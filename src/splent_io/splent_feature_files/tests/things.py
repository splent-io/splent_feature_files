from splent_framework.db import db


class FilesFolder(db.Model):
    """Something of another feature that has files."""

    id = db.Column(db.Integer, primary_key=True)
    owner = db.Column(db.String(50))
    public = db.Column(db.Boolean, default=False)
    closed = db.Column(db.Boolean, default=False)
