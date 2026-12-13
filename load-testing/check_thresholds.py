"""Validate JMeter CSV, select the steady window and enforce the release SLO."""

import csv
import json
import sys
from pathlib import Path

LABELS = ("Sync", "Candles", "Indicators", "Analysis")
PROFILES = {"CI": (10, 25), "Stress": (10, 25, 50, 100)}
REQUIRED = {"timeStamp", "elapsed", "label", "success", "responseCode"}


def read_jtl(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if not REQUIRED.issubset(fields) or len(set(fields)) != len(fields):
            raise ValueError(f"{path}: invalid header")
        rows = []
        for row in reader:
            if (
                None in row
                or None in row.values()
                or row["label"] not in LABELS
                or row["success"] not in ("true", "false")
                or not row["timeStamp"].isdecimal()
                or not row["elapsed"].isdecimal()
                or not row.get("grpThreads", "0").isdecimal()
                or not row["responseCode"]
                or (row["success"] == "true" and row["responseCode"] != "200")
            ):
                raise ValueError(f"{path}: invalid sample on line {reader.line_num}")
            rows.append(row)
    if not rows:
        raise ValueError(f"{path}: empty JTL")
    return rows


def select_window(folder, start_ms, seconds):
    rows = read_jtl(folder / "raw.jtl")
    end_ms = start_ms + 1000 * seconds
    steady, ramp = [], []
    for row in rows:
        stamp = int(row["timeStamp"])
        if start_ms <= stamp < end_ms:
            steady.append(row)
        elif stamp < start_ms:
            ramp.append(row)
    for name, items in (("rampup.jtl", ramp), ("results.jtl", steady)):
        with (folder / name).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(items)
    if not steady:
        raise ValueError(f"{folder}: no samples in window")
    return {
        "start_ms": start_ms,
        "end_ms": end_ms,
        "seconds": seconds,
        "ramp_samples": len(ramp),
        "ramp_errors": sum(r["success"] == "false" for r in ramp),
        "after_window": len(rows) - len(steady) - len(ramp),
    }


def statistics(rows, seconds):
    times = sorted(int(r["elapsed"]) for r in rows)
    n = len(times)
    if not n or seconds <= 0:
        raise ValueError("No samples or invalid duration")
    errors = sum(r["success"] == "false" for r in rows)
    return {
        "requests": n,
        "success": n - errors,
        "errors": errors,
        "error_percent": errors * 100 / n,
        "rps": n / seconds,
        "mean_ms": sum(times) / n,
        "min_ms": times[0],
        "max_ms": times[-1],
        **{f"p{p}_ms": times[(n * p + 99) // 100 - 1] for p in (50, 90, 95, 99)},
    }


def evaluate(rows, seconds=60, limit=1000):
    metrics = {"All": statistics(rows, seconds)}
    failures = []
    if metrics["All"]["error_percent"] > 1:
        failures.append("error rate > 1%")
    for label in LABELS:
        group = [r for r in rows if r["label"] == label]
        if not group:
            failures.append(f"missing {label}")
        else:
            metrics[label] = statistics(group, seconds)
    for label, values in metrics.items():
        if values["p95_ms"] > limit:
            failures.append(f"{label} p95 > {limit} ms")
    return metrics, failures


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def gate(root):
    metadata = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    limit = 0 if metadata["demo"] else 1000
    results, table, failures = {}, [], []
    print("Users Sampler     Total   Errors%     RPS   p90   p95   p99 (ms)")
    for users in (5, *PROFILES[metadata["profile"]]):
        name = "warmup" if users == 5 else f"users-{users}"
        folder = root / name
        stage = metadata["steps"].get(name, {})
        seconds = 30 if users == 5 else 60
        if not stage.get("complete") or stage.get("seconds") != seconds:
            failures.append(f"{name}: incomplete run")
        index = folder / "report/index.html"
        if not index.is_file() or not index.stat().st_size:
            failures.append(f"{name}: missing HTML")
        if users == 5:
            continue
        try:
            rows = read_jtl(folder / "results.jtl")
            metrics, issues = evaluate(rows, seconds, limit)
        except (ValueError, OSError, csv.Error) as exc:
            failures.append(f"{name}: {exc}")
            continue
        results[name] = {"metrics": metrics, "violations": issues}
        save(folder / "summary.json", results[name])
        failures.extend(f"{name}: {msg}" for msg in issues)
        for label, m in metrics.items():
            table.append({"users": users, "label": label, **m})
            print(
                f"{users:5} {label:10} {m['requests']:6} {m['error_percent']:9.3f} "
                f"{m['rps']:7.2f} {m['p90_ms']:5} {m['p95_ms']:5} {m['p99_ms']:5}"
            )
    if metadata["demo"] and not failures:
        failures.append("Demo guard: no nonzero p95 recorded")
    save(root / "summary.json", {"p95_limit_ms": limit, "steps": results, "failures": failures})
    if table:
        with (root / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
    for failure in failures:
        print(failure, file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(gate(Path("results")))
