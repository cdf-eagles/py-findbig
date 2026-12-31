"""Tests for packaging/sign_apk.py, run with python3 -m unittest."""

import contextlib
import gzip
import importlib.util
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "packaging", "sign_apk.py")
KEY_NAME = "test.rsa.pub"


def load():
    """Import the script by its path; packaging/ is not a package."""
    spec = importlib.util.spec_from_file_location("sign_apk", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sign_apk = load()


def segment(name, content):
    """Return a compressed tar segment that holds one file."""
    info = tarfile.TarInfo(name)
    info.size = len(content)
    padding = bytes(-len(content) % tarfile.BLOCKSIZE)
    return gzip.compress(info.tobuf() + content + padding, mtime=0)


CONTROL = segment(".PKGINFO", b"pkgname = findbig\n")
DATA = segment("usr/bin/findbig", b"#!/usr/bin/env python3\n")


@unittest.skipIf(shutil.which("openssl") is None, "openssl is not installed")
class TestSignApk(unittest.TestCase):
    """sign_apk.py puts a SHA-256 signature in front of an unsigned .apk."""

    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.keys)
        cls.private = os.path.join(cls.keys, "test.rsa")
        cls.public = os.path.join(cls.keys, KEY_NAME)
        cls.openssl("genrsa", "-out", cls.private, "2048")
        cls.openssl("pkey", "-in", cls.private, "-pubout", "-out", cls.public)

    @staticmethod
    def openssl(*args, data=b""):
        """Run openssl with data on its input; raise when it fails."""
        subprocess.run(
            ["openssl", *args], input=data, capture_output=True, check=True
        )

    def setUp(self):
        self.path = os.path.join(self.keys, f"{self.id()}.apk")

    def run_main(self, package, key=None):
        """Write package, sign it; return the status, stderr, and result."""
        with open(self.path, "wb") as file:
            file.write(package)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            status = sign_apk.main([key or self.private, KEY_NAME, self.path])
        with open(self.path, "rb") as file:
            return status, stderr.getvalue(), file.read()

    def test_signature_verifies_over_the_control_segment(self):
        """openssl verifies the signature with SHA-256 and the public key."""
        status, stderr, signed = self.run_main(CONTROL + DATA)
        self.assertEqual((status, stderr), (0, ""))
        first, control, data = sign_apk.split_streams(signed)
        self.assertEqual((control, data), (CONTROL, DATA))
        self.assertEqual(
            sign_apk.first_name(first), f".SIGN.RSA256.{KEY_NAME}"
        )
        content = gzip.decompress(first)
        block = tarfile.BLOCKSIZE
        self.assertEqual(len(content), 2 * block)
        signature = os.path.join(self.keys, "signature")
        with open(signature, "wb") as file:
            file.write(content[block:][:256])
        verify = ("dgst", "-sha256", "-verify", self.public)
        self.openssl(*verify, "-signature", signature, data=control)
        with self.assertRaises(subprocess.CalledProcessError):
            self.openssl(*verify, "-signature", signature, data=data)

    def test_signs_the_same_package_the_same_way(self):
        """Two runs over one package give the same bytes."""
        first = self.run_main(CONTROL + DATA)
        self.assertEqual(self.run_main(CONTROL + DATA), first)

    def test_refuses_what_is_not_an_unsigned_apk(self):
        """A refused file keeps its bytes."""
        signed = self.run_main(CONTROL + DATA)[2]
        cases = {
            "signed": (signed, "not an unsigned .apk"),
            "segments swapped": (DATA + CONTROL, "not an unsigned .apk"),
            "no data segment": (CONTROL, "not an unsigned .apk"),
            "empty": (b"", "not an unsigned .apk"),
            "cut short": ((CONTROL + DATA)[:-1], "cut short"),
            "not gzip": (CONTROL + DATA + b"x" * 20, "not a gzip stream"),
        }
        for name, (package, message) in cases.items():
            with self.subTest(name):
                status, stderr, after = self.run_main(package)
                self.assertEqual(status, 1)
                self.assertIn(message, stderr)
                self.assertEqual(after, package)

    def test_a_missing_key_leaves_the_package_unsigned(self):
        """openssl's failure is reported, and the file keeps its bytes."""
        missing = os.path.join(self.keys, "missing.rsa")
        status, stderr, after = self.run_main(CONTROL + DATA, missing)
        self.assertEqual(status, 1)
        self.assertIn("returned non-zero exit status", stderr)
        self.assertEqual(after, CONTROL + DATA)

    def test_wrong_number_of_arguments(self):
        """The usage goes to standard error with exit status 64."""
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(sign_apk.main([]), 64)
        self.assertIn("usage: sign_apk.py", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
