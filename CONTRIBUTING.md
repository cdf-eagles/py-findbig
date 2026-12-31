# Contributing

Pull requests are squash merged into `main`. The branch prefix sets the [next version](RELEASES.md#versions).

## Set up

```sh
export PIP_UPLOADED_PRIOR_TO=P7D
python3 -m venv .venv
.venv/bin/pip install -r ci/requirements.txt
PATH="$PWD/.venv/bin:$PATH" pre-commit install
```

This also installs a `pre-push` hook that runs gitleaks over the commits being pushed.

## Checks

```sh
export PATH="$PWD/.venv/bin:$PATH"
pre-commit run --all-files
yamllint --strict .
shellcheck -s sh scripts/*.sh packaging/*.sh packaging/freebsd/build-pkg.sh packaging/test/check-installed.sh
python3 -m unittest discover -s tests -t .
```

* The tests need only the Python standard library, `git`, and `openssl`.
* After changing an option, update the [manual page](docs/findbig.1) and the help block in [docs/usage.md](docs/usage.md). Tests compare both with the code; the help block's test is skipped before Python 3.13.
* Keep the release scripts in portable `sh`: they run on macOS and Linux.

## Build the packages

`packaging/` builds the `.deb`, `.rpm`, and `.apk` with nFPM, and `packaging/sign_apk.py` signs the `.apk` over SHA-256. With `nfpm` on `PATH`, build them with throwaway signing keys, then install and run each one with Docker:

```sh
mkdir -p build
openssl genrsa -out build/apk-signing.rsa 2048
openssl pkey -in build/apk-signing.rsa -pubout -out build/apk-signing.rsa.pub
export GNUPGHOME="$(mktemp -d)"
gpg --batch --passphrase '' --quick-generate-key "test <noreply@github.com>" rsa4096 sign 1d
gpg --batch --armor --export-secret-keys > build/rpm-signing.asc
gpg --batch --armor --export > build/rpm-signing.pub.asc
unset GNUPGHOME
version=$(python3 findbig.py --version | sed 's/.* v//')
sh packaging/build-linux-packages.sh "$version" findbig.py dist
sh packaging/test-linux-packages.sh "$version" dist build/apk-signing.rsa.pub build/rpm-signing.pub.asc
```

**Set the temporary `GNUPGHOME` first**: without it, `gpg` exports your own secret keys.

On FreeBSD, `sh packaging/freebsd/build-pkg.sh <version> findbig.py <output directory>` builds the FreeBSD package.

## Continuous integration

The continuous integration (CI) workflow, `.github/workflows/ci.yaml`, runs on pull requests to `main`, pushes to `main`, and weekly:

| Job | Does |
|---|---|
| Lint | shellcheck, yamllint, and the pre-commit hooks |
| Secret scan | gitleaks over the checked-out commit's history |
| Test | The unit tests |
| Snyk | Fails on a high or critical issue in `ci/requirements.txt`, a scan error, or a missing `SNYK_TOKEN` |
| SonarCloud | Sends the analysis and test coverage, and fails when the quality gate does, which includes 80 percent coverage of new code. Runs on pushes to `main` and on this repository's own pull requests |
| Packages / Linux | Builds the `.deb`, `.rpm`, and `.apk`, then installs, removes, reinstalls, and runs each as `nobody` on Debian 13, AlmaLinux 9 and 10, and Alpine Linux. Checks the `.rpm` signature, and that the `.apk` is signed over SHA-256 |
| Packages / FreeBSD | Lints the manual page, then builds, installs, runs, and removes the package in a FreeBSD virtual machine |
| Tool drift | Weekly; opens an issue when a pinned tool has a newer release |

### Tool versions

Dependabot opens its pull requests weekly. After a Tool drift issue, raise the pin by hand.

| Tools | Pinned in | Updated by |
|---|---|---|
| Python tools | `ci/requirements.txt` | Dependabot |
| Pre-commit hooks | `rev:` in `.pre-commit-config.yaml` | Dependabot |
| GitHub Actions | `uses:` in `.github/workflows/` | Dependabot |
| Package test images | `FROM` in `packaging/test/*/Dockerfile` | Dependabot; `almalinux9` gets minor releases only |
| gitleaks | `GITLEAKS_VERSION` and `GITLEAKS_SHA256` in `ci.yaml` | Hand, after Tool drift |
| Snyk command-line tool | `SNYK_VERSION` and `SNYK_SHA256` in `ci.yaml` | Hand, after Tool drift |
| nFPM | `NFPM_VERSION` and `NFPM_SHA256` in `packages.yaml`, from the release's `checksums.txt` | Hand, after Tool drift |
| Python, its end of life included | `PYTHON_VERSION` in `ci.yaml`, `packages.yaml`, and `release.yaml`, the same in all three | Hand, after Tool drift |
| FreeBSD release for the package | `FREEBSD_RELEASE` in `packages.yaml` | Hand; Tool drift does not watch it |

### Package cooldown

CI installs no Python package released less than seven days ago
(`PIP_UPLOADED_PRIOR_TO` in `ci.yaml`), and Dependabot's version updates wait the
same seven days.

Its security updates do not wait, so CI fails on one for a Python package until
the release is seven days old. To merge it sooner, push a commit to its branch
that sets `PIP_UPLOADED_PRIOR_TO` to `P0D` in `ci.yaml`, and restore `P7D` once
the release is seven days old.

### Secrets

* `SNYK_TOKEN` is both an Actions and a Dependabot secret, because Dependabot's pull requests cannot read Actions secrets.
* `AWS_SONARCLOUD_ROLE_ARN` is the Amazon Resource Name (ARN) of an Amazon Web Services (AWS) role. The SonarCloud job assumes it with the run's OpenID Connect (OIDC) token and reads the SonarCloud token from Systems Manager Parameter Store. Dependabot and fork pull requests get no OIDC token and skip the job; `main` is analyzed after their merge.
* [RELEASES.md](RELEASES.md#secrets-and-variables) lists the release secrets. Pull requests sign packages with keys made for the run.
