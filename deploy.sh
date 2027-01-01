#!/usr/bin/env bash
# Deploys Campus Nexus on Namecheap shared hosting. See docs/deployment.md.
#
#   deploy.sh            deploy the latest tested version
#   deploy.sh --auto     the same, for cron: silent when there is nothing to do
#   deploy.sh --undo     put the previous version's code back
#   deploy.sh --backup   back up the database and uploaded files
#   deploy.sh --check    report whether this server is ready; changes nothing
set -uo pipefail

PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
# Passenger watches tmp/restart.txt in the cPanel app root. On the live server
# that is the folder above this checkout.
if [ -z "${APP_ROOT:-}" ]; then
  APP_ROOT="$PROJECT_DIR"
  if [ -f "$PROJECT_DIR/../passenger_wsgi.py" ]; then APP_ROOT="$(cd "$PROJECT_DIR/.." && pwd)"; fi
fi
VIRTUALENV="${VIRTUALENV:-/home/codemsdx/virtualenv/campusnexus.codersug.com/3.12}"
# CI moves this branch forward only after the tests pass on main.
BRANCH="${BRANCH:-production}"
STATE_DIR="${STATE_DIR:-$HOME/campusnexus-backups}"
SITE_URL="${SITE_URL:-https://campusnexus.codersug.com}"
HEALTH_ATTEMPTS="${HEALTH_ATTEMPTS:-12}"
HEALTH_DELAY="${HEALTH_DELAY:-5}"
export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-core.settings.production}"

say() { echo "$*"; }
record() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$STATE_DIR/history.log"; }
short() { git rev-parse --short "$1"; }

activate() {
  local dir
  for dir in "$VIRTUALENV" .nexusenv .venv; do
    if [ -f "$dir/bin/activate" ]; then
      set +u
      # shellcheck disable=SC1091
      source "$dir/bin/activate"
      set -u
      return 0
    fi
  done
  say "Error: no Python virtual environment found at $VIRTUALENV."
  return 1
}

# Uploaded files and generated themes live in media/ and change on the server.
local_changes() { git status --porcelain --untracked-files=no -- . ':!media' ':!tmp/restart.txt'; }

applied_migrations() {
  python -c '
import django
django.setup()
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
print(len(MigrationRecorder(connection).applied_migrations()))
'
}

page_ok() { [ "$(curl -sL -o /dev/null -m 20 -w '%{http_code}' "$SITE_URL$1")" = "200" ]; }

pages_ok() {
  page_ok /api/health/ && page_ok /admin/login/ || return 1
  [ ! -f campus_nexus/static/staff/manifest.json ] || page_ok /staff/
}

# The old processes can keep answering for a moment after a restart. The site
# reports which release it runs, so wait for the new one. Versions older than
# this script report nothing; for those, the pause before each attempt must do.
new_release_running() {
  grep -q X-Release core/views.py || return 0
  curl -s -m 20 -D - -o /dev/null "$SITE_URL/api/health/" | tr -d '\r' | grep -qi "^x-release: $(git rev-parse HEAD)\$"
}

site_healthy() {
  local attempt
  for ((attempt = 1; attempt <= HEALTH_ATTEMPTS; attempt++)); do
    sleep "$HEALTH_DELAY"
    if new_release_running && pages_ok; then return 0; fi
  done
  say "Error: the site did not answer correctly after the restart."
  return 1
}

BACKUP_COMMAND=campus_nexus/management/commands/backup_site.py

# backup_database COMMIT: the first deploy of this script runs over a version
# that has no backup_site command yet, so take the command from COMMIT.
backup_database() {
  if [ -f "$BACKUP_COMMAND" ]; then
    python manage.py backup_site "$STATE_DIR"
  else
    git show "$1:$BACKUP_COMMAND" | python -c '
import sys, django
from django.core.management import call_command
django.setup()
module = {"__name__": "backup_site"}
exec(sys.stdin.read(), module)
call_command(module["Command"](), sys.argv[1])
' "$STATE_DIR"
  fi
}

restart_and_verify() {
  mkdir -p tmp "$APP_ROOT/tmp" && git rev-parse HEAD > tmp/release &&
    touch "$APP_ROOT/tmp/restart.txt" && site_healthy
}

release() {
  say "Installing dependencies..." && pip install --quiet --disable-pip-version-check -r requirements.txt &&
    say "Checking the code..." && python manage.py check --deploy &&
    say "Updating the database..." && python manage.py migrate --noinput &&
    say "Collecting static files..." && python manage.py collectstatic --noinput --verbosity 0 &&
    say "Restarting and checking the site..." && restart_and_verify
}

# put_back COMMIT: return the code, not the database, to COMMIT.
put_back() {
  local from
  from="$(git rev-parse HEAD)"
  # --keep preserves changed media files, and stops rather than overwrite one.
  git reset --quiet --keep "$1" || return 1
  if ! git diff --quiet "$from" "$1" -- requirements.txt; then
    pip install --quiet --disable-pip-version-check -r requirements.txt || return 1
  fi
  python manage.py collectstatic --noinput --verbosity 0 && restart_and_verify
}

stop_deploy() { # COMMIT MESSAGE: cron will not retry COMMIT
  echo "$1" > "$STATE_DIR/skip"
  record "FAILED $(short "$1"): $2"
  say "Error: $2"
  return 1
}

deploy() {
  local auto="$1" old new before after
  if ! git fetch --quiet origin "$BRANCH"; then
    record "Could not fetch $BRANCH from GitHub"
    [ "$auto" = yes ] || say "Error: could not fetch the $BRANCH branch from GitHub."
    return 1
  fi
  old="$(git rev-parse HEAD)"
  new="$(git rev-parse FETCH_HEAD)"

  if git merge-base --is-ancestor "$new" "$old"; then
    [ "$auto" = yes ] || say "Already up to date ($(short "$old"))."
    return 0
  fi
  if [ "$auto" = yes ] && [ "$(cat "$STATE_DIR/skip" 2>/dev/null)" = "$new" ]; then
    return 0
  fi

  say "Deploying $(short "$new") over $(short "$old")..."
  if [ -n "$(local_changes)" ]; then
    local_changes
    stop_deploy "$new" "files were edited on the server. Nothing was changed."
    return 1
  fi
  activate || { stop_deploy "$new" "no virtual environment. Nothing was changed."; return 1; }

  say "Backing up the database..."
  if ! backup_database "$new"; then
    stop_deploy "$new" "the backup failed. Nothing was changed."
    return 1
  fi
  if ! before="$(applied_migrations)"; then
    stop_deploy "$new" "the database could not be read. Nothing was changed."
    return 1
  fi
  if ! git merge --quiet --ff-only "$new"; then
    stop_deploy "$new" "the new code could not be merged. Nothing was changed."
    return 1
  fi

  if release; then
    after="$(applied_migrations)"
    echo "$old" > "$STATE_DIR/previous"
    rm -f "$STATE_DIR/skip" "$STATE_DIR/migrations-ran"
    [ "$before" = "$after" ] || touch "$STATE_DIR/migrations-ran"
    record "Deployed $(short "$new") (was $(short "$old"))"
    say "Deployment complete: $(short "$new") is live."
    return 0
  fi

  say "The deployment failed. Putting $(short "$old") back..."
  after="$(applied_migrations)"
  if put_back "$old"; then
    stop_deploy "$new" "the new version did not work. The previous version is live again."
  else
    stop_deploy "$new" "the new version did not work, and the previous one did not come back cleanly. Check the site now."
  fi
  if [ "$before" != "$after" ]; then
    say "Note: database changes from $(short "$new") were applied and remain. See docs/deployment.md."
  fi
  return 1
}

undo() {
  local previous current
  previous="$(cat "$STATE_DIR/previous" 2>/dev/null)"
  current="$(git rev-parse HEAD)"
  if [ -z "$previous" ]; then
    say "Error: there is no earlier deployment to go back to."
    return 1
  fi
  if [ -n "$(local_changes)" ]; then
    local_changes
    say "Error: files were edited on the server. Nothing was changed."
    return 1
  fi
  activate || return 1
  say "Going back from $(short "$current") to $(short "$previous")..."
  echo "$current" > "$STATE_DIR/skip"
  if ! put_back "$previous"; then
    record "FAILED undo to $(short "$previous")"
    say "Error: the undo did not finish cleanly. Check the site now."
    return 1
  fi
  rm -f "$STATE_DIR/previous"
  record "Undid $(short "$current"), back to $(short "$previous")"
  say "Done: $(short "$previous") is live. Cron will wait for a newer version."
  if [ -f "$STATE_DIR/migrations-ran" ]; then
    say "Note: that deployment also changed the database, and those changes remain. See docs/deployment.md."
  fi
}

check_server() {
  local ok=0
  report() { if [ "$1" = 0 ]; then say "OK    $2"; else say "FAIL  $2"; ok=1; fi; }
  git rev-parse --verify --quiet HEAD >/dev/null; report $? "The website folder is a Git checkout"
  git ls-remote --exit-code origin "refs/heads/$BRANCH" >/dev/null 2>&1; report $? "GitHub is reachable and has a $BRANCH branch"
  [ -z "$(local_changes)" ]; report $? "No code files were edited on the server"
  grep -qs PassengerAppRoot "$APP_ROOT/.htaccess"; report $? "App folder is $APP_ROOT"
  activate >/dev/null; report $? "Python virtual environment"
  python manage.py migrate --check >/dev/null 2>&1; report $? "Database reachable and up to date"
  command -v mysqldump >/dev/null || command -v mariadb-dump >/dev/null; report $? "Database backup tool"
  command -v flock >/dev/null; report $? "Lock tool (flock)"
  pages_ok; report $? "The site answers"
  say "Free disk space (your plan's quota may be lower): $(df -h "$HOME" | awk 'NR==2 {print $4}')"
  return $ok
}

main() {
  cd "$PROJECT_DIR" || exit 1
  local mode="${1:-}"
  case "$mode" in
    --check) check_server; exit $? ;;
    "" | --auto | --undo | --backup) ;;
    *) say "Usage: deploy.sh [--auto | --undo | --backup | --check]"; exit 2 ;;
  esac

  mkdir -p "$STATE_DIR" && chmod 700 "$STATE_DIR" || exit 1
  exec 9> "$STATE_DIR/lock"
  # A backup waits its turn: cron may start it in the same minute as a deploy.
  local wait=0
  [ "$mode" != --backup ] || wait=900
  if ! flock -w "$wait" 9; then
    [ "$mode" = --auto ] || say "Another deployment or backup is running (or flock is missing). Try again shortly."
    [ "$mode" = --auto ]; exit
  fi

  case "$mode" in
    "") deploy no ;;
    --auto) deploy yes ;;
    --undo) undo ;;
    --backup) activate && python manage.py backup_site "$STATE_DIR" --media ;;
  esac
  exit $?
}

# Bash reads main whole before running it, so replacing this file mid-deploy is safe.
main "$@"
