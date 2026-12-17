# Gen3D Monitor Admin

Deploy this folder as an independent Node service rooted at `admin-dashboard`. Use Node 22.12 or newer.

- Build command `npm ci && npm run build`
- Start command `npm start`
- Set `NODE_ENV=production`, `MONGODB_URI`, `MONGODB_DATABASE` (defaults to `Gen3DModel`), and `ADMIN_SESSION_SECRET` (a separate random secret of at least 32 characters). Use HTTPS in production.
- Grant the server database account read access to `team_credentials`, `monitor_usage` and `monitor_metadata_sync`. Add an administrator credential through your existing credential management with `role: "admin"`. The website accepts only credentials with that role, case-insensitively. Keys stay server-side after verification.
- The dashboard displays persisted operator sessions and the latest synchronized scene snapshot, including slice timing. Refresh requests the latest database records. Missing logouts and activity that never reached the database cannot be inferred.
- Scene and operator data are private. Restrict deployment access to authorized administrators. On a reverse proxy the login throttle defaults to the connecting peer address and can apply across users behind the same proxy.

