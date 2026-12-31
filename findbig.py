#!/usr/bin/env python3
#
# https://github.com/cdf-eagles/py-findbig
#
# A Python implementation of Jason Fesler's (https://github.com/jfesler) Perl
# "findbig" script.
#
"""
Find the largest files and directories in the current (or specified)
directory and list them largest to smallest, as a table, as
comma-separated values, or as JSON
"""

import argparse
import collections
import csv
import dataclasses
import fnmatch
import heapq
import itertools
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
from datetime import datetime, timezone

# The release this script belongs to, as tagged on GitHub without the "v"
__version__ = "0.10.0"
NAME_MIN_WIDTH = 16
# Marks the part cut out of a name wider than its column
CUT_MARK = "..."
AGE_WIDTH = 12
SIZE_WIDTH = 10
# Every column but the name, the three " | " separators, and one spare column
FIXED_WIDTH = 2 * AGE_WIDTH + SIZE_WIDTH + 3 * 3 + 1
SIZE_UNITS = ("K", "M", "G", "T")
# The comma-separated values columns and the JSON fields, in order
FIELDS = ("path", "size_bytes", "created", "changed", "modified")
MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
YEAR = 365 * DAY
# The unit of a stat result's st_blocks, in bytes
BLOCK = 512
# A time less than this many seconds ahead is shown as an age of 0
FUTURE_SLACK = 1
# The most unreadable paths that are named, rather than only counted
NAMED_UNREADABLE = 10

Walk = collections.namedtuple("Walk", "rows unreadable")


@dataclasses.dataclass(frozen=True)
class Options:
    """What a walk covers and which of its entries are listed."""

    one_file_system: bool = False
    exclude: tuple = ()
    min_size: int = 0
    files_only: bool = False
    dirs_only: bool = False
    disk_usage: bool = False


@dataclasses.dataclass
class Directory:
    """
    A directory a walk has found: its place among the entries met, and the
    total of the files counted in it so far.
    """

    path: str
    parent: "Directory" = None
    place: int = 0
    total: int = 0


class LargestRows:
    """
    The count largest of the entries added, or every one when count is 0,
    without those smaller than min_size bytes.
    """

    def __init__(self, count, min_size=0):
        self.count = count
        self.min_size = min_size
        # A heap: the first row is always the next one to give up
        self.heap = []

    def add(self, path, size, place):
        """
        Add an entry; of two the same size, the one with the lower place is
        the larger.
        """
        if size < self.min_size:
            return
        row = (size, -place, path)
        if self.count and len(self.heap) >= self.count:
            heapq.heappushpop(self.heap, row)
        else:
            heapq.heappush(self.heap, row)

    def in_order(self):
        """Return the (path, size) pairs kept, largest first."""
        rows = sorted(self.heap, reverse=True)
        return [(path, size) for size, _, path in rows]


class Unreadable:
    """
    The paths that could not be read: how many, and the first
    NAMED_UNREADABLE of them.
    """

    def __init__(self):
        self.count = 0
        self.paths = []

    def add(self, path):
        """Count path, and keep it if it is one of the first."""
        self.count += 1
        if self.count <= NAMED_UNREADABLE:
            self.paths.append(path)

    def report(self):
        """Return the lines that tell the user, or none if all was read."""
        if not self.count:
            return []
        lines = [f"cannot read {visible(path)}" for path in self.paths]
        more = self.count - len(self.paths)
        if more:
            noun = "path" if more == 1 else "paths"
            lines.append(f"cannot read {more} more {noun}")
        lines.append("the totals are incomplete")
        return lines


def human_size(size):
    """
    Return a size in bytes as text: bytes below 1024, otherwise the largest
    unit up to terabytes that keeps the value, rounded to two places, below
    1024.
    """
    if size < 1024:
        return f"{size}B"
    value = float(size)
    for unit in SIZE_UNITS:
        value /= 1024
        if round(value, 2) < 1024:
            return f"{round(value, 2)}{unit}"
    return f"{round(value, 2)}{SIZE_UNITS[-1]}"


def format_age(seconds):
    """
    Return an age in seconds in the largest unit up to years; "future" for
    a time more than FUTURE_SLACK seconds ahead.
    """
    if seconds < -FUTURE_SLACK:
        return "future"
    seconds = max(seconds, 0)
    if seconds <= MINUTE:
        return f"{seconds:.2f} (sec)"
    for limit, unit_seconds, unit in (
        (HOUR, MINUTE, "min"),
        (DAY, HOUR, "hr"),
        (YEAR, DAY, "d"),
    ):
        if seconds < limit:
            return f"{seconds / unit_seconds:.2f} ({unit})"
    return f"{seconds / YEAR:.2f} (yr)"


def visible(text):
    """
    Return text with a backslash, and every character that cannot be
    printed, written as a backslash escape; a byte that is not valid UTF-8
    is written as its own value.
    """
    parts = []
    for char in text:
        code = ord(char)
        if char == "\\":
            parts.append("\\\\")
        elif 0xDC80 <= code <= 0xDCFF:
            parts.append(f"\\x{code - 0xDC00:02x}")
        elif char.isprintable():
            parts.append(char)
        else:
            parts.append(char.encode("unicode_escape").decode("ascii"))
    return "".join(parts)


def char_width(char):
    """
    Return the number of terminal columns a printable character takes: 0
    when it is drawn over the one before it, 2 when it is wide.
    """
    # The vowels and final consonants of decomposed Korean syllables
    if "\u1160" <= char <= "\u11ff" or "\ud7b0" <= char <= "\ud7ff":
        return 0
    if unicodedata.category(char) in ("Mn", "Me"):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def text_width(text):
    """Return the number of terminal columns printable text takes."""
    if text.isascii():
        return len(text)
    return sum(map(char_width, text))


def start_of(text, width):
    """Return the longest start of text that takes at most width columns."""
    for index, char in enumerate(text):
        width -= char_width(char)
        if width < 0:
            return text[:index]
    return text


def end_of(text, width):
    """
    Return the longest end of text that takes at most width columns, without
    the marks of a character that did not fit.
    """
    start = len(text)
    for index in range(len(text) - 1, -1, -1):
        columns = char_width(text[index])
        width -= columns
        if width < 0:
            break
        if columns:
            start = index
    return text[start:]


def fit(name, width):
    """
    Return name in at most width columns: one that is wider keeps its start
    and its last path component around CUT_MARK, or only its end when that
    component alone does not fit.
    """
    if text_width(name) <= width:
        return name
    keep = width - len(CUT_MARK)
    index = name.rfind(os.sep, 0, len(name) - 1)
    last = name[index:] if index >= 0 else name
    room = keep - text_width(last)
    if room <= 0:
        return CUT_MARK + end_of(name, keep)
    return start_of(name, room) + CUT_MARK + last


def pad(name, width):
    """Return name followed by the spaces that make it width columns wide."""
    return name + " " * (width - text_width(name))


def name_width(names):
    """
    Return the width of the table's name column: the widest name, limited
    to the terminal's width only when standard output is a terminal.
    """
    widest = max([NAME_MIN_WIDTH] + [text_width(name) for name in names])
    if not sys.stdout.isatty():
        return widest
    columns = shutil.get_terminal_size().columns
    return max(NAME_MIN_WIDTH, min(widest, columns - FIXED_WIDTH))


def creation_column(stat_type=os.stat_result):
    """
    Return the creation column's label and the stat field it reads: the birth
    time where the operating system records one, otherwise the inode change
    time.
    """
    if hasattr(stat_type, "st_birthtime"):
        return "Created", "st_birthtime"
    return "Changed", "st_ctime"


def ages(path, field, now):
    """
    Return the ages of path from field and from its modification time, read
    from the entry itself with one lstat; "-" when it cannot be read or the
    time is not recorded.
    """
    try:
        info = os.lstat(path)
    except OSError:
        return "-", "-"
    created = getattr(info, field)
    created_age = format_age(now - created) if created > 0 else "-"
    return created_age, format_age(now - info.st_mtime)


def entry_size(entry, disk_usage=False):
    """
    Return a file entry's size in bytes, or with disk_usage the space
    allocated to it: 0 for a symbolic link or an entry that has vanished, and
    None for one that cannot be read.
    """
    try:
        if entry.is_symlink():
            return 0
        info = entry.stat(follow_symlinks=False)
        return info.st_blocks * BLOCK if disk_usage else info.st_size
    except FileNotFoundError:
        return 0
    except OSError:
        return None


def is_directory(entry):
    """Return True if entry is a directory and not a symbolic link."""
    try:
        return entry.is_dir(follow_symlinks=False)
    except OSError:
        return False


def excluded(name, patterns):
    """Return True if name matches one of the shell-style patterns."""
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


def device_of(path):
    """Return the device path is on; None when it cannot be read."""
    try:
        return os.stat(path).st_dev
    except OSError:
        return None


def on_device(entry, device):
    """
    Return True if entry is on device, if device is None, or if the entry
    cannot be read.
    """
    if device is None:
        return True
    try:
        return entry.stat(follow_symlinks=False).st_dev == device
    except OSError:
        return True


def identity(info):
    """
    Return what a directory's stat result shows alike at every path that
    leads to it. The change time tells apart two volumes' top directories
    that share a device and an inode number.
    """
    return info.st_dev, info.st_ino, info.st_ctime_ns


def identities(path):
    """Return a set of the path's identity; empty when it cannot be read."""
    try:
        return {identity(os.stat(path))}
    except OSError:
        return set()


def first_sight(entry, seen):
    """
    Return True unless the directory entry is one already in seen, and add
    it; also True if it cannot be read.
    """
    try:
        key = identity(entry.stat(follow_symlinks=False))
    except OSError:
        return True
    if key in seen:
        return False
    seen.add(key)
    return True


def first_name(entry, seen):
    """
    Return True unless the file entry is another name of a hard-linked file
    already in seen, and add it; also True if it cannot be read.
    """
    try:
        info = entry.stat(follow_symlinks=False)
    except OSError:
        return True
    if info.st_nlink < 2:
        return True
    key = info.st_dev, info.st_ino
    if key in seen:
        return False
    seen.add(key)
    return True


def covered(path, device, seen, options):
    """
    Yield each entry of the directory path that a walk covers, with whether
    it is a directory: every entry on device but a directory in seen, an
    entry whose name matches one of options.exclude, and with
    options.disk_usage a hard-linked file in seen.
    """
    with os.scandir(path) as entries:
        for entry in entries:
            if excluded(entry.name, options.exclude):
                continue
            if not on_device(entry, device):
                continue
            directory = is_directory(entry)
            if directory:
                kept = first_sight(entry, seen)
            else:
                kept = not options.disk_usage or first_name(entry, seen)
            if kept:
                yield entry, directory


def walk(top, options=None, count=0):
    """
    Return a Walk: the (path, size in bytes) rows of the count largest of top
    and every file and directory under it, or of all when count is 0, largest
    first, and the paths that could not be read. Only what is listed is kept,
    so the memory a walk takes depends on the number of directories and on
    count, not on the number of files.

    A directory's size is the total of the files below it, and it is listed
    before an entry of the same size in it. Symbolic links count as 0 bytes
    and are not followed, and an entry that vanishes or cannot be read counts
    as 0 bytes; one that vanishes is not one that could not be read. A
    directory that several paths lead to is walked, counted, and listed once,
    at the path nearest to top.

    With options.one_file_system, an entry on another file system than top's
    is neither walked, counted, nor listed, and neither is an entry whose name
    matches one of options.exclude. With options.disk_usage, a file's size is
    the space allocated to it, and a hard-linked file is counted and listed
    once, at the name nearest to top. options.min_size, options.files_only,
    and options.dirs_only limit what is listed, not what is counted.
    """
    options = options or Options()
    device = device_of(top) if options.one_file_system else None
    rows = LargestRows(count, options.min_size)
    unreadable = Unreadable()
    directories = []
    places = itertools.count()
    seen = identities(top)
    # First in, first out, so the path nearest to top is met first
    pending = collections.deque([Directory(top)])
    while pending:
        current = pending.popleft()
        current.place = next(places)
        directories.append(current)
        try:
            for entry, directory in covered(
                current.path, device, seen, options
            ):
                if directory:
                    pending.append(Directory(entry.path, current))
                    continue
                size = entry_size(entry, options.disk_usage)
                if size is None:
                    unreadable.add(entry.path)
                    size = 0
                current.total += size
                if not options.dirs_only:
                    rows.add(entry.path, size, next(places))
        except FileNotFoundError:
            pass
        except OSError:
            unreadable.add(current.path)

    # A directory is met before everything under it, so reversed order
    # totals every subdirectory before its parent.
    for current in reversed(directories):
        if current.parent:
            current.parent.total += current.total
        if not options.files_only:
            rows.add(current.path, current.total, current.place)
    return Walk(rows.in_order(), unreadable)


def walk_sizes(top, options=None):
    """Return the size of every path of walk(top, options)."""
    return dict(walk(top, options).rows)


def print_table(rows):
    """Print (path, size) rows as a table sized for the terminal."""
    label, field = creation_column()
    names = [visible(path) for path, _ in rows]
    width = name_width(names)

    header = (
        f"{'Directory/File':^{width}} | {label:^{AGE_WIDTH}} | "
        f"{'Modified':^{AGE_WIDTH}} | {'Size':^{SIZE_WIDTH}}"
    )
    print(header.rstrip())
    print(
        "-|-".join("-" * w for w in (width, AGE_WIDTH, AGE_WIDTH, SIZE_WIDTH))
    )

    now = time.time()
    for name, (path, size) in zip(names, rows):
        created, modified = ages(path, field, now)
        print(
            f"{pad(fit(name, width), width)} | {created:<{AGE_WIDTH}} | "
            f"{modified:<{AGE_WIDTH}} | {human_size(size):>{SIZE_WIDTH}}"
        )


def utc_timestamp(seconds):
    """
    Return a time in seconds since the epoch as ISO 8601 text in UTC; None
    when it is outside the years 1 to 9999.
    """
    try:
        moment = datetime.fromtimestamp(seconds, timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None
    return moment.isoformat(timespec="seconds")


def utc_times(path):
    """
    Return the creation, change, and modification times of path as UTC
    timestamps, read from the entry itself with one lstat: None for all
    three when it cannot be read, for a creation or change time that is not
    recorded, and for a time outside the years 1 to 9999.
    """
    try:
        info = os.lstat(path)
    except OSError:
        return None, None, None
    born = getattr(info, "st_birthtime", 0)
    return (
        utc_timestamp(born) if born > 0 else None,
        utc_timestamp(info.st_ctime) if info.st_ctime > 0 else None,
        utc_timestamp(info.st_mtime),
    )


def times(path):
    """Return utc_times(path) with an empty text in place of each None."""
    return tuple(value or "" for value in utc_times(path))


def json_names(path):
    """
    Return the JSON fields that name path: path, its bytes read as UTF-8 in
    every locale, and only when they are not valid UTF-8 path_encoded, the
    bytes percent-encoded.
    """
    name = os.fsencode(path)
    try:
        return {"path": name.decode("utf-8")}
    except UnicodeDecodeError:
        return {
            "path": name.decode("utf-8", "surrogateescape"),
            "path_encoded": urllib.parse.quote(name),
        }


def write_csv(rows, stream=None):
    """
    Write (path, size) rows as comma-separated values with a header row of
    FIELDS: the full path, the size in bytes, and the creation, change, and
    modification times in UTC.
    """
    writer = csv.writer(stream or sys.stdout, lineterminator="\n")
    writer.writerow(FIELDS)
    for path, size in rows:
        writer.writerow((path, size) + times(path))


def write_json(rows, stream=None):
    """
    Write (path, size) rows as one JSON array of objects with FIELDS as
    their names; a time that cannot be read or is not recorded is null. A
    path that is not valid UTF-8 also has its bytes, percent-encoded, as
    path_encoded.
    """
    records = []
    for path, size in rows:
        record = dict(zip(FIELDS, (path, size) + utc_times(path)))
        record.update(json_names(path))
        records.append(record)
    stream = stream or sys.stdout
    json.dump(records, stream, indent=2)
    stream.write("\n")


def write_names_as_bytes():
    """
    Make standard output write a byte of a name that is not valid UTF-8
    unchanged.
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(errors="surrogateescape")


def findbig(
    search_path,
    rows_to_print,
    csv_output=False,
    json_output=False,
    options=None,
):
    """
    Walk search_path and print its rows_to_print largest files and
    directories, or all of them when that is 0, as a table, as comma-separated
    values when csv_output is true, or as JSON when json_output is true.
    Return the paths that could not be read, as an Unreadable.
    """
    rows, unreadable = walk(search_path, options, rows_to_print)
    if csv_output:
        write_names_as_bytes()
        write_csv(rows)
    elif json_output:
        write_json(rows)
    else:
        print_table(rows)
    return unreadable


def report_unreadable(unreadable):
    """Name on standard error what could not be read."""
    program = os.path.basename(sys.argv[0])
    for line in unreadable.report():
        print(f"{program}: {line}", file=sys.stderr)


def existing_directory(path):
    """Return the search path if it names an existing directory"""
    if not os.path.isdir(path):
        raise argparse.ArgumentTypeError(f"{path} is not a directory")
    return path


def row_count(text):
    """Return text as an integer if it is a whole number, 0 included"""
    try:
        value = int(text)
    except ValueError:
        value = -1
    if value < 0:
        raise argparse.ArgumentTypeError(
            f"{text} is not a whole number of 0 or more"
        )
    return value


def name_pattern(text):
    """Return text as a pattern if it holds no slash, as no name does"""
    if os.sep in text:
        raise argparse.ArgumentTypeError(
            f"{text} holds a slash: a pattern matches one name, not a path"
        )
    return text


def size_in_bytes(text):
    """
    Return text as a number of bytes: a whole number, alone or followed by
    K, M, G, or T for a unit of 1024 each.
    """
    match = re.fullmatch(r"(\d+)([KMGT]?)", text.upper(), re.ASCII)
    if not match:
        raise argparse.ArgumentTypeError(
            f"{text} is not a size: a whole number, alone or followed by "
            "K, M, G, or T"
        )
    number, unit = match.groups()
    power = SIZE_UNITS.index(unit) + 1 if unit else 0
    return int(number) * 1024**power


def table_lines():
    """Return the lines a table has by default: those the terminal holds"""
    return max(1, shutil.get_terminal_size().lines - 5)


def build_parser():
    """Return the command line parser"""
    parser = argparse.ArgumentParser(
        description="This script recursively finds the largest "
        "files/directories in the current working directory (default) or "
        "the specified directory.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        epilog="Example: %(prog)s -n 10 /tmp",
    )
    parser.add_argument(
        "search_path",
        nargs="?",
        default="./",
        type=existing_directory,
        help="If provided, program will search the provided path instead of "
        "the current working directory.",
    )
    parser.add_argument(
        "-n",
        "--num",
        dest="lines_to_print",
        metavar="LINES",
        type=row_count,
        default=argparse.SUPPRESS,
        help="The number of lines to display; 0 displays every one. "
        f"(default: {table_lines()}, or 0 with --csv or --json)",
    )
    parser.add_argument(
        "-x",
        "--one-file-system",
        action="store_true",
        help="Skip files and directories on file systems other than the "
        "search path's own.",
    )
    parser.add_argument(
        "--exclude",
        metavar="PATTERN",
        type=name_pattern,
        action="append",
        default=argparse.SUPPRESS,
        help="Neither walk, count, nor list an entry whose name matches "
        "this shell-style pattern; may be given more than once.",
    )
    parser.add_argument(
        "--min-size",
        metavar="SIZE",
        type=size_in_bytes,
        default=0,
        help="List nothing smaller than this many bytes; K, M, G, or T "
        "after the number means a unit of 1024 each.",
    )
    parser.add_argument(
        "--disk-usage",
        action="store_true",
        help="Size each file by the disk space allocated to it, and count "
        "and list a hard-linked file once.",
    )
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument(
        "--files",
        dest="files_only",
        action="store_true",
        help="List only files, and anything else that is not a directory.",
    )
    kind.add_argument(
        "--dirs",
        dest="dirs_only",
        action="store_true",
        help="List only directories.",
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--csv",
        dest="csv_output",
        action="store_true",
        help="Write comma-separated values (path, size in bytes, and UTC "
        "times) instead of the table.",
    )
    output.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Write a JSON array of objects (path, size in bytes, and UTC "
        "times) instead of the table.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s v{__version__}",
        help=f"Show the release version (v{__version__}) and exit.",
    )
    return parser


def parse_args(argv=None):
    """Return the parsed command line arguments"""
    args = build_parser().parse_args(argv)
    if "lines_to_print" not in args:
        every = args.csv_output or args.json_output
        args.lines_to_print = 0 if every else table_lines()
    return args


def discard_output():
    """
    Point standard output at the null device, so that Python's flush of it
    at exit cannot fail.
    """
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main(argv=None):
    """main function execution"""
    args = parse_args(argv)
    try:
        unreadable = findbig(
            args.search_path,
            args.lines_to_print,
            args.csv_output,
            args.json_output,
            Options(
                one_file_system=args.one_file_system,
                exclude=tuple(getattr(args, "exclude", ())),
                min_size=args.min_size,
                files_only=args.files_only,
                dirs_only=args.dirs_only,
                disk_usage=args.disk_usage,
            ),
        )
        sys.stdout.flush()
    except BrokenPipeError:
        discard_output()
        sys.exit(1)
    except KeyboardInterrupt:
        discard_output()
        sys.exit(130)
    if unreadable.count:
        report_unreadable(unreadable)
        sys.exit(1)


if __name__ == "__main__":
    main()
