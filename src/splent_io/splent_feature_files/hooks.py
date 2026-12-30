"""``target.page``: the page of a thing calls it with the thing, and whatever
the thing offers is drawn there."""

from flask import render_template
from flask_login import current_user
from splent_framework.hooks.template_hooks import register_template_hook
from splent_framework.targets import target_of

from splent_io.splent_feature_files.limits import OFFER, limits_of
from splent_io.splent_feature_files.services import FilesService


def files_panel(item):
    target = target_of(item)
    if not target.offers(OFFER) or not target.allows("view", current_user):
        return ""
    files = FilesService().of(item)
    editable = target.allows("edit", current_user)
    if not files and not editable:
        return ""
    return render_template(
        "files/_panel.html",
        target=target,
        files=files,
        limits=limits_of(target),
        editable=editable,
    )


register_template_hook("target.page", files_panel, order=50)
