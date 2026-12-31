#!/usr/bin/env python3
"""Sign an unsigned .apk over SHA-256.

Usage: sign_apk.py < unsigned.apk > signed.apk

Run from the repository root with openssl on PATH and the signing key, an
unencrypted RSA private key in PEM form, at build/apk-signing.rsa. apk
looks for the public key as /etc/apk/keys/py-findbig.rsa.pub.

An unsigned .apk is two gzip streams: the control segment, which holds
.PKGINFO, and the data segment. The signature covers the bytes of the
control segment, and goes in front of both as a third gzip stream that
holds one file, .SIGN.RSA256.py-findbig.rsa.pub. .PKGINFO holds the
SHA-256 checksum of the data segment.
"""

import gzip
import subprocess
import sys
import tarfile
import zlib

PRIVATE_KEY = "build/apk-signing.rsa"
SIGNATURE_NAME = ".SIGN.RSA256.py-findbig.rsa.pub"
GZIP_WBITS = 31


def split_streams(data):
    """Return the gzip streams that data is made of, still compressed."""
    streams = []
    while data:
        stream = zlib.decompressobj(GZIP_WBITS)
        try:
            stream.decompress(data)
        except zlib.error as error:
            raise ValueError(f"not a gzip stream: {error}") from error
        if not stream.eof:
            raise ValueError("the last gzip stream is cut short")
        size = len(data) - len(stream.unused_data)
        streams.append(data[:size])
        data = data[size:]
    return streams


def first_name(stream):
    """Return the name of the first file in a compressed tar segment."""
    header = gzip.decompress(stream)[: tarfile.BLOCKSIZE]
    return header[:100].rstrip(b"\0").decode("utf-8", "replace")


def signature_segment(signature):
    """Return the gzip stream that holds the signature's file."""
    info = tarfile.TarInfo(SIGNATURE_NAME)
    info.size = len(signature)
    padding = -len(signature) % tarfile.BLOCKSIZE
    segment = info.tobuf(tarfile.USTAR_FORMAT) + signature + bytes(padding)
    return gzip.compress(segment, mtime=0)


def sign(package):
    """Return package, the bytes of an unsigned .apk, with a signature."""
    streams = split_streams(package)
    if len(streams) != 2 or first_name(streams[0]) != ".PKGINFO":
        raise ValueError("not an unsigned .apk")
    signature = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", PRIVATE_KEY],
        input=streams[0],
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    return signature_segment(signature) + package


def main():
    """Sign the package on standard input; return the exit status."""
    try:
        signed = sign(sys.stdin.buffer.read())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"sign_apk.py: {error}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(signed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
