"""The content of the files, on disk, each under a random key.

    storage/files/private/objects/ab/ab12...   a file
    storage/files/private/trash/<when>-ab12... one that was deleted

The key says neither whose file it is nor what it is called: that is in its
row, so moving or renaming never touches the disk.
"""

import hashlib
import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from splent_framework.db import db
from splent_framework.storage import feature_storage

from splent_io.splent_feature_files.pending import after_transaction

OBJECTS = "objects"
TRASH = "trash"
CHUNK = 64 * 1024
KEY = re.compile(r"^[0-9a-f]{32}$")
_STAMP = "%Y%m%dT%H%M%S"
#: How long a file without a row is left alone: its upload may be under way.
GRACE_SECONDS = 24 * 3600


class TooLarge(ValueError):
    """The content is over the limit."""


@dataclass(frozen=True)
class Stored:
    key: str
    size: int
    sha256: str


def storage():
    return feature_storage(__name__)


def path_of(key: str) -> str:
    if not KEY.match(key or ""):
        raise ValueError(f"Not the key of a file: {key!r}")
    return storage().path(OBJECTS, key[:2], key)


def write(stream, limit: int | None = None) -> Stored:
    """Keep what ``stream`` has. Undoing the transaction takes it away.
    TooLarge, with nothing kept, past ``limit`` bytes."""
    key = secrets.token_hex(16)
    digest, size = hashlib.sha256(), 0
    with storage().temp() as folder:
        part = os.path.join(folder, key)
        with open(part, "wb") as target:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if limit is not None and size > limit:
                    raise TooLarge()
                digest.update(chunk)
                target.write(chunk)
        path = path_of(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.replace(part, path)
    after_transaction(db.session(), rollback=lambda: _remove(path))
    return Stored(key, size, digest.hexdigest())


def copy(key: str) -> str:
    """The same content under another key, which it answers. Undoing the
    transaction takes it away."""
    new = secrets.token_hex(16)
    path = path_of(new)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    after_transaction(db.session(), rollback=lambda: _remove(path))
    try:
        # Nothing writes over a file, so two names of the same one will do.
        os.link(path_of(key), path)
        os.utime(path)  # new to the sweep
    except FileNotFoundError:
        raise
    except OSError:
        shutil.copyfile(path_of(key), path)
    return new


def discard(key: str, session) -> None:
    """To the trash, once the transaction of ``session`` is committed."""
    path_of(key)
    after_transaction(session, commit=lambda: _to_trash(key))


def _to_trash(key: str) -> None:
    path = path_of(key)
    if os.path.exists(path):
        name = f"{datetime.now(UTC).strftime(_STAMP)}-{key}"
        os.replace(path, os.path.join(storage().ensure(TRASH), name))


def _remove(path: str) -> None:
    if os.path.exists(path):
        os.remove(path)


def sweep(known, trash_days: int, dry_run: bool = False) -> dict:
    """Delete what has been in the trash ``trash_days`` days, and send there
    the files no row has. ``known(keys)`` answers which of them have one."""
    before = datetime.now(UTC) - timedelta(days=trash_days)
    trash = storage().path(TRASH)
    expired = [name for name in _names(trash) if _thrown_away(name, before)]
    lost = []
    objects = storage().path(OBJECTS)
    for shelf in _names(objects):
        folder = os.path.join(objects, shelf)
        old = [
            name
            for name in _names(folder)
            if KEY.match(name)
            and os.path.getmtime(os.path.join(folder, name))
            < time.time() - GRACE_SECONDS
        ]
        if old:
            lost += sorted(set(old) - set(known(old)))
    if not dry_run:
        for name in expired:
            _remove(os.path.join(trash, name))
        for key in lost:
            _to_trash(key)
        storage().sweep_temporaries(GRACE_SECONDS)
    return {"expired": len(expired), "lost": len(lost)}


def _names(folder: str) -> list[str]:
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def _thrown_away(name: str, before: datetime) -> bool:
    try:
        when = datetime.strptime(name.split("-")[0], _STAMP).replace(tzinfo=UTC)
    except ValueError:
        return False
    return when <= before
