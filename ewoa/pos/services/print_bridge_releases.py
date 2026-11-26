"""
Artefactos Oceanic PrintBridge servidos desde el backend tenant.
"""

from __future__ import annotations
from django.utils.translation import gettext as _

import gzip
import hashlib
import io
import re
import tarfile
import zipfile
from pathlib import Path

from django.conf import settings

CONFIG_MARKER = b"#OCEANIC_CONFIG\n"
ENV_FILENAME = "oceanic-bridge.env"

RELEASE_WINDOWS_EXE = "OceanicPrintBridge-Setup.exe"
RELEASE_WINDOWS_ZIP = "oceanic-print-bridge-windows.zip"
RELEASE_LINUX_RUN = "oceanic-print-bridge-linux.run"
RELEASE_LINUX_TAR = "oceanic-print-bridge-linux.tar.gz"

# Preferido en metadatos si existe
PLATFORM_PREFERRED = {
    "windows": RELEASE_WINDOWS_EXE,
    "linux": RELEASE_LINUX_RUN,
}


def releases_dir() -> Path:
    configured = getattr(settings, "PRINT_BRIDGE_RELEASES_DIR", None)
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / "print_bridge_releases"


def _platform_candidates(platform: str) -> list[tuple[str, str, str]]:
    if platform == "windows":
        return [
            (RELEASE_WINDOWS_EXE, "application/octet-stream", "append"),
            (RELEASE_WINDOWS_ZIP, "application/zip", "zip"),
        ]
    if platform == "linux":
        return [
            (RELEASE_LINUX_RUN, "application/octet-stream", "append"),
            (RELEASE_LINUX_TAR, "application/gzip", "tar"),
        ]
    return []


def resolve_release(platform: str) -> tuple[Path, str, str, str] | None:
    """Ruta, nombre de descarga, content-type, modo personalización."""
    for filename, content_type, mode in _platform_candidates(platform):
        path = releases_dir() / filename
        if path.is_file():
            return path, filename, content_type, mode
    return None


def release_path(platform: str) -> Path | None:
    resolved = resolve_release(platform)
    return resolved[0] if resolved else None


def release_content_type(platform: str) -> str | None:
    resolved = resolve_release(platform)
    return resolved[2] if resolved else None


def public_api_base() -> str | None:
    url = getattr(settings, "API_PUBLIC_URL", None) or ""
    url = str(url).strip().rstrip("/")
    return url or None


def build_download_path(platform: str) -> str:
    return f"/pos/print-bridge/download/{platform}/"


def downloads_metadata(*, api_base: str) -> dict:
    base = api_base.rstrip("/")
    out: dict[str, dict] = {}
    for platform in ("windows", "linux"):
        resolved = resolve_release(platform)
        if resolved:
            _path, filename, _ctype, _mode = resolved
            available = True
        else:
            filename = PLATFORM_PREFERRED[platform]
            available = False
        out[platform] = {
            "filename": filename,
            "available": available,
            "url": f"{base}{build_download_path(platform)}",
        }
    return out


def _env_file_bytes(*, api_base: str, tenant_key: str) -> bytes:
    base = api_base.rstrip("/")
    lines = [
        f"API_PUBLIC_URL={base}",
        f"OCEANIC_API_BASE={base}",
        f"PRINT_BRIDGE_TENANT_KEY={tenant_key}",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _append_embedded_config(blob: bytes, *, api_base: str, tenant_key: str) -> bytes:
    idx = blob.rfind(CONFIG_MARKER)
    if idx >= 0:
        blob = blob[:idx]
    return blob + CONFIG_MARKER + _env_file_bytes(
        api_base=api_base, tenant_key=tenant_key
    )


def _personalize_zip(blob: bytes, *, api_base: str, tenant_key: str) -> bytes:
    env_blob = _env_file_bytes(api_base=api_base, tenant_key=tenant_key)
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob), "r") as zin:
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for name in zin.namelist():
                if name == ENV_FILENAME:
                    continue
                zout.writestr(name, zin.read(name))
            zout.writestr(ENV_FILENAME, env_blob)
    return buf.getvalue()


def _personalize_tar(blob: bytes, *, api_base: str, tenant_key: str) -> bytes:
    env_blob = _env_file_bytes(api_base=api_base, tenant_key=tenant_key)
    buf = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as base_tar:
        with tarfile.open(fileobj=buf, mode="w:gz") as out_tar:
            for member in base_tar.getmembers():
                if _is_env_tar_member(member.name):
                    continue
                extracted = base_tar.extractfile(member)
                if extracted is None:
                    out_tar.addfile(member)
                else:
                    out_tar.addfile(member, extracted)
            info = tarfile.TarInfo(name=ENV_FILENAME)
            info.size = len(env_blob)
            out_tar.addfile(info, io.BytesIO(env_blob))
    return buf.getvalue()


def _is_env_tar_member(name: str) -> bool:
    base = name.rstrip("/").split("/")[-1]
    return base == ENV_FILENAME


def _is_makeself_archive(blob: bytes) -> bool:
    head = blob[:4096]
    return b"Makeself" in head and re.search(rb'^skip="\d+"', head, re.MULTILINE)


def _makeself_split(blob: bytes) -> tuple[bytes, bytes]:
    match = re.search(rb'^skip="(\d+)"', blob[:16384], re.MULTILINE)
    if not match:
        raise ValueError(_("Archivo makeself sin línea skip."))
    skip_lines = int(match.group(1))
    offset = 0
    for _ in range(skip_lines):
        offset = blob.index(b"\n", offset) + 1
    return blob[:offset], blob[offset:]


def _replace_env_in_gzip_tar(gzip_blob: bytes, env_blob: bytes) -> bytes:
    raw_tar = gzip.decompress(gzip_blob)
    out_tar = io.BytesIO()
    env_written = False
    with tarfile.open(fileobj=io.BytesIO(raw_tar)) as base_tar:
        with tarfile.open(fileobj=out_tar, mode="w") as tar_out:
            for member in base_tar.getmembers():
                if _is_env_tar_member(member.name):
                    info = tarfile.TarInfo(name=member.name)
                    info.size = len(env_blob)
                    tar_out.addfile(info, io.BytesIO(env_blob))
                    env_written = True
                    continue
                extracted = base_tar.extractfile(member)
                if extracted is None:
                    tar_out.addfile(member)
                else:
                    tar_out.addfile(member, extracted)
            if not env_written:
                info = tarfile.TarInfo(name=f"./{ENV_FILENAME}")
                info.size = len(env_blob)
                tar_out.addfile(info, io.BytesIO(env_blob))
    return gzip.compress(out_tar.getvalue(), compresslevel=9)


def _makeself_repack_header(header: bytes, archive: bytes) -> bytes:
    md5 = hashlib.md5(archive).hexdigest()
    size = str(len(archive))
    header = re.sub(
        rb'filesizes="[^"]*"',
        f'filesizes="{size}"'.encode(),
        header,
        count=1,
    )
    header = re.sub(
        rb'totalsize="[^"]*"',
        f'totalsize="{size}"'.encode(),
        header,
        count=1,
    )
    header = re.sub(
        rb'MD5="[^"]*"',
        f'MD5="{md5}"'.encode(),
        header,
        count=1,
    )
    return header + archive


def _personalize_makeself(blob: bytes, *, api_base: str, tenant_key: str) -> bytes:
    env_blob = _env_file_bytes(api_base=api_base, tenant_key=tenant_key)
    header, archive = _makeself_split(blob)
    new_archive = _replace_env_in_gzip_tar(archive, env_blob)
    return _makeself_repack_header(header, new_archive)


def build_personalized_release(
    platform: str, *, api_base: str, tenant_key: str
) -> tuple[bytes, str, str]:
    resolved = resolve_release(platform)
    if not resolved:
        raise FileNotFoundError(platform)
    path, filename, content_type, mode = resolved
    blob = path.read_bytes()
    if mode == "zip":
        personalized = _personalize_zip(blob, api_base=api_base, tenant_key=tenant_key)
    elif mode == "tar":
        personalized = _personalize_tar(blob, api_base=api_base, tenant_key=tenant_key)
    elif mode == "append" and _is_makeself_archive(blob):
        personalized = _personalize_makeself(
            blob, api_base=api_base, tenant_key=tenant_key
        )
    else:
        personalized = blob
    return personalized, filename, content_type
