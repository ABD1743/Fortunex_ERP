"""Run the local demo: API, document worker, AI worker and web app together, until Ctrl+C.

Each program writes to its own file in ``backend/var/localdemo/logs``. A worker that ends (they stop
by themselves every hour) is started again; when the API or the web app ends, the demo stops and says
so. Run ``prepare_local_demo`` first; ``scripts/local-demo.ps1`` does both.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import IO, ClassVar

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from localdemo import config

START_TIMEOUT_S = 90
STOP_TIMEOUT_S = 10
RESTART_AFTER_S = 5


@dataclass
class Program:
    name: str
    command: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    restart: bool = False
    process: subprocess.Popen[bytes] | None = None
    log: IO[bytes] | None = None
    ended_at: float = 0.0

    def start(self, logs: Path) -> None:
        if self.log is None:
            self.log = open(logs / f"{self.name}.log", "ab")  # noqa: SIM115 (closed in stop)
        self.process = subprocess.Popen(  # noqa: S603 (fixed commands, no user input)
            self.command,
            cwd=self.cwd,
            env={**os.environ, **self.env},
            stdin=subprocess.DEVNULL,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )

    def stop(self, *, ending: bool) -> None:
        """``ending``: it was told to stop already and may finish what it holds."""
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.wait(timeout=STOP_TIMEOUT_S if ending else 0.1)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=STOP_TIMEOUT_S)
        if self.log is not None:
            self.log.close()
            self.log = None


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:  # noqa: S310 (fixed local addresses)
            return bool(response.status == 200)
    except (urllib.error.URLError, OSError):
        return False


def port_in_use(port: int) -> bool:
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex((host, port)) == 0:
                return True
    return False


class Command(BaseCommand):
    help = "Run the local demo (API, workers, web app) until Ctrl+C."
    # What the local ERP (``localerp``) has differently.
    title = "Fortunex ERP local demo"
    prepare = "prepare_local_demo"
    settings_module = "config.settings.localdemo"
    place: ModuleType = config
    api_env: ClassVar[dict[str, str]] = {"LOCAL_DEMO_PROCESS": "api"}
    web_mode = "localdemo"
    web_env: ClassVar[dict[str, str]] = {}

    def handle(self, *args, **options):
        if not self.place.API_PASSWORD_FILE.is_file():
            raise CommandError(f"Run {self.prepare} first.")
        for port in (self.place.API_PORT, self.place.WEB_PORT):
            if port_in_use(port):
                raise CommandError(
                    f"Port {port} is in use: another Fortunex server is running (perhaps this one already). "
                    "Stop it first."
                )
        logs = self.place.DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        programs = self._programs()
        interrupted = False
        try:
            for program in programs:
                program.start(logs)
            self._wait_until_ready(programs, logs)
            self.stdout.write(self.style.SUCCESS(f"\n{self.title}: http://localhost:{self.place.WEB_PORT}"))
            self.stdout.write(f"Logs: {logs}\nPress Ctrl+C to stop.\n")
            self._watch(programs, logs)
        except KeyboardInterrupt:
            self.stdout.write("Stopping...")
            interrupted = True  # Ctrl+C reached the programs too
        finally:
            for program in reversed(programs):
                program.stop(ending=interrupted)
        self.stdout.write(f"{self.title} is stopped.")

    def _programs(self) -> list[Program]:
        backend = Path(settings.BASE_DIR)
        web = backend.parent / "frontend" / "web"
        vite = web / "node_modules" / "vite" / "bin" / "vite.js"
        node = shutil.which("node")
        if node is None or not vite.is_file():
            raise CommandError("The web app is not installed: run 'npm ci' in frontend/web (needs Node 22+).")

        def manage(*args: str) -> list[str]:
            return [sys.executable, "-u", "manage.py", *args, "--settings", self.settings_module]

        address = f"127.0.0.1:{self.place.API_PORT}"
        poll = ["--duration", "3600"]
        return [
            Program("api", manage("runserver", address, "--noreload"), backend, self.api_env),
            Program("documents", manage("process_documents", *poll), backend, restart=True),
            Program("ai", manage("process_ai_runs", *poll), backend, restart=True),
            Program("web", [node, str(vite), "--mode", self.web_mode], web, self.web_env),
        ]

    def _wait_until_ready(self, programs: list[Program], logs: Path) -> None:
        waiting = {
            "API and database": f"http://127.0.0.1:{self.place.API_PORT}/health/ready",
            "web app": f"http://localhost:{self.place.WEB_PORT}/",
        }
        deadline = time.monotonic() + START_TIMEOUT_S
        while waiting:
            self._check(programs, logs)
            for name in [n for n, url in waiting.items() if answers(url)]:
                self.stdout.write(f"  {name}: running")
                del waiting[name]
            if waiting and time.monotonic() > deadline:
                raise CommandError(f"No answer from: {', '.join(waiting)}. See {logs}.")
            time.sleep(0.5)

    def _watch(self, programs: list[Program], logs: Path) -> None:
        while True:
            self._check(programs, logs)
            time.sleep(1)

    def _check(self, programs: list[Program], logs: Path) -> None:
        now = time.monotonic()
        for program in programs:
            code = program.process.poll() if program.process else None
            if code is None:
                continue
            if not program.restart:
                raise CommandError(f"{program.name} stopped (exit code {code}). See {logs}.")
            if not program.ended_at:
                program.ended_at = now
                if code:
                    self.stderr.write(f"{program.name} worker stopped (exit code {code}); starting it again.")
            if code == 0 or now - program.ended_at >= RESTART_AFTER_S:
                program.ended_at = 0.0
                program.start(logs)
