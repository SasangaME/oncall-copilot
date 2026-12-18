"""Alembic runs this file for each command. Run the commands from backend/."""

from alembic import context
from sqlalchemy import Connection, create_engine

from oncall_copilot.config import get_settings
from oncall_copilot.db.models import Base


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("The migrations do not support --sql. Connect to a database.")

# The tests give a connection to their own database
test_connection = context.config.attributes.get("connection")
if test_connection is not None:
    run(test_connection)
else:
    url = get_settings().database_url
    if url is None:
        raise SystemExit("DATABASE_URL is not set. Refer to .env.example.")
    with create_engine(url.get_secret_value()).connect() as connection:
        run(connection)
