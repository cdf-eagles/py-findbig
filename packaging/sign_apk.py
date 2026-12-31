#!/usr/bin/env python3
"""Sign an unsigned .apk in place over SHA-256.

Usage: sign_apk.py <private-key> <public-key-name> <package.apk>

The private key is an unencrypted RSA key in PEM form. apk looks for the
public key as /etc/apk/keys/<public-key-name>. Needs openssl on PATH.

An unsigned .apk is two gzip streams: the control segment, which holds
.PKGINFO, and the data segment. The signature covers the bytes of the
control segment, and goes in front of both as a third gzip stream that
holds one file, .SIGN.RSA256.<public-key-name>. .PKGINFO holds the
SHA-256 checksum of the data segment.
"""

import gzip
import subprocess
import sys
import tarfile
import zlib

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


def signature_segment(signature, name):
    """Return the gzip stream that holds signature as the file name."""
    info = tarfile.TarInfo(name)
    info.size = len(signature)
    padding = -len(signature) % tarfile.BLOCKSIZE
    segment = info.tobuf(tarfile.USTAR_FORMAT) + signature + bytes(padding)
    return gzip.compress(segment, mtime=0)


def sign(package, private_key, key_name):
    """Return package, the bytes of an unsigned .apk, with a signature."""
    streams = split_streams(package)
    if len(streams) != 2 or first_name(streams[0]) != ".PKGINFO":
        raise ValueError("not an unsigned .apk")
    signature = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", private_key],
        input=streams[0],
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    return signature_segment(signature, f".SIGN.RSA256.{key_name}") + package


def main(args):
    """Sign the package that args name; return the exit status."""
    if len(args) != 3:
        print(
            "usage: sign_apk.py <private-key> <public-key-name> <package.apk>",
            file=sys.stderr,
        )
        return 64
    private_key, key_name, path = args
    try:
        with open(path, "rb") as file:
            package = file.read()
        signed = sign(package, private_key, key_name)
        with open(path, "wb") as file:
            file.write(signed)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"{path}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
