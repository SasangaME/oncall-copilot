"""Fixtures for the tests that use PostgreSQL."""

import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, make_url, text

BACKEND = Path(__file__).parents[1]


def alembic_config(connection: Connection) -> Config:
    config = Config(toml_file=BACKEND / "pyproject.toml")
    config.attributes["connection"] = connection
    return config


@pytest.fixture
def empty_database() -> Iterator[Engine]:
    """Make a new database on the test server, and delete it after the test."""
    yield from _new_database()


@pytest.fixture(scope="session")
def migrated_database() -> Iterator[Engine]:
    yield from _new_migrated_database()


@pytest.fixture
def own_database() -> Iterator[Engine]:
    """A new database with all the migrations, for a test that commits its changes."""
    yield from _new_migrated_database()


@pytest.fixture
def db(migrated_database: Engine) -> Iterator[Connection]:
    """A connection to a database with all the migrations. The changes of the test are rolled back."""
    with migrated_database.connect() as connection:
        yield connection
        connection.rollback()


def _new_migrated_database() -> Iterator[Engine]:
    for engine in _new_database():
        with engine.connect() as connection:
            command.upgrade(alembic_config(connection), "head")
        yield engine


def _new_database() -> Iterator[Engine]:
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        pytest.skip("TEST_DATABASE_URL is not set")
    name = f"oncall_test_{uuid4().hex}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    engine = create_engine(make_url(server).set(database=name))
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()
