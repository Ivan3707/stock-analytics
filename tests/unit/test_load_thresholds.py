import csv
import json
import runpy
from pathlib import Path

import pytest

gate = runpy.run_path(str(Path(__file__).parents[2] / "load-testing/check_thresholds.py"))
LABELS = gate["LABELS"]


def samples(size=100):
    return [
        dict(
            timeStamp=str(10000 + i),
            elapsed="50",
            label=LABELS[i % 4],
            success="true",
            responseCode="200",
            Latency="1",
            grpThreads="10",
        )
        for i in range(size)
    ]


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_valid_jtl_and_nearest_rank(tmp_path):
    rows = samples()
    for i, row in enumerate(rows):
        row["elapsed"] = str(100 - i)
    path = tmp_path / "raw.jtl"
    write(path, rows)
    stats, failures = gate["evaluate"](gate["read_jtl"](path))
    assert failures == []
    assert stats["All"] == dict(
        requests=100,
        success=100,
        errors=0,
        error_percent=0,
        rps=100 / 60,
        mean_ms=50.5,
        min_ms=1,
        max_ms=100,
        p50_ms=50,
        p90_ms=90,
        p95_ms=95,
        p99_ms=99,
    )
    assert stats["Analysis"]["requests"] == 25
    assert stats["Analysis"]["rps"] == 25 / 60


@pytest.mark.parametrize("errors", [1, 2])
def test_assertion_failure_and_timeout(errors):
    rows = samples()
    rows[0]["success"] = "false"  # HTTP 200 with failed JSON assertion
    if errors == 2:
        rows[1].update(
            success="false", responseCode="Non HTTP response code: SocketTimeoutException"
        )
    stats, failures = gate["evaluate"](rows)
    assert stats["All"]["error_percent"] == errors
    assert stats["Sync"]["errors"] == 1
    assert stats["Candles"]["errors"] == errors - 1
    assert bool(failures) == (errors > 1)


@pytest.mark.parametrize("elapsed", [1000, 1001])
def test_p95_boundary(elapsed):
    rows = samples()
    for row in rows:
        row["elapsed"] = str(elapsed)
    stats, failures = gate["evaluate"](rows)
    assert stats["All"]["p95_ms"] == elapsed
    assert len(failures) == (0 if elapsed == 1000 else 5)


def test_endpoint_p95_can_fail_alone():
    rows = samples()
    rows[0]["elapsed"] = rows[4]["elapsed"] = "1001"
    stats, failures = gate["evaluate"](rows)
    assert stats["All"]["p95_ms"] == 50
    assert failures == ["Sync p95 > 1000 ms"]


@pytest.mark.parametrize(
    "body",
    [
        "",
        "timeStamp,elapsed,label,success,responseCode\n",
        "timeStamp,elapsed,label,success\n1,2,Sync,true",
        'timeStamp,elapsed,label,success,responseCode\n1,2,"Sync,true,200',
        *[
            "timeStamp,elapsed,label,success,responseCode\n" + line
            for line in (
                "1,2,Sync,true",
                "1,2,Sync,true,200,extra",
                "1,-1,Sync,true,200",
                "1,5,Other,true,200",
                "1,3,Sync,maybe,200",
                "bad,1,Sync,false,500",
                "1,3,Sync,true,500",
            )
        ],
    ],
)
def test_invalid_csv(tmp_path, body):
    path = tmp_path / "raw.jtl"
    path.write_text(body, encoding="utf-8")
    with pytest.raises((csv.Error, ValueError)):
        gate["read_jtl"](path)


def test_missing_file_and_sampler(tmp_path):
    with pytest.raises(FileNotFoundError):
        gate["read_jtl"](tmp_path / "missing.jtl")
    _, issues = gate["evaluate"](samples(3))
    assert issues == ["missing Analysis"]


def test_window_inclusive_start_exclusive_end(tmp_path):
    rows = samples(4)
    for row, stamp in zip(rows, [9999, 10000, 69999, 70000], strict=True):
        row["timeStamp"] = str(stamp)
    rows[0]["success"] = "false"
    write(tmp_path / "raw.jtl", rows)
    meta = gate["select_window"](tmp_path, 10000, 60)
    assert meta["ramp_errors"] == meta["ramp_samples"] == meta["after_window"] == 1
    assert gate["read_jtl"](tmp_path / "results.jtl") == rows[1:3]
    assert gate["read_jtl"](tmp_path / "rampup.jtl") == rows[:1]
    with pytest.raises(ValueError, match="no samples"):
        gate["select_window"](tmp_path, 80000, 60)


def test_gate_excludes_warmup_and_fails_on_missing_report_or_incomplete_run(tmp_path):
    meta = {"profile": "CI", "demo": False, "steps": {}}
    for users in [5, 10, 25]:
        name = "warmup" if users == 5 else f"users-{users}"
        folder = tmp_path / name
        (folder / "report").mkdir(parents=True)
        (folder / "report/index.html").write_text("test", encoding="utf-8")
        rows = samples()
        if users == 5:
            for row in rows:
                row["elapsed"] = "5000"
        write(folder / "results.jtl", rows)
        meta["steps"][name] = {"complete": True, "seconds": 30 if users == 5 else 60}
    gate["save"](tmp_path / "metadata.json", meta)
    assert gate["gate"](tmp_path) == 0
    data = json.loads((tmp_path / "summary.json").read_text())
    assert set(data["steps"]) == {"users-10", "users-25"}
    assert len((tmp_path / "summary.csv").read_text().splitlines()) == 11
    meta["demo"] = True
    gate["save"](tmp_path / "metadata.json", meta)
    assert gate["gate"](tmp_path) == 1
    assert (tmp_path / "users-10/report/index.html").exists()
    meta["demo"] = False
    meta["steps"]["users-10"]["complete"] = False
    gate["save"](tmp_path / "metadata.json", meta)
    assert gate["gate"](tmp_path) == 1
    meta["steps"]["users-10"]["complete"] = True
    gate["save"](tmp_path / "metadata.json", meta)
    (tmp_path / "users-25/report/index.html").unlink()
    assert gate["gate"](tmp_path) == 1
