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
    cfg = install.load_profile(profile)
    lines = install.fstab_lines(cfg, drill=False)
    appdata = [line for line in lines if "/mnt/appdata" in line]
    assert len(appdata) == 1 and "x-systemd.automount" in appdata[0]


def test_drill_mounts_everything_read_only():
    cfg = install.load_profile("services")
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


def test_no_mac_address_in_tracked_files():
    # The repo is public: real VM configs stay git-ignored, only *.example files are tracked.
    repo = DEPLOY.parent
    files = subprocess.run(["git", "ls-files"], cwd=repo, check=True, capture_output=True,
                           text=True).stdout.split()
    mac = re.compile(r"\b([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
    hits = [f for f in files if (repo / f).is_file()
            and mac.search((repo / f).read_text(errors="ignore"))]
    assert not hits, f"real MAC address in tracked files (use a git-ignored file + .example): {hits}"
