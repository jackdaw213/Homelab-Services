#!/usr/bin/env python3
"""Install a home lab VM from the Arch ISO.

Usage (as root on the Arch ISO, from a copy of this repo):
    python deploy/install.py services --nas <NAS IP>   # arch-server (VM 100)
    python deploy/install.py network --nas <NAS IP>    # network-server (VM 101)

Options:
    --nas ADDRESS     NAS (TrueNAS VM 103) address for the NFS lines in /etc/fstab
    --disk /dev/sdX   target disk (default /dev/sda); everything on it is erased
    --drill           restore test: NFS mounts read-only, no backup timer
    --no-reboot       stay in the ISO after the install

After the reboot, log in as jackdaw and run: sudo homelab-restore <profile>
Profiles: deploy/hosts/common.json + deploy/hosts/<profile>.json. Files to copy into
the new system: deploy/files/common/ and deploy/files/<profile>/ (paths from /).
"""

import argparse
import getpass
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

DEPLOY = Path(__file__).resolve().parent
REPO = DEPLOY.parent
PROFILES = ("services", "network")
TARGET = Path("/mnt")


def run(cmd, **kw):
    """Run a command (list or shell string), print it first, stop on error."""
    shown = cmd if isinstance(cmd, str) else shlex.join(map(str, cmd))
    print(f"[+] {shown}", flush=True)
    subprocess.run(cmd, shell=isinstance(cmd, str), check=True, **kw)


def chroot(script, user=None):
    """Run a bash script inside the new system, as root or as a user."""
    cmd = ["arch-chroot", str(TARGET)]
    if user:
        cmd += ["runuser", "-u", user, "--"]
    run(cmd + ["bash", "-euxc", script])


def load_profile(name):
    common = json.loads((DEPLOY / "hosts/common.json").read_text())
    host = json.loads((DEPLOY / f"hosts/{name}.json").read_text())
    cfg = dict(common)
    for key, value in host.items():
        cfg[key] = common[key] + value if isinstance(value, list) and key in common else value
    cfg["profile"] = name
    return cfg


def fstab_lines(cfg, drill):
    """NFS lines for /etc/fstab. A drill mounts every share read-only."""
    lines = []
    for share in cfg["nfs"] + [cfg["appdata"]]:
        options = share["options"] + (",ro" if drill else "")
        lines.append(f"{cfg['nas']}:{share['export']}  {share['mount']}  nfs  {options}  0  0")
    return lines


def disk_gib(disk):
    out = subprocess.check_output(["lsblk", "-bdno", "SIZE", disk], text=True)
    return int(out.strip()) / 1024**3


def preflight(cfg, disk, drill):
    if os.geteuid() != 0:
        sys.exit("Run as root.")
    if not Path("/sys/firmware/efi").is_dir():
        sys.exit("Not booted in UEFI mode.")
    size = disk_gib(disk)
    low, high = cfg["disk_gib"]
    # A drill VM may have a smaller disk; the upper limit protects data disks.
    if size > high or (size < low and not drill):
        sys.exit(f"{disk} is {size:.0f} GiB; profile {cfg['profile']} expects {low}-{high} GiB.")
    run(["lsblk", "-o", "NAME,SIZE,TYPE,MOUNTPOINTS", disk])
    answer = input(f"Type 'erase {disk}' to erase it and install {cfg['hostname']}: ")
    if answer.strip() != f"erase {disk}":
        sys.exit("Stopped: no changes made.")


def ask_password(user):
    while True:
        first = getpass.getpass(f"Password for {user}: ")
        if first and first == getpass.getpass("Again: "):
            return first
        print("Empty or not the same. Try again.")


def partition(disk):
    part = "p" if disk[-1].isdigit() else ""
    efi, root = f"{disk}{part}1", f"{disk}{part}2"
    run(["wipefs", "-af", disk])
    run(["sfdisk", disk], input=b"label: gpt\nsize=1GiB, type=U\ntype=L\n")
    run(["udevadm", "settle"])
    run(["mkfs.fat", "-F", "32", efi])
    run(["mkfs.ext4", "-F", root])
    run(["mount", root, TARGET])
    run(["mount", "--mkdir", efi, TARGET / "boot/efi"])


def tune_pacman(conf):
    text = Path(conf).read_text()
    text = text.replace("#ParallelDownloads = 5", "ParallelDownloads = 10")
    text = text.replace("#Color", "Color\nILoveCandy")
    text = text.replace("#[multilib]\n#Include", "[multilib]\nInclude")
    Path(conf).write_text(text)


def copy_tree(src, dst):
    if src.is_dir():
        run(["cp", "-a", "--no-preserve=ownership", f"{src}/.", str(dst)])


def install(cfg, disk, drill, password):
    user = cfg["user"]
    home = TARGET / "home" / user

    tune_pacman("/etc/pacman.conf")
    run("timedatectl set-ntp true")
    run("pacman -Sy --needed --noconfirm archlinux-keyring")
    partition(disk)
    run(["pacstrap", "-K", TARGET] + cfg["packages"])

    run(f"genfstab -U {TARGET} >> {TARGET}/etc/fstab")
    with open(TARGET / "etc/fstab", "a") as fstab:
        fstab.write("\n# NAS (TrueNAS VM 103)\n" + "\n".join(fstab_lines(cfg, drill)) + "\n")
    tune_pacman(TARGET / "etc/pacman.conf")
    (TARGET / "etc/hostname").write_text(cfg["hostname"] + "\n")
    (TARGET / "etc/hosts").write_text(
        f"127.0.0.1 localhost\n::1 localhost\n127.0.1.1 {cfg['hostname']}\n")
    (TARGET / "etc/locale.gen").write_text(f"{cfg['locale']} UTF-8\n")
    (TARGET / "etc/locale.conf").write_text(f"LANG={cfg['locale']}\n")
    (TARGET / "etc/sudoers.d/10-wheel").write_text("%wheel ALL=(ALL) ALL\n")

    copy_tree(DEPLOY / "files/common", TARGET)
    copy_tree(DEPLOY / f"files/{cfg['profile']}", TARGET)
    run(["install", "-m755", DEPLOY / "backup.sh", TARGET / "usr/local/sbin/homelab-backup"])
    run(["install", "-m755", DEPLOY / "restore.sh", TARGET / "usr/local/sbin/homelab-restore"])
    for unit in ("homelab-backup@.service", "homelab-backup@.timer"):
        run(["install", "-m644", DEPLOY / "systemd" / unit, TARGET / "etc/systemd/system" / unit])

    mounts = " ".join(s["mount"] for s in cfg["nfs"] + [cfg["appdata"]])
    chroot(f"""
        ln -sf /usr/share/zoneinfo/{cfg['timezone']} /etc/localtime
        hwclock --systohc
        locale-gen
        useradd -m -G {','.join(cfg['groups'])} -s /usr/bin/fish {user} || \
            usermod -aG {','.join(cfg['groups'])} -s /usr/bin/fish {user}
        chown -R {user}:{user} /home/{user}
        chmod 700 /home/{user}/.ssh && chmod 600 /home/{user}/.ssh/authorized_keys
        passwd -l root
        mkdir -p {mounts}
        sed -i 's|^GRUB_CMDLINE_LINUX_DEFAULT=.*|GRUB_CMDLINE_LINUX_DEFAULT="{cfg['cmdline']}"|' \
            /etc/default/grub
        grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=GRUB --removable
        grub-mkconfig -o /boot/grub/grub.cfg
    """)
    run(["arch-chroot", TARGET, "chpasswd"], input=f"{user}:{password}\n".encode())

    # AUR packages: built as the user, with a sudo rule that exists only during the install.
    # sudo applies the last matching rule: the name sorts after 10-wheel.
    nopasswd = TARGET / "etc/sudoers.d/zz-install"
    nopasswd.write_text(f"{user} ALL=(ALL) NOPASSWD: ALL\n")
    nopasswd.chmod(0o440)
    try:
        chroot(f"""
            cd /tmp && rm -rf yay-bin
            git clone --depth 1 https://aur.archlinux.org/yay-bin.git
            cd yay-bin && makepkg -si --noconfirm && cd .. && rm -rf yay-bin
            yay -S --needed --noconfirm --removemake {' '.join(cfg['aur'])}
            pacman -Q {' '.join(cfg['aur'])}  # yay exits 0 when a package is missing from the AUR
            yay -Scc --noconfirm >/dev/null
        """, user=user)
    finally:
        nopasswd.unlink()

    units = cfg["enable"] + ([] if drill else [f"homelab-backup@{cfg['profile']}.timer"])
    chroot("systemctl enable " + " ".join(units))

    for repo in cfg["repos"]:
        dest = home / repo["dest"]
        if repo.get("self"):
            run(["cp", "-a", f"{REPO}/.", str(dest)])
            chroot(f"chown -R {user}:{user} /home/{user}/{repo['dest']}")
        else:
            chroot(f"git clone {repo['url']} /home/{user}/{repo['dest']}", user=user)

    # Last step: inside the chroot, /etc/resolv.conf is a bind mount and cannot change.
    if cfg.get("resolv_conf"):
        link = TARGET / "etc/resolv.conf"
        link.unlink()
        link.symlink_to(cfg["resolv_conf"])


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("--nas", required=True, help="NAS address (LAN IPs stay out of git)")
    parser.add_argument("--disk", default="/dev/sda")
    parser.add_argument("--drill", action="store_true")
    parser.add_argument("--no-reboot", action="store_true")
    args = parser.parse_args()

    cfg = load_profile(args.profile)
    cfg["nas"] = args.nas
    preflight(cfg, args.disk, args.drill)
    password = ask_password(cfg["user"])
    install(cfg, args.disk, args.drill, password)
    print(f"\nDone. After the reboot: log in as {cfg['user']}, run "
          f"'sudo homelab-restore {args.profile}'.")
    if not args.no_reboot:
        run(["umount", "-R", TARGET])
        run(["reboot"])


if __name__ == "__main__":
    main()
