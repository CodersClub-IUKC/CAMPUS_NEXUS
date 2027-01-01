# Deployment

Campus Nexus runs on Namecheap shared hosting as a cPanel Python app. The app folder is `~/campusnexus.codersug.com`. It holds `passenger_wsgi.py` and `tmp/restart.txt`, and the Git checkout is in its `CAMPUS_NEXUS` folder.

1. A pull request is merged into `main`.
2. GitHub runs the tests. If they pass, it moves the `production` branch to that version.
3. The server fetches `production` with `deploy.sh`, either from cron or when someone runs it.

Nothing on GitHub holds a password or key for the server.

`deploy.sh` backs up the database, updates the code, dependencies, database and static files, restarts the app, then checks that the new version answers. If a step fails, it puts the previous code back.

The staff app's built files are in the repository, so the server does not need Node.js.

## Commands

Run these in cPanel > Terminal:

```bash
cd ~/campusnexus.codersug.com/CAMPUS_NEXUS
bash deploy.sh            # deploy the latest tested version
bash deploy.sh --undo     # put the previous version's code back
bash deploy.sh --backup   # back up the database and uploaded files
bash deploy.sh --check    # report whether the server is ready; changes nothing
```

Backups and `history.log`, the list of past deployments, are in `~/campusnexus-backups`. It is outside the website folder because backups contain member data. The last 14 database backups and 2 uploaded-file backups are kept.

## First-time setup

The version on the server does not have the new script yet, so run it once from a temporary copy. Do this after `production` appears in GitHub's branch list.

```bash
cd ~/campusnexus.codersug.com/CAMPUS_NEXUS
git fetch origin production
git show FETCH_HEAD:deploy.sh > ~/first-deploy.sh
PROJECT_DIR=$PWD bash ~/first-deploy.sh --check
```

Continue only if every line says `OK`:

```bash
PROJECT_DIR=$PWD bash ~/first-deploy.sh
rm ~/first-deploy.sh
```

Then add two jobs in cPanel > Cron Jobs. Namecheap does not allow intervals under 5 minutes. The server clock is 8 hours behind Kampala in winter and 7 in summer.

| When | Command |
| --- | --- |
| Every 5 minutes (`*/5 * * * *`) | `/bin/bash $HOME/campusnexus.codersug.com/CAMPUS_NEXUS/deploy.sh --auto` |
| Every night, 3:03 AM in Kampala (`3 19 * * *`) | `/bin/bash $HOME/campusnexus.codersug.com/CAMPUS_NEXUS/deploy.sh --backup` |

With the first job, a merge goes live by itself. Leave it out to deploy by hand. It prints nothing unless it deploys, so a cron email address in cPanel receives one message per deployment.

Keep `GITHUB_DEPLOY_WEBHOOK_ENABLED` off. Cron replaces the webhook.

## When a deployment fails

The previous code is put back and cron does not retry that version. Fix the problem and merge again. To retry the same version, run `bash deploy.sh`.

If the message says files were edited on the server, run `git status` to see them. Move the edits into a pull request, then discard them with `git checkout -- <file>`.

## Undo and the database

Undo and automatic recovery change the code only. Database changes stay, because restoring a backup would also erase everything members and staff saved since it was made. Old code usually works with a newer database, but not always: a new required column, for example, can stop the old code from saving.

Restore a backup only when data is damaged:

1. Stop the app in cPanel > Setup Python App.
2. Run `bash deploy.sh --backup` to keep a copy of the current state.
3. In phpMyAdmin, drop all tables in the Campus Nexus database.
4. Activate the virtual environment and load the backup:

   ```bash
   source ~/virtualenv/campusnexus.codersug.com/3.12/bin/activate
   export DJANGO_SETTINGS_MODULE=core.settings.production
   gunzip -c ~/campusnexus-backups/database-<date>.sql.gz | python manage.py dbshell
   ```

5. Start the app.

These backups are on the same server as the site, so download one regularly. Namecheap's own backups are a last resort.
