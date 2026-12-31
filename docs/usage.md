# Usage

`findbig` lists the largest files and directories under a directory as a table, comma-separated values (CSV), or JavaScript Object Notation (JSON), with times in Coordinated Universal Time (UTC) in the last two. Packages install it as `findbig`; a clone or a download runs as `findbig.py`.

## Options

```console
$ findbig.py -h
usage: findbig.py [-h] [-n LINES] [-x] [--exclude PATTERN] [--min-size SIZE]
                  [--disk-usage] [--files | --dirs] [--csv | --json] [-V]
                  [search_path]

This script recursively finds the largest files/directories in the current
working directory (default) or the specified directory.

positional arguments:
  search_path           If provided, program will search the provided path
                        instead of the current working directory. (default:
                        ./)

options:
  -h, --help            show this help message and exit
  -n, --num LINES       The number of lines to display; 0 displays every one.
                        (default: 19, or 0 with --csv or --json)
  -x, --one-file-system
                        Skip files and directories on file systems other than
                        the search path's own. (default: False)
  --exclude PATTERN     Neither walk, count, nor list an entry whose name
                        matches this shell-style pattern; may be given more
                        than once.
  --min-size SIZE       List nothing smaller than this many bytes; K, M, G, or
                        T after the number means a unit of 1024 each.
                        (default: 0)
  --disk-usage          Size each file by the disk space allocated to it, and
                        count and list a hard-linked file once. (default:
                        False)
  --files               List only files, and anything else that is not a
                        directory. (default: False)
  --dirs                List only directories. (default: False)
  --csv                 Write comma-separated values (path, size in bytes, and
                        UTC times) instead of the table. (default: False)
  --json                Write a JSON array of objects (path, size in bytes,
                        and UTC times) instead of the table. (default: False)
  -V, --version         Show the release version (v0.10.0) and exit.

Example: findbig.py -n 10 /tmp
```

* `-n` defaults to every entry with `--csv` and `--json`. For the table it defaults to the terminal's height less 5, or to 19 when the output goes to a file or a pipe.
* Listing every entry takes more memory, because every path is then kept.
* `--min-size` takes a whole number, with the unit in upper or lower case.
* `--exclude` matches the whole name of each entry under the search path, never a path, so a pattern that holds a slash (`.git/`, `src/build`) is a usage error. Case matters. Quote a pattern such as `'*.iso'` so that the shell does not expand it.
* `--files` includes symbolic links. The directories above a large file repeat its bytes and fill the first rows; `--files` leaves them out.
* A run that lists nothing prints an empty table, header row, or array, and is not an error.

## What is counted

* A directory's size is the total of the files below it, without the directory's own size, so an empty one shows `0B`. It is listed before an entry of the same size inside it.
* Symbolic links are listed, not followed, and count as 0 bytes. The search path itself may be a link to a directory.
* A directory that several paths lead to is counted and listed once, at the path nearest to the search path: on macOS, `/Users` and not `/System/Volumes/Data/Users`; on Linux, a bind mount. Two cases are counted again: a single file mounted at a second path, and a FreeBSD `nullfs` mount unless `-x` is given.
* Mounted file systems are walked. `-x` leaves them out, telling them apart by device number, so `findbig -x /` skips `/proc` and network mounts. On macOS `/` and `/Users` share a number, so it still includes `/Users`.
* A file or directory that vanishes during the walk, or that cannot be read, counts as 0 bytes. One that cannot be read is also [reported](#exit-statuses).

## How sizes are measured

| | Default | `--disk-usage` |
|---|---|---|
| Size of a file | Bytes in it | Disk space allocated to it, so a sparse or compressed file shows what it occupies |
| Hard-linked file | Counted once for each name | Counted and listed once, at the name nearest to the search path |

`--min-size` compares the size shown. Neither column matches `du`, which counts disk blocks and adds the sizes of directories and symbolic links themselves.

## Output formats

### Table

* Units are 1024 each: bytes (B), kilobytes (K), megabytes (M), gigabytes (G), and terabytes (T).
* `Created` is the time since the entry's birth. Where Python reports no birth time, as on Linux, the column is `Changed`, the time since the inode last changed.
* Times are the entry's own, so a symbolic link shows its own and not its target's. `-` is a time that cannot be read or is not recorded; `future` is one more than a second ahead.
* Columns line up when a path holds wide characters, such as Japanese ones, or combining accents, on a terminal that draws them at their standard width.
* On a terminal, a path that is too wide keeps its start and its last component around `...`. Nothing is cut in a file or a pipe.
* A backslash is doubled, and a character that cannot be printed, or a byte that is not valid 8-bit Unicode Transformation Format (UTF-8), is shown as an escape (`\n`, `\x1b`, `\xff`), so a name cannot split a row or change the terminal.

### CSV and JSON

| Field | Holds |
|---|---|
| `path` | The full path, never cut or escaped as in the table |
| `size_bytes` | Whole bytes |
| `created` | Birth time; empty where Python reports none, as on Linux |
| `changed` | Time the inode last changed |
| `modified` | Time of the last modification |
| `path_encoded` | JSON only, and only for a path that is not valid UTF-8: its bytes, percent-encoded except for plain letters, digits, and `/_.-~` |

A time that cannot be read, is not recorded, or lies outside the years 1 to 9999 is empty in CSV and `null` in JSON.

`--csv` writes a header row, quotes a path that holds a comma, a quote, or a line break, and writes a byte that is not valid UTF-8 unchanged:

```text
path,size_bytes,created,changed,modified
./a,65011712,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
"./c/file, with a comma",10485760,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
```

`--json` writes one array of objects:

```json
[
  {
    "path": "./a",
    "size_bytes": 98566144,
    "created": null,
    "changed": "2026-12-22T21:13:44+00:00",
    "modified": "2026-12-22T21:13:44+00:00"
  }
]
```

To list every entry over 40,000,000 bytes with `jq`:

```sh
findbig --json | jq -r '.[] | select(.size_bytes > 40000000) | "\(.size_bytes)\t\(.path)"'
```

## Exit statuses

| Status | Meaning |
|---|---|
| 0 | Success |
| 1 | A file or directory could not be read, so the totals above it are too low. Or the reader closed the output early, as `head` does |
| 2 | Usage error, such as a search path that is not a directory |
| 130 | Interrupted |

After the output, standard error names the first 10 paths that could not be read, escaped as in the table, and says how many more there are:

```text
findbig: cannot read ./private
findbig: cannot read ./shared/notes.txt
findbig: the totals are incomplete
```

A file or directory that only vanished during the walk is not reported.
