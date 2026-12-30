import mimetypes

from splent_framework.dates import utcnow
from splent_framework.db import db
from splent_framework.services.file_access import safe_content_type
from splent_framework.targets import TargetMixin
from sqlalchemy import event
from sqlalchemy.orm import object_session

from splent_io.splent_feature_files import store
from splent_io.splent_feature_files.limits import OFFER

NAME_LENGTH = 255


class StoredFile(TargetMixin, db.Model):
    """A file of a thing of the product, which its owner answers for. Its
    content is on disk, under ``storage_key`` (store.py)."""

    __tablename__ = "stored_file"
    target_offer = OFFER

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(NAME_LENGTH), nullable=False)
    size = db.Column(db.BigInteger, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    storage_key = db.Column(db.String(32), nullable=False, unique=True)
    #: Who uploaded it, None once the account is gone.
    uploaded_by = db.Column(
        db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), index=True
    )
    uploaded_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def carried_to(self, item):
        return StoredFile(
            name=self.name,
            size=self.size,
            sha256=self.sha256,
            storage_key=store.copy(self.storage_key),
            uploaded_by=self.uploaded_by,
            uploaded_at=self.uploaded_at,
        ).point_at(item)

    def fingerprint(self) -> str:
        return f"{self.sha256} {self.name}"

    @property
    def mimetype(self) -> str:
        return mimetypes.guess_type(self.name)[0] or ""

    @property
    def opens(self) -> bool:
        """Whether a browser shows it, rather than downloading it."""
        return safe_content_type(self.mimetype)[1] == "inline"

    def __repr__(self):
        return f"StoredFile<{self.id}>"


@event.listens_for(StoredFile, "after_delete")
def _take_its_content(mapper, connection, file) -> None:
    """Whoever deletes the row, the thing it belongs to included."""
    store.discard(file.storage_key, object_session(file))
