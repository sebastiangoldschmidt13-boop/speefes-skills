"""Run Blender headless: `blender -b --factory-startup --python script -- args`, with a timeout and a log.

Never opens a live Blender, never uses the Blender MCP. The child gets BFS_REPO_ROOT and
BFS_VAULT_ROOT in its environment, so the Blender-side save guard sees the same repo as this process.
"""

import datetime
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import paths

DEFAULT_TIMEOUT = 300


class BlenderNotFound(Exception):
    pass


@dataclass
class RunResult:
    returncode: int
    timed_out: bool
    log_path: str
    seconds: float
    script_error: bool = False      # Blender exits 0 when a --python script raises; the log's traceback is the only sign

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out and not self.script_error


def find_blender() -> Path:
    exe = paths.blender_exe()
    if not exe.is_file():
        raise BlenderNotFound(f"blender.exe not found at {exe} (set BFS_BLENDER to override)")
    return exe


def build_command(script, script_args=(), blend=None, exe=None) -> list:
    """The exact argument list. -b headless, --factory-startup so no user add-ons or prefs leak in."""
    exe = Path(exe) if exe else find_blender()
    cmd = [str(exe), "-b", "--factory-startup", "-noaudio"]
    if blend:
        cmd.append(str(blend))
    cmd += ["--python", str(script)]
    args = list(script_args)
    if args:
        cmd += ["--"] + [str(a) for a in args]
    return cmd


def child_env() -> dict:
    env = dict(os.environ)
    env["BFS_REPO_ROOT"] = str(paths.repo_root())
    env["BFS_VAULT_ROOT"] = str(paths.vault_root())
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def log_path_for(script) -> Path:
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(str(script)).stem) or "run"
    return paths.logs_dir() / "blender" / f"{stamp}_{stem}.log"


def run_process(cmd, timeout=DEFAULT_TIMEOUT, log_path=None, env=None, cwd=None) -> RunResult:
    """Run any command with a hard timeout, output to a log file. On timeout the child is killed."""
    import time

    log = Path(log_path) if log_path else log_path_for(cmd[-1] if cmd else "run")
    log.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    timed_out = False
    with open(log, "wb") as fh:
        fh.write(("$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n").encode("utf-8"))
        fh.flush()
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env, cwd=cwd)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            proc.wait()
            fh.write(f"\n[bfs] killed after the {timeout} s timeout\n".encode("utf-8"))
    code = proc.returncode if proc.returncode is not None else -1
    return RunResult(returncode=code, timed_out=timed_out, log_path=str(log), seconds=round(time.time() - started, 2))


def run(script, script_args=(), timeout=DEFAULT_TIMEOUT, blend=None, log_path=None) -> RunResult:
    script = Path(script)
    if not script.is_file():
        raise FileNotFoundError(f"script not found: {script}")
    cmd = build_command(script.resolve(), script_args, blend)
    result = run_process(cmd, timeout=timeout, log_path=log_path or log_path_for(script), env=child_env())
    result.script_error = log_has_traceback(result.log_path)
    return result


TRACEBACK_MARK = "Traceback (most recent call last):"


def log_has_traceback(log_path) -> bool:
    try:
        return TRACEBACK_MARK in Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def log_tail(log_path, lines=25) -> str:
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


if __name__ == "__main__":  # pragma: no cover
    sys.exit("use: python -m bfs blender run <script.py> [-- args]")
