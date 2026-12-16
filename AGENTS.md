# Homelab_Services

Docker Compose stacks for arch-server (Proxmox VM 100) and the tools to back up and rebuild
arch-server and network-server (VM 101; its stacks live in the repo Homelab-Network).

## Layout
- `<Stack>/docker-compose.yml`: one folder per stack. Git-ignored live state (the nightly backup
  copies it): every `.env` and `config/`, `Vaultwarden/data/`, `Seafile/data/`.
- `start.sh` / `down.sh`: start or remove all stacks on arch-server.
- `deploy/`: `install.py` (Arch ISO installer), `restore.sh`, `backup.sh`, `hosts/*.json`
  (profiles `services`, `network`), `files/` (copied into `/`), `systemd/`, `proxmox/`, `tests/`.
  Runbooks: `deploy/README.md` (rebuild), `deploy/proxmox-host.md` (host and VM setup),
  `deploy/storage.md` (storage, TRIM, VM repair).

## Gate
`make check` (shellcheck, py_compile, pytest, `docker compose config`). Hook: `.githooks/pre-commit`
(`git config core.hooksPath .githooks`).

## Invariants
- Databases stay on the VM disk, never on NFS. One exception by operator choice: Portainer's data
  (`/mnt/lab_data/portainer-data`). The NAS holds media (`/mnt/lab_data`), personal
  files (`/mnt/personal`) and the backup copies (`/mnt/appdata`).
- Docker starts only with `/mnt/lab_data` and `/mnt/personal` mounted (`RequiresMountsFor`).
- Sonarr/Radarr see library and downloads under one mount (`/data`) so imports are hardlinks.
- The lab is read-only for agents unless the operator approves the exact change.
- The repo becomes public: no hardware details, serials, LAN IPs, MAC addresses or secrets in
  tracked files (`deploy/tests` checks IPs and MACs). The NAS address is an `install.py --nas`
  argument; the real VM configs `deploy/proxmox/*.conf` are git-ignored.
- Docs state the current state, not history. Git keeps the history.
