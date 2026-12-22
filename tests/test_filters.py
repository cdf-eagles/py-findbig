"""Unit tests for findbig.py's options that limit what is listed."""

import argparse
import json
import os
import shutil
import tempfile
import unittest

import findbig
from tests.test_findbig import run_main, write_file


class TestFilters(unittest.TestCase):
    """The --files, --dirs, --min-size, and --exclude options."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sub = os.path.join(self.tmp, "sub")
        self.skip = os.path.join(self.tmp, "skip")
        os.makedirs(self.sub)
        os.makedirs(self.skip)
        write_file(os.path.join(self.sub, "big.bin"), 2048)
        write_file(os.path.join(self.skip, "huge.bin"), 8192)
        write_file(os.path.join(self.tmp, "small.txt"), 100)

    def records(self, *args):
        """Run main() with --json and args; return the records."""
        code, out, err = run_main(["--json", *args, self.tmp])
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)

    def names(self, *args):
        """Return the last component of each path records(args) lists."""
        return [os.path.basename(r["path"]) for r in self.records(*args)]

    def test_files_lists_no_directory(self):
        """With --files every row is a file, and the rows still fill."""
        self.assertEqual(
            self.names("--files"), ["huge.bin", "big.bin", "small.txt"]
        )
        self.assertEqual(
            self.names("--files", "-n", "2"), ["huge.bin", "big.bin"]
        )

    def test_dirs_lists_no_file(self):
        """With --dirs every row is a directory, and the rows still fill."""
        top = os.path.basename(self.tmp)
        self.assertEqual(self.names("--dirs"), [top, "skip", "sub"])
        self.assertEqual(self.names("--dirs", "-n", "2"), [top, "skip"])

    def test_link_to_a_directory_is_not_a_directory(self):
        """A symbolic link is listed with --files and not with --dirs."""
        os.symlink(self.sub, os.path.join(self.tmp, "link"))
        self.assertIn("link", self.names("--files"))
        self.assertNotIn("link", self.names("--dirs"))

    def test_files_and_dirs_cannot_be_combined(self):
        """Asking for both is a usage error."""
        code, _, err = run_main(["--files", "--dirs", self.tmp])
        self.assertEqual(code, 2)
        self.assertIn("not allowed with argument", err)

    def test_sizes_are_read_with_units(self):
        """A size is a whole number, alone or with a unit of 1024."""
        cases = [("10", 10), ("1K", 1024), ("2m", 2 * 1024**2), ("1T", 2**40)]
        for text, expected in cases:
            self.assertEqual(findbig.size_in_bytes(text), expected)
        for text in ("", "K", "1.5K", "-1", "5X", "1KK", "\u0661"):
            with self.assertRaises(argparse.ArgumentTypeError):
                findbig.size_in_bytes(text)

    def test_min_size_leaves_out_smaller_entries(self):
        """With --min-size no record is smaller than the size given."""
        sizes = [r["size_bytes"] for r in self.records("--min-size", "2K")]
        self.assertEqual(sorted(sizes), [2048, 2048, 8192, 8192, 10340])

    def test_exclude_is_neither_walked_nor_counted(self):
        """An excluded directory and its contents leave the totals."""
        names = self.names("--exclude", "skip")
        self.assertNotIn("skip", names)
        self.assertNotIn("huge.bin", names)
        records = self.records("--exclude", "skip")
        self.assertEqual(records[0]["size_bytes"], 2148)

    @unittest.skipIf(os.geteuid() == 0, "root reads every directory")
    def test_excluded_unreadable_directory_is_not_reported(self):
        """Excluding a directory that cannot be read makes the run succeed."""
        os.chmod(self.skip, 0)
        self.addCleanup(os.chmod, self.skip, 0o755)
        self.assertEqual(run_main([self.tmp])[0], 1)
        self.assertNotIn("skip", self.names("--exclude", "skip"))

    def test_exclude_may_be_repeated(self):
        """Each pattern is applied, to files and to directories."""
        records = self.records("--exclude", "skip", "--exclude", "*.bin")
        paths = sorted(record["path"] for record in records)
        expected = [self.tmp, os.path.join(self.tmp, "small.txt"), self.sub]
        self.assertEqual(paths, sorted(expected))

    def test_exclude_matches_the_whole_name_and_its_case(self):
        """Part of a name, or the other case, is no match."""
        for pattern in ("ski", "SKIP", ""):
            self.assertIn("skip", self.names("--exclude", pattern))

    def test_exclude_does_not_apply_to_the_search_path(self):
        """The search path is listed even when its own name matches."""
        records = self.records("--exclude", os.path.basename(self.tmp))
        self.assertEqual(records[0]["size_bytes"], 10340)

    def test_exclude_refuses_a_path(self):
        """No name holds a slash, so a pattern that does is an error."""
        for pattern in ("skip/", "sub/big.bin", "/proc"):
            code, _, err = run_main(["--exclude", pattern, self.tmp])
            self.assertEqual(code, 2)
            self.assertIn("matches one name, not a path", err)

    def test_nothing_listed_is_not_an_error(self):
        """When no entry is left the output is empty, in each format."""
        self.assertEqual(self.records("--min-size", "1T"), [])
        code, out, _ = run_main(["--min-size", "1T", self.tmp])
        self.assertEqual((code, len(out.splitlines())), (0, 2))
        code, out, _ = run_main(["--csv", "--min-size", "1T", self.tmp])
        self.assertEqual((code, len(out.splitlines())), (0, 1))


if __name__ == "__main__":
    unittest.main()
