"""Stale ftcache PID file after a container restart (PID reused by another process)."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from freqtrade.ohlcv_cache import client as client_mod


linux_only = pytest.mark.skipif(not Path("/proc/self").is_dir(), reason="needs /proc")


@pytest.fixture
def sleeper():
    procs = []

    def _start(*extra_args):
        p = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)", *extra_args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(p)
        return p

    yield _start
    for p in procs:
        p.kill()
        p.wait()


def test_own_pid_is_never_the_daemon():
    assert client_mod._pid_is_ftcache_daemon(os.getpid()) is False


@linux_only
def test_daemon_cmdline_is_recognised(sleeper):
    p = sleeper("-m", "freqtrade.ohlcv_cache.daemon", "--socket", "/tmp/x.sock")
    assert client_mod._pid_is_ftcache_daemon(p.pid) is True


@linux_only
def test_unrelated_process_is_not_the_daemon(sleeper):
    p = sleeper()
    assert client_mod._pid_is_ftcache_daemon(p.pid) is False


@linux_only
def test_vanished_pid_is_not_the_daemon(sleeper):
    p = sleeper()
    p.kill()
    p.wait()
    assert client_mod._pid_is_ftcache_daemon(p.pid) is False


def test_unreadable_cmdline_keeps_previous_behaviour():
    with patch.object(Path, "read_bytes", side_effect=PermissionError):
        assert client_mod._pid_is_ftcache_daemon(1) is None


def test_reused_pid_file_respawns_instead_of_waiting(tmp_path):
    """Reboot scenario: /tmp kept a PID file whose PID now belongs to the bot itself."""
    sock = str(tmp_path / "ftcache.sock")
    (tmp_path / "ftcache.sock.pid").write_text(str(os.getpid()))
    spawned = []

    def fake_popen(args, **kwargs):
        spawned.append(args)
        Path(sock).touch()  # the "daemon" creates its socket

    with (
        patch.object(client_mod, "default_log_dir", return_value=tmp_path / "logs"),
        patch.object(client_mod.subprocess, "Popen", side_effect=fake_popen),
        patch.object(client_mod, "_daemon_responsive", side_effect=lambda s: bool(spawned)),
    ):
        client_mod._ensure_daemon_running(
            socket_path=sock,
            lock_path=str(tmp_path / "ftcache.lock"),
            log_path=str(tmp_path / "logs" / "daemon.log"),
            spawn_timeout_s=2.0,
            daemon_config={},
        )

    assert len(spawned) == 1
    assert "freqtrade.ohlcv_cache.daemon" in spawned[0]
    assert not (tmp_path / "ftcache.sock.pid").exists()


def test_live_daemon_pid_still_prevents_duplicate_spawn(tmp_path, sleeper):
    """A PID that really is a daemon keeps the old guard: wait, never spawn a second one."""
    d = sleeper("-m", "freqtrade.ohlcv_cache.daemon")
    sock = str(tmp_path / "ftcache.sock")
    (tmp_path / "ftcache.sock.pid").write_text(str(d.pid))

    with (
        patch.object(client_mod, "default_log_dir", return_value=tmp_path / "logs"),
        patch.object(client_mod.subprocess, "Popen") as popen,
        patch.object(client_mod, "_daemon_responsive", return_value=False),
        patch.object(client_mod, "_pid_is_ftcache_daemon", return_value=True),
        pytest.raises(client_mod.CacheUnavailable, match="never became responsive"),
    ):
        client_mod._ensure_daemon_running(
            socket_path=sock,
            lock_path=str(tmp_path / "ftcache.lock"),
            log_path=str(tmp_path / "logs" / "daemon.log"),
            spawn_timeout_s=0.6,
            daemon_config={},
        )
    popen.assert_not_called()
