"""Unit tests for what findbig.py must not leave out or misplace."""

import csv
import io
import json
import os
import re
import shlex
import shutil
import tempfile
import tracemalloc
import unittest
from unittest import mock

import findbig
from tests.test_findbig import line_for, run_main, table_paths, write_file

DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")


class TreeTest(unittest.TestCase):
    """A test with an empty directory to fill."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def add_files(self, count, size=1, folder="."):
        """Create count files of size bytes in folder; return their paths."""
        parent = os.path.normpath(os.path.join(self.tmp, folder))
        os.makedirs(parent, exist_ok=True)
        paths = [os.path.join(parent, f"f{n:04d}") for n in range(count)]
        for path in paths:
            write_file(path, size)
        return paths


class TestEveryRow(TreeTest):
    """Listings of every entry."""

    def test_zero_lists_every_entry_in_the_table(self):
        """-n 0 lists more than the default number of lines."""
        paths = {self.tmp, *self.add_files(50)}
        _, out, _ = run_main([self.tmp])
        self.assertEqual(len(table_paths(out)), 19)
        code, out, _ = run_main(["-n", "0", self.tmp])
        self.assertEqual((code, set(table_paths(out))), (0, paths))

    def test_csv_and_json_list_every_entry_by_default(self):
        """Without -n, as with -n 0, neither stops at the table's lines."""
        paths = {self.tmp, *self.add_files(50)}
        for args in ([], ["-n", "0"]):
            with self.subTest(args=args):
                _, out, _ = run_main([*args, "--json", self.tmp])
                self.assertEqual({r["path"] for r in json.loads(out)}, paths)
                _, out, _ = run_main([*args, "--csv", self.tmp])
                rows = list(csv.reader(io.StringIO(out)))[1:]
                self.assertEqual({row[0] for row in rows}, paths)

    def test_documented_jq_examples_list_every_entry(self):
        """The options both documents pipe to jq leave no entry out."""
        self.add_files(50)
        for name in ("usage.md", "findbig.1"):
            with self.subTest(name=name):
                path = os.path.join(DOCS, name)
                with open(path, encoding="utf-8") as stream:
                    found = re.findall(r"findbig (.*?) \| jq", stream.read())
                self.assertEqual(len(found), 1)
                _, out, _ = run_main([*shlex.split(found[0]), self.tmp])
                self.assertEqual(len(json.loads(out)), 51)


class TestUnreadable(TreeTest):
    """Files and directories that cannot be read."""

    def test_only_a_vanished_file_counts_as_read(self):
        """A file that is gone has 0 bytes; one that is refused has none."""
        entry = mock.Mock()
        entry.is_symlink.return_value = False
        entry.stat.side_effect = FileNotFoundError
        self.assertEqual(findbig.entry_size(entry), 0)
        entry.stat.side_effect = PermissionError
        self.assertIsNone(findbig.entry_size(entry))

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_unreadable_file_is_named(self):
        """A file in a directory without search permission is reported."""
        (path,) = self.add_files(1, 5000, "locked")
        (other,) = self.add_files(1, 100)
        locked = os.path.dirname(path)
        os.chmod(locked, 0o600)
        self.addCleanup(os.chmod, locked, 0o755)
        code, out, err = run_main([self.tmp])
        self.assertEqual(code, 1)
        self.assertTrue(line_for(out, path).endswith("0B"))
        self.assertTrue(line_for(out, other).endswith("100B"))
        self.assertEqual(len(err.splitlines()), 2)
        self.assertIn(f": cannot read {path}\n", err)
        self.assertIn(": the totals are incomplete\n", err)

    def test_unlisted_unreadable_file_is_reported(self):
        """The options that limit the rows do not hide the warning."""
        (path,) = self.add_files(1)
        for args in (["--dirs"], ["--min-size", "1K"], ["-n", "1"]):
            with self.subTest(args=args), mock.patch.object(
                findbig, "entry_size", return_value=None
            ):
                code, _, err = run_main([*args, self.tmp])
            self.assertEqual(code, 1)
            self.assertIn(f"cannot read {path}\n", err)

    def test_first_ten_are_named_and_the_rest_counted(self):
        """Up to ten paths are named; the others are a number."""
        for count, more in (
            (10, []),
            (11, ["cannot read 1 more path"]),
            (25, ["cannot read 15 more paths"]),
        ):
            with self.subTest(count=count):
                unreadable = findbig.Unreadable()
                for number in range(count):
                    unreadable.add(f"p{number}")
                expected = [f"cannot read p{n}" for n in range(10)] + more
                self.assertEqual(
                    unreadable.report(),
                    [*expected, "the totals are incomplete"],
                )
                self.assertEqual(len(unreadable.paths), 10)

    def test_names_are_escaped(self):
        """A name cannot add a line or an escape sequence to the report."""
        unreadable = findbig.Unreadable()
        unreadable.add("a\n\x1b[31m\udcff")
        self.assertEqual(
            unreadable.report()[0], "cannot read a\\n\\x1b[31m\\xff"
        )


class TestDisplayWidth(TreeTest):
    """Names whose characters do not each take one column."""

    WIDE = "\u65e5\u672c\u8a9e"
    ACCENTED = "e\u0301a\u0300"
    KOREAN = "\u1112\u1161\u11ab"

    def test_columns_are_counted(self):
        """Wide characters take two columns and combining ones none."""
        for text, width in (
            ("plain", 5),
            ("na\u00efve", 5),
            (self.WIDE, 6),
            (self.ACCENTED, 2),
            (self.KOREAN, 2),
            ("\uff21", 2),
            ("\U0001f600", 2),
        ):
            with self.subTest(text=text):
                self.assertEqual(findbig.text_width(text), width)

    def test_table_lines_up(self):
        """Every row's first separator is in the same column."""
        for name in (self.WIDE * 9, self.ACCENTED * 9, self.KOREAN * 9):
            write_file(os.path.join(self.tmp, name), 1)
        _, out, _ = run_main([self.tmp])
        rule, *rows = out.splitlines()[1:]
        self.assertEqual(len(rows), 4)
        for row in rows:
            name = row.split(" | ")[0]
            self.assertEqual(findbig.text_width(name), rule.index("-|-"))

    def test_cut_name_fits_its_column(self):
        """A cut by columns keeps the last component, or its end."""
        last = "/" + self.WIDE
        cut = findbig.fit("/" + self.WIDE * 9 + last, 20)
        self.assertEqual(cut, "/" + self.WIDE + self.WIDE[0] + "..." + last)
        cut = findbig.fit("/" + self.WIDE * 9, 16)
        self.assertEqual(cut, "..." + self.WIDE * 2)
        for name in (cut, "short"):
            self.assertEqual(findbig.text_width(findbig.pad(name, 16)), 16)

    def test_cut_does_not_leave_a_mark_behind(self):
        """No accent is kept without the letter it belongs to."""
        self.assertEqual(findbig.end_of("xe\u0301yz", 2), "yz")
        self.assertEqual(findbig.end_of("xe\u0301yz", 3), "e\u0301yz")
        self.assertEqual(findbig.start_of("e\u0301yz", 1), "e\u0301")


class TestBoundedWalk(TreeTest):
    """A walk keeps only what it lists."""

    def test_first_rows_are_those_of_a_full_walk(self):
        """Whatever the count, the rows are the start of the full list."""
        for number, folder in enumerate(("a", "a/b", "c", "a/b/d")):
            self.add_files(5, 100 * (number % 3), folder)
        for options in (
            findbig.Options(),
            findbig.Options(files_only=True),
            findbig.Options(dirs_only=True),
            findbig.Options(min_size=100),
        ):
            rows = findbig.walk(self.tmp, options).rows
            for count in range(1, len(rows) + 2):
                with self.subTest(options=options, count=count):
                    limited = findbig.walk(self.tmp, options, count).rows
                    self.assertEqual(limited, rows[:count])

    def test_memory_does_not_grow_with_the_files(self):
        """Listing five of 3000 files does not keep the other paths."""
        self.add_files(3000)
        findbig.walk(self.tmp, count=5)
        peaks = []
        for count in (5, 0):
            tracemalloc.start()
            findbig.walk(self.tmp, count=count)
            peaks.append(tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
        self.assertLess(peaks[0] * 5, peaks[1])


if __name__ == "__main__":
    unittest.main()
