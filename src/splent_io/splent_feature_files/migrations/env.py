"""Alembic migration environment for splent_feature_files."""

from splent_io.splent_feature_files import models  # noqa
from splent_framework.migrations.feature_env import run_feature_migrations

FEATURE_NAME = "splent_feature_files"
FEATURE_TABLES = {"stored_file"}

run_feature_migrations(FEATURE_NAME, FEATURE_TABLES)
