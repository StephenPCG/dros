from __future__ import annotations

import io
import re

import pytest
import yaml
from rich.console import Console

from dros.delete import apply_delete_plan, build_delete_plan
from dros.settings import DrosPaths, DrosSettings
from dros.update import UpdateValidationError, run_update

TEST_KEY = "test-udp2raw-shared-key"


@pytest.fixture
def config(tmp_path):
    settings = DrosSettings(
        sysRoot=tmp_path / "sysroot",
        paths=DrosPaths(configs=tmp_path / "configs", run=tmp_path / "run"),
    )
    settings.paths.configs.mkdir()

    def write(spec, name="wg0"):
        (settings.paths.configs / f"{name}.yaml").write_text(
            yaml.safe_dump({"kind": "Interface", "metadata": {"name": name}, "spec": spec})
        )

    return settings, write


def client(public_key, host, **options):
    return {
        "publicKey": public_key,
        "endpoint": f"{host}:51820",
        "udp2rawClient": {"serverPort": 4096, "key": TEST_KEY, **options},
    }


def test_mixed_wireguard_services_reconcile_and_prune(config):
    settings, write = config
    root = settings.sys_root
    spec = {
        "type": "wireguard",
        "address": "10.20.0.1/24",
        "privateKey": "test-private-key",
        "listenPort": 51820,
        "udp2rawServer": {"listenPort": 4096, "key": TEST_KEY},
        "peers": [
            client("peer-a", "hub-a.example.net"),
            client("peer-b", "hub-b.example.net"),
            {"publicKey": "peer-c", "endpoint": "office.example.net:51820"},
        ],
    }
    write(spec)
    output = io.StringIO()
    result = run_update(settings, console=Console(file=output), verbose=2)
    assert TEST_KEY not in output.getvalue()
    assert TEST_KEY not in str(result.actions)
    assert "test-private-key" not in output.getvalue()

    units = sorted(root.glob("etc/systemd/system/dros-udp2raw-*.service"))
    profiles = sorted(root.glob("etc/dros/udp2raw/*.conf"))
    assert len(units) == len(profiles) == 3
    assert all(profile.stat().st_mode & 0o777 == 0o600 for profile in profiles)
    assert any("-r 127.0.0.1:51820" in profile.read_text() for profile in profiles)
    assert any("hub-a.example.net 4096" in unit.read_text() for unit in units)
    iface = next(root.glob("etc/network/interfaces.d/*-dros-wg0.cfg"))
    assert "mtu 1280" in iface.read_text()
    wg = root / "etc/wireguard/wg0.conf"
    assert "Endpoint = office.example.net:51820" in wg.read_text()
    a, b = re.findall(r"Endpoint = 127\.0\.0\.1:(\d+)", wg.read_text())
    assert a != b
    nft = next(root.glob("etc/dros/nftables.d/30-udp2raw-*.nft"))
    assert "tcp dport 4096 drop" in nft.read_text()
    assert f"tcp sport 4096 tcp dport {a} drop" in nft.read_text()

    spec["peers"].reverse()
    write(spec)
    run_update(settings, target="iface/wg0", verbose=0)
    assert re.findall(r"Endpoint = 127\.0\.0\.1:(\d+)", wg.read_text()) == [b, a]

    spec["udp2rawServer"]["enabled"] = False
    for peer in spec["peers"]:
        if "udp2rawClient" in peer:
            peer["udp2rawClient"]["enabled"] = False
    write(spec)
    result = run_update(settings, target="iface/wg0", verbose=0)
    commands = [action.command for action in result.actions if action.command]
    assert not any(command[0] == "ifdown" for command in commands)
    mtu_update = next(command for command in commands if "dros-wireguard-mtu" in command)
    assert mtu_update[-1] == "1420"
    peer_update = next(i for i, cmd in enumerate(commands) if "dros-wireguard-reconcile" in cmd)
    unit_stop = next(i for i, cmd in enumerate(commands) if cmd[:2] == ["systemctl", "stop"])
    assert peer_update < unit_stop
    assert "Endpoint = hub-a.example.net:51820" in wg.read_text()
    assert "mtu" not in iface.read_text()
    assert not any(path.exists() for path in [*units, *profiles, nft])
    assert (
        "udp dport 51820 accept"
        in next(root.glob("etc/dros/nftables.d/30-interface-*")).read_text()
    )


def test_udp2raw_validates_enabled_blocks_only(config):
    settings, write = config
    spec = {
        "type": "wireguard",
        "privateKey": "test-private-key",
        "udp2rawServer": {"enabled": False},
        "peers": [{"publicKey": "peer-a", "udp2rawClient": {"enabled": False}}],
    }
    write(spec)
    run_update(settings, verbose=0)
    assert not (settings.sys_root / "etc/dros/udp2raw").exists()

    spec["udp2rawServer"] = {"listenPort": 4096, "key": "sensitive value is invalid"}
    spec["peers"][0]["udp2rawClient"] = {}
    write(spec)
    with pytest.raises(UpdateValidationError) as error:
        run_update(settings, verbose=0)
    assert "requires spec.listenPort" in str(error.value)
    assert "udp2rawClient.serverPort" in str(error.value)
    assert "requires a peer endpoint" in str(error.value)
    assert "sensitive value" not in str(error.value)


def test_explicit_mtu_wins_and_offline_delete_cleans_udp2raw(config):
    settings, write = config
    write({"type": "ethernet", "mtu": 1492}, name="eth0")
    write(
        {
            "type": "wireguard",
            "mtu": 1300,
            "privateKey": "test-private-key",
            "peers": [client("peer-a", "hub-a.example.net")],
        }
    )
    root = settings.sys_root
    run_update(settings, verbose=0)
    assert "mtu 1300" in next(root.glob("etc/network/interfaces.d/*-dros-wg0.cfg")).read_text()
    assert "mtu 1492" in next(root.glob("etc/network/interfaces.d/*-dros-eth0.cfg")).read_text()

    plan = build_delete_plan(settings, "iface/wg0")
    paths = [file.path for file in plan.resources[0].files]
    assert any(path.endswith(".target") for path in paths)
    assert any("/udp2raw/" in path for path in paths)
    assert any("/30-udp2raw-" in path for path in paths)
    apply_delete_plan(settings, plan)
    assert all(not (root / path.lstrip("/")).exists() for path in paths)
    assert next(root.glob("etc/network/interfaces.d/*-dros-eth0.cfg")).exists()
