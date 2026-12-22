# Contributing

## Local setup (macOS)

* Create a virtual environment with the pinned tools, and install the Git hooks
  * `python3 -m venv .venv`
  * `.venv/bin/pip install -r ci/requirements.txt`
  * `PATH="$PWD/.venv/bin:$PATH" pre-commit install`
* Run every check over all files
  * `PATH="$PWD/.venv/bin:$PATH" pre-commit run --all-files`
  * `PATH="$PWD/.venv/bin:$PATH" yamllint --strict .`
  * `python3 -m unittest discover -s tests -t .`

The hooks run black, isort, flake8, pylint, actionlint, the secret checks, and the GitHub workflow and Dependabot schema checks. A `pre-push` hook also runs gitleaks over the commits being pushed, so install gitleaks locally (`brew install gitleaks`).

## Where tool versions live

The README's [Tool versions](README.md#tool-versions) section lists every pin, the file that holds it, and what updates it.

## Branches and releases

* Work goes to `main` only through squash-merged pull requests. The branch prefix decides the next release's version bump: `major/` (major), `feat/` (minor), `fix/` (patch); `build/`, `ignore/`, and Dependabot's branches do not bump and ship with the next release.
* Cutting a release, step by step; the README's [Releases](README.md#releases) section says what the workflow does at each step, and names its GitHub Apps and secrets:
  * `scripts/next-version.sh` proposes the next version and prints the tag commands; it needs the GitHub CLI (`gh`) to read the squash-merged pull requests.
  * If `__version__` in `findbig.py` differs from the proposal, a `build/` pull request raises it first, with its changelog lines.
  * Tag the proposal's release candidate with the signed `git tag -s vX.Y.Z-rc.N` command it prints, on that `main` commit, and push the tag. The Release workflow refuses a tag that is not annotated, not verified-signed, not on `main`, or does not match `__version__` (`scripts/check-release-version.sh`).
  * Check the pre-release's `findbig.py` and its four packages (`.deb`, `.rpm`, `.apk`, and FreeBSD `.pkg`), then push the signed `vX.Y.Z` tag on the same commit; the workflow republishes the release candidate's own files.
  * The final release opens two pull requests: one on [homebrew-tap](https://github.com/cdf-eagles/homebrew-tap) for the formula, and one on [packages](https://github.com/cdf-eagles/packages) for the four packages. Merge each once its own continuous integration (CI) passes; until then Homebrew and the package repository do not offer the release.
* The release scripts are POSIX `sh`, shellcheck-clean, and run on macOS and Linux; their tests are in `tests/test_release_scripts.py`.

## Packages

* `packaging/` builds the `.deb`, `.rpm`, and `.apk` (nFPM) and the FreeBSD package; `docs/findbig.1` is the manual page every package installs. A unit test fails when an option is missing from the page or the page names one the script lacks.
* The `.apk` is signed with the `APK_SIGNING_KEY` repository secret, whose public half is `packaging/alpine/py-findbig.rsa.pub`, and the `.rpm` with the `PACKAGES_SIGNING_KEY` secret, an OpenPGP key whose public half is `packaging/packages-signing.asc`; a release fails when either does not match. Pull request runs sign with keys made for the run.
* To build the Linux packages locally, put `nfpm` on `PATH`, an RSA key at `build/apk-signing.rsa` (`openssl genrsa -out build/apk-signing.rsa 2048`), and an unencrypted OpenPGP secret key at `build/rpm-signing.asc` (`gpg --batch --passphrase '' --quick-generate-key "test <noreply@github.com>" ed25519 sign 1d`, then `gpg --armor --export-secret-keys > build/rpm-signing.asc`), then run `sh packaging/build-linux-packages.sh "$(python3 findbig.py --version | sed 's/.* v//')" findbig.py dist`. With Docker, `sh packaging/test-linux-packages.sh <version> dist <apk public key> <rpm public key>` installs and runs them.
