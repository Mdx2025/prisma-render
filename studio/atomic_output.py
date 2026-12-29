"""Publish complete files with a non-replacing link on the same filesystem."""

import os
import re
from uuid import uuid4


def staged(name):
    # Reserved for uncommitted output, never a frame, receipt or manifest.
    return re.fullmatch(r"\.prisma-[0-9a-f]{32}\.part", name) is not None


def write_once(dest, data):
    # If killed before unlink, only a reserved .part file survives. Readers
    # never promote it, even if the bytes look like a valid PNG or JSON.
    pending = dest.with_name(f".prisma-{uuid4().hex}.part")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    fd = os.open(pending, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.link(pending, dest)
    finally:
        pending.unlink()
