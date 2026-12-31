# Releases

[CHANGELOG.md](CHANGELOG.md) lists the changes, and [GitHub releases](https://github.com/cdf-eagles/py-findbig/releases) hold the files.

## Verify a download

`SHA256SUMS` covers every other file, and each of those has an attestation of its build provenance. With the files in one directory:

```sh
shasum -a 256 --ignore-missing -c SHA256SUMS
gh attestation verify findbig.py --repo cdf-eagles/py-findbig
```

On Linux, use `sha256sum` in place of `shasum -a 256`.

[`packaging/packages-signing.asc`](packaging/packages-signing.asc) verifies the signature of the `.rpm`. For v0.7.0 to v0.10.0, use the [earlier key](https://github.com/cdf-eagles/packages/blob/main/keys/packages-signing-old.asc).

## Versions

| Branch prefix | Raises |
|---|---|
| `major/` | Major version |
| `feat/` | Minor version |
| `fix/` | Patch version |
| `build/`, `ignore/`, and `dependabot/` | Nothing; ships with the next release |

## Make a release

1. Run `scripts/next-version.sh`, which proposes the version from the pull requests merged since the last release and prints the tag commands. It needs the GitHub command-line tool, `gh`.
2. If `__version__` in `findbig.py` differs, raise it in a `build/` pull request, with its changelog lines and the version in the help block of [docs/usage.md](docs/usage.md).
3. Push the signed `vX.Y.Z-rc.N` tag on that `main` commit. The workflow refuses a tag that is not annotated, verified as signed, on `main`, and equal to `__version__`. It then tests the script, builds, signs, and tests the packages, and publishes a pre-release.
4. Check the pre-release's `findbig.py` and four packages (`.deb`, `.rpm`, `.apk`, and FreeBSD `.pkg`), then push the signed `vX.Y.Z` tag on the same commit. The workflow publishes the candidate's own files after checking their checksums and attestations.
5. Merge the two pull requests the workflow opens, each once its own checks pass. Until then Homebrew and the package repository do not offer the release:
   * [homebrew-tap](https://github.com/cdf-eagles/homebrew-tap): points the formula at the release's source archive (`scripts/update-homebrew-formula.sh`)
   * [packages](https://github.com/cdf-eagles/packages): adds the four packages to `sources/py-findbig.txt` (`scripts/update-package-repository.sh`)

## Secrets and variables

| Name | Holds |
|---|---|
| `APK_SIGNING_KEY` (secret) | The key that signs the `.apk`. It must match `packaging/alpine/py-findbig.rsa.pub`, or the release fails |
| `PACKAGES_SIGNING_KEY` (secret) | The OpenPGP key that signs the `.rpm`. It must match `packaging/packages-signing.asc`, or the release fails |
| `HOMEBREW_TAP_APP_CLIENT_ID` (variable) and `HOMEBREW_TAP_APP_PRIVATE_KEY` (secret) | The GitHub App that opens the pull request on `homebrew-tap`, installed only there |
| `PACKAGES_APP_CLIENT_ID` (variable) and `PACKAGES_APP_PRIVATE_KEY` (secret) | The GitHub App that opens the pull request on `packages`, installed only there |

Each app needs write access to contents and pull requests.
