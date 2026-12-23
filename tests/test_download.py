import hashlib
import io
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

download = runpy.run_path(str(Path(__file__).resolve().parents[1] / "bin/jbtools"))["download"]


def response(data, content_range=None):
    stream = io.BytesIO(data)
    stream.status = 206 if content_range else 200
    stream.headers = {"Content-Length": "6", "Content-Range": content_range}
    return stream


class Downloads(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "ide.part"
        self.release = SimpleNamespace(link="https://download.jetbrains.com/test", size=6)
        self.enterContext(patch.dict(download.__globals__, emit=lambda event: None))
        self.enterContext(patch("time.sleep"))
        self.open = self.enterContext(patch("urllib.request.urlopen"))

    def run_download(self):
        digest = download("idea", self.release, self.path)
        self.assertEqual(digest, hashlib.sha256(b"abcdef").hexdigest())

    def test_short_response_resumes_automatically(self):
        self.open.side_effect = [response(b"abc"), response(b"def", "bytes 3-5/6")]
        self.run_download()
        self.assertEqual(self.open.call_args.args[0].get_header("Range"), "bytes=3-")

    def test_retry_later(self):
        self.open.side_effect = [response(b"abc")] + [TimeoutError()] * 3
        with self.assertRaisesRegex(Exception, "interrupted"):
            self.run_download()
        self.assertEqual(self.path.read_bytes(), b"abc")
        self.open.side_effect = [response(b"def", "bytes 3-5/6")]
        self.run_download()

    def test_no_range_support(self):
        self.path.write_bytes(b"abc")
        self.open.return_value = response(b"abcdef")
        self.run_download()

    def test_wrong_range(self):
        self.path.write_bytes(b"abc")
        self.open.return_value = response(b"ef", "bytes 4-5/6")
        with self.assertRaisesRegex(Exception, "Invalid download range"):
            self.run_download()
        self.assertEqual(self.path.read_bytes(), b"abc")
