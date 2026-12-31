#!/bin/sh
#
# Build the .deb, .rpm, and .apk packages of findbig with nFPM. nFPM signs
# the .rpm; sign_apk.py signs the .apk over SHA-256.
#
# Usage: build-linux-packages.sh <version> <findbig.py> <output-dir>
#
# Run from the repository root with nfpm and openssl on PATH, the .apk
# signing key, an RSA private key in PEM form, at build/apk-signing.rsa, and
# the .rpm signing key, an unencrypted OpenPGP private key, at
# build/rpm-signing.asc.

set -eu

if [ "$#" -ne 3 ]; then
    echo "usage: $0 <version> <findbig.py> <output-dir>" >&2
    exit 64
fi

version=$1
script=$2
outdir=$3

case ${version} in
    *[!0-9.]* | '')
        echo "unsupported version: ${version}" >&2
        exit 65
        ;;
    *) ;;
esac

reported=$(python3 "${script}" --version)
if [ "${reported}" != "$(basename "${script}") v${version}" ]; then
    echo "${script} reports '${reported}', not v${version}" >&2
    exit 65
fi

if [ ! -f build/apk-signing.rsa ]; then
    echo "no .apk signing key at build/apk-signing.rsa" >&2
    exit 66
fi

if [ ! -f build/rpm-signing.asc ]; then
    echo "no .rpm signing key at build/rpm-signing.asc" >&2
    exit 66
fi

mkdir -p build/stage "${outdir}"
install -m 0755 "${script}" build/stage/findbig
gzip -9nc docs/findbig.1 > build/stage/findbig.1.gz

for packager in deb rpm; do
    VERSION=${version} nfpm package --packager "${packager}" \
        --config packaging/nfpm.yaml --target "${outdir}/"
done
VERSION=${version} nfpm package --packager apk \
    --config packaging/nfpm.yaml --target build/unsigned.apk
python3 packaging/sign_apk.py < build/unsigned.apk \
    > "${outdir}/findbig_${version}_noarch.apk"
