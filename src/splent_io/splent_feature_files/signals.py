from splent_framework.signals.signal_utils import connect_signal

from splent_io.splent_feature_files.models import StoredFile


@connect_signal("user-deleting", "splent_feature_files")
def keep_the_files(sender, user, session, **kwargs):
    """The files belong to the thing, not to who uploaded them."""
    for file in session.query(StoredFile).filter_by(uploaded_by=user.id):
        file.uploaded_by = None
