"""Publish complete workspace records and exports using a same-directory rename."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def atomic_open(path, *, binary=False, encoding="utf-8"):
    """Leave the previous file intact if serialization, flushing or replacement fails."""
    path = Path(path)
    options = {} if binary else {"encoding": encoding, "newline": ""}
    tmp = NamedTemporaryFile(
        mode="wb" if binary else "w",
        dir=path.parent,
        prefix=".autonomous-flow-",
        suffix=".tmp",
        delete=False,
        **options,
    )
    try:
        with tmp as stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp.name, path)
        # Flush the directory entry where the filesystem supports this operation.
        if hasattr(os, "O_DIRECTORY"):
            try:
                fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            except OSError:
                pass
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def write_text(path, text, *, encoding="utf-8"):
    with atomic_open(path, encoding=encoding) as stream:
        stream.write(text)


def write_json(path, data):
    write_text(path, json.dumps(data, indent=2, allow_nan=False))
