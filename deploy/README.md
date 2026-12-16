# Rebuild runbook (arch-server, network-server)

The NAS (TrueNAS VM 103) holds three datasets:

| Dataset | Mounted at (arch-server) | Content | Snapshots |
|---|---|---|---|
| `Main/media` | `/mnt/lab_data` | movies, tvseries, downloads, TubeArchivist, Immich model cache, Portainer data | no |
| `Main/personal` | `/mnt/personal` | `immich/` (Immich uploads), `seafile/` (Seafile files) | no |
| `Main/appdata` | `/mnt/appdata` (both VMs, automount) | nightly copy of each VM's service state | daily 05:30 (30 days), monthly (6 months) |

Databases stay on the VM disk (Immich Postgres, Seafile MariaDB, Memos, Vaultwarden, *arr SQLite).
`homelab-backup@<profile>.timer` copies them to `appdata` at 04:30. Each stack stops while its
files are copied (about 1 to 20 s after the first run).

## Nightly backup

- Script: `deploy/backup.sh` → installed as `/usr/local/sbin/homelab-backup`.
- Run by hand: `sudo systemctl start homelab-backup@services` (or `@network`).
- Result: `/mnt/appdata/<profile>/LAST_BACKUP` (`<time> OK` or `<time> FAILED <items>`); a failure
  also leaves the unit failed (`systemctl --failed`).
- Revert one bad config: copy the files back from
  `/mnt/appdata/.zfs/snapshot/<snapshot>/<profile>/stacks/...` (TrueNAS: Datasets → appdata → Snapshots).

## Rebuild a VM

1. Proxmox: if the VM is gone, re-create it from `deploy/proxmox/<id>.conf`. Git tracks only
   `<id>.conf.example`; the real file with the MAC address is git-ignored (copies: the operator's PC and
   `/etc/pve/qemu-server/` on the Proxmox host). Keep the
   MAC address: the router gives the IP by MAC. Host and VM setup details: `deploy/proxmox-host.md`.
   Storage layout and TRIM: `deploy/storage.md`. Attach the Arch ISO and boot it.
2. On the ISO, as root:
   ```
   pacman -Sy --noconfirm git
   git clone https://<github-token>@github.com/jackdaw213/Homelab-Services.git
   python Homelab-Services/deploy/install.py services --nas <NAS IP>   # or: network
   ```
   It asks you to type `erase /dev/sda` and a password for `jackdaw`, then installs and reboots.
   Before that, in Proxmox, remove the ISO (CD/DVD → "Do not use any media"): a reboot from
   inside the VM keeps the old boot order, so the VM boots the ISO again otherwise.
3. After the reboot, log in as `jackdaw`:
   ```
   sudo homelab-restore services                            # or: network
   ```
   Step 2 installed `deploy/restore.sh` as `/usr/local/sbin/homelab-restore`.
   It checks `LAST_BACKUP`, copies the state back, creates `main_net`, starts all stacks and
   prints a status table.

Restore drill (test VM): `install.py <profile> --nas <NAS IP> --drill` (NFS read-only, no backup timer), then
`homelab-restore <profile> --only "Vaultwarden Memos"`.

## Sonarr / Radarr imports

Sonarr and Radarr mount `/mnt/lab_data` as `/data` (one file system), so an import is a hardlink:
the file exists once on disk, in `downloads/` and in the library. qBittorrent stops a torrent at
ratio 1; then Sonarr/Radarr ("Remove Completed") remove the torrent and its download link, and
only the library file stays. Remote path mapping: qbittorrent `/downloads/` → `/data/downloads/`.
