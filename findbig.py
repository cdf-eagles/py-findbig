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
import heapq
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from operator import itemgetter

# The release this script belongs to, as tagged on GitHub without the "v"
__version__ = "0.8.0"
NAME_MIN_WIDTH = 16
# Marks the part cut out of a name wider than its column
CUT_MARK = "..."
AGE_WIDTH = 12
SIZE_WIDTH = 10
# Every column but the name, the three " | " separators, and one spare column
FIXED_WIDTH = 2 * AGE_WIDTH + SIZE_WIDTH + 3 * 3 + 1
SIZE_UNITS = ("K", "M", "G", "T")
MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
YEAR = 365 * DAY
# A time less than this many seconds ahead is shown as an age of 0
FUTURE_SLACK = 1

Walk = collections.namedtuple("Walk", "sizes unreadable")


@dataclasses.dataclass(frozen=True)
class Options:
    """What a walk covers."""

    one_file_system: bool = False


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


def fit(name, width):
    """
    Return name in at most width characters: one that is longer keeps its
    start and its last path component around CUT_MARK, or only its end when
    that component alone does not fit.
    """
    if len(name) <= width:
        return name
    keep = width - len(CUT_MARK)
    index = name.rfind(os.sep, 0, len(name) - 1)
    last = name[index:] if index >= 0 else name
    if len(last) >= keep:
        return CUT_MARK + name[-keep:]
    return name[: keep - len(last)] + CUT_MARK + last


def name_width(names):
    """
    Return the width of the table's name column: the longest name, limited
    to the terminal's width only when standard output is a terminal.
    """
    longest = max(NAME_MIN_WIDTH, max(len(name) for name in names))
    if not sys.stdout.isatty():
        return longest
    columns = shutil.get_terminal_size().columns
    return max(NAME_MIN_WIDTH, min(longest, columns - FIXED_WIDTH))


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


def entry_size(entry):
    """
    Return a file entry's size in bytes: 0 for a symbolic link or an entry
    that can no longer be read.
    """
    try:
        if entry.is_symlink():
            return 0
        return entry.stat(follow_symlinks=False).st_size
    except OSError:
        return 0


def is_directory(entry):
    """Return True if entry is a directory and not a symbolic link."""
    try:
        return entry.is_dir(follow_symlinks=False)
    except OSError:
        return False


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


def covered(path, device, seen):
    """
    Yield each entry of the directory path that a walk covers, with whether
    it is a directory: every entry on device but a directory in seen.
    """
    with os.scandir(path) as entries:
        for entry in entries:
            if not on_device(entry, device):
                continue
            directory = is_directory(entry)
            if not directory or first_sight(entry, seen):
                yield entry, directory


def walk(top, options=None):
    """
    Return a Walk: the size in bytes of top and of every file and directory
    under it, and the directories that could not be read. A directory's size
    is the total of the files below it. Symbolic links count as 0 bytes and
    are not followed, and an entry that vanishes or cannot be read counts as
    0 bytes; a directory that vanishes is not one that could not be read.
    A directory that several paths lead to is walked, counted, and listed
    once, at the path nearest to top. With options.one_file_system, an entry
    on another file system than top's is neither walked, counted, nor listed.
    """
    options = options or Options()
    device = device_of(top) if options.one_file_system else None
    sizes = {}
    unreadable = []
    subdirectories = {}
    seen = identities(top)
    # First in, first out, so the path nearest to top is met first
    pending = collections.deque([top])
    while pending:
        path = pending.popleft()
        # Placed before its entries so a directory sorts ahead of a tie
        sizes[path] = 0
        found = []
        total = 0
        try:
            for entry, directory in covered(path, device, seen):
                if directory:
                    found.append(entry.path)
                else:
                    size = entry_size(entry)
                    sizes[entry.path] = size
                    total += size
        except FileNotFoundError:
            pass
        except OSError:
            unreadable.append(path)
        sizes[path] = total
        subdirectories[path] = found
        pending.extend(found)

    # A directory is listed before everything under it, so reversed order
    # totals every subdirectory before its parent.
    for path in reversed(list(subdirectories)):
        sizes[path] += sum(sizes[sub] for sub in subdirectories[path])
    return Walk(sizes, unreadable)


def walk_sizes(top):
    """Return only the sizes of walk(top)."""
    return walk(top).sizes


def largest(sizes, count):
    """Return the count largest (path, size) pairs, largest first."""
    return heapq.nlargest(count, sizes.items(), key=itemgetter(1))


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
            f"{fit(name, width):<{width}} | {created:<{AGE_WIDTH}} | "
            f"{modified:<{AGE_WIDTH}} | {human_size(size):>{SIZE_WIDTH}}"
        )


def utc_timestamp(seconds):
    """Return a time in seconds since the epoch as ISO 8601 text in UTC."""
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(
        timespec="seconds"
    )


def utc_times(path, field):
    """
    Return the times of path from field and from its modification time as
    UTC timestamps, read from the entry itself with one lstat; None when it
    cannot be read or the time is not recorded.
    """
    try:
        info = os.lstat(path)
    except OSError:
        return None, None
    created = getattr(info, field)
    created_time = utc_timestamp(created) if created > 0 else None
    return created_time, utc_timestamp(info.st_mtime)


def times(path, field):
    """
    Return the times of path from field and from its modification time as
    UTC timestamps; empty when it cannot be read or the time is not recorded.
    """
    return tuple(value or "" for value in utc_times(path, field))


def write_csv(rows, stream=None):
    """
    Write (path, size) rows as comma-separated values with a header row:
    the full path, the size in bytes, and the creation (or change) and
    modification times in UTC.
    """
    label, field = creation_column()
    writer = csv.writer(stream or sys.stdout, lineterminator="\n")
    writer.writerow(("path", "size_bytes", label.lower(), "modified"))
    for path, size in rows:
        writer.writerow((path, size) + times(path, field))


def write_json(rows, stream=None):
    """
    Write (path, size) rows as one JSON array of objects with the same fields
    as the comma-separated values; a time that cannot be read or is not
    recorded is null.
    """
    label, field = creation_column()
    records = []
    for path, size in rows:
        created, modified = utc_times(path, field)
        records.append(
            {
                "path": path,
                "size_bytes": size,
                label.lower(): created,
                "modified": modified,
            }
        )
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
    Walk search_path and print its largest files and directories, as a table,
    as comma-separated values when csv_output is true, or as JSON when
    json_output is true. Return the number of directories that could not be
    read.
    """
    found = walk(search_path, options)
    rows = largest(found.sizes, rows_to_print)
    if csv_output:
        write_names_as_bytes()
        write_csv(rows)
    elif json_output:
        write_json(rows)
    else:
        print_table(rows)
    return len(found.unreadable)


def report_unreadable(count):
    """Tell standard error how many directories could not be read."""
    noun = "directory" if count == 1 else "directories"
    print(
        f"{os.path.basename(sys.argv[0])}: {count} {noun} could not be read, "
        "so the totals are incomplete",
        file=sys.stderr,
    )


def existing_directory(path):
    """Return the search path if it names an existing directory"""
    if not os.path.isdir(path):
        raise argparse.ArgumentTypeError(f"{path} is not a directory")
    return path


def positive_int(text):
    """Return text as an integer if it is a whole number greater than 0"""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        raise argparse.ArgumentTypeError(
            f"{text} is not a whole number greater than 0"
        )
    return value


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
        type=positive_int,
        default=max(1, shutil.get_terminal_size().lines - 5),
        help="The number of lines to display.",
    )
    parser.add_argument(
        "-x",
        "--one-file-system",
        action="store_true",
        help="Skip files and directories on file systems other than the "
        "search path's own.",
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
    return build_parser().parse_args(argv)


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
            Options(one_file_system=args.one_file_system),
        )
        sys.stdout.flush()
    except BrokenPipeError:
        discard_output()
        sys.exit(1)
    except KeyboardInterrupt:
        discard_output()
        sys.exit(130)
    if unreadable:
        report_unreadable(unreadable)
        sys.exit(1)


if __name__ == "__main__":
    main()
