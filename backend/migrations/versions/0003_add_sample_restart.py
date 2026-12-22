"""Add the sample values after a restart

The simulated provider applies these values when it restarts a service. A restart of redis-cache empties the cache,
and then checkout-api is fast again, as the redis-cache runbook says. A restart does not correct checkout-api or
payments-worker, so their values do not change.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Not the model from the app: this migration must not change when the model changes
SERVICES = sa.table(
    "services",
    sa.column("name", sa.Text),
    sa.column("sample_restart", postgresql.JSONB),
)

AFTER_REDIS_CACHE_RESTART = {
    "redis-cache": {
        "status": "healthy",
        "detail": "Memory is at 6% of 4 GB",
        "logs": ["INFO redis-cache started, the cache is empty"],
        "metrics": {"memory": 6, "evictions": 0},
    },
    "checkout-api": {
        "status": "healthy",
        "detail": None,
        "logs": ["INFO carts are read from redis-cache again"],
        "metrics": {"p99_latency": 0.3, "error_rate": 0.2},
    },
}


def upgrade() -> None:
    op.add_column("services", sa.Column("sample_restart", postgresql.JSONB))
    op.execute(
        SERVICES.update().where(SERVICES.c.name == "redis-cache").values(sample_restart=AFTER_REDIS_CACHE_RESTART)
    )


def downgrade() -> None:
    op.drop_column("services", "sample_restart")
