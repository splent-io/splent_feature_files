"""Uploading, reading and removing a file. Whoever owns the thing it belongs
to says who may: ``view`` to read it, ``edit`` to add or remove."""

from flask import abort, current_app, flash, redirect, render_template, request
from flask_babel import gettext as _
from flask_login import current_user, login_required
from splent_framework.configuration.layers import from_environment
from splent_framework.db import db
from splent_framework.services.file_access import send_protected_file
from splent_framework.services.service_locator import service_proxy
from splent_framework.pages import page_of
from splent_framework.targets import resolve_target, resolve_targets

from splent_io.splent_feature_files import files_bp, store
from splent_io.splent_feature_files.limits import (
    OFFER,
    REQUEST_MARGIN,
    product_limits,
)
from splent_io.splent_feature_files.models import StoredFile
from splent_io.splent_feature_files.services import FileRefused, too_large

files = service_proxy("FilesService")


def _target_or_abort(key, id, action="view"):
    """What ``key`` and ``id`` name. Who may not see it is told it is not
    there."""
    target = resolve_target(key, id)
    if target is None or not target.offers(OFFER):
        abort(404)
    if not target.allows("view", current_user):
        abort(404)
    if not target.allows(action, current_user):
        abort(403)
    return target


def _back_to(target):
    return redirect(target.url or f"{request.script_root}/")


@files_bp.route("/attachments/<key>/<int:item_id>", methods=["POST"])
@login_required
def upload(key, item_id):
    target = _target_or_abort(key, item_id, "edit")
    sent = request.files.get("file")
    if not sent or not sent.filename:
        flash(_("Choose a file first."), "warning")
        return _back_to(target)
    user = current_user._get_current_object()
    try:
        file = files.upload(target, sent.stream, sent.filename, user)
        flash(_("%(name)s added.", name=file.name), "success")
    except FileRefused as refused:
        flash(str(refused), "danger")
    return _back_to(_target_or_abort(key, item_id))


@files_bp.route("/attachments", methods=["GET"])
@login_required
def mine():
    """What each one uploaded, wherever it is."""
    words = request.args.get("q", "").strip()[:100]
    page = page_of(files.uploaded_by(current_user, words))
    targets = resolve_targets((f.target_type, f.target_id) for f in page.items)
    rows = []
    for file in page.items:
        target = targets.get((file.target_type, file.target_id))
        # Of a thing they no longer see, only that it is theirs.
        seen = target if target and target.allows("view", current_user) else None
        rows.append((file, seen))
    return render_template("files/mine.html", page=page, rows=rows, words=words)


@files_bp.route("/attachments/<int:file_id>", methods=["GET"])
def read(file_id):
    file = db.session.get(StoredFile, file_id)
    target = file and file.target
    if target is None or not target.allows("view", current_user):
        # The same for a file that is not there, which this does not tell.
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        abort(404)
    return send_protected_file(
        store.path_of(file.storage_key),
        store.storage().private_dir,
        "" if "download" in request.args else file.mimetype,
        file.name,
    )


@files_bp.route("/attachments/<int:file_id>/delete", methods=["POST"])
@login_required
def delete(file_id):
    file = db.get_or_404(StoredFile, file_id)
    target = _target_or_abort(file.target_type, file.target_id, "edit")
    name = file.name
    try:
        files.remove(file, current_user._get_current_object())
        flash(_("%(name)s removed.", name=name), "success")
    except FileRefused as refused:
        flash(str(refused), "danger")
    return _back_to(target)


def cap_the_upload():
    """An upload carries as much as the largest file of the product, whatever
    the limit of the other requests. A MAX_CONTENT_LENGTH of the environment
    is the deployment's choice, and stays."""
    if request.endpoint != "files.upload" or from_environment("MAX_CONTENT_LENGTH"):
        return
    limit = product_limits().max_size
    request.max_content_length = None if limit is None else limit + REQUEST_MARGIN


@files_bp.errorhandler(413)
def _too_large(error):
    """Told on the page of the thing, as any other refusal."""
    limit = product_limits().max_size
    if request.endpoint != "files.upload" or limit is None:
        return error
    args = request.view_args
    target = _target_or_abort(args["key"], args["item_id"], "edit")
    flash(too_large(_("The file"), limit), "danger")
    return _back_to(target)
