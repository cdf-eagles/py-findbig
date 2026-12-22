"""Unit tests for the fields findbig.py's --csv and --json have in common."""

import csv
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.parse
from unittest import mock

import findbig
from tests.test_findbig import run_main

NAMES = ["path", "size_bytes", "created", "changed", "modified"]
DAY = "1970-01-02T00:00:00+00:00"
LATER = ["1970-01-03T00:00:00+00:00", "1970-01-04T00:00:00+00:00"]


def record_of(path, times=(None, None, None)):
    """Return the JSON object written for path with the given times."""
    out = io.StringIO()
    with mock.patch.object(findbig, "utc_times", return_value=times):
        findbig.write_json([(path, 1)], out)
    return json.loads(out.getvalue())[0]


class TestStableFields(unittest.TestCase):
    """The same fields on every system."""

    def test_fields_do_not_depend_on_the_birth_time(self):
        """Both formats have the same names with and without a birth time."""
        for extra in ({}, {"st_birthtime": 86400}):
            info = types.SimpleNamespace(st_ctime=172800, st_mtime=259200)
            info.__dict__.update(extra)
            with self.subTest(extra=extra), mock.patch.object(
                findbig.os, "lstat", return_value=info
            ):
                created = DAY if extra else None
                values = ["x", 1, created, *LATER]
                out = io.StringIO()
                findbig.write_json([("x", 1)], out)
                record = json.loads(out.getvalue())[0]
                self.assertEqual(list(record.items()), [*zip(NAMES, values)])
                out = io.StringIO()
                findbig.write_csv([("x", 1)], out)
                rows = list(csv.reader(io.StringIO(out.getvalue())))
                self.assertEqual(rows[0], NAMES)
                self.assertEqual(rows[1], ["x", "1", created or "", *LATER])

    def test_time_that_is_not_recorded_is_null(self):
        """A creation or change time of 0 or less is no time."""
        for value in (0, -1):
            info = types.SimpleNamespace(
                st_birthtime=value, st_ctime=value, st_mtime=86400
            )
            with self.subTest(value=value), mock.patch.object(
                findbig.os, "lstat", return_value=info
            ):
                self.assertEqual(findbig.utc_times("x"), (None, None, DAY))

    def test_time_outside_the_calendar_is_null(self):
        """A time before the year 1 or after the year 9999 is None."""
        last = datetime.datetime(
            9999, 12, 31, 23, 59, 59, tzinfo=datetime.timezone.utc
        )
        self.assertEqual(
            findbig.utc_timestamp(last.timestamp()),
            "9999-12-31T23:59:59+00:00",
        )
        self.assertEqual(
            findbig.utc_timestamp(-86400), "1969-12-31T00:00:00+00:00"
        )
        beyond = last.timestamp() + 1
        for seconds in (beyond, -(10**11), 10**17, 10**20, -(10**20)):
            with self.subTest(seconds=seconds):
                self.assertIsNone(findbig.utc_timestamp(seconds))

    def test_far_time_does_not_stop_the_listing(self):
        """Every entry is listed beside one dated after the year 9999."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        far = os.path.join(tmp, "far")
        for path in (far, os.path.join(tmp, "near")):
            with open(path, "wb"):
                pass
        lstat = os.lstat

        def dated(path, **options):
            info = lstat(path, **options)
            return types.SimpleNamespace(
                st_ctime=info.st_ctime,
                st_mtime=300_000_000_000 if path == far else info.st_mtime,
            )

        with mock.patch.object(findbig.os, "lstat", dated):
            code, out, err = run_main(["--json", tmp])
            self.assertEqual((code, err), (0, ""))
            modified = {r["path"]: r["modified"] for r in json.loads(out)}
            code, out, err = run_main(["--csv", tmp])
            self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(modified), 3)
        self.assertEqual([p for p, m in modified.items() if m is None], [far])
        rows = {row[0]: row for row in csv.reader(io.StringIO(out))}
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[far][4], "")
        self.assertNotEqual(rows[far][3], "")


class TestPathEncoded(unittest.TestCase):
    """The extra field of a path that is not valid UTF-8."""

    def test_valid_names_do_not_have_it(self):
        """A name in UTF-8 has no extra field, whatever it holds."""
        for name in ("plain", "100%/\u00e9 \u65e5", "line\nbreak"):
            record = record_of(os.fsdecode(name.encode()))
            self.assertEqual(list(record), NAMES)
            self.assertEqual(record["path"], name)

    def test_every_byte_can_be_recovered(self):
        """Decoding the field gives the bytes of the whole path."""
        for name, expected in (
            (b"d %41/\xc3\xa9/bad-\xff\n", "d%20%2541/%C3%A9/bad-%FF%0A"),
            (b"\x80", "%80"),
        ):
            encoded = record_of(os.fsdecode(name))["path_encoded"]
            self.assertEqual(encoded, expected)
            self.assertEqual(urllib.parse.unquote_to_bytes(encoded), name)

    def test_locale_makes_no_difference(self):
        """A name reads the same where Python takes names to be ASCII."""
        script = (
            "import findbig, os\n"
            "names = [b'caf\\xc3\\xa9', b'bad-\\xff']\n"
            "findbig.write_json([(os.fsdecode(n), 1) for n in names])\n"
        )
        folder = os.path.dirname(os.path.abspath(findbig.__file__))
        result = subprocess.run(
            [sys.executable, "-c", script],
            stdout=subprocess.PIPE,
            env=dict(
                os.environ,
                PYTHONPATH=folder,
                LC_ALL="C",
                PYTHONUTF8="0",
                PYTHONCOERCECLOCALE="0",
            ),
            check=True,
        )
        valid, invalid = json.loads(result.stdout)
        self.assertEqual(valid["path"], "caf\u00e9")
        self.assertNotIn("path_encoded", valid)
        self.assertEqual(invalid["path_encoded"], "bad-%FF")

    def test_real_file_is_found_again(self):
        """The field of a real file names that file."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        name = os.path.join(os.fsencode(tmp), b"bad-\xff\xfe-name")
        try:
            with open(name, "wb"):
                pass
        except OSError:
            self.skipTest("the file system refuses a name that is not UTF-8")
        code, out, err = run_main(["--json", "--files", tmp])
        self.assertEqual((code, err), (0, ""))
        encoded = json.loads(out)[0]["path_encoded"]
        self.assertEqual(urllib.parse.unquote_to_bytes(encoded), name)


if __name__ == "__main__":
    unittest.main()
