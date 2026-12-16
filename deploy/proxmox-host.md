# Proxmox host and VM setup

Host `prox` runs three VMs: 100 arch-server, 101 network-server, 103 truenas.
This file covers host setup and the VM settings. Storage layout and TRIM: `storage.md`.
Rebuild runbook: `README.md` (this folder).

## Host scripts

Run on the Proxmox host (tteck/Proxmox helper scripts):

```bash
bash -c "$(wget -qLO - https://github.com/tteck/Proxmox/raw/main/misc/microcode.sh)"
bash -c "$(wget -qLO - https://github.com/tteck/Proxmox/raw/main/misc/scaling-governor.sh)" - schedutil
bash -c "$(wget -qLO - https://github.com/tteck/Proxmox/raw/main/misc/post-pve-install.sh)"
```

## VM settings

All VMs: BIOS OVMF (UEFI), machine q35, CPU type `host` (flags `+pdpe1gb`),
`virtio-scsi-single`, guest agent on, `discard=on,iothread=1,ssd=1` on the data disk,
4M EFI disk, `onboot: 1`.

| Setting | 100 arch-server | 101 network-server |
|---|---|---|
| CPU | 16 cores | 2 cores |
| RAM | 18 GB | 1 GB |
| Data disk | 80G (`vm-100-disk-0`) | 20G (`vm-101-disk-1`) |
| GPU passthrough | Intel iGPU: `hostpci0: 0000:00:02,pcie=1,x-vga=1` | none |
| Startup order | `order=1000` (starts after truenas, `order=1`) | default |

arch-server mounts `/mnt/lab_data` from the NAS over NFS, so it must start after
truenas serves. The iGPU gives arch-server hardware video encoding (see the
Jellyfin and Immich READMEs).

### Add an EFI disk and boot option

Create the VM with the OVMF BIOS and Proxmox adds the EFI disk and a boot option
(follow the Proxmox guide for OVMF VMs).

### Attach a physical disk

List the disk IDs:

```bash
ls -n /dev/disk/by-id/
```

Attach a disk to the VM (replace `*X*` and `*disk id*`):

```bash
/sbin/qm set 100 -virtio*X* /dev/disk/by-id/*disk id*
```

### NFS mounts (written by `install.py`)

`install.py` writes the fstab entries from `deploy/hosts/<profile>.json`. The NAS
address is the `--nas` argument:

- `<NAS IP>:/mnt/Main/media` → `/mnt/lab_data`
- `<NAS IP>:/mnt/Main/personal` → `/mnt/personal`

Options: `defaults,_netdev`. Use NFS, not mergerfs.

### Docker network

`homelab-restore` creates the network if it is missing:

```bash
docker network create --subnet=172.18.0.0/16 main_net
```