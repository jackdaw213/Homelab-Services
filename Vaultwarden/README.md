# Vaultwarden

Self-hosted Bitwarden-compatible server. One container: SQLite is built in and
websockets run on the same port (v1.31+). All clients stay official Bitwarden
apps and extensions — in each client, set the server URL to
`https://vaultwarden.jackdawmd.duckdns.org` before logging in.

The web vault lives at the same URL.

## Deploy (on arch-server)

1. `git pull`
2. Generate the admin token hash (you type a password; that password unlocks
   `/admin` later). Copy the printed `$argon2id$...` string:
   ```
   docker run --rm -it vaultwarden/server /vaultwarden hash
   ```
3. Create `.env` in this folder. Single quotes matter:
   ```
   VAULTWARDEN_ADMIN_TOKEN='$argon2id$v=19$m=65540,t=3,p=4$...'
   ```
4. `docker compose up -d`
5. Nginx Proxy Manager: proxy host `vaultwarden.jackdawmd.duckdns.org` →
   `<arch-server IP>:8222`, request a Let's Encrypt cert, Force SSL,
   WebSockets support on. No DNS change needed (AdGuard already rewrites
   `*.jackdawmd.duckdns.org` to NPM; DuckDNS serves the wildcard publicly).
6. Open the web vault and log in. A rebuild restores the account from the
   backup; there is no signup step.
7. Signups stay closed: `docker-compose.yml` sets `SIGNUPS_ALLOWED=false`.
8. Enable 2FA in the vault (TOTP or WebAuthn — no SMTP needed).

No SMTP is configured: no email invites, no login alerts, and a lost master
password has no reset path. Keep an encrypted vault export
(Tools → Export vault) somewhere safe.

## Backup

The nightly `homelab-backup@services` (`deploy/backup.sh`) stops this stack and copies the whole
folder, `./data` included, to `/mnt/appdata/services/`. Restore one stack:
`sudo homelab-restore services --only Vaultwarden` (`deploy/README.md`).

## Bulk URI match fix

`set-host-match.mjs` sets URI match detection = Host on every item under
`*.jackdawmd.duckdns.org` (stops one subdomain offering another subdomain's
logins). When adding a new service you can instead just set Match detection →
Host by hand (gear icon next to the URI field). Run the script after a `bw login`:
see the usage comment at the top of the file.
