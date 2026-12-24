"""Startar den simulerade pumpen och appen, så att testerna går hela vägen över Modbus TCP."""
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASSWORD = "test-losenord"


def free_ports(count: int) -> int:
    """Första av flera lediga portar i rad.

    Under 32768, eftersom systemet lånar ut högre portar till utgående anslutningar när som helst.
    """
    while True:
        first = random.randrange(20000, 32000)
        try:
            for port in range(first, first + count):
                with socket.socket() as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    s.bind(("0.0.0.0", port))
            return first
        except OSError:
            continue


def wait_for_port(port: int, proc: subprocess.Popen, timeout: float = 20) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"Processen avslutades med kod {proc.returncode}")
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Port {port} öppnades aldrig")


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


class Running:
    """En simulerad pump och en app som läser den varje sekund."""

    def __init__(self, tmp_path: Path, fault: str = "none", password: str = PASSWORD, garage: float | None = None,
                 garage_config: str = ""):
        self.pump_port = free_ports(4)  # pumpen, appen och garagets två moduler
        self.web_port, shelly = self.pump_port + 1, self.pump_port + 2
        self.url = f"http://127.0.0.1:{self.web_port}"
        config = tmp_path / "config.toml"
        config.write_text(
            f'[pump]\nhost = "127.0.0.1"\nport = {self.pump_port}\npoll_seconds = 1\n'
            f'[web]\nwrite_password = "{password}"\n'
            + (f'[garage]\nair_host = "127.0.0.1:{shelly}"\nfloor_host = "127.0.0.1:{shelly + 1}"\n{garage_config}'
               if garage is not None else ""),
            encoding="utf-8",
        )
        env = {**os.environ, "NIBE_CONFIG": str(config), "NIBE_DB": str(tmp_path / "nibe.db")}
        self.pump = subprocess.Popen(
            [sys.executable, "simulator.py", "--port", str(self.pump_port), "--fault", fault,
             *(["--shelly-port", str(shelly), "--garage", str(garage)] if garage is not None else [])], cwd=ROOT
        )
        self.web = None
        try:
            wait_for_port(self.pump_port, self.pump)
            self.web = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.web_port)],
                cwd=ROOT, env=env,
            )
            wait_for_port(self.web_port, self.web)
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        for proc in (self.web, self.pump):
            if proc is not None:
                stop(proc)


@pytest.fixture
def start(tmp_path):
    running = []

    def _start(**kwargs) -> Running:
        r = Running(tmp_path, **kwargs)
        running.append(r)
        return r

    yield _start
    for r in running:
        r.close()
