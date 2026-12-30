"""What waits for the transaction: a file is on disk before its row is saved,
and leaves the disk after its row is gone.

``after_transaction`` keeps two actions. ``commit`` runs once everything is
committed, ``rollback`` if it is undone, or the session is closed without
either. A savepoint undone inside the transaction undoes its own only. A
failure is logged and not raised: the database has decided already.
"""

import logging

from sqlalchemy import event
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_KEY = "splent_feature_files.pending"


def after_transaction(session, *, commit=None, rollback=None) -> None:
    session.info.setdefault(_KEY, []).append(
        (session.get_nested_transaction(), commit, rollback)
    )


def _run(actions) -> None:
    for action in actions:
        if action is None:
            continue
        try:
            action()
        except Exception:
            logger.exception("A file could not be moved after the transaction")


def _inside(savepoint, undone) -> bool:
    while savepoint is not None:
        if savepoint is undone:
            return True
        savepoint = savepoint.parent
    return False


@event.listens_for(Session, "after_commit")
def _committed(session) -> None:
    # Leaving a savepoint says it too, and nothing is final then.
    if not session.in_nested_transaction():
        _run([commit for _, commit, _ in session.info.pop(_KEY, ())])


@event.listens_for(Session, "after_soft_rollback")
def _savepoint_undone(session, undone) -> None:
    pending = session.info.get(_KEY)
    if not pending or not undone.nested:
        return
    session.info[_KEY] = [p for p in pending if not _inside(p[0], undone)]
    _run([rollback for at, _, rollback in pending if _inside(at, undone)])


@event.listens_for(Session, "after_transaction_end")
def _ended(session, transaction) -> None:
    if transaction.parent is None:
        _run([rollback for _, _, rollback in session.info.pop(_KEY, ())])
