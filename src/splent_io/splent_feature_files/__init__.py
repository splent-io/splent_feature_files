"""files: the files of anything in the product.

A thing that offers ``files`` (``register_target``) has them, and its owner
says who sees them, who changes them and which it takes. This feature knows
none of its owners, and none of them knows it.
"""

from pathlib import Path

from flask_babel import lazy_gettext as _l
from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.nav.menu_registry import register_menu_item
from splent_framework.optional import optional_module
from splent_framework.services.service_locator import register_service
from splent_framework.targets import register_content, target_of

from splent_io.splent_feature_files import store
from splent_io.splent_feature_files.limits import OFFER
from splent_io.splent_feature_files.services import FilesService

files_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_io.splent_feature_files.routes import cap_the_upload

    register_service(app, "FilesService", FilesService)
    register_content(_held)
    register_menu_item(
        "files_mine",
        _l("My files"),
        endpoint="files.mine",
        icon="folder",
        section="main",
        order=45,
    )
    # Before CSRF's check, which reads the form: the framework adds it after
    # the features.
    app.before_request(cap_the_upload)
    account_data = optional_module("splent_io.splent_feature_auth.account_data")
    if account_data is not None:
        account_data.register_account_exporter("files", FilesService().export)


def _held(item):
    """What a download of ``item`` takes from here."""
    if not target_of(item).offers(OFFER):
        return []
    return [
        (f.name, Path(store.path_of(f.storage_key))) for f in FilesService().of(item)
    ]
