"""``splent feature:files sweep``: empty the trash."""

import click
from flask import current_app


@click.command("sweep")
@click.option("--dry-run", is_flag=True, help="Say what would go, and touch nothing.")
def sweep(dry_run):
    """Delete the files that have been in the trash FILES_TRASH_DAYS days."""
    from splent_io.splent_feature_files.services import FilesService

    report = FilesService().sweep(current_app.config["FILES_TRASH_DAYS"], dry_run)
    click.echo(
        f"  {report['expired']} deleted for good, "
        f"{report['lost']} that belonged to nothing sent to the trash."
        + (" Nothing touched." if dry_run else "")
    )


cli_commands = [sweep]
