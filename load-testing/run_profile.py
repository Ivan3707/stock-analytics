"""Run one sequential profile. Jenkins invokes the gate after checking PostgreSQL."""

import csv
import re
import subprocess
import sys
from pathlib import Path
from time import monotonic

from check_thresholds import LABELS, PROFILES, read_jtl, save, select_window

ROOT = Path("results")
DEFAULTS = {
    "protocol": "http",
    "host": "load-app",
    "port": 8000,
    "think_time": 200,
    "date_from": "2025-01-06",
    "date_to": "2025-04-25",
    "sampleresult.timestamp.start": "true",
    "jmeter.save.saveservice.timestamp_format": "ms",
    "jmeter.save.saveservice.output_format": "csv",
    "jmeter.save.saveservice.print_field_names": "true",
    "jmeter.save.saveservice.thread_counts": "true",
    "jmeter.save.saveservice.response_data": "false",
    "jmeter.save.saveservice.samplerData": "false",
    "jmeter.save.saveservice.requestHeaders": "false",
    "jmeter.save.saveservice.responseHeaders": "false",
}


def run(args, log, timeout):
    with log.with_suffix(".console.txt").open("w") as stream:
        try:
            command = ["jmeter", *args, "-j", str(log)]
            rc = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            print("JMeter timeout", file=stream)
            return False
    if rc.returncode or not log.exists():
        return False
    return not re.search(r"\b(?:ERROR|FATAL)\b", log.read_text(errors="replace"))


def step(folder, users, info):
    folder.mkdir()
    ramp, hold = (5, 30) if users == 5 else (10, 60)
    duration = ramp + hold
    args = {
        **DEFAULTS,
        "threads": users,
        "rampup": ramp,
        "duration": duration,
        "epoch_file": str((folder / "epoch.txt").resolve()),
    }
    info.update(users=users, ramp_seconds=ramp, complete=False)
    print(f"Starting {users} users, ramp {ramp}s + {hold}s", flush=True)
    started = monotonic()
    ok = run(
        [
            "-n",
            "-t",
            "stock-analytics.jmx",
            "-l",
            str(folder / "raw.jtl"),
            *[f"-J{k}={v}" for k, v in args.items()],
        ],
        folder / "jmeter.log",
        duration + 60,
    )
    elapsed = monotonic() - started
    info["process_seconds"] = elapsed
    try:
        epoch = int((folder / "epoch.txt").read_text())
        if epoch <= 0:
            raise ValueError("Invalid scheduler epoch")
        info.update(select_window(folder, epoch + 1000 * ramp, hold))
    except (OSError, ValueError, csv.Error):
        # A partial run can have usable samples, but no measurable steady window.
        raw = folder / "raw.jtl"
        read_jtl(raw)
        info["diagnostic_report"] = run(
            ["-g", str(raw), "-o", str(folder / "partial-report")],
            folder / "partial-dashboard.log",
            90,
        )
        raise
    report = run(
        ["-g", str(folder / "results.jtl"), "-o", str(folder / "report")],
        folder / "dashboard.log",
        90,
    )
    rows = read_jtl(folder / "results.jtl")
    # Reject interrupted runs even if JMeter returned zero.
    complete = (
        ok
        and report
        and elapsed >= duration
        and max(int(r["timeStamp"]) + int(r["elapsed"]) for r in rows) >= info["end_ms"] - 1500
        and {r["label"] for r in rows} == set(LABELS)
        and any(r["success"] == "true" for r in rows)
        and max(int(r.get("grpThreads", "0")) for r in rows) >= users
    )
    info["complete"] = complete
    if not complete:
        raise RuntimeError(f"{folder}: failed or incomplete JMeter run, inspect logs")


def main(profile, sha, demo):
    if profile not in PROFILES or demo not in ("yes", "no"):
        raise ValueError("Invalid profile")
    ROOT.mkdir(exist_ok=True)
    metadata = {
        "profile": profile,
        "sha": sha,
        "demo": demo == "yes",
        "settings": DEFAULTS,
        "steps": {},
    }
    for users in (5, *PROFILES[profile]):
        name = "warmup" if users == 5 else f"users-{users}"
        info = metadata["steps"][name] = {}
        save(ROOT / "metadata.json", metadata)
        try:
            step(ROOT / name, users, info)
        except (OSError, ValueError, csv.Error) as exc:
            info["error"] = str(exc)
            print(f"{name}: cannot produce a complete HTML report: {exc}", file=sys.stderr)
            return 1
        finally:
            save(ROOT / "metadata.json", metadata)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
