import os
import unicodedata

from flask_babel import gettext as _
from splent_framework.audit import record_event
from splent_framework.db import db
from splent_framework.sizes import format_size
from splent_framework.targets import changing, target_of

from splent_io.splent_feature_files import store
from splent_io.splent_feature_files.limits import OFFER, limits_of
from splent_io.splent_feature_files.models import NAME_LENGTH, StoredFile


class FileRefused(ValueError):
    """A file that is not taken, with the reason in words for its sender."""


class FilesService:
    """The files of anything that offers ``files``."""

    FileRefused = FileRefused

    def of(self, item) -> list[StoredFile]:
        """The files of ``item``, the oldest first."""
        return (
            StoredFile.query.filter(StoredFile.about(item))
            .order_by(StoredFile.id)
            .all()
        )

    @staticmethod
    def uploaded_by(user, words: str = ""):
        """The query of what ``user`` uploaded, the latest first, with
        ``words`` in its name."""
        theirs = StoredFile.query.filter_by(uploaded_by=user.id)
        for word in words.split():
            theirs = theirs.filter(StoredFile.name.icontains(word, autoescape=True))
        return theirs.order_by(StoredFile.uploaded_at.desc(), StoredFile.id.desc())

    def attach(self, item, stream, filename: str, user=None) -> StoredFile:
        """Give ``item`` a file, in the caller's transaction, whoever asks.

        The same file twice is one. Another with the same name gets a number.
        FileRefused when the item does not take it."""
        limits = limits_of(target_of(item))
        name = clean_name(filename)
        if not name:
            raise FileRefused(_("The file has no name."))
        if len(name) > NAME_LENGTH:
            raise FileRefused(_("The name of the file is too long."))
        if not limits.takes(name):
            raise FileRefused(_not_taken(name, limits))
        try:
            stored = store.write(stream, limits.max_size)
        except store.TooLarge:
            raise FileRefused(too_large(name, limits.max_size)) from None
        try:
            return self._keep(item, name, stored, limits, user)
        except FileRefused:
            store.discard(stored.key, db.session())
            raise

    def _keep(self, item, name, stored, limits, user) -> StoredFile:
        if not stored.size:
            raise FileRefused(_("%(name)s is empty.", name=name))
        files = self.of(item)
        for file in files:
            if (file.name, file.sha256) == (name, stored.sha256):
                store.discard(stored.key, db.session())
                return file
        if len(files) >= limits.max_files:
            raise FileRefused(
                _(
                    "The limit of files has been reached: %(count)s.",
                    count=limits.max_files,
                )
            )
        file = StoredFile(
            name=_free_name(name, {file.name for file in files}),
            size=stored.size,
            sha256=stored.sha256,
            storage_key=stored.key,
            uploaded_by=user.id if user else None,
        ).point_at(item)
        db.session.add(file)
        db.session.flush()
        return file

    def upload(self, target, stream, filename: str, user) -> StoredFile:
        """``attach`` for a person, one at a time for each thing, and saved.
        Whether they may is asked when their turn comes, so nothing gets in
        while the thing is being closed."""
        with changing(target.key, target.id) as target:
            _still_open(target, user)
            try:
                file = self.attach(target.item, stream, filename, user)
                self._record("file.added", file)
                db.session.commit()
            except Exception:
                db.session.rollback()
                raise
        return file

    def remove(self, file: StoredFile, user) -> None:
        """For a person, in the same queue as ``upload``."""
        id = file.id
        with changing(file.target_type, file.target_id) as target:
            _still_open(target, user)
            file = db.session.get(StoredFile, id)
            if file is not None:
                self._record("file.removed", file)
                db.session.delete(file)
                db.session.commit()

    @staticmethod
    def _record(action, file) -> None:
        record_event(
            action,
            target_type=file.target_type,
            target_id=file.target_id,
            data={"file": file.id, "name": file.name, "sha256": file.sha256},
            session=db.session(),
        )

    @staticmethod
    def sweep(trash_days: int, dry_run: bool = False) -> dict:
        def known(keys):
            column = StoredFile.storage_key
            return [key for (key,) in db.session.query(column).filter(column.in_(keys))]

        return store.sweep(known, trash_days, dry_run)

    @staticmethod
    def export(user) -> list[dict]:
        """What files somebody uploaded, not what is in them."""
        return [
            {
                "name": file.name,
                "size": file.size,
                "sha256": file.sha256,
                "uploaded_at": file.uploaded_at,
                "of": file.target and file.target.title,
            }
            for file in FilesService.uploaded_by(user)
        ]


def _still_open(target, user) -> None:
    if target is None or not target.allows("edit", user):
        raise FileRefused(_("Its files can no longer be changed."))


def clean_name(filename) -> str:
    """The name without its folders, nor the characters that make it lie."""
    name = os.path.basename(str(filename or "").replace("\\", "/"))
    name = unicodedata.normalize("NFC", name)
    name = "".join(c for c in name if not unicodedata.category(c).startswith("C"))
    name = name.strip()
    return "" if name in (".", "..") else name


def too_large(name: str, limit: int) -> str:
    return _(
        "%(name)s is too large. The limit is %(size)s.",
        name=name,
        size=format_size(limit),
    )


def _not_taken(name, limits) -> str:
    if not limits.extensions:
        return _("No file is taken here.")
    return _(
        "%(name)s is not of a type taken here: %(types)s.",
        name=name,
        types=", ".join(limits.extensions),
    )


def _free_name(name: str, taken: set[str]) -> str:
    """``report.pdf``, or ``report (2).pdf`` when it is taken."""
    stem, extension = os.path.splitext(name)
    free, number = name, 1
    while free in taken:
        number += 1
        tail = f" ({number}){extension}"
        free = stem[: NAME_LENGTH - len(tail)] + tail
    return free


__all__ = ["OFFER", "FileRefused", "FilesService", "clean_name", "too_large"]
