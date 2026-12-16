# Home lab storage runbook

Covers: the storage on the Proxmox host `prox`, the LVM thin pool, TRIM, and how
to repair a VM that loses its kernel. VM settings: `proxmox-host.md`.

## 1. Storage layout

The hypervisor sees **one** disk for the VM disks. Everything virtual lives on it.

```
/dev/sde   KINGSTON SA400S37240G, 224 GB
└─ sde3    222.57 G  →  VG "pve"   (VFree = 0)
   ├─ root              65.64 G   Proxmox OS
   ├─ swap               8.00 G
   └─ thin pool data   146.27 G   ← all VM disks
      ├─ vm-100-disk-0   80 G     arch-server
      ├─ vm-101-disk-1   20 G     network-server
      ├─ vm-103-disk-1   35 G     truenas (its boot disk)
      └─ vm-1xx-disk-0    4 M     EFI variable store, one per VM
```

The NAS data is **not** on this disk. The SATA controller `00:17.0`
(Intel 8086:43d2) is passed to VM 103 with `hostpci0: 0000:00:17` and driver
`vfio-pci`. The physical disks behind it form the TrueNAS pool `Main`: 50.9 T
capacity, 12.5 T allocated (`zpool list Main`). The `Main/media` export reports
25 T in `df` on arch-server (5.9 T used, 19 T available).

That is why the host SSD is the bottleneck: the NAS pool is large, but it does
not add space to the thin pool.

---

## 2. Three different things called "pool"

This naming causes real confusion. Keep them apart.

| Name | What it is | Where it lives |
|---|---|---|
| `pve/data` | Proxmox LVM thin pool | the 224 GB SSD |
| `boot-pool` | TrueNAS ZFS pool with the TrueNAS OS | inside `vm-103-disk-1` |
| `Main` | TrueNAS ZFS pool with your data | physical disks on the passed-through controller |

- TRIM on `Main` frees blocks on the physical disks. It does **not** free Proxmox space.
- TRIM on `boot-pool` sends discards to `vm-103-disk-1`. It **does** free Proxmox space.

A full thin pool does not look full inside the guests: the guests show free
space while the host refuses every write. Always check the host (section 6).

---

## 3. Return space when the thin pool is full

### 3.1 Give the pool headroom

```
lvextend -l +100%FREE /dev/pve/data
```

This runs online: no VM stops. It needs free space in the volume group.

### 3.2 Return the dead blocks

On each Arch guest:

```
sudo fstrim -av
```

### 3.3 Repair a VM that cannot boot

See section 5.

### 3.4 Return the TrueNAS blocks

Inside TrueNAS:

```
sudo zpool set autotrim=on boot-pool
sudo zpool trim boot-pool
sudo zpool status -t boot-pool
```

This sends discards to `vm-103-disk-1` and frees Proxmox space (section 2).

---

## 4. TRIM settings to keep

| Where | Setting | Why |
|---|---|---|
| Each Proxmox VM disk | `discard=on` in the disk line | lets the guest TRIM reach the thin pool |
| Each Arch guest | `sudo systemctl enable --now fstrim.timer` | weekly batched trim, `Persistent=true` |
| TrueNAS `boot-pool` | `autotrim=on` | ZFS returns freed blocks by itself |
| TrueNAS `Main` | leave autotrim **off** | spinning disks gain nothing from it |
| Host filesystems | no `discard` mount option | batch trim is better for thin storage |

Current state: `discard=on` is set on the VM disks. `fstrim.timer` is enabled on
`arch-server` and `network-server`. TrueNAS autotrims `boot-pool`.

---

## 5. Repair a VM that cannot boot (kernel missing)

Symptom at the console: `error: file '/boot/vmlinuz-linux' not found`, then
`error: you need to load the kernel first`.

Do **not** add an ISO. Repair the disk from the host instead:

```
qm stop 101
LOOP=$(losetup -Pf --show /dev/pve/vm-101-disk-1)
mkdir -p /mnt/netroot
mount ${LOOP}p3 /mnt/netroot                      # mount the root partition
cat /mnt/netroot/etc/fstab                        # read it: root partition and ESP mount point
mount ${LOOP}p1 /mnt/netroot/boot/efi             # mount the ESP where the fstab says
for d in dev proc sys; do mount --bind /$d /mnt/netroot/$d; done
ls /mnt/netroot/boot                              # confirms the kernel is missing
```

Then repair the package database and reinstall the kernel:

```
rm -f /mnt/netroot/var/lib/pacman/db.lck
chroot /mnt/netroot sh -c "pacman -U --noconfirm --overwrite '*' /var/cache/pacman/pkg/linux-*.pkg.tar.zst"
chroot /mnt/netroot pacman -Syu --noconfirm   # finish the interrupted upgrade
chroot /mnt/netroot grub-mkconfig -o /boot/grub/grub.cfg
```

The glob must expand inside the chroot, where the package cache lives.

Clean up before you start the VM:

```
sync
umount -R /mnt/netroot
losetup -d $LOOP
e2fsck -f -p ${LOOP}p3                       # after an unclean stop
qm start 101
```

### Rules

1. **Stop the VM before you mount its disk.** Two writable mounts of one filesystem corrupt it.
2. **Check the guest `/etc/fstab`.** It tells you the root partition and where the ESP mounts. Do not guess.
3. **Delete the stale `db.lck`.** An interrupted transaction leaves it behind.
4. **Drop broken local database entries.** A directory with a 0-byte `desc` or `files` blocks every install. Remove it, then reinstall with `--overwrite '*'`.
5. **Use the package cache first.** `/var/cache/pacman/pkg` restores a kernel with no network and no partial upgrade.
6. **Unmount everything before starting the VM.** If `umount -R` reports a busy mount, stop and fix it. Never start the VM anyway.
7. **Run `e2fsck -f -p` after any unclean stop.**

---

## 6. Regular checks

Run these monthly, and after any failed upgrade.

```
lvs -o lv_name,lv_size,data_percent pve
vgs --units g
pvesm status
qm list
```

Watch the `data` line in `lvs`.

- Below 80%: fine.
- At 85%: act. Trim the guests, or remove a stale file.
- At 95%: urgent. Writes are about to fail.

Guest free space:

```
df -h
```

---

## 7. Hard limits to remember

1. **The volume group is fully allocated.** `VFree 0`. No new VM and no new disk until you add hardware.
2. **One 224 GB consumer SSD holds the whole estate.** Adding a second disk to `pve` is the only durable fix.
3. **Autoextend cannot save you.** The default threshold is 100%, and it needs free VG space that you do not have.
4. **A full thin pool does not look full inside the guests.** Always check the host.

---

## 8. Related notes

- The fstab line `install.py` writes for the media share (NAS address is the `--nas` argument):
  `<NAS IP>:/mnt/Main/media  /mnt/lab_data  nfs  defaults,_netdev  0  0`
- Start order on the hypervisor: NAS first (`startup: order=1`), `arch-server`
  (`order=1000`) last. arch-server mounts `/mnt/lab_data` from TrueNAS over NFS,
  so it must start after the NAS is serving.