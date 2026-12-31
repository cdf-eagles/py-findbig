"""Unit tests for findbig.py, run with python3 -m unittest."""

import argparse
import contextlib
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from unittest import mock

import findbig

WIDE_TERMINAL = os.terminal_size((300, 24))


def run_findbig(path, rows=10):
    """Run findbig() on path and return what it printed."""
    out = io.StringIO()
    with mock.patch.object(
        shutil, "get_terminal_size", return_value=WIDE_TERMINAL
    ), contextlib.redirect_stdout(out):
        findbig.findbig(path, rows)
    return out.getvalue()


def run_main(argv):
    """Run main() with argv; return its exit code, stdout, and stderr."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with mock.patch.object(
        shutil, "get_terminal_size", return_value=WIDE_TERMINAL
    ), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            findbig.main(argv)
        except SystemExit as raised:
            code = raised.code
    return code, out.getvalue(), err.getvalue()


def line_for(output, path):
    """Return the table line that starts with path."""
    for line in output.splitlines():
        if line.startswith(path + " "):
            return line
    raise AssertionError(f"no line for {path} in:\n{output}")


def table_paths(output):
    """Return the paths of a table's rows, in order."""
    return [line.split(" | ")[0].rstrip() for line in output.splitlines()[2:]]


def write_file(path, size):
    """Create a file of size bytes."""
    with open(path, "wb") as handle:
        handle.write(b"\0" * size)


class TestFormatting(unittest.TestCase):
    """Size and age formatting."""

    def test_human_readable_units(self):
        """Sizes use bytes, then the largest unit up to terabytes."""
        cases = [
            (0, "0B"),
            (512, "512B"),
            (1023, "1023B"),
            (1536, "1.5K"),
            (3 * 1024**2, "3.0M"),
            (1024**2 - 1, "1.0M"),
            (5 * 1024**3, "5.0G"),
            (7 * 1024**4, "7.0T"),
            (2048 * 1024**4, "2048.0T"),
        ]
        for size, expected in cases:
            self.assertEqual(findbig.human_size(size), expected)

    def test_age_buckets(self):
        """Ages use seconds, minutes, hours, days, and years."""
        cases = [
            (30, "30.00 (sec)"),
            (60, "60.00 (sec)"),
            (120, "2.00 (min)"),
            (7200, "2.00 (hr)"),
            (2 * 86400, "2.00 (d)"),
            (730 * 86400, "2.00 (yr)"),
        ]
        for seconds, expected in cases:
            self.assertEqual(findbig.format_age(seconds), expected)

    def test_future_times(self):
        """A time ahead shows as future; one within a second as no age."""
        self.assertEqual(findbig.format_age(-5), "future")
        self.assertEqual(findbig.format_age(-0.5), "0.00 (sec)")


class TestArguments(unittest.TestCase):
    """The command line arguments."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_directory_is_accepted(self):
        """An existing directory is returned unchanged."""
        self.assertEqual(findbig.existing_directory(self.tmp), self.tmp)

    def test_missing_path_is_refused(self):
        """A path that does not exist is refused."""
        with self.assertRaises(argparse.ArgumentTypeError):
            findbig.existing_directory(os.path.join(self.tmp, "missing"))

    def test_file_is_refused(self):
        """A path that names a file is refused."""
        path = os.path.join(self.tmp, "file")
        write_file(path, 1)
        with self.assertRaises(argparse.ArgumentTypeError):
            findbig.existing_directory(path)

    def test_main_exits_2_on_a_missing_path(self):
        """main() prints the usage error and exits with status 2."""
        code, _, err = run_main([os.path.join(self.tmp, "missing")])
        self.assertEqual(code, 2)
        self.assertIn("is not a directory", err)

    def test_whole_counts_are_accepted(self):
        """A whole number, 0 included, is returned as an integer."""
        self.assertEqual(findbig.row_count("3"), 3)
        self.assertEqual(findbig.row_count("0"), 0)

    def test_other_counts_are_refused(self):
        """Negative and non-integer counts are refused."""
        for text in ("-2", "ten", "1.5", ""):
            with self.assertRaises(argparse.ArgumentTypeError):
                findbig.row_count(text)

    def test_main_exits_2_on_negative_lines(self):
        """-n -1 is a usage error with status 2, not a traceback."""
        code, out, err = run_main(["-n", "-1", self.tmp])
        self.assertEqual(code, 2)
        self.assertIn("0 or more", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(out, "")

    def test_lines_limit_the_rows(self):
        """-n limits the table to that many rows."""
        for name in ("a", "b", "c"):
            write_file(os.path.join(self.tmp, name), 10)
        code, out, _ = run_main(["-n", "2", self.tmp])
        self.assertEqual(code, 0)
        self.assertEqual(len(table_paths(out)), 2)

    def test_default_lines_follow_the_terminal(self):
        """A table defaults to the height less 5, and at least 1 line."""
        for lines, expected in ((24, 19), (3, 1)):
            size = os.terminal_size((80, lines))
            with mock.patch.object(
                shutil, "get_terminal_size", return_value=size
            ):
                args = findbig.parse_args([self.tmp])
            self.assertEqual(args.lines_to_print, expected)


class TestCreationColumn(unittest.TestCase):
    """The creation column's label and source."""

    def test_birth_time_where_recorded(self):
        """A stat result with a birth time gives a Created column."""
        with_birth = types.SimpleNamespace(st_birthtime=None)
        self.assertEqual(
            findbig.creation_column(with_birth), ("Created", "st_birthtime")
        )

    def test_change_time_otherwise(self):
        """A stat result without a birth time gives a Changed column."""
        self.assertEqual(
            findbig.creation_column(types.SimpleNamespace()),
            ("Changed", "st_ctime"),
        )

    def test_unrecorded_birth_time_shows_a_dash(self):
        """A birth time of 0 or less shows as -."""
        now = time.time()
        info = types.SimpleNamespace(st_birthtime=-1, st_mtime=now - 120)
        with mock.patch.object(findbig.os, "lstat", return_value=info):
            self.assertEqual(
                findbig.ages("x", "st_birthtime", now), ("-", "2.00 (min)")
            )

    def test_header_names_the_column(self):
        """The table header uses this system's creation column label."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        header = run_findbig(tmp).splitlines()[0]
        self.assertIn(f" {findbig.creation_column()[0]} ", header)


class TestWalk(unittest.TestCase):
    """Walking a tree and printing the largest entries."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.top = os.path.join(self.tmp, "top")
        self.sub = os.path.join(self.top, "sub")
        os.makedirs(self.sub)
        self.big = os.path.join(self.sub, "big.bin")
        write_file(self.big, 2048)

    def test_file_size_is_listed(self):
        """A file is listed with its size."""
        output = run_findbig(self.top)
        self.assertTrue(line_for(output, self.big).endswith("2.0K"))

    def test_directory_size_is_the_total_of_its_files(self):
        """A directory's own size is not added to its total."""
        write_file(os.path.join(self.top, "small.bin"), 100)
        empty = os.path.join(self.top, "empty")
        os.makedirs(empty)
        sizes = findbig.walk_sizes(self.top)
        self.assertEqual(sizes[self.top], 2148)
        self.assertEqual(sizes[self.sub], 2048)
        self.assertEqual(sizes[empty], 0)

    def test_largest_first_and_directory_before_a_tie(self):
        """Rows run largest first; a directory precedes an equal entry."""
        small = os.path.join(self.top, "small.bin")
        write_file(small, 100)
        empty = os.path.join(self.top, "empty")
        os.makedirs(empty)
        self.assertEqual(
            table_paths(run_findbig(self.top)),
            [self.top, self.sub, self.big, small, empty],
        )

    def test_no_line_ends_in_a_space(self):
        """Every table line, the header included, ends without a space."""
        for line in run_findbig(self.top).splitlines():
            self.assertEqual(line, line.rstrip())

    def test_symbolic_link_counts_as_zero(self):
        """A link to a file counts as 0 bytes and is not followed."""
        link = os.path.join(self.top, "link.bin")
        os.symlink(self.big, link)
        sizes = findbig.walk_sizes(self.top)
        self.assertEqual(sizes[link], 0)
        self.assertEqual(sizes[self.top], 2048)

    def test_link_to_a_directory_is_not_followed(self):
        """A link to a directory counts as 0 bytes and is not walked."""
        link = os.path.join(self.top, "loop")
        os.symlink(self.top, link)
        sizes = findbig.walk_sizes(self.top)
        self.assertEqual(sizes[link], 0)
        self.assertNotIn(os.path.join(link, "sub"), sizes)

    @unittest.skipIf(os.geteuid() == 0, "root can read every directory")
    def test_unreadable_directory_is_skipped(self):
        """A subdirectory that cannot be read does not stop the walk."""
        locked = os.path.join(self.top, "locked")
        os.makedirs(os.path.join(locked, "inner"))
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o755)
        output = run_findbig(self.top)
        self.assertTrue(line_for(output, self.big).endswith("2.0K"))
        self.assertTrue(line_for(output, locked).endswith("0B"))

    @unittest.skipIf(os.geteuid() == 0, "root reads every directory")
    def test_unreadable_directories_are_reported(self):
        """Each one is named on standard error and the status is 1."""
        named = set()
        for name in ("locked-1", "locked-2"):
            locked = os.path.join(self.top, name)
            os.makedirs(locked)
            os.chmod(locked, 0)
            self.addCleanup(os.chmod, locked, 0o755)
            named.add(f"cannot read {locked}")
            code, out, err = run_main([self.top])
            self.assertEqual(code, 1)
            self.assertTrue(line_for(out, self.big).endswith("2.0K"))
            lines = [line.split(": ", 1)[1] for line in err.splitlines()]
            self.assertEqual(set(lines[:-1]), named)
            self.assertEqual(lines[-1], "the totals are incomplete")

    def test_readable_tree_reports_nothing(self):
        """A tree read in full exits 0 with nothing on standard error."""
        code, _, err = run_main([self.top])
        self.assertEqual((code, err), (0, ""))

    def test_future_time_fits_its_column(self):
        """An entry dated ahead shows future and keeps the table aligned."""
        ahead = time.time() + 86400
        os.utime(self.big, (ahead, ahead))
        output = run_findbig(self.top)
        row = line_for(output, self.big)
        self.assertIn(f"| {'future':<{findbig.AGE_WIDTH}} |", row)
        self.assertEqual(len(row), len(output.splitlines()[1]))

    def test_symbolic_link_search_path(self):
        """A search path that is a link to a directory of files is walked."""
        link = os.path.join(self.tmp, "link")
        os.symlink(self.sub, link)
        output = run_findbig(link)
        big = os.path.join(link, "big.bin")
        self.assertTrue(line_for(output, big).endswith("2.0K"))

    def test_broken_symbolic_link_is_listed(self):
        """A link whose target is gone is listed with its own age."""
        link = os.path.join(self.top, "dangling.sh")
        os.symlink(os.path.join(self.tmp, "missing-target"), link)
        output = run_findbig(self.top)
        line = line_for(output, link)
        self.assertTrue(line.endswith("0B"))
        self.assertNotIn(" - ", line)

    def test_entries_that_vanish_during_the_walk(self):
        """Both count as 0 bytes, and neither is reported."""
        gone_dir = os.path.join(self.top, "gone-dir")
        gone_file = os.path.join(self.top, "gone-file")
        os.makedirs(gone_dir)
        write_file(gone_file, 4096)
        real_scandir = os.scandir

        def remove_gone(entries):
            for entry in entries:
                if entry.path == gone_file:
                    os.remove(gone_file)
                elif entry.path == gone_dir:
                    os.rmdir(gone_dir)
                yield entry

        @contextlib.contextmanager
        def scandir(path):
            with real_scandir(path) as entries:
                yield remove_gone(entries)

        with mock.patch.object(findbig.os, "scandir", scandir):
            code, output, err = run_main([self.top])
        self.assertEqual((code, err), (0, ""))
        gone = line_for(output, gone_file)
        self.assertTrue(gone.endswith("0B"))
        self.assertIn(" - ", gone)
        self.assertTrue(line_for(output, gone_dir).endswith("0B"))
        self.assertTrue(line_for(output, self.top).endswith("2.0K"))

    def test_vanished_directory_is_not_unreadable(self):
        """A directory removed before it is read is not reported."""
        gone = os.path.join(self.top, "gone")
        real_scandir = os.scandir

        def scandir(path):
            if path == gone:
                raise FileNotFoundError(path)
            return real_scandir(path)

        os.makedirs(gone)
        with mock.patch.object(findbig.os, "scandir", scandir):
            rows, unreadable = findbig.walk(self.top)
        self.assertEqual((dict(rows)[gone], unreadable.count), (0, 0))


class TestFileNames(unittest.TestCase):
    """Names holding characters that cannot be printed."""

    def test_printable_names_are_unchanged(self):
        """Printable characters, ASCII or not, are shown as they are."""
        self.assertEqual(
            findbig.visible("na\u00efve \u65e5\u672c"),
            "na\u00efve \u65e5\u672c",
        )

    def test_escapes_are_unambiguous(self):
        """A backslash is doubled, so an escape cannot be forged."""
        self.assertEqual(findbig.visible("a\\x1bb"), "a\\\\x1bb")
        self.assertEqual(findbig.visible("a\x1bb"), "a\\x1bb")

    def test_table_shows_control_characters_as_escapes(self):
        """An escape character or a line break never reaches the table."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        write_file(os.path.join(tmp, "esc\x1b[31m\nname"), 4096)
        output = run_findbig(tmp)
        self.assertNotIn("\x1b", output)
        self.assertEqual(len(output.splitlines()), 4)
        self.assertIn(
            findbig.visible(tmp) + os.sep + "esc\\x1b[31m\\nname ", output
        )

    def test_table_lists_a_name_that_is_not_utf_8(self):
        """Such a name is shown with its bytes escaped, on a strict stream."""
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="utf-8", errors="strict")
        with mock.patch.object(
            shutil, "get_terminal_size", return_value=WIDE_TERMINAL
        ), contextlib.redirect_stdout(out):
            findbig.print_table([("bad-\udcff\udcfe-name", 1)])
        out.flush()
        self.assertIn(b"bad-\\xff\\xfe-name ", raw.getvalue())

    def test_csv_writes_a_name_that_is_not_utf_8_as_its_bytes(self):
        """Such a name is written with the bytes it has on disk."""
        raw = io.BytesIO()
        out = io.TextIOWrapper(
            raw, encoding="utf-8", errors="strict", newline=""
        )
        with mock.patch.object(
            findbig,
            "walk",
            return_value=findbig.Walk(
                [("bad-\udcff\udcfe-name", 1)], findbig.Unreadable()
            ),
        ), contextlib.redirect_stdout(out):
            findbig.findbig("top", 5, csv_output=True)
        out.flush()
        self.assertIn(b"\nbad-\xff\xfe-name,1,", raw.getvalue())


class TestOneFileSystem(unittest.TestCase):
    """The -x option."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.other = os.path.join(self.tmp, "other")
        os.makedirs(self.other)
        write_file(os.path.join(self.other, "far.bin"), 4096)
        write_file(os.path.join(self.tmp, "near.bin"), 1024)

    def test_off_by_default(self):
        """Without -x every directory is walked."""
        self.assertFalse(findbig.parse_args([self.tmp]).one_file_system)
        for flag in ("-x", "--one-file-system"):
            self.assertTrue(
                findbig.parse_args([flag, self.tmp]).one_file_system
            )
        self.assertEqual(findbig.walk_sizes(self.tmp)[self.tmp], 5120)

    def test_device_is_compared(self):
        """An entry is on the device when its device number matches."""
        entry = mock.Mock()
        entry.stat.return_value = types.SimpleNamespace(st_dev=7)
        self.assertTrue(findbig.on_device(entry, None))
        self.assertTrue(findbig.on_device(entry, 7))
        self.assertFalse(findbig.on_device(entry, 8))
        entry.stat.side_effect = OSError
        self.assertTrue(findbig.on_device(entry, 8))

    def test_other_file_system_is_left_out(self):
        """A directory on another device is not walked, counted or listed."""

        def on_device(entry, device):
            return device is None or entry.path != self.other

        with mock.patch.object(findbig, "on_device", on_device):
            code, out, err = run_main(["-x", self.tmp])
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("other", out)
        self.assertTrue(line_for(out, self.tmp).endswith("1.0K"))

    def test_file_mounted_from_another_file_system_is_left_out(self):
        """A single file on another device is not counted or listed."""
        mounted = os.path.join(self.tmp, "near.bin")

        def on_device(entry, device):
            return device is None or entry.path != mounted

        with mock.patch.object(findbig, "on_device", on_device):
            code, out, err = run_main(["-x", self.tmp])
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("near.bin", out)
        self.assertTrue(line_for(out, self.tmp).endswith("4.0K"))

    def test_search_path_that_vanished_counts_as_0_bytes(self):
        """A search path gone before the walk is no error with -x either."""
        gone = os.path.join(self.tmp, "gone")
        options = findbig.Options(one_file_system=True)
        rows, unreadable = findbig.walk(gone, options)
        self.assertEqual((rows, unreadable.count), ([(gone, 0)], 0))

    def test_same_file_system_is_walked(self):
        """With -x a directory on the search path's device is walked."""
        options = findbig.Options(one_file_system=True)
        sizes = findbig.walk_sizes(self.tmp, options)
        self.assertEqual(sizes[self.other], 4096)


class TestTwoPathsToOneDirectory(unittest.TestCase):
    """A directory that more than one path leads to."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def add_file(self, *parts):
        """Create a 1024-byte file under the tree; return its directory."""
        path = os.path.join(self.tmp, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_file(path, 1024)
        return os.path.dirname(path)

    def sizes_with_same_directory(self, first, second, options=None):
        """Walk the tree as if first and second were one directory."""
        real = findbig.identity
        known = real(os.stat(first))
        twin = real(os.stat(second))

        def identity(info):
            found = real(info)
            return known if found == twin else found

        with mock.patch.object(findbig, "identity", identity):
            return findbig.walk_sizes(self.tmp, options)

    def test_counted_once_at_the_nearest_path(self):
        """The nearest path is kept whichever name the walk meets first."""
        near = self.add_file("m", "file")
        for name in ("a", "z"):
            with self.subTest(name=name):
                far = self.add_file(name, "data", "m", "file")
                sizes = self.sizes_with_same_directory(near, far)
                self.assertEqual(sizes[self.tmp], 1024)
                self.assertEqual(sizes[near], 1024)
                self.assertEqual(sizes[os.path.dirname(far)], 0)
                self.assertNotIn(far, sizes)
                self.assertNotIn(os.path.join(far, "file"), sizes)
                shutil.rmtree(os.path.join(self.tmp, name))

    def test_excluded_path_does_not_hide_the_other(self):
        """A directory excluded at one path is counted at the other."""
        near = self.add_file("near", "file")
        far = self.add_file("deep", "far", "file")
        for kept, name in ((far, "near"), (near, "far")):
            with self.subTest(name=name):
                sizes = self.sizes_with_same_directory(
                    near, far, findbig.Options(exclude=(name,))
                )
                self.assertEqual(sizes[kept], 1024)
                self.assertEqual(sizes[self.tmp], 1024)

    def test_search_path_inside_itself_is_left_out(self):
        """The search path is not walked again at a path below it."""
        inner = self.add_file("inner", "file")
        sizes = self.sizes_with_same_directory(self.tmp, inner)
        self.assertEqual(sizes, {self.tmp: 0})

    def test_different_directories_are_kept_apart(self):
        """Two directories are one only when all three numbers match."""
        fields = {"st_dev": 1, "st_ino": 2, "st_ctime_ns": 3}
        same = findbig.identity(types.SimpleNamespace(**fields))
        for field in fields:
            other = types.SimpleNamespace(**{**fields, field: 9})
            self.assertNotEqual(findbig.identity(other), same)

    def test_entry_that_cannot_be_read_is_kept(self):
        """An entry without a readable identity is never left out."""
        entry = mock.Mock()
        entry.stat.side_effect = OSError
        self.assertTrue(findbig.first_sight(entry, set()))
        self.assertTrue(findbig.first_sight(entry, set()))


class TestEarlyEnd(unittest.TestCase):
    """A reader that closes early, and an interrupt."""

    def test_closed_pipe_exits_quietly(self):
        """A broken pipe ends the run with status 1 and no message."""
        with mock.patch.object(
            findbig, "findbig", side_effect=BrokenPipeError
        ), mock.patch.object(findbig, "discard_output") as discard:
            code, out, err = run_main(["."])
        self.assertEqual((code, out, err), (1, "", ""))
        discard.assert_called_once_with()

    def test_interrupt_exits_130(self):
        """An interrupt ends the run with status 130 and no message."""
        with mock.patch.object(
            findbig, "findbig", side_effect=KeyboardInterrupt
        ), mock.patch.object(findbig, "discard_output") as discard:
            code, out, err = run_main(["."])
        self.assertEqual((code, out, err), (130, "", ""))
        discard.assert_called_once_with()

    def test_interrupt_after_the_reader_closed_exits_130(self):
        """Rows still buffered at an interrupt cause no message at exit."""
        script = (
            "import findbig\n"
            "def stop(*_args):\n"
            "    print('row')\n"
            "    raise KeyboardInterrupt\n"
            "findbig.findbig = stop\n"
            "findbig.main([])\n"
        )
        folder = os.path.dirname(os.path.abspath(findbig.__file__))
        reader, writer = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, writer)
        result = subprocess.run(
            [sys.executable, "-c", script],
            stdout=writer,
            stderr=subprocess.PIPE,
            env=dict(os.environ, PYTHONPATH=folder),
            check=False,
        )
        self.assertEqual((result.returncode, result.stderr), (130, b""))

    def test_reader_that_closes_early_sees_no_traceback(self):
        """The script itself, piped to a reader that reads one line."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        for number in range(3000):
            write_file(os.path.join(tmp, f"file-{number:04d}"), 0)
        command = [sys.executable, findbig.__file__, "-n", "100000", tmp]
        with subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as process:
            process.stdout.readline()
            process.stdout.close()
            errors = process.stderr.read()
            code = process.wait()
        self.assertEqual((code, errors), (1, b""))


class TestLongPaths(unittest.TestCase):
    """Paths wider than the table's name column."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.deep = os.path.join(self.tmp, "d" * 40, "e" * 40)
        os.makedirs(self.deep)
        self.name = os.path.join(self.deep, "wanted.bin")
        write_file(self.name, 4096)

    def table(self, terminal):
        """Return the table for a terminal 60 columns wide, or for a pipe."""
        out = io.StringIO()
        narrow = os.terminal_size((60, 24))
        with mock.patch.object(
            shutil, "get_terminal_size", return_value=narrow
        ), mock.patch.object(
            out, "isatty", return_value=terminal
        ), contextlib.redirect_stdout(
            out
        ):
            findbig.findbig(self.tmp, 10)
        return out.getvalue()

    def test_short_names_are_unchanged(self):
        """A name that fits is shown whole."""
        self.assertEqual(findbig.fit("/a/b", 16), "/a/b")

    def test_cut_keeps_the_last_component(self):
        """A longer name keeps its start and its last component."""
        cut = findbig.fit("/top/" + "d" * 30 + "/wanted.bin", 24)
        self.assertEqual(cut, "/top/ddddd.../wanted.bin")

    def test_cut_keeps_the_end_of_a_long_component(self):
        """A last component wider than the column keeps its end."""
        cut = findbig.fit("/top/" + "f" * 40 + ".bin", 16)
        self.assertEqual(cut, "..." + "f" * 9 + ".bin")

    def test_terminal_table_keeps_the_file_name(self):
        """On a terminal the cut row fits and still names the file."""
        lines = self.table(terminal=True).splitlines()
        row = [line for line in lines if "wanted.bin " in line]
        self.assertEqual(len(row), 1)
        self.assertIn("...", row[0])
        self.assertEqual(len(row[0]), len(lines[1]))
        self.assertLessEqual(len(lines[1]), 60)

    def test_piped_table_is_not_cut(self):
        """When standard output is not a terminal the path is whole."""
        output = self.table(terminal=False)
        self.assertIn(self.name + " ", output)
        self.assertNotIn("...", output)


class TestCsvOutput(unittest.TestCase):
    """The --csv option."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sub = os.path.join(self.tmp, "sub")
        os.makedirs(self.sub)
        self.big = os.path.join(self.sub, "big.bin")
        write_file(self.big, 2048)
        write_file(os.path.join(self.tmp, "small.bin"), 100)

    def csv_rows(self, *args):
        """Run main() with --csv and args; return the parsed rows."""
        code, out, err = run_main(["--csv", *args])
        self.assertEqual((code, err), (0, ""))
        return list(csv.reader(io.StringIO(out, newline="")))

    def test_off_by_default(self):
        """Without --csv the option is off and the table is printed."""
        self.assertFalse(findbig.parse_args([self.tmp]).csv_output)
        self.assertTrue(findbig.parse_args(["--csv", self.tmp]).csv_output)
        code, out, _ = run_main([self.tmp])
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[0].strip().startswith("Directory"))
        self.assertEqual(table_paths(out)[0], self.tmp)

    def test_header_names_the_columns(self):
        """The header names the same five columns on every system."""
        self.assertEqual(
            self.csv_rows(self.tmp)[0],
            ["path", "size_bytes", "created", "changed", "modified"],
        )

    def test_rows_read_back_to_the_walk(self):
        """Paths and whole-byte sizes match the walk, largest first."""
        expected = findbig.walk(self.tmp, count=10).rows
        rows = self.csv_rows("-n", "10", self.tmp)[1:]
        self.assertEqual([(row[0], int(row[1])) for row in rows], expected)

    def test_lines_limit_the_rows(self):
        """-n limits the rows after the header."""
        self.assertEqual(len(self.csv_rows("-n", "2", self.tmp)), 3)

    def test_awkward_paths_are_quoted(self):
        """A comma, a quote, or a line break in a path survives a read."""
        name = os.path.join(self.tmp, 'odd, "name"\nhere')
        write_file(name, 4096)
        paths = [row[0] for row in self.csv_rows(self.tmp)[1:]]
        self.assertIn(name, paths)

    def test_long_paths_are_not_cut(self):
        """A path wider than the terminal is written whole."""
        deep = os.path.join(self.tmp, "d" * 120, "e" * 120)
        os.makedirs(deep)
        write_file(os.path.join(deep, "f"), 8192)
        narrow = os.terminal_size((80, 24))
        out = io.StringIO()
        with mock.patch.object(
            shutil, "get_terminal_size", return_value=narrow
        ), contextlib.redirect_stdout(out):
            findbig.main(["--csv", self.tmp])
        paths = [row[0] for row in csv.reader(io.StringIO(out.getvalue()))]
        self.assertIn(os.path.join(deep, "f"), paths)

    def test_times_are_utc_timestamps(self):
        """The modified column is the file's mtime in UTC, to the second."""
        os.utime(self.big, (1_700_000_000.75, 1_700_000_000.75))
        row = next(
            row for row in self.csv_rows(self.tmp) if row[0] == self.big
        )
        modified = datetime.fromisoformat(row[4])
        self.assertEqual(modified.utcoffset().total_seconds(), 0)
        self.assertEqual(
            modified,
            datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc),
        )
        self.assertNotEqual(row[3], "")

    def test_unrecorded_or_unreadable_times_are_empty(self):
        """A birth time of 0 or an entry lstat cannot read gives empty."""
        day = "1970-01-02T00:00:00+00:00"
        info = types.SimpleNamespace(
            st_birthtime=0, st_ctime=86400, st_mtime=86400
        )
        with mock.patch.object(findbig.os, "lstat", return_value=info):
            self.assertEqual(findbig.times("x"), ("", day, day))
        with mock.patch.object(
            findbig.os, "lstat", side_effect=FileNotFoundError
        ):
            self.assertEqual(findbig.times("x"), ("", "", ""))

    def test_system_without_a_birth_time_has_an_empty_created(self):
        """Where lstat gives no birth time the created column is empty."""
        day = "1970-01-02T00:00:00+00:00"
        info = types.SimpleNamespace(st_ctime=86400, st_mtime=86400)
        with mock.patch.object(findbig.os, "lstat", return_value=info):
            self.assertEqual(findbig.times("x"), ("", day, day))


class TestJsonOutput(unittest.TestCase):
    """The --json option."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sub = os.path.join(self.tmp, "sub")
        os.makedirs(self.sub)
        self.big = os.path.join(self.sub, "big.bin")
        write_file(self.big, 2048)
        write_file(os.path.join(self.tmp, "small.bin"), 100)

    def json_records(self, *args):
        """Run main() with --json and args; return the parsed records."""
        code, out, err = run_main(["--json", *args])
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)

    def test_off_by_default(self):
        """Without --json the option is off and the table is printed."""
        self.assertFalse(findbig.parse_args([self.tmp]).json_output)
        self.assertTrue(findbig.parse_args(["--json", self.tmp]).json_output)
        code, out, _ = run_main([self.tmp])
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[0].strip().startswith("Directory"))

    def test_records_read_back_to_the_walk(self):
        """Paths and whole-byte sizes match the walk, largest first."""
        expected = findbig.walk(self.tmp, count=10).rows
        records = self.json_records("-n", "10", self.tmp)
        self.assertIsInstance(records, list)
        self.assertEqual(
            [(record["path"], record["size_bytes"]) for record in records],
            expected,
        )
        for record in records:
            self.assertIsInstance(record["size_bytes"], int)
            self.assertNotIsInstance(record["size_bytes"], bool)

    def test_fields_match_the_csv_header(self):
        """Each object has the CSV's fields, in the CSV's order."""
        for record in self.json_records(self.tmp):
            self.assertEqual(list(record), list(findbig.FIELDS))

    def test_lines_limit_the_records(self):
        """-n limits the number of objects."""
        self.assertEqual(len(self.json_records("-n", "2", self.tmp)), 2)

    def test_not_allowed_with_csv(self):
        """--json with --csv is a usage error."""
        code, out, err = run_main(["--json", "--csv", self.tmp])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not allowed with argument", err)

    def test_awkward_paths_survive_a_read(self):
        """A quote, a backslash, or a line break in a path reads back."""
        name = os.path.join(self.tmp, 'odd "name"\\\nhere')
        write_file(name, 4096)
        paths = [record["path"] for record in self.json_records(self.tmp)]
        self.assertIn(name, paths)

    def test_undecodable_names_read_back(self):
        """A name holding bytes that are not UTF-8 still writes and reads."""
        path = "bad-\udcff-name"
        out = io.StringIO()
        with mock.patch.object(
            findbig, "utc_times", return_value=(None, None, None)
        ):
            findbig.write_json([(path, 1)], out)
        record = json.loads(out.getvalue())[0]
        self.assertEqual(record["path"], path)
        self.assertEqual(record["path_encoded"], "bad-%FF-name")

    def test_times_are_utc_timestamps(self):
        """The modified field is the file's mtime in UTC, to the second."""
        os.utime(self.big, (1_700_000_000.75, 1_700_000_000.75))
        record = next(
            record
            for record in self.json_records(self.tmp)
            if record["path"] == self.big
        )
        modified = datetime.fromisoformat(record["modified"])
        self.assertEqual(modified.utcoffset().total_seconds(), 0)
        self.assertEqual(
            modified,
            datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(record["changed"])

    def test_unrecorded_or_unreadable_times_are_null(self):
        """A birth time of 0 or an entry lstat cannot read gives null."""
        day = "1970-01-02T00:00:00+00:00"
        info = types.SimpleNamespace(
            st_birthtime=0, st_ctime=86400, st_mtime=86400
        )
        with mock.patch.object(findbig.os, "lstat", return_value=info):
            self.assertEqual(findbig.utc_times("x"), (None, day, day))
        with mock.patch.object(
            findbig.os, "lstat", side_effect=FileNotFoundError
        ):
            out = io.StringIO()
            findbig.write_json([("x", 5)], out)
        record = json.loads(out.getvalue())[0]
        self.assertEqual(list(record.values())[2:], [None, None, None])


class TestUsageDocument(unittest.TestCase):
    """The help block in docs/usage.md."""

    @unittest.skipUnless(
        sys.version_info >= (3, 13),
        "argparse lays out options this way from Python 3.13",
    )
    def test_help_block_matches_help(self):
        """The findbig.py -h block is the 80x24 --help output."""
        docs = os.path.join(os.path.dirname(__file__), "..", "docs")
        with open(os.path.join(docs, "usage.md"), encoding="utf-8") as stream:
            text = stream.read()
        block = re.search(r"\$ findbig\.py -h\n(.*?)```", text, re.DOTALL)
        self.assertIsNotNone(block)
        out = io.StringIO()
        with mock.patch.object(
            shutil,
            "get_terminal_size",
            return_value=os.terminal_size((80, 24)),
        ), mock.patch.object(sys, "argv", ["findbig.py"]), mock.patch.dict(
            os.environ, {"COLUMNS": "80", "LINES": "24"}
        ), contextlib.redirect_stdout(
            out
        ):
            with self.assertRaises(SystemExit):
                findbig.parse_args(["-h"])
        self.assertEqual(block.group(1).strip(), out.getvalue().strip())


def parser_options():
    """Return the option strings --help lists, such as -n and --csv."""
    # From Python 3.14, help for a terminal has color codes in it
    with mock.patch.object(sys, "argv", ["findbig.py"]), mock.patch.dict(
        os.environ, {"PYTHON_COLORS": "0"}
    ):
        text = findbig.build_parser().format_help()
    return set(re.findall(r"(?<![\w-])(--?[A-Za-z][-A-Za-z]*)", text))


class TestManualPage(unittest.TestCase):
    """The manual page, docs/findbig.1."""

    def setUp(self):
        page = os.path.join(os.path.dirname(__file__), "..", "docs")
        with open(os.path.join(page, "findbig.1"), encoding="utf-8") as stream:
            self.page = stream.read()

    def test_every_option_is_documented(self):
        """Each option the parser takes has an .It entry in the page."""
        for option in parser_options():
            with self.subTest(option=option):
                self.assertRegex(
                    self.page,
                    rf"(?m)^\.It .*\bFl {re.escape(option[1:])}(?![-\w])",
                )

    def test_page_names_no_option_the_parser_lacks(self):
        """Every Fl entry in the page is an option the parser takes."""
        options = parser_options()
        for flag in re.findall(r"\bFl (-?-?[A-Za-z][-A-Za-z]*)", self.page):
            with self.subTest(flag=flag):
                self.assertIn("-" + flag, options)


class TestVersion(unittest.TestCase):
    """The release version in --version and --help."""

    def test_version_option_prints_the_release(self):
        """--version prints the release tag and exits with status 0."""
        code, out, _ = run_main(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(out.split()[-1], f"v{findbig.__version__}")

    def test_help_shows_the_release(self):
        """--help names the release version."""
        code, out, _ = run_main(["--help"])
        self.assertEqual(code, 0)
        self.assertIn(f"(v{findbig.__version__})", out)

    def test_version_is_a_release_number(self):
        """The version is three dot-separated numbers, as tags use."""
        self.assertRegex(findbig.__version__, r"^[0-9]+\.[0-9]+\.[0-9]+$")


if __name__ == "__main__":
    unittest.main()
