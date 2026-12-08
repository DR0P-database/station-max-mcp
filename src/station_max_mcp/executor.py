"""Command execution backends for local Android (on-device) and remote (ADB/SSH)."""

from __future__ import annotations

from dataclasses import dataclass
import shlex
import subprocess
from typing import Protocol, Sequence


DEFAULT_AM_PATH = "/system/bin/am"
DEFAULT_TIMEOUT_SEC = 10.0


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def combined_output(self) -> str:
        parts = [p for p in (self.stdout.strip(), self.stderr.strip()) if p]
        return "\n".join(parts)


class CommandExecutor(Protocol):
    """Abstract executor so tools work identically on-device and over ADB/SSH."""

    def run(self, argv: Sequence[str], timeout: float = DEFAULT_TIMEOUT_SEC) -> CommandResult:
        ...


class LocalExecutor:
    """Executes Android commands directly on the Station Max without a shell."""

    def run(self, argv: Sequence[str], timeout: float = DEFAULT_TIMEOUT_SEC) -> CommandResult:
        proc = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(proc.returncode, proc.stdout, proc.stderr)


class ADBExecutor:
    """Executes Android commands on a remote Station Max via `adb -s <ip>:5555 shell`."""

    def __init__(self, station_ip: str, adb_port: int = 5555, adb_bin: str = "adb") -> None:
        self.target = f"{station_ip}:{adb_port}"
        self.adb_bin = adb_bin

    def run(self, argv: Sequence[str], timeout: float = DEFAULT_TIMEOUT_SEC) -> CommandResult:
        remote_cmd = shlex.join(argv)
        proc = subprocess.run(
            [self.adb_bin, "-s", self.target, "shell", remote_cmd],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(proc.returncode, proc.stdout, proc.stderr)


class SSHExecutor:
    """Executes Android commands on a remote Station Max via root SSH."""

    def __init__(
        self,
        station_ip: str,
        ssh_port: int = 2222,
        user: str = "root",
        ssh_bin: str = "ssh",
    ) -> None:
        self.target = f"{user}@{station_ip}"
        self.ssh_port = str(ssh_port)
        self.ssh_bin = ssh_bin

    def run(self, argv: Sequence[str], timeout: float = DEFAULT_TIMEOUT_SEC) -> CommandResult:
        remote_cmd = shlex.join(argv)
        proc = subprocess.run(
            [
                self.ssh_bin,
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=5",
                "-p",
                self.ssh_port,
                self.target,
                remote_cmd,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CommandResult(proc.returncode, proc.stdout, proc.stderr)
