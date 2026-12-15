import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.atomic_json import read_json_with_backup, write_json_atomically
from modules.security import (
    UnsafeUrlError,
    UploadValidationError,
    cleanup_old_uploads,
    is_allowed_host,
    is_allowed_origin,
    save_upload_limited,
    validate_public_url,
)


class LocalGuardHelpersTest(unittest.TestCase):
    def test_host_and_origin(self):
        self.assertTrue(is_allowed_host("127.0.0.1:8877"))
        self.assertTrue(is_allowed_host("localhost:8877"))
        self.assertFalse(is_allowed_host("evil.example"))
        self.assertTrue(is_allowed_origin(None))
        self.assertTrue(is_allowed_origin("http://127.0.0.1:8877"))
        self.assertFalse(is_allowed_origin("https://evil.example"))


class SsrfValidationTest(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_private_and_local_urls(self):
        for url in [
            "http://127.0.0.1:8877/api/config",
            "http://10.0.0.1/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://localhost:8000/",
            "file:///etc/passwd",
            "https://user:pass@example.com/",
        ]:
            with self.subTest(url=url):
                with self.assertRaises(UnsafeUrlError):
                    await validate_public_url(url)

    async def test_accepts_public_literal_ip(self):
        self.assertEqual(
            await validate_public_url("https://8.8.8.8/page"),
            "https://8.8.8.8/page",
        )


class FakeUpload:
    def __init__(self, data: bytes):
        self._stream = io.BytesIO(data)

    async def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)


class UploadValidationTest(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_magic_mismatch_and_removes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "fake.png"
            with self.assertRaises(UploadValidationError):
                await save_upload_limited(FakeUpload(b"not a png"), destination, 1024)
            self.assertFalse(destination.exists())

    async def test_rejects_oversize_and_removes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "big.png"
            data = b"\x89PNG\r\n\x1a\n" + b"x" * 2048
            with self.assertRaises(UploadValidationError):
                await save_upload_limited(FakeUpload(data), destination, 1024)
            self.assertFalse(destination.exists())

    async def test_accepts_valid_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "ok.png"
            data = b"\x89PNG\r\n\x1a\n" + b"x" * 32
            size = await save_upload_limited(FakeUpload(data), destination, 1024)
            self.assertEqual(size, len(data))
            self.assertEqual(destination.read_bytes(), data)

    def test_cleanup_old_uploads(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "old.mp4"
            keep = Path(tmp) / ".gitkeep"
            old.write_bytes(b"x")
            keep.write_bytes(b"")
            old_time = time.time() - 8 * 24 * 60 * 60
            os.utime(old, (old_time, old_time))
            self.assertEqual(cleanup_old_uploads(tmp, max_age_days=7), 1)
            self.assertFalse(old.exists())
            self.assertTrue(keep.exists())


class AtomicJsonTest(unittest.TestCase):
    def test_backup_and_corrupt_primary_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            write_json_atomically(path, {"version": 1})
            write_json_atomically(path, {"version": 2})
            self.assertEqual(json.loads(path.read_text()), {"version": 2})
            self.assertEqual(
                json.loads((Path(tmp) / "config.json.bak").read_text()),
                {"version": 1},
            )
            path.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(read_json_with_backup(path), {"version": 1})


if __name__ == "__main__":
    unittest.main()
