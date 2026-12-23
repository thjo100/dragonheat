"""installera.sh med låtsaskommandon, så att inget installeras på riktigt."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STUB = '#!/bin/sh\necho "$(basename "$0") $*" >> "$LOG"\n'


@pytest.fixture
def pi(tmp_path):
    """En låtsas-Pi utan Docker och Tailscale. Returnerar en funktion som kör skriptet."""
    app, bin_ = tmp_path / "egen-app", tmp_path / "bin"
    app.mkdir()
    bin_.mkdir()
    for name in ("installera.sh", "config.example.toml"):
        shutil.copy(ROOT / name, app / name)
    for tool in ("sh", "dirname", "basename", "grep", "sed", "chmod", "mv", "rm", "mktemp", "cat"):
        os.symlink(shutil.which(tool, path="/usr/bin:/bin"), bin_ / tool)
    log = tmp_path / "log"
    log.write_text("")

    def stub(name, body=""):
        (bin_ / name).write_text(STUB + body)
        (bin_ / name).chmod(0o755)

    (app / "uppgradera.sh").write_text(STUB)
    stub("id", '[ "$1" = -u ] && echo "${FAKE_UID:-1000}" || echo "pi sudo"\n')
    stub("dpkg", 'echo "${FAKE_ARCH:-arm64}"\n')
    stub("hostname", "echo varmepump\n")
    stub("sudo")
    stub("sg")
    # curl -fsSL <adress> -o <fil>: det hämtade skriptet noterar bara att det kördes
    stub("curl", '[ -z "$OFFLINE" ] || exit 6\necho "echo ran $2 >> $LOG" > "$4"\n')

    def run(*args, **env):
        r = subprocess.run([str(app / "installera.sh"), *args], capture_output=True, text=True,
                           env={"PATH": str(bin_), "LOG": str(log), "USER": "pi", **env})
        return r, log.read_text(), app / "config.toml"

    run.stub = stub
    return run


def test_new_pi_gets_everything(pi):
    r, log, config = pi("192.168.1.77")
    assert r.returncode == 0, r.stderr
    assert 'host = "192.168.1.77"' in config.read_text()
    for wanted in ("ran https://get.docker.com", "ran https://tailscale.com/install.sh",
                   "sudo usermod -aG docker pi", "sg docker -c ./uppgradera.sh", "sudo tailscale up"):
        assert wanted in log
    assert "http://varmepump:8080" in r.stdout


def test_second_run_keeps_settings_and_login(pi):
    pi("192.168.1.77")
    pi.stub("docker")
    pi.stub("tailscale")
    _, before, _ = pi("192.168.1.77")
    r, log, config = pi("10.0.0.1")
    again = log[len(before):]
    assert r.returncode == 0
    assert '192.168.1.77' in config.read_text() and '10.0.0.1' not in config.read_text()
    assert "curl" not in again and "tailscale up" not in again


@pytest.mark.parametrize(("args", "env", "message"), [
    ((), {}, "Ange pumpens IP-adress"),
    (("hej",), {}, "Ange pumpens IP-adress"),
    (("192.168.1.77",), {"FAKE_ARCH": "armhf"}, "64-bitars"),
    (("192.168.1.77",), {"FAKE_UID": "0"}, "utan sudo"),
])
def test_refuses_before_changing_anything(pi, args, env, message):
    r, log, config = pi(*args, **env)
    assert r.returncode == 1 and message in r.stderr
    assert not config.exists() and "sudo" not in log and "curl" not in log


def test_no_internet_stops_before_the_app(pi):
    r, log, _ = pi("192.168.1.77", OFFLINE="1")
    assert r.returncode == 1 and "Kontrollera internet" in r.stderr
    assert "uppgradera" not in log
