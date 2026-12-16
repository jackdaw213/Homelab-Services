"""Checks for the deploy profiles and the installer helpers (no root, no disk access)."""

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("install", DEPLOY / "install.py")
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)

TEST_NAS = "192.0.2.10"  # documentation range (RFC 5737), not a lab address


@pytest.mark.parametrize("profile", install.PROFILES)
def test_profile_merges_common(profile):
    cfg = install.load_profile(profile)
    common = json.loads((DEPLOY / "hosts/common.json").read_text())
    assert set(common["packages"]) <= set(cfg["packages"])
    assert set(common["enable"]) <= set(cfg["enable"])
    assert "zram-generator" in cfg["packages"]
    assert (DEPLOY / "files/common/etc/systemd/zram-generator.conf").is_file()
    assert cfg["profile"] == profile


@pytest.mark.parametrize("profile", install.PROFILES)
def test_fstab_has_appdata_automount(profile):
    cfg = install.load_profile(profile) | {"nas": TEST_NAS}
    lines = install.fstab_lines(cfg, drill=False)
    appdata = [line for line in lines if "/mnt/appdata" in line]
    assert len(appdata) == 1 and "x-systemd.automount" in appdata[0]


def test_drill_mounts_everything_read_only():
    cfg = install.load_profile("services") | {"nas": TEST_NAS}
    lines = install.fstab_lines(cfg, drill=True)
    assert lines and all(",ro " in line for line in lines)


def test_services_mounts_match_docker_dropin():
    cfg = install.load_profile("services")
    dropin = (DEPLOY / "files/services/etc/systemd/system/docker.service.d/wait-for-nas.conf")
    required = dropin.read_text().split("RequiresMountsFor=")[1].split()
    assert sorted(required) == sorted(s["mount"] for s in cfg["nfs"])


def test_authorized_keys_present():
    keys = (DEPLOY / "files/common/home/jackdaw/.ssh/authorized_keys").read_text().split("\n")
    assert any(k.startswith("ssh-ed25519 ") for k in keys)


def test_no_mac_or_lan_ip_in_tracked_files():
    # The repo becomes public: real VM configs stay git-ignored (only *.example files are
    # tracked), and LAN addresses are arguments or placeholders such as `<NAS IP>`.
    repo = DEPLOY.parent
    files = subprocess.run(["git", "ls-files", "-z"], cwd=repo, check=True, capture_output=True,
                           text=True).stdout.split("\0")
    private = re.compile(r"\b([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b|\b192\.168\.\d{1,3}\.\d{1,3}\b")
    hits = [f for f in files if f and (repo / f).is_file()
            and private.search((repo / f).read_text(errors="ignore"))]
    assert not hits, f"MAC or LAN IP in tracked files (use a placeholder or a git-ignored file): {hits}"
