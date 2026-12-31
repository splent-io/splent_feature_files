from splent_framework.signals.signal_utils import connect_signal

from splent_io.splent_feature_files.repositories import FileRepository


@connect_signal("user-deleting", "splent_feature_files")
def keep_the_files(sender, user, session, **kwargs):
    """The files belong to the thing, not to who uploaded them."""
    for file in FileRepository().uploaded_in(session, user.id):
        file.uploaded_by = None
