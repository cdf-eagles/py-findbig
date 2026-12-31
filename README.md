# py-findbig

[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![CI](https://github.com/cdf-eagles/py-findbig/actions/workflows/ci.yaml/badge.svg)](https://github.com/cdf-eagles/py-findbig/actions/workflows/ci.yaml)
[![Release](https://github.com/cdf-eagles/py-findbig/actions/workflows/release.yaml/badge.svg)](https://github.com/cdf-eagles/py-findbig/actions/workflows/release.yaml)
[![CodeQL](https://github.com/cdf-eagles/py-findbig/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/cdf-eagles/py-findbig/actions/workflows/github-code-scanning/codeql)
[![Latest release](https://img.shields.io/github/v/release/cdf-eagles/py-findbig)](https://github.com/cdf-eagles/py-findbig/releases/latest)
[![Quality Gate Status](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![Coverage](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=coverage)](https://sonarcloud.io/component_measures?id=cdf-eagles_py-findbig&metric=coverage)
[![Bugs](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=bugs)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![Code Smells](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=code_smells)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![Duplicated Lines (%)](https://sonarcloud.io/api/project_badges/measure?project=cdf-eagles_py-findbig&metric=duplicated_lines_density)](https://sonarcloud.io/summary/new_code?id=cdf-eagles_py-findbig)
[![License](https://img.shields.io/github/license/cdf-eagles/py-findbig)](LICENSE)

`findbig` lists the largest files and directories under a directory, largest first, as a table, comma-separated values (CSV), or JavaScript Object Notation (JSON). It is a Python 3 implementation of [Jason Fesler's](https://github.com/jfesler) Perl 5 `findbig` script.

It is tested on macOS, FreeBSD, and Linux, and should work on other UNIX systems. It needs only Python 3 and its standard library.

## Documentation

* [Usage](docs/usage.md): options, what is counted, output formats, and exit statuses
* `man findbig`: the [manual page](docs/findbig.1)
* [Contributing](CONTRIBUTING.md), [releases](RELEASES.md), and [changelog](CHANGELOG.md)

## Use

```sh
findbig -n 4
```

```text
 Directory/File  |   Created    |   Modified   |    Size
-----------------|--------------|--------------|-----------
./               | 0.06 (sec)   | 0.06 (sec)   |     160.0M
./a              | 0.06 (sec)   | 0.06 (sec)   |      94.0M
./a/1            | 0.06 (sec)   | 0.06 (sec)   |      84.0M
./b              | 0.06 (sec)   | 0.06 (sec)   |      56.0M
```

A directory's size is the total of the files below it. To list only files of 10 megabytes or more, outside any `.git` directory:

```sh
findbig --files --min-size 10M --exclude .git /path/to/search
```

## Install

The account's [package repository](https://github.com/cdf-eagles/packages) offers each new release as an upgrade.

### Debian and Ubuntu

```sh
sudo install -d -m 0755 /etc/apt/keyrings
sudo curl -fsSLo /etc/apt/keyrings/packages-signing.asc https://cdf-eagles.github.io/packages/packages-signing.asc
sudo curl -fsSLo /etc/apt/sources.list.d/packages.sources https://cdf-eagles.github.io/packages/packages.sources
sudo apt update
sudo apt install findbig
```

### Red Hat Enterprise Linux (RHEL), Rocky Linux, AlmaLinux, and Fedora

```sh
sudo curl -fsSLo /etc/yum.repos.d/packages.repo https://cdf-eagles.github.io/packages/packages.repo
sudo dnf install findbig
```

Before accepting the signing keys, compare each fingerprint with the [published ones](https://github.com/cdf-eagles/packages#keys).

### Alpine Linux

```sh
sudo wget -qO /etc/apk/keys/py-findbig.rsa.pub https://cdf-eagles.github.io/packages/py-findbig.rsa.pub
echo https://cdf-eagles.github.io/packages/alpine | sudo tee -a /etc/apk/repositories
sudo apk update
sudo apk add findbig
```

### FreeBSD 15 (amd64)

```sh
sudo mkdir -p /usr/local/etc/ssl/pkg /usr/local/etc/pkg/repos
sudo fetch -o /usr/local/etc/ssl/pkg/py-findbig.rsa.pub https://cdf-eagles.github.io/packages/py-findbig.rsa.pub
sudo fetch -o /usr/local/etc/pkg/repos/packages.conf https://cdf-eagles.github.io/packages/packages.conf
sudo pkg update
sudo pkg install findbig
```

### macOS

With [Homebrew](https://brew.sh), from the account's [tap](https://github.com/cdf-eagles/homebrew-tap):

```sh
brew install cdf-eagles/tap/findbig
```

### From a downloaded file

Download a [release](https://github.com/cdf-eagles/py-findbig/releases) file and [verify it](RELEASES.md#verify-a-download). It gets no upgrades.

| File | Install |
|---|---|
| `.deb` | `sudo apt install ./findbig_<version>_all.deb` |
| `.rpm` | `sudo dnf install ./findbig-<version>-1.noarch.rpm` |
| `.apk` | Install the key with the `wget` command under [Alpine Linux](#alpine-linux), then `sudo apk add ./findbig_<version>_noarch.apk`. Needs apk-tools 2.14.3 or later |
| `.pkg` | `sudo pkg install python3`, then `sudo pkg add ./findbig-<version>.pkg` |
| `findbig.py` | None; run `python3 findbig.py` |

### From a clone

Link the script into a directory on your `PATH`, here `~/bin`:

```sh
git clone https://github.com/cdf-eagles/py-findbig.git
ln -s "$PWD/py-findbig/findbig.py" ~/bin/findbig.py
```

## Licenses

This repository is under the [BSD 3-Clause license](LICENSE). It does not contain the Perl 5 `findbig` script by Jason Fesler that it reimplements.

The release packages (`.deb`, `.rpm`, `.apk`, and FreeBSD `.pkg`) and the Homebrew formula install `findbig` and its manual page. They depend on, and do not bundle, Python 3 (Python Software Foundation License 2.0).
