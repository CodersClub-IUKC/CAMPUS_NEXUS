# Staff app

The React admin at `/staff/`. Django serves it, signs staff in and decides what each role may see and change.

- `npm ci`, then `npm run dev` for development (run Django on port 8000 as well, and sign in at `/admin/` first).
- `npm run build` writes to `campus_nexus/static/staff/`. **Commit the result**: the server has no Node.js, and CI fails if the committed build is out of date.
- `npm run lint` and `npm test` are what CI runs.

The data comes from `campus_nexus/staff/`. Writes go through the matching class in `campus_nexus/admin.py`, so permissions and validation live there, not here.
