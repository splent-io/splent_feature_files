from splent_framework.repositories.BaseRepository import BaseRepository

from splent_io.splent_feature_files.models import StoredFile


class FileRepository(BaseRepository):
    def __init__(self):
        super().__init__(StoredFile)

    def of(self, item) -> list[StoredFile]:
        return (
            StoredFile.query.filter(StoredFile.about(item))
            .order_by(StoredFile.id)
            .all()
        )

    def uploaded_by(self, user_id: int, words: str = ""):
        """The query of what somebody uploaded, the latest first, with every
        one of ``words`` in its name."""
        theirs = StoredFile.query.filter_by(uploaded_by=user_id)
        for word in words.split():
            theirs = theirs.filter(StoredFile.name.icontains(word, autoescape=True))
        return theirs.order_by(StoredFile.uploaded_at.desc(), StoredFile.id.desc())

    def uploaded_in(self, session, user_id: int):
        """What somebody uploaded, in the session that deletes their account."""
        return session.query(StoredFile).filter_by(uploaded_by=user_id)

    def known_keys(self, keys) -> list[str]:
        """Which of ``keys`` have a row."""
        column = StoredFile.storage_key
        found = self.session.query(column).filter(column.in_(keys))
        return [key for (key,) in found]
