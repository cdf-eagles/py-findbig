"""Unit tests for findbig.py's --disk-usage option."""

import contextlib
import json
import os
import shutil
import tempfile
import types
import unittest
from unittest import mock

import findbig
from tests.test_findbig import run_main

MEBIBYTE = 1024**2


def file_entry(is_symlink=False, **info):
    """Return a stand-in for a directory entry with the given stat fields."""
    entry = mock.Mock()
    entry.is_symlink.return_value = is_symlink
    entry.stat.return_value = types.SimpleNamespace(**info)
    return entry


class TestDiskUsage(unittest.TestCase):
    """Allocated sizes, and one entry for a hard-linked file."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sub = os.path.join(self.tmp, "sub")
        os.makedirs(self.sub)
        self.data = os.path.join(self.tmp, "data.bin")
        with open(self.data, "wb") as handle:
            handle.write(os.urandom(100001))

    def sizes(self, *args):
        """Run main() with --json and args; return the size of each path."""
        code, out, err = run_main(["--json", *args, self.tmp])
        self.assertEqual((code, err), (0, ""))
        return {r["path"]: r["size_bytes"] for r in json.loads(out)}

    def add_name(self):
        """Give the data file a second name in the subdirectory."""
        other = os.path.join(self.sub, "same.bin")
        os.link(self.data, other)
        return other

    def test_off_by_default(self):
        """Without the option sizes are the bytes under every name."""
        other = self.add_name()
        self.assertEqual(
            self.sizes(),
            {
                self.tmp: 200002,
                self.data: 100001,
                self.sub: 100001,
                other: 100001,
            },
        )

    def test_blocks_are_512_bytes(self):
        """The allocated size is the number of blocks times 512."""
        entry = file_entry(st_size=5000, st_blocks=3)
        self.assertEqual(findbig.entry_size(entry), 5000)
        self.assertEqual(findbig.entry_size(entry, disk_usage=True), 1536)

    def test_symbolic_link_counts_as_zero(self):
        """A link's own blocks are not counted."""
        entry = file_entry(is_symlink=True, st_size=200, st_blocks=8)
        self.assertEqual(findbig.entry_size(entry, disk_usage=True), 0)

    def test_sparse_file_shows_what_it_occupies(self):
        """A sparse file has its allocated size, and so has its directory."""
        sparse = os.path.join(self.sub, "sparse.img")
        with open(sparse, "wb") as handle:
            handle.truncate(64 * MEBIBYTE)
        self.assertEqual(self.sizes()[sparse], 64 * MEBIBYTE)
        sizes = self.sizes("--disk-usage")
        self.assertLess(sizes[sparse], MEBIBYTE)
        self.assertEqual(sizes[self.sub], sizes[sparse])
        self.assertGreater(sizes[self.data], 0)
        self.assertEqual(sizes[self.tmp], sizes[self.data] + sizes[sparse])
        self.assertNotIn(
            sparse, self.sizes("--disk-usage", "--min-size", "1M")
        )

    def test_hard_linked_file_is_listed_once(self):
        """Only the name nearest to the search path is counted and listed."""
        other = self.add_name()
        sizes = self.sizes("--disk-usage")
        self.assertNotIn(other, sizes)
        self.assertEqual(sizes[self.sub], 0)
        self.assertGreater(sizes[self.data], 0)
        self.assertEqual(sizes[self.tmp], sizes[self.data])

    def test_name_in_the_nearer_directory_is_kept(self):
        """The nearer name is kept over names met before and after it."""
        scandir = os.scandir

        @contextlib.contextmanager
        def by_name(path):
            with scandir(path) as entries:
                yield sorted(entries, key=lambda entry: entry.name)

        names = [
            os.path.join(self.tmp, *parts, "same.bin")
            for parts in (("a", "deep"), ("m",), ("z", "deep"))
        ]
        for name in names:
            os.makedirs(os.path.dirname(name))
            os.link(self.data, name)
        with mock.patch.object(os, "scandir", by_name):
            sizes = self.sizes("--disk-usage", "--exclude", "data.bin")
        self.assertEqual(
            [name in sizes for name in names], [False, True, False]
        )

    def test_files_are_told_apart(self):
        """Only a file with several names is one by device and inode."""
        cases = [
            ("same file", 2, (1, 7), False),
            ("other inode", 2, (1, 8), True),
            ("other device", 2, (2, 7), True),
            ("one name", 1, (1, 7), True),
        ]
        for label, names, (device, inode), kept in cases:
            with self.subTest(label):
                seen = set()
                first = file_entry(st_nlink=names, st_dev=1, st_ino=7)
                self.assertTrue(findbig.first_name(first, seen))
                second = file_entry(
                    st_nlink=names, st_dev=device, st_ino=inode
                )
                self.assertEqual(findbig.first_name(second, seen), kept)

    def test_excluded_name_does_not_hide_the_other(self):
        """A file excluded under one name is counted under the other."""
        other = self.add_name()
        sizes = self.sizes("--disk-usage", "--exclude", "data.bin")
        self.assertGreater(sizes[other], 0)
        self.assertEqual(sizes[self.tmp], sizes[other])

    def test_entry_that_cannot_be_read_is_kept(self):
        """An entry that cannot be read is kept and has no size."""
        entry = file_entry()
        entry.stat.side_effect = OSError
        self.assertTrue(findbig.first_name(entry, set()))
        self.assertIsNone(findbig.entry_size(entry, disk_usage=True))


if __name__ == "__main__":
    unittest.main()
