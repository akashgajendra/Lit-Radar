"""The nightly `lit daily` job. macOS (launchd) runs it; its file holds the time and number of papers."""

import os
import plistlib
import re
import subprocess
import time
from pathlib import Path

from litradar.config import LitError, settings

LABEL = "com.litradar.daily"
TEMPLATE = Path(__file__).parents[2] / f"{LABEL}.plist"
AGENTS = Path("~/Library/LaunchAgents").expanduser()
MAX_PAPERS = 50


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _file() -> Path:
    return AGENTS / f"{LABEL}.plist"


def load() -> dict:
    """on and running come from macOS itself; time and papers from the installed file."""
    job = plistlib.loads((_file() if _file().exists() else TEMPLATE).read_bytes())
    at = job["StartCalendarInterval"]
    limit = re.search(r"lit daily --limit (\d+)", job["ProgramArguments"][-1])
    state = _launchctl("print", f"{_domain()}/{LABEL}")
    return {
        "on": state.returncode == 0,
        "running": bool(re.search(r"^\tstate = running$", state.stdout, re.M)),
        "time": f"{at.get('Hour', 0):02d}:{at.get('Minute', 0):02d}",
        "papers": int(limit[1]) if limit else settings().daily_papers,
    }


def save(on: bool, at: str, papers: int) -> None:
    """Write the job's file, then have macOS load it, or unload it when off."""
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", at)
    if not m:
        raise LitError("Enter a start time, like 00:30.")
    if not 1 <= papers <= MAX_PAPERS:
        raise LitError(f"Papers per night must be from 1 to {MAX_PAPERS}.")
    now = load()
    if now["running"]:                  # reloading the job would kill it halfway
        raise LitError("Tonight's run is still going. Change the schedule once it has finished.")
    job = plistlib.loads(TEMPLATE.read_bytes())
    job["Label"] = LABEL
    job["StartCalendarInterval"] = {"Hour": int(m[1]), "Minute": int(m[2])}
    job["ProgramArguments"][-1] = job["ProgramArguments"][-1].replace("lit daily", f"lit daily --limit {papers}")
    if not on:
        job["Disabled"] = True          # keeps your choices, but macOS won't load it at login
    if now["on"]:
        _launchctl("bootout", f"{_domain()}/{LABEL}")
    AGENTS.mkdir(parents=True, exist_ok=True)
    _file().write_bytes(plistlib.dumps(job))
    for _ in range(10):                 # macOS can take a moment to let go of the old job
        if on:
            result = _launchctl("bootstrap", _domain(), str(_file()))
        if load()["on"] == on:
            return
        time.sleep(0.5)
    raise LitError(f"macOS did not {'load' if on else 'stop'} the job"
                   + (f": {result.stderr.strip()}" if on else "."))
