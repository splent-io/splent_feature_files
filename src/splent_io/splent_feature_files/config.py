"""The most the product takes; the owner of each thing may ask for less
(limits.py). [tool.splent.config] has the same defaults."""

import os


def inject_config(app):
    app.config.update(
        {
            "FILES_EXTENSIONS": os.getenv("FILES_EXTENSIONS", "*"),
            "FILES_MAX_SIZE": os.getenv("FILES_MAX_SIZE", "20M"),
            "FILES_MAX_FILES": int(os.getenv("FILES_MAX_FILES", "20")),
            "FILES_TRASH_DAYS": int(os.getenv("FILES_TRASH_DAYS", "30")),
        }
    )
