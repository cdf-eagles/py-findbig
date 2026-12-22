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
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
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

Walk = collections.namedtuple("Walk", "sizes unreadable directories")


@dataclasses.dataclass(frozen=True)
class Options:
    """What a walk covers and which of its entries are listed."""

    one_file_system: bool = False
    exclude: tuple = ()
    min_size: int = 0
    files_only: bool = False
    dirs_only: bool = False
    disk_usage: bool = False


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
    longest = max([NAME_MIN_WIDTH] + [len(name) for name in names])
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


def entry_size(entry, disk_usage=False):
    """
    Return a file entry's size in bytes, or with disk_usage the space
    allocated to it: 0 for a symbolic link or an entry that can no longer be
    read.
    """
    try:
        if entry.is_symlink():
            return 0
        info = entry.stat(follow_symlinks=False)
        return info.st_blocks * BLOCK if disk_usage else info.st_size
    except OSError:
        return 0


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


def walk(top, options=None):
    """
    Return a Walk: the size in bytes of top and of every file and directory
    under it, and the directories that could not be read. A directory's size
    is the total of the files below it. Symbolic links count as 0 bytes and
    are not followed, and an entry that vanishes or cannot be read counts as
    0 bytes; a directory that vanishes is not one that could not be read.
    A directory that several paths lead to is walked, counted, and listed
    once, at the path nearest to top. With options.one_file_system, an entry
    on another file system than top's is neither walked, counted, nor listed,
    and neither is an entry whose name matches one of options.exclude. With
    options.disk_usage, a file's size is the space allocated to it, and a
    hard-linked file is counted and listed once, at the name nearest to top.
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
            for entry, directory in covered(path, device, seen, options):
                if directory:
                    found.append(entry.path)
                else:
                    size = entry_size(entry, options.disk_usage)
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
    return Walk(sizes, unreadable, frozenset(subdirectories))


def walk_sizes(top):
    """Return only the sizes of walk(top)."""
    return walk(top).sizes


def listed(found, options):
    """
    Return the sizes of the entries of a Walk that options list: at least
    options.min_size bytes, and only directories, or only entries that are
    not, when options ask for one of them.
    """
    sizes = {}
    for path, size in found.sizes.items():
        directory = path in found.directories
        if directory and options.files_only:
            continue
        if not directory and options.dirs_only:
            continue
        if size >= options.min_size:
            sizes[path] = size
    return sizes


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
    Walk search_path and print its largest files and directories, as a table,
    as comma-separated values when csv_output is true, or as JSON when
    json_output is true. Return the number of directories that could not be
    read.
    """
    options = options or Options()
    found = walk(search_path, options)
    rows = largest(listed(found, options), rows_to_print)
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
    if unreadable:
        report_unreadable(unreadable)
        sys.exit(1)


if __name__ == "__main__":
    main()
