"""files: the files of anything in the product.

A thing that offers ``files`` (``register_target``) has them, and its owner
says who sees them, who changes them and which it takes. This feature knows
none of its owners, and none of them knows it.
"""

from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_files.services import FilesService

files_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_io.splent_feature_files.routes import cap_the_upload

    register_service(app, "FilesService", FilesService)
    # Before CSRF's check, which reads the form: the framework adds it after
    # the features.
    app.before_request(cap_the_upload)
