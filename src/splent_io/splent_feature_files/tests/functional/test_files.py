"""The files of a thing: its owner decides, and the disk follows the database."""

import io
import json
import os
import threading
import time

import pytest
from splent_framework.db import db
from splent_framework.helpers.test_helpers_auth import login
from splent_framework.targets import carry_targets, contents_of, fingerprints

from splent_io.splent_feature_auth.account_data import export_account
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_files import store
from splent_io.splent_feature_files.models import StoredFile
from splent_io.splent_feature_files.services import FileRefused, FilesService
from splent_io.splent_feature_files.tests.things import FilesFolder


def _as(client, name):
    client.get("/logout")
    login(client, f"{name}@us.es", "test1234")


def _send(client, folder, content=b"hello", name="a.pdf"):
    return client.post(
        f"/attachments/test_folder/{folder}",
        data={"file": (io.BytesIO(content), name)},
        follow_redirects=True,
    )


def _page(client, folder):
    return client.get(f"/test-folders/{folder}").get_data(as_text=True)


def _said(client):
    with client.session_transaction() as session:
        return " ".join(text for _, text in session.pop("_flashes", []))


def _files(client):
    with client.application.app_context():
        return [
            (f.id, f.name, store.path_of(f.storage_key))
            for f in StoredFile.query.order_by(StoredFile.id)
        ]


def _on_disk(storage, folder="objects"):
    return sorted(p.name for p in (storage / folder).rglob("*") if p.is_file())


def _change(client, folder, **values):
    with client.application.app_context():
        for key, value in values.items():
            setattr(db.session.get(FilesFolder, folder), key, value)
        db.session.commit()


# -- who may ------------------------------------------------------------------


def test_the_owner_uploads_reads_and_removes(test_client, folder, storage):
    _as(test_client, "ada")
    assert _send(test_client, folder).status_code == 200
    assert "a.pdf added" in _said(test_client)
    [(id, name, path)] = _files(test_client)
    assert name == "a.pdf" and name in _page(test_client, folder)

    answer = test_client.get(f"/attachments/{id}")
    assert answer.data == b"hello" and answer.mimetype == "application/pdf"
    assert answer.headers["Content-Disposition"].startswith("inline")
    assert "no-store" in answer.headers["Cache-Control"]
    answer = test_client.get(f"/attachments/{id}?download=1")
    assert answer.headers["Content-Disposition"].startswith("attachment")

    test_client.post(f"/attachments/{id}/delete")
    assert _files(test_client) == [] and not os.path.exists(path)
    assert len(_on_disk(storage, "trash")) == 1


def test_nobody_else_gets_in(test_client, folder):
    _as(test_client, "ada")
    _send(test_client, folder)
    [(id, _, _)] = _files(test_client)

    _as(test_client, "bob")
    assert test_client.get(f"/attachments/{id}").status_code == 404
    assert _send(test_client, folder).status_code == 404
    assert test_client.post(f"/attachments/{id}/delete").status_code == 404
    assert _page(test_client, folder) == ""

    test_client.get("/logout")
    there = test_client.get(f"/attachments/{id}")
    not_there = test_client.get("/attachments/99999")
    assert there.status_code == not_there.status_code != 200
    assert len(_files(test_client)) == 1


def test_whoever_only_sees_does_not_change(test_client, folder):
    _as(test_client, "ada")
    _send(test_client, folder)
    [(id, _, _)] = _files(test_client)
    _change(test_client, folder, public=True, closed=True)

    for name in ("bob", "ada"):
        _as(test_client, name)
        assert test_client.get(f"/attachments/{id}").status_code == 200
        assert _send(test_client, folder, b"other").status_code == 403
        assert test_client.post(f"/attachments/{id}/delete").status_code == 403
        page = _page(test_client, folder)
        assert "a.pdf" in page and "<form" not in page

    test_client.get("/logout")
    assert test_client.get(f"/attachments/{id}").status_code == 200


def test_what_offers_no_files_has_none(test_client, folder):
    _as(test_client, "ada")
    assert test_client.post("/attachments/user/1").status_code == 404
    assert test_client.post("/attachments/nothing/1").status_code == 404
    assert test_client.post("/attachments/test_folder/999").status_code == 404


def test_a_page_is_downloaded_and_never_run(test_client, folder):
    _as(test_client, "ada")
    _send(test_client, folder, b"<script>1</script>", "x.html")
    [(id, _, _)] = _files(test_client)
    answer = test_client.get(f"/attachments/{id}")
    assert answer.mimetype == "application/octet-stream"
    assert answer.headers["Content-Disposition"].startswith("attachment")
    assert answer.headers["X-Content-Type-Options"] == "nosniff"


# -- which ones ---------------------------------------------------------------


@pytest.mark.parametrize(
    "asked, content, name, said",
    [
        ({"extensions": ["pdf"]}, b"x", "a.exe", "not of a type taken here: .pdf"),
        ({"extensions": ["exe"]}, b"x", "a.exe", "No file is taken here"),
        ({"max_size": 3}, b"four", "a.pdf", "too large. The limit is 3 bytes"),
        ({"max_files": 0}, b"x", "a.pdf", "has been reached: 0"),
        ({}, b"", "a.pdf", "is empty"),
        ({}, b"x" * 2000, "a.pdf", "The limit is 1000 bytes"),
        ({"max_size": "5M"}, b"x" * 2000, "a.pdf", "The limit is 1000 bytes"),
        ({}, b"x", "n" * 252 + ".pdf", "too long"),
    ],
)
def test_a_refusal_says_why_and_leaves_nothing(
    test_client, folder, storage, terms, monkeypatch, asked, content, name, said
):
    config = test_client.application.config
    monkeypatch.setitem(config, "FILES_MAX_SIZE", 1000)
    monkeypatch.setitem(config, "FILES_EXTENSIONS", ["pdf", ".odt"])
    terms.update(asked)
    _as(test_client, "ada")
    _send(test_client, folder, content, name)
    assert said in _said(test_client)
    assert _files(test_client) == [] and _on_disk(storage) == []


def test_a_term_that_is_not_one_is_said(test_client, folder, terms):
    terms["max_sise"] = "1M"
    with test_client.application.app_context():
        with pytest.raises(ValueError, match="'max_sise'"):
            FilesService().attach(
                db.session.get(FilesFolder, folder), io.BytesIO(b"x"), "a.pdf"
            )


def test_a_file_larger_than_the_other_requests_gets_in(
    test_client, folder, monkeypatch
):
    config = test_client.application.config
    monkeypatch.setitem(config, "MAX_CONTENT_LENGTH", 1000)
    monkeypatch.setitem(config, "FILES_MAX_SIZE", 5000)
    monkeypatch.setattr(
        "splent_io.splent_feature_files.routes.from_environment", lambda key: False
    )
    _as(test_client, "ada")
    _send(test_client, folder, b"x" * 4000)
    assert len(_files(test_client)) == 1
    monkeypatch.setattr("splent_io.splent_feature_files.routes.REQUEST_MARGIN", 0)
    _said(test_client)
    _send(test_client, folder, b"y" * 9000, "b.pdf")
    assert "too large" in _said(test_client)
    assert len(_files(test_client)) == 1


def test_names(test_client, folder):
    _as(test_client, "ada")
    _send(test_client, folder, b"1", "../../etc/informe\u202e.pdf")
    _send(test_client, folder, b"1", "informe.pdf")
    _send(test_client, folder, b"2", "informe.pdf")
    _send(test_client, folder, b"3", "informe.pdf")
    names = [name for _, name, _ in _files(test_client)]
    assert names == ["informe.pdf", "informe (2).pdf", "informe (3).pdf"]


# -- the disk follows the database --------------------------------------------


def test_the_files_go_with_the_thing(test_client, folder, storage):
    _as(test_client, "ada")
    _send(test_client, folder, b"1", "a.pdf")
    _send(test_client, folder, b"2", "b.pdf")
    with test_client.application.app_context():
        db.session.delete(db.session.get(FilesFolder, folder))
        db.session.flush()
        assert len(_on_disk(storage)) == 2
        db.session.rollback()
        assert len(_on_disk(storage)) == 2 and StoredFile.query.count() == 2
        db.session.delete(db.session.get(FilesFolder, folder))
        db.session.commit()
        assert StoredFile.query.count() == 0
    assert _on_disk(storage) == [] and len(_on_disk(storage, "trash")) == 2


def test_what_is_not_committed_is_not_kept(test_client, folder, storage):
    def attach(content):
        item = db.session.get(FilesFolder, folder)
        return FilesService().attach(item, io.BytesIO(content), "a.pdf")

    with test_client.application.app_context():
        attach(b"1")
        assert len(_on_disk(storage)) == 1
        db.session.rollback()
        assert _on_disk(storage) == []

        attach(b"1")
        db.session.remove()
        assert _on_disk(storage) == []

        kept = attach(b"1").storage_key
        savepoint = db.session.begin_nested()
        attach(b"2")
        savepoint.rollback()
        assert _on_disk(storage) == [kept]
        with db.session.begin_nested():
            second = attach(b"3").storage_key
        db.session.commit()
        assert _on_disk(storage) == sorted([kept, second])


def test_a_deletion_undone_in_a_savepoint_keeps_the_file(test_client, folder, storage):
    with test_client.application.app_context():
        item = db.session.get(FilesFolder, folder)
        file = FilesService().attach(item, io.BytesIO(b"1"), "a.pdf")
        db.session.commit()
        savepoint = db.session.begin_nested()
        db.session.delete(file)
        db.session.flush()
        savepoint.rollback()
        db.session.commit()
        assert StoredFile.query.count() == 1 and len(_on_disk(storage)) == 1


def test_nothing_is_final_until_the_whole_transaction_is(test_client, folder, storage):
    with test_client.application.app_context():
        item = db.session.get(FilesFolder, folder)
        file = FilesService().attach(item, io.BytesIO(b"1"), "a.pdf")
        db.session.commit()
        kept = file.storage_key
        with db.session.begin_nested():
            db.session.delete(file)
        with db.session.begin_nested():
            FilesService().attach(item, io.BytesIO(b"2"), "b.pdf")
        db.session.rollback()
        assert _on_disk(storage) == [kept] and _on_disk(storage, "trash") == []


def test_a_new_version_takes_the_files_and_the_old_one_keeps_them(
    test_client, folder, storage
):
    with test_client.application.app_context():
        old, new = db.session.get(FilesFolder, folder), FilesFolder(owner="ada@us.es")
        db.session.add(new)
        files = FilesService()
        file = files.attach(old, io.BytesIO(b"1"), "a.pdf")
        db.session.commit()
        carry_targets(old, new)
        db.session.rollback()
        assert _on_disk(storage) == [file.storage_key]

        db.session.add(new)
        db.session.flush()
        carry_targets(old, new)
        db.session.commit()
        assert fingerprints(old) == fingerprints(new) != []
        assert len(_on_disk(storage)) == 2
        db.session.delete(old)
        db.session.commit()
        [left] = files.of(new)
        with open(store.path_of(left.storage_key), "rb") as content:
            assert content.read() == b"1"


def test_what_was_closed_meanwhile_keeps_its_file(test_client, folder):
    with test_client.application.app_context():
        user = User.query.filter_by(email="ada@us.es").one()
        item = db.session.get(FilesFolder, folder)
        file = FilesService().attach(item, io.BytesIO(b"1"), "a.pdf")
        item.closed = True
        db.session.commit()
        with pytest.raises(FileRefused, match="no longer"):
            FilesService().remove(file, user)
        assert StoredFile.query.count() == 1


def test_an_account_that_goes_leaves_its_files(test_client, folder):
    _as(test_client, "ada")
    _send(test_client, folder)
    from splent_framework.signals.registry import get_signal

    with test_client.application.app_context():
        user = User.query.filter_by(email="ada@us.es").one()
        assert StoredFile.query.one().uploaded_by == user.id
        get_signal("user-deleting").send(None, user=user, session=db.session)
        db.session.delete(user)
        db.session.commit()
        assert StoredFile.query.one().uploaded_by is None


def test_the_sweep(test_client, folder, storage):
    _as(test_client, "ada")
    _send(test_client, folder, b"1", "kept.pdf")
    _send(test_client, folder, b"2", "gone.pdf")
    test_client.post(f"/attachments/{_files(test_client)[1][0]}/delete")
    lost = storage / "objects" / "ab" / ("ab" + "0" * 30)
    recent = storage / "objects" / "cd" / ("cd" + "0" * 30)
    for path in (lost, recent):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    kept = _files(test_client)[0][2]
    for path in (lost, kept):
        os.utime(path, (time.time() - 90000,) * 2)

    with test_client.application.app_context():
        sweep = FilesService().sweep
        assert sweep(30) == {"expired": 0, "lost": 1}
        assert os.path.exists(kept) and recent.exists() and not lost.exists()
        assert sweep(0, dry_run=True)["expired"] == 2
        assert len(_on_disk(storage, "trash")) == 2
        assert sweep(0) == {"expired": 2, "lost": 0}
    assert _on_disk(storage, "trash") == []


def test_two_at_once_do_not_pass_the_limit(test_client, folder, terms):
    terms["max_files"] = 3
    app, refused = test_client.application, []

    def send(number):
        with app.app_context():
            from splent_framework.targets import resolve_target

            user = User.query.filter_by(email="ada@us.es").one()
            target = resolve_target("test_folder", folder)
            content = io.BytesIO(str(number).encode())
            try:
                FilesService().upload(target, content, "a.pdf", user)
            except FileRefused as why:
                refused.append(str(why))

    threads = [threading.Thread(target=send, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(refused) == 5
    names = [name for _, name, _ in _files(test_client)]
    assert names == ["a.pdf", "a (2).pdf", "a (3).pdf"]


# -- everything of somebody ----------------------------------------------------


def test_what_each_one_uploaded(test_client, folder):
    _as(test_client, "ada")
    assert "You have not uploaded" in test_client.get("/attachments").text
    _send(test_client, folder, name="Minutes_1.pdf")
    _send(test_client, folder, b"other", name="photo.png")
    page = test_client.get("/attachments").text
    assert "Minutes_1.pdf" in page and "photo.png" in page
    assert f"Folder {folder}" in page and f"/test-folders/{folder}" in page
    page = test_client.get("/attachments?q=es_1").text
    assert "Minutes_1.pdf" in page and "photo.png" not in page
    # Of what they no longer see, nothing but that it is theirs.
    _change(test_client, folder, owner="bob@us.es", public=False)
    page = test_client.get("/attachments").text
    assert "photo.png" in page and f"Folder {folder}" not in page
    assert "download=1" not in page
    _as(test_client, "bob")
    assert "photo.png" not in test_client.get("/attachments").text


def test_what_a_download_takes(test_client, folder):
    _as(test_client, "ada")
    _send(test_client, folder)
    with test_client.application.app_context():
        [(name, path)] = contents_of(db.session.get(FilesFolder, folder))
        assert name == "a.pdf" and path.read_bytes() == b"hello"


def _export(client, email):
    """What the account of ``email`` downloads, once it is JSON."""
    with client.application.app_context():
        user = User.query.filter_by(email=email).one()
        return json.loads(json.dumps(export_account(user)))


def test_the_export_has_what_they_uploaded(test_client, folder, storage):
    _as(test_client, "ada")
    _send(test_client, folder)
    [mine] = _export(test_client, "ada@us.es")["files"]
    assert (mine["name"], mine["size"]) == ("a.pdf", 5)
    assert "storage_key" not in mine
