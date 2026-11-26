"""Personalización de instaladores PrintBridge al descargar."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

import pytest

from ewoa.pos.services.print_bridge_releases import (
    _personalize_makeself,
    build_personalized_release,
    releases_dir,
)

RUN_NAME = "oceanic-print-bridge-linux.run"


def _run_fixture_path() -> Path | None:
    local = Path("/home/braulio07/Descargas") / RUN_NAME
    if local.is_file():
        return local
    bundled = releases_dir() / RUN_NAME
    if bundled.is_file():
        return bundled
    return None


@pytest.mark.skipif(_run_fixture_path() is None, reason="Sin .run de PrintBridge")
def test_personalize_linux_run_rewrites_env_in_payload():
    src = _run_fixture_path()
    assert src is not None
    blob = src.read_bytes()
    api = "https://operaciones.oceanicunno.com/api"
    key = "tenant-test-key-xyz"
    out = _personalize_makeself(blob, api_base=api, tenant_key=key)

    import gzip
    import re

    match = re.search(rb'^skip="(\d+)"', out[:16384], re.MULTILINE)
    assert match
    skip = int(match.group(1))
    offset = 0
    for _ in range(skip):
        offset = out.index(b"\n", offset) + 1
    raw = gzip.decompress(out[offset:])
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        env_member = next(
            m for m in tar.getmembers() if m.name.endswith("oceanic-bridge.env")
        )
        body = tar.extractfile(env_member).read().decode()
    assert "operaciones.oceanicunno.com" in body
    assert key in body


def test_build_personalized_release_linux_uses_makeself_when_run_present():
    path = _run_fixture_path()
    if path is None:
        pytest.skip("Sin .run de PrintBridge")
    import gzip
    import re
    import shutil
    import tempfile

    from django.test import override_settings

    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / RUN_NAME
        shutil.copy(path, dest)
        with override_settings(PRINT_BRIDGE_RELEASES_DIR=tmp):
            data, name, _ctype = build_personalized_release(
                "linux",
                api_base="https://operaciones.oceanicunno.com/api",
                tenant_key="k1",
            )
        assert name == RUN_NAME
        match = re.search(rb'^skip="(\d+)"', data[:16384], re.MULTILINE)
        assert match
        offset = 0
        for _ in range(int(match.group(1))):
            offset = data.index(b"\n", offset) + 1
        raw = gzip.decompress(data[offset:])
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            env_member = next(
                m for m in tar.getmembers() if m.name.endswith("oceanic-bridge.env")
            )
            body = tar.extractfile(env_member).read().decode()
        assert "operaciones.oceanicunno.com" in body
        assert "k1" in body
