"""Local-service security helpers.

The workstation is intentionally a single-user local application.  Binding to
127.0.0.1 is not, by itself, a complete browser security boundary: a malicious
website can still try to reach localhost, and DNS rebinding can make a public
name resolve to a loopback address.  The helpers in this module therefore
combine Host/Origin checks with a per-process token for API requests.

They also provide the SSRF and upload validation used by the media routes.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import secrets
import socket
import time
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

# A fixed token can be supplied by a desktop launcher or tests.  Otherwise a
# fresh token is generated for every process and injected only into the local
# index page.
LOCAL_API_TOKEN = os.environ.get("CW_LOCAL_TOKEN") or secrets.token_urlsafe(32)
LOCAL_TOKEN_HEADER = "x-cw-token"

_DEFAULT_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}
ALLOWED_HOSTS = _DEFAULT_ALLOWED_HOSTS | {
    host.strip().lower()
    for host in os.environ.get("CW_ALLOWED_HOSTS", "").split(",")
    if host.strip()
}


class UnsafeUrlError(ValueError):
    """Raised when a user-supplied URL is not safe to fetch server-side."""


class UploadValidationError(ValueError):
    """Raised when an upload is too large or does not match its extension."""


def _hostname_from_header(value: str | None) -> str:
    if not value:
        return ""
    value = value.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end != -1 else value
    return value.split(":", 1)[0]


def is_allowed_host(host_header: str | None) -> bool:
    return _hostname_from_header(host_header) in ALLOWED_HOSTS


def is_allowed_origin(origin: str | None) -> bool:
    """Allow absent Origin (non-browser clients) and local browser origins."""

    if not origin:
        return True
    parsed = urlparse(origin)
    return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in ALLOWED_HOSTS


def has_valid_local_token(value: str | None) -> bool:
    return bool(value) and secrets.compare_digest(value, LOCAL_API_TOKEN)


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    # ``is_global`` excludes loopback, RFC1918, link-local (including cloud
    # metadata addresses), multicast, reserved and unspecified addresses.
    return address.is_global


async def validate_public_url(url: str) -> str:
    """Validate a URL before any server-side fetch/download.

    DNS is resolved and *every* returned address must be public.  Callers that
    follow redirects must call this again for each redirect target.  This is a
    defence-in-depth check; it cannot completely eliminate DNS-rebinding
    TOCTOU races in third-party download tools, so those tools are only given
    URLs that passed this validation immediately beforehand.
    """

    if not url or not url.strip():
        raise UnsafeUrlError("请输入链接地址")
    candidate = url.strip()
    if "://" not in candidate:
        candidate = "https://" + candidate

    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeUrlError("仅支持 http/https 链接")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("链接不能包含用户名或密码")
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise UnsafeUrlError("链接缺少主机名")
    if hostname == "localhost" or hostname.endswith((".localhost", ".local", ".internal")):
        raise UnsafeUrlError("不允许抓取本机或内网地址")

    # Literal IPs do not need DNS.
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not _is_public_ip(hostname):
            raise UnsafeUrlError("不允许抓取本机或内网地址")
        return candidate

    loop = asyncio.get_running_loop()
    try:
        records = await loop.getaddrinfo(
            hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise UnsafeUrlError("无法解析链接主机名") from exc

    addresses = {record[4][0] for record in records if record and record[4]}
    if not addresses or not all(_is_public_ip(address) for address in addresses):
        raise UnsafeUrlError("不允许抓取本机或内网地址")
    return candidate


# Magic-byte signatures for the formats the application accepts.  Extensions
# alone are user-controlled, so uploads are checked against the file header.
_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".bmp": (b"BM",),
    ".flv": (b"FLV",),
    ".ogg": (b"OggS",),
    ".webm": (b"\x1a\x45\xdf\xa3",),
    ".mkv": (b"\x1a\x45\xdf\xa3",),
    ".wma": (bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c"),),
}


def _matches_signature(extension: str, header: bytes) -> bool:
    extension = extension.lower()
    if extension == ".webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if extension == ".avi":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"AVI "
    if extension == ".wav":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"
    if extension in {".mp4", ".mov", ".m4v", ".m4a"}:
        return len(header) >= 8 and header[4:8] == b"ftyp"
    if extension == ".mp3":
        return header.startswith(b"ID3") or (
            len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0
        )
    if extension == ".aac":
        return len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xF6) == 0xF0
    signatures = _SIGNATURES.get(extension)
    return bool(signatures and any(header.startswith(signature) for signature in signatures))


async def save_upload_limited(upload_file, destination: str | Path, max_bytes: int) -> int:
    """Stream an UploadFile to disk with size and magic-byte validation.

    The partially written file is removed on every validation failure.
    """

    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    destination = Path(destination)
    extension = destination.suffix.lower()
    total = 0
    header = bytearray()
    validated = False
    try:
        with destination.open("wb") as output:
            while chunk := await upload_file.read(1024 * 1024):
                total += len(chunk)
                if total > max_bytes:
                    raise UploadValidationError(
                        f"文件过大，最大允许 {max_bytes // (1024 * 1024)} MB"
                    )
                if not validated:
                    header.extend(chunk[: max(0, 16 - len(header))])
                    if len(header) >= 16 or len(chunk) < 1024 * 1024:
                        if not _matches_signature(extension, bytes(header)):
                            raise UploadValidationError("文件内容与扩展名不匹配")
                        validated = True
                output.write(chunk)
        if total == 0:
            raise UploadValidationError("上传文件为空")
        if not validated and not _matches_signature(extension, bytes(header)):
            raise UploadValidationError("文件内容与扩展名不匹配")
        return total
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def cleanup_old_uploads(
    upload_dir: str | Path,
    *,
    max_age_days: int | None = None,
    keep_names: Iterable[str] = (".gitkeep",),
) -> int:
    """Remove stale uploaded files; returns the number removed."""

    if max_age_days is None:
        try:
            max_age_days = int(os.environ.get("CW_UPLOAD_RETENTION_DAYS", "7"))
        except ValueError:
            max_age_days = 7
    if max_age_days < 0:
        return 0

    root = Path(upload_dir)
    if not root.exists():
        return 0
    cutoff = time.time() - max_age_days * 24 * 60 * 60
    keep = set(keep_names)
    removed = 0
    for path in root.iterdir():
        if path.name in keep or path.is_symlink() or not path.is_file():
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed
