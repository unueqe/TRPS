"""Migrations must apply, roll back and apply again."""

import re
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from testcontainers.community.postgres import PostgresContainer

pytestmark = pytest.mark.integration

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _config(database_url: str) -> Config:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_upgrade_downgrade_upgrade(postgres_container: PostgresContainer) -> None:
    config = _config(postgres_container.get_connection_url())

    for _ in range(3):
        command.upgrade(config, "head")
        command.downgrade(config, "base")

    command.upgrade(config, "head")


def test_every_migration_has_a_downgrade() -> None:
    """A migration without a rollback is a migration that cannot be undone."""
    for path in sorted((PROJECT_ROOT / "migrations" / "versions").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        body = re.search(r"def downgrade\(\) -> None:(.*?)(?=\ndef |\Z)", text, re.S)
        assert body, f"{path.name}: no downgrade function"
        assert "pass" not in body.group(1), f"{path.name}: downgrade is empty"
