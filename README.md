[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![CI](https://github.com/cdf-eagles/py-findbig/actions/workflows/ci.yaml/badge.svg)](https://github.com/cdf-eagles/py-findbig/actions/workflows/ci.yaml)
[![Quality Gate Status](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![Bugs](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=bugs)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![Code Smells](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=code_smells)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![Duplicated Lines (%)](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=duplicated_lines_density)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![main](https://img.shields.io/badge/main-stable-green.svg?maxAge=2592000)](https://github.com/cdf-eagles/py-findbig/tree/main)

# Python Implementation of 'findbig'

This is a Python 3 implementation of [Jason Fesler's](https://github.com/jfesler) Perl 5 'findbig' script. It lists the largest files and directories under the current directory, or a directory you name, largest first, as a table or, with `--csv` or `--json`, as comma-separated values or JavaScript Object Notation (JSON).

It has been tested on macOS and FreeBSD, and it should work on other UNIX and Linux systems with Python 3 installed. It needs only the Python standard library.

## Installation

Each [release](https://github.com/cdf-eagles/py-findbig/releases) from v0.5.0 on publishes packages that install the command as `findbig`, with its manual page (`man findbig`), and depend on the distribution's `python3`.

From v0.7.0 on, the account's package repository, [packages](https://github.com/cdf-eagles/packages) (served at <https://cdf-eagles.github.io/packages/>), serves the Linux and FreeBSD packages, so the package manager installs them and offers each new release as an upgrade:

* Debian and Ubuntu:
  * `sudo install -d -m 0755 /etc/apt/keyrings`
  * `sudo curl -fsSLo /etc/apt/keyrings/packages-signing.asc https://cdf-eagles.github.io/packages/packages-signing.asc`
  * `sudo curl -fsSLo /etc/apt/sources.list.d/packages.sources https://cdf-eagles.github.io/packages/packages.sources`
  * `sudo apt update && sudo apt install findbig`
* Red Hat Enterprise Linux (RHEL), Rocky Linux, AlmaLinux, and Fedora:
  * `sudo curl -fsSLo /etc/yum.repos.d/packages.repo https://cdf-eagles.github.io/packages/packages.repo`
  * `sudo dnf install findbig`, accepting the signing key whose fingerprint is `CFB4 69E9 9EB8 7CAA 961E  BF13 9241 DF59 F784 6543`
* Alpine Linux:
  * `sudo wget -qO /etc/apk/keys/py-findbig.rsa.pub https://cdf-eagles.github.io/packages/py-findbig.rsa.pub`
  * `echo https://cdf-eagles.github.io/packages/alpine | sudo tee -a /etc/apk/repositories`
  * `sudo apk update && sudo apk add findbig`
* FreeBSD 15 (amd64):
  * `sudo mkdir -p /usr/local/etc/ssl/pkg /usr/local/etc/pkg/repos`
  * `sudo fetch -o /usr/local/etc/ssl/pkg/py-findbig.rsa.pub https://cdf-eagles.github.io/packages/py-findbig.rsa.pub`
  * `sudo fetch -o /usr/local/etc/pkg/repos/packages.conf https://cdf-eagles.github.io/packages/packages.conf`
  * `sudo pkg update && sudo pkg install findbig`, which takes `python3` from the FreeBSD repository
* macOS with [Homebrew](https://brew.sh): `brew install cdf-eagles/tap/findbig` installs the command and its manual page from the account's tap ([homebrew-tap](https://github.com/cdf-eagles/homebrew-tap)), with Homebrew's Python, and `brew upgrade findbig` takes each new release; no download is needed.

The packages also install from a downloaded release file, without the repository (v0.9.0's file names): `sudo apt install ./findbig_0.9.0_all.deb`, `sudo dnf install ./findbig-0.9.0-1.noarch.rpm`, after installing the `.apk` key as above `sudo apk add ./findbig_0.9.0_noarch.apk`, or on FreeBSD `sudo pkg install python3` then `sudo pkg add ./findbig-0.9.0.pkg`, since `pkg add` takes dependencies only from the package's own directory. Installed that way, the package manager does not offer new releases. The `.rpm` is signed with the repository's OpenPGP key from v0.7.0 on (`packaging/packages-signing.asc`).

`SHA256SUMS` and the build provenance attestations cover every package, as they do `findbig.py` (below).

Or clone the repository and link the script into a directory on your `PATH`:

```
git clone https://github.com/cdf-eagles/py-findbig.git
ln -s "$PWD/py-findbig/findbig.py" ~/bin/findbig.py
```

Or download `findbig.py` and `SHA256SUMS` from a [release](https://github.com/cdf-eagles/py-findbig/releases) and check them before use: `shasum -a 256 -c SHA256SUMS` on macOS (`sha256sum -c SHA256SUMS` elsewhere), and `gh attestation verify findbig.py --repo cdf-eagles/py-findbig` for the build provenance.

## What it reports

* Each row is a file or directory under the search path, largest first, up to the number of lines asked for. Of two entries the same size, a directory is listed before what is in it.
* The directories above a large file repeat its bytes, so they fill the first rows. `--files` lists everything but directories, symbolic links included, and `--dirs` lists only directories, each still filling the number of lines asked for; the two cannot be combined.
* `--min-size SIZE` lists nothing smaller than `SIZE`, a whole number of bytes, alone or followed by `K`, `M`, `G`, or `T` for a unit of 1024 each. A run that lists nothing prints an empty table, header row, or array, and is not an error.
* `--exclude PATTERN`, which may be given more than once, takes a shell-style pattern such as `.git` or `*.iso`, matched against the whole name of each entry under the search path, with upper and lower case kept apart. A matching file or directory is neither walked, counted in the directories above it, nor listed, and one that cannot be read is not reported. Unlike the pattern of GNU `du --exclude`, it is never matched against a path, so a pattern that holds a slash, such as `.git/` or `src/build`, is a usage error. Quote a pattern so that the shell does not expand it.
* A directory's size is the total of the files below it; the size the file system reports for the directory itself is not counted, so an empty directory shows `0B`. A hard-linked file counts once for each of its names, unless `--disk-usage` is given.
* A directory that several paths lead to is counted and listed once, at the path nearest to the search path. A walk of `/` on macOS therefore lists `/Users` and not `/System/Volumes/Data/Users`, and a directory bind-mounted on Linux is not counted again; a single file mounted at a second path is. A FreeBSD `nullfs` mount has a device number of its own, so it is counted again unless `-x` leaves it out.
* Sizes are apparent sizes (the bytes in each file) unless `--disk-usage` is given, shown in bytes, then kilobytes (K), megabytes (M), gigabytes (G), or terabytes (T) of 1024 each. Apparent sizes are not what `du` shows: `du` counts disk blocks by default, and counts each directory's own size and each hard-linked file once.
* With `--disk-usage`, which is off by default, a file's size is the disk space its file system reports as allocated to it instead of the bytes in it, so a sparse file, such as a virtual machine's disk image, or a file on a compressed file system shows what it occupies. `--min-size` then compares that size. A hard-linked file is counted and listed once, at the name nearest to the search path, as `du` does for the first name it meets; the sizes of directories and symbolic links themselves are still not counted, so totals are lower than those of `du`.
* Symbolic links are listed but not followed, and count as 0 bytes. The search path itself may be a symbolic link to a directory.
* Every file system mounted under the search path is walked. With `-x` (`--one-file-system`), which is off by default, a file or directory on another file system than the search path's own is neither walked, counted, nor listed, as with `du -x`; `findbig -x /` then leaves out `/proc` and network mounts. File systems are told apart by device number; on macOS `/` and `/Users` share one, so `findbig -x /` still includes `/Users`.
* A file or directory that vanishes during the walk, or a directory that cannot be read, counts as 0 bytes, and an age that cannot be read shows as `-`.
* When a directory could not be read, the totals above it are too low, so after the output one line on standard error says how many there were, and the exit status is 1 instead of 0. A directory that only vanished during the walk is not reported.
* A time more than a second in the future shows as `future` in the table.
* When the program reading the output closes early, as `head` does, the run ends quietly with exit status 1, and an interrupt ends it with exit status 130.
* The second column is the time since the entry was created, labelled `Created`, on systems that record a birth time, such as macOS and FreeBSD; a file system that records none shows `-`. Elsewhere, such as on Linux, it is the time since the entry's inode last changed, labelled `Changed`.
* In the table, a path wider than the terminal keeps its start and its last component, with `...` in place of what is cut, so the file or directory it names stays readable. Nothing is cut when the output goes to a file or a pipe.
* Ages are read from each entry itself, so a symbolic link shows its own ages, not its target's.
* In the table, a backslash in a name is doubled, and every character that cannot be printed, such as a line break, an escape character, or a byte that is not valid 8-bit Unicode Transformation Format (UTF-8), is shown as a backslash escape (`\n`, `\x1b`, `\xff`), so a name cannot split a row or change the terminal's display. `--csv` and `--json` are for other tools and keep the name itself.
* With `--csv`, which is off by default, the output is comma-separated values (CSV) instead of the table, for a spreadsheet or another tool: a header row, then one row per entry with the full path (never cut to the terminal's width), the size in whole bytes, and the creation, change, and modification times as Coordinated Universal Time (UTC) timestamps in ISO 8601 form. The columns are `path`, `size_bytes`, `created`, `changed`, and `modified` on every system; `created` is the birth time and is empty where the file system records none or Python does not report it, as on Linux, `changed` is the time the entry's inode last changed, and a time that cannot be read, or that lies outside the years 1 to 9999, is empty. A path holding a comma, a quote, or a line break is quoted, and a byte of a name that is not valid UTF-8 is written unchanged.
* With `--json`, which is off by default and cannot be combined with `--csv`, the output is one JSON array of objects instead of the table, for `jq` or another tool: each object has the same fields as the CSV columns, with the same names. The size is a whole number of bytes, and a time that is empty in the CSV is `null`. A name that is not valid UTF-8 cannot be written in JSON as it is, so its object also has `path_encoded`, the path's bytes with every byte outside plain letters, digits, and `/_.-~` percent-encoded; other objects do not have that field.

## Example Usage

### Help

The default number of lines is the terminal's height less 5: a standard 80x24 terminal prints 19 lines. `-n` takes a whole number greater than 0; anything else is a usage error. `-V` (`--version`) prints the release the script belongs to, the same version as its GitHub release tag, and the help shows it too.

```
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
  -n, --num LINES       The number of lines to display. (default: 19)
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
  -V, --version         Show the release version (v0.9.0) and exit.

Example: findbig.py -n 10 /tmp
```

The examples below ran on macOS in a newly created tree.

### Default use and output

```
$ findbig.py
 Directory/File  |   Created    |   Modified   |    Size
-----------------|--------------|--------------|-----------
./               | 0.03 (sec)   | 0.03 (sec)   |     160.0M
./a              | 0.03 (sec)   | 0.03 (sec)   |      94.0M
./a/1            | 0.03 (sec)   | 0.03 (sec)   |      84.0M
./b              | 0.03 (sec)   | 0.03 (sec)   |      56.0M
./a/1/file1      | 0.03 (sec)   | 0.03 (sec)   |      52.0M
./b/2            | 0.03 (sec)   | 0.03 (sec)   |      46.0M
./b/2/file2      | 0.03 (sec)   | 0.03 (sec)   |      43.0M
./a/1/z          | 0.03 (sec)   | 0.03 (sec)   |      32.0M
./a/1/z/filez    | 0.03 (sec)   | 0.03 (sec)   |      32.0M
./a/filea        | 0.03 (sec)   | 0.03 (sec)   |      10.0M
./c              | 0.03 (sec)   | 0.03 (sec)   |      10.0M
./c/filec        | 0.03 (sec)   | 0.03 (sec)   |      10.0M
./b/fileb        | 0.03 (sec)   | 0.03 (sec)   |      10.0M
./b/2/y          | 0.03 (sec)   | 0.03 (sec)   |       3.0M
./b/2/y/filey    | 0.03 (sec)   | 0.03 (sec)   |       3.0M
./c/3            | 0.03 (sec)   | 0.03 (sec)   |         0B
./c/3/x          | 0.03 (sec)   | 0.03 (sec)   |         0B
```

### Limit number of lines of output

```
$ findbig.py -n 4
 Directory/File  |   Created    |   Modified   |    Size
-----------------|--------------|--------------|-----------
./               | 0.06 (sec)   | 0.06 (sec)   |     160.0M
./a              | 0.06 (sec)   | 0.06 (sec)   |      94.0M
./a/1            | 0.06 (sec)   | 0.06 (sec)   |      84.0M
./b              | 0.06 (sec)   | 0.06 (sec)   |      56.0M
```

### Limit number of lines of output and specify directory to evaluate

```
$ findbig.py -n 4 ./a
 Directory/File  |   Created    |   Modified   |    Size
-----------------|--------------|--------------|-----------
./a              | 0.09 (sec)   | 0.09 (sec)   |      94.0M
./a/1            | 0.09 (sec)   | 0.09 (sec)   |      84.0M
./a/1/file1      | 0.09 (sec)   | 0.09 (sec)   |      52.0M
./a/1/z          | 0.09 (sec)   | 0.09 (sec)   |      32.0M
```

### List only files, with a minimum size and a name left out

This example ran on Linux, where the second column is `Changed`, in the tree above. It leaves out the directory `./a/1/z` with the 32 megabytes in it.

```
$ findbig.py --files --min-size 10M --exclude z
 Directory/File  |   Changed    |   Modified   |    Size
-----------------|--------------|--------------|-----------
./a/1/file1      | 0.04 (sec)   | 0.04 (sec)   |      52.0M
./b/2/file2      | 0.04 (sec)   | 0.04 (sec)   |      43.0M
./a/filea        | 0.04 (sec)   | 0.04 (sec)   |      10.0M
./c/filec        | 0.03 (sec)   | 0.03 (sec)   |      10.0M
./b/fileb        | 0.03 (sec)   | 0.03 (sec)   |      10.0M
```

### CSV output

This example ran on Linux, where `created` is empty, in a tree like the one above with a file whose name holds a comma.

```
$ findbig.py --csv
path,size_bytes,created,changed,modified
./,120586240,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./a,65011712,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./a/1,54525952,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./a/1/file1,54525952,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./b,45088768,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./b/2,45088768,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./b/2/file2,45088768,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./a/filea,10485760,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
./c,10485760,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
"./c/file, with a comma",10485760,,2026-12-22T21:13:44+00:00,2026-12-22T21:13:44+00:00
```

### JSON output

This example ran on Linux, where `created` is `null`, in the tree of the default example.

```
$ findbig.py --json -n 3
[
  {
    "path": "./",
    "size_bytes": 167772160,
    "created": null,
    "changed": "2026-12-22T21:13:44+00:00",
    "modified": "2026-12-22T21:13:44+00:00"
  },
  {
    "path": "./a",
    "size_bytes": 98566144,
    "created": null,
    "changed": "2026-12-22T21:13:44+00:00",
    "modified": "2026-12-22T21:13:44+00:00"
  },
  {
    "path": "./a/1",
    "size_bytes": 88080384,
    "created": null,
    "changed": "2026-12-22T21:13:44+00:00",
    "modified": "2026-12-22T21:13:44+00:00"
  }
]
```

`jq` reads the array directly, for example to list every entry over 40,000,000 bytes:

```
$ findbig.py --json | jq -r '.[] | select(.size_bytes > 40000000) | "\(.size_bytes)\t\(.path)"'
167772160	./
98566144	./a
88080384	./a/1
58720256	./b
54525952	./a/1/file1
48234496	./b/2
45088768	./b/2/file2
```

## Development and CI

See [CONTRIBUTING.md](CONTRIBUTING.md) to set up the checks locally.

The `CI` workflow (`.github/workflows/ci.yaml`) runs on every pull request to `main`, every push to `main`, and weekly. It has these jobs:

* `Lint` runs shellcheck over `scripts/`, yamllint, then every pre-commit hook over all files: black, isort, flake8, pylint, actionlint, the GitHub workflow and Dependabot schema checks, and the private-key checks.
* `Secret scan` runs gitleaks over the full git history.
* `Test` runs the unit tests in `tests/` with `python3 -m unittest`.
* `Snyk` installs the Python tools pinned in `ci/requirements.txt` and tests them with the Snyk command-line interface (CLI), failing on any high or critical dependency issue, a scan error, or a missing `SNYK_TOKEN` secret. The secret is set both as an Actions secret and as a Dependabot secret, because Dependabot's pull requests cannot read Actions secrets.
* `SonarCloud` runs the unit tests under coverage.py, then sends the analysis and the coverage report (`coverage.xml`) to SonarCloud with pysonar, configured by `sonar-project.properties`, and fails when the quality gate fails, which includes 80 percent coverage of new code. It reads its SonarCloud token from Amazon Web Services (AWS) Systems Manager Parameter Store through a role it assumes with the run's OpenID Connect (OIDC) token; the role's Amazon Resource Name (ARN) is the `AWS_SONARCLOUD_ROLE_ARN` secret. It runs on pushes to `main` and on pull requests from this repository's own branches; Dependabot and fork pull requests receive no OIDC token and skip it, and `main` is analysed when their change merges.
* `Packages` runs the reusable `Packages` workflow (`.github/workflows/packages.yaml`). Its `Linux` job builds the `.deb`, `.rpm`, and `.apk` with nFPM (`packaging/nfpm.yaml`, `packaging/build-linux-packages.sh`), signing the `.apk` and the `.rpm` with keys made for the run, then installs, removes, and reinstalls each one in a Debian 13, AlmaLinux 9 and 10, and Alpine Linux container and runs it as the unprivileged user `nobody` (`packaging/test-linux-packages.sh`); the AlmaLinux containers first check the `.rpm`'s signature with `rpm --checksig`. Its `FreeBSD` job lints the manual page with `mandoc`, then builds, installs, runs, and removes the FreeBSD package in a FreeBSD virtual machine (`packaging/freebsd/build-pkg.sh`).
* `Tool drift` runs weekly and opens an issue when a pinned tool has a newer release.

The tests need only the Python standard library (and `git` for the release script tests): `python3 -m unittest discover -s tests -t .` runs them locally.

### Tool versions

Every pinned tool version, and what updates it:

* Python tools: `ci/requirements.txt`, exact `==` pins. Dependabot updates them.
* Pre-commit hooks: the `rev:` of each hook in `.pre-commit-config.yaml`. Dependabot updates them, and so does `pre-commit autoupdate`.
* GitHub Actions: the commit that a `uses:` line in `.github/workflows/` pins. Dependabot updates them.
* Package test images: the `FROM` line of each `packaging/test/*/Dockerfile`. Dependabot updates them.
* gitleaks: `GITLEAKS_VERSION` and `GITLEAKS_SHA256` in `.github/workflows/ci.yaml`. The Tool drift job watches it.
* Snyk CLI: `SNYK_VERSION` and `SNYK_SHA256` in `.github/workflows/ci.yaml`. The Tool drift job watches it.
* nFPM: `NFPM_VERSION` and `NFPM_SHA256` in `.github/workflows/packages.yaml`, from the release's `checksums.txt`. The Tool drift job watches it.
* Python on the CI runners: `PYTHON_VERSION` in `ci.yaml`, `packages.yaml`, and `release.yaml` in `.github/workflows/`, the same in all three. The Tool drift job watches it, its end of life included.
* The FreeBSD release the package is built and tested on: `FREEBSD_RELEASE` in `.github/workflows/packages.yaml`. It is raised by hand.

Dependabot opens its pull requests weekly. The weekly Tool drift job opens an issue, and the pin is then raised by hand.

## Releases

Work is squash merged into `main` through pull requests from `fix/`, `feat/`, `major/`, `build/`, or `ignore/` branches. A release is cut from `main`:

1. `scripts/next-version.sh` proposes the next version from the branch prefixes of the pull requests merged since the last release tag (it looks them up with the GitHub CLI, `gh`): `major/` bumps the major version, `feat/` the minor, and `fix/` the patch.
2. `__version__` in `findbig.py` must name that version, since `--version` and `--help` show it; a `build/` pull request raises it when it does not.
3. A signed release candidate tag `vX.Y.Z-rc.N` on that `main` commit runs the `Release` workflow (`.github/workflows/release.yaml`). It checks that the tag is annotated, verified-signed, on `main`, and matches `__version__`, runs the unit tests, builds and tests the packages through the `Packages` workflow with the `.apk` signed by the `APK_SIGNING_KEY` secret (which must match `packaging/alpine/py-findbig.rsa.pub`) and the `.rpm` by the `PACKAGES_SIGNING_KEY` secret (which must match `packaging/packages-signing.asc`), and publishes a pre-release holding `findbig.py`, the packages, the `.apk` public key, `SHA256SUMS`, and build provenance attestations.
4. After the pre-release's `findbig.py` and packages are checked, the same commit is tagged `vX.Y.Z`. The workflow publishes the release candidate's own files as the release, after checking them against their checksums and attestations.
5. The workflow's `homebrew` job then opens a pull request on [homebrew-tap](https://github.com/cdf-eagles/homebrew-tap) that points `Formula/findbig.rb` at the release's source archive (`scripts/update-homebrew-formula.sh pr`). It signs in as a GitHub App installed only on the tap, whose client ID is the `HOMEBREW_TAP_APP_CLIENT_ID` repository variable and whose private key is the `HOMEBREW_TAP_APP_PRIVATE_KEY` secret, with a token limited to the tap's contents and pull requests. The tap's CI audits, installs, and tests the new formula, and the pull request is merged by hand once it passes.
6. The workflow's `package-repository` job opens a pull request on [packages](https://github.com/cdf-eagles/packages) that adds the release's `.deb`, `.rpm`, `.apk`, and FreeBSD `.pkg`, with their SHA-256 checksums and the release candidate tag their attestations name, to `sources/py-findbig.txt` (`scripts/update-package-repository.sh pr`). It signs in as a GitHub App installed only on that repository, whose client ID is the `PACKAGES_APP_CLIENT_ID` repository variable and whose private key is the `PACKAGES_APP_PRIVATE_KEY` secret. The pull request is merged by hand once that repository's CI passes, and its deploy then checks the files against their checksums and attestations and publishes them.

`build/`, `dependabot/`, and `ignore/` pull requests do not bump the version and ship with the next release.

## Licenses

The files in this repository are under the [BSD 3-Clause license](LICENSE). `findbig` is a Python implementation of Jason Fesler's Perl 5 `findbig` script, credited above; this repository does not contain the Perl script.

The release packages (`.deb`, `.rpm`, `.apk`, and the FreeBSD package) and the Homebrew formula install `findbig` and its manual page. `findbig` uses only the Python standard library, and the packages depend on the system's Python 3 (Python Software Foundation License 2.0), which they do not bundle.
