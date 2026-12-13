import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import ghcr

SHA = "a" * 40
ROOT = Path(__file__).resolve().parents[2]
SHELL = shutil.which("sh") or "C:/Program Files/Git/usr/bin/sh.exe"
TOKEN = (200, b'{"token":"private"}')
MISSING = (404, b'{"errors":[{"code":"MANIFEST_UNKNOWN"}]}')


@pytest.mark.parametrize(
    ("responses", "reason"),
    [
        ([TOKEN, MISSING, (200, json.dumps({"name": ghcr.REPO, "tags": ["old"]}))], None),
        ([TOKEN, (200, b"private")], "LOAD_ONLY"),
        ([(401, b"private")], "authorization"),
        ([TOKEN, (403, b"private")], "authorization"),
        ([TOKEN, MISSING, (403, b"private")], "authorization"),
        ([TOKEN, (404, b'{"errors":[{"code":"NAME_UNKNOWN"}]}')], "unconfirmed"),
        ([TOKEN, (404, b"private")], "Invalid"),
        ([TOKEN, (503, b"private")], "unconfirmed"),
        ([TimeoutError("private")], "timeout"),
        ([OSError("private")], "network"),
    ],
)
def test_registry_guard(monkeypatch, responses, reason):
    monkeypatch.setenv("GHCR_USER", "user")
    monkeypatch.setenv("GHCR_TOKEN", "private")
    monkeypatch.setenv("IMAGE_TAG", SHA)
    monkeypatch.setattr(ghcr, "get", Mock(side_effect=responses))
    if reason is None:
        ghcr.main()
        return
    with pytest.raises(SystemExit, match=reason) as exc:
        ghcr.main()
    assert "private" not in str(exc.value)


@pytest.mark.parametrize(
    ("prod", "load", "record", "reason"),
    [
        ("good", "good", "good", None),
        ("old", "good", "good", "production ID"),
        ("good", "other", "good", "load-app ID"),
        ("good", "good", "other", "published ID"),
        ("good", "good", "", "publication record"),
    ],
)
def test_load_identity(tmp_path, prod, load, record, reason):
    records = tmp_path / "stock-releases"
    records.mkdir()
    (records / SHA).write_bytes((record + "\n").encode() if record else b"")
    code = """
    . scripts/registry.sh
    . scripts/release-image.sh
    engine() {
        case "$1 $*" in
            "ps "*) echo prod ;;
            "image "*) echo good ;;
            *State.Running*) echo "true healthy $image" ;;
            *prod) echo "$PROD" ;;
            *load) echo "$LOAD_ID" ;;
            *) exit 99 ;;
        esac
    }
    check_production load
    """
    result = subprocess.run(
        [SHELL, "-c", code],
        cwd=ROOT,
        env=dict(
            os.environ,
            RELEASE_MODE="load",
            IMAGE_TAG=SHA,
            SOURCE_SHA=SHA,
            PROD=prod,
            LOAD_ID=load,
            JENKINS_HOME=tmp_path.as_posix(),
        ),
        capture_output=True,
        text=True,
    )
    if reason is None:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode != 0 and reason in result.stderr
        assert f"SHA={SHA} expected=good production={prod} load={load}" in result.stderr


def test_pipeline_contract():
    pipeline = (ROOT / "Jenkinsfile").read_text()
    assert "params.LOAD_ONLY && (previous || params.DEMO_CRITICAL)" in pipeline
    assert pipeline.index("Check GHCR Tag") < pipeline.index("stage('Tests')")
    assert "env.RELEASE_MODE in ['release', 'demo']" in pipeline
    assert "env.RELEASE_MODE in ['release', 'rollback']" in pipeline
    assert 'sh scripts/rollback.sh "$IMAGE_TAG"' in pipeline
    assert pipeline.count("env.RELEASE_MODE in ['release', 'load']") == 2
    load = pipeline.split("stage('Load Test')")[1]
    assert load.index("always {") < load.index("archiveArtifacts") < load.index("cleanup {")
    publish = (ROOT / "scripts/publish.sh").read_text()
    assert publish.index("\npython3 scripts/ghcr.py") < publish.index("build-engine push")
