from splent_framework.fixtures.fixtures import *  # noqa: F401,F403

import pytest
from flask import render_template_string
from splent_framework.db import db
from splent_framework.targets import register_target
from splent_framework.targets.registry import _kinds
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_files.tests.things import FilesFolder

PAGE = """{% for hook in get_template_hooks("target.page") %}{{ hook(item) }}{% endfor %}"""


def _mine(folder, user):
    return user.is_authenticated and user.email == folder.owner


@pytest.fixture(scope="session", autouse=True)
def folder_page(test_app):
    @test_app.route("/test-folders/<int:id>")
    def test_folder(id):
        return render_template_string(PAGE, item=db.session.get(FilesFolder, id))


@pytest.fixture(autouse=True)
def in_english(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "BABEL_SUPPORTED_LOCALES", ["en"])
    monkeypatch.setitem(test_app.config, "BABEL_DEFAULT_LOCALE", "en")


@pytest.fixture(autouse=True)
def storage(test_app, monkeypatch, tmp_path):
    monkeypatch.setitem(test_app.config, "SPLENT_STORAGE_DIR", str(tmp_path))
    return tmp_path / "files" / "private"


@pytest.fixture(autouse=True)
def terms():
    """The terms of a folder, for the test to change."""
    terms = {}
    before = dict(_kinds)
    register_target(
        "test_folder",
        FilesFolder,
        label="Folder",
        title=lambda f: f"Folder {f.id}",
        url=lambda f: f"/test-folders/{f.id}",
        allows={
            "view": lambda f, user: f.public or _mine(f, user),
            "edit": lambda f, user: _mine(f, user) and not f.closed,
        },
        offers={"files": lambda f: terms},
    )
    yield terms
    _kinds.clear()
    _kinds.update(before)


@pytest.fixture
def folder(test_client):
    """The folder of ada@us.es, with the accounts ada and bob. Its id."""
    with test_client.application.app_context():
        for email in ("ada@us.es", "bob@us.es"):
            user = User(email=email, active=True, role="user")
            user.set_password("test1234")
            db.session.add(user)
        made = FilesFolder(owner="ada@us.es")
        db.session.add(made)
        db.session.commit()
        return made.id
