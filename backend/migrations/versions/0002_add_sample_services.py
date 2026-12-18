"""Add the sample services

The sample status is the incident from the README: redis-cache is full, which makes checkout-api slow. The expired API
key of payments-worker is a separate fault. The thresholds come from the runbooks.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Not the model from the app: this migration must not change when the model changes
SERVICES = sa.table(
    "services",
    sa.column("name", sa.Text),
    sa.column("workload", sa.Text),
    sa.column("metrics", postgresql.JSONB),
    sa.column("sample_status", sa.Text),
    sa.column("sample_detail", sa.Text),
    sa.column("sample_logs", postgresql.ARRAY(sa.Text)),
    sa.column("sample_metrics", postgresql.JSONB),
)

# The Prometheus queries stay null until the demo services exist (M7)
ROWS = [
    {
        "name": "checkout-api",
        "workload": "checkout-api",
        "metrics": [
            {"name": "p99_latency", "unit": "s", "threshold": 1, "query": None},
            {"name": "error_rate", "unit": "%", "threshold": 2, "query": None},
        ],
        "sample_status": "degraded",
        "sample_detail": "p99 latency is above 1s",
        "sample_logs": [
            "WARN cart not in redis-cache, rebuilding it from Postgres",
            "WARN slow request: GET /cart took 2412 ms",
        ],
        "sample_metrics": {"p99_latency": 2.4, "error_rate": 0.5},
    },
    {
        "name": "redis-cache",
        "workload": "redis-cache",
        "metrics": [
            {"name": "memory", "unit": "%", "threshold": 90, "query": None},
            {"name": "evictions", "unit": "keys/s", "threshold": 0, "query": None},
        ],
        "sample_status": "degraded",
        "sample_detail": "Memory is at 97% of 4 GB and keys are evicted",
        "sample_logs": [],
        "sample_metrics": {"memory": 97, "evictions": 1200},
    },
    {
        "name": "payments-worker",
        "workload": "payments-worker",
        "metrics": [],
        "sample_status": "down",
        "sample_detail": "CrashLoopBackOff, provider API key expired",
        "sample_logs": [
            "ERROR payment provider returned 401 Unauthorized: provider API key expired",
            "ERROR cannot start the worker, exiting with code 1",
        ],
        "sample_metrics": {},
    },
]


def upgrade() -> None:
    op.bulk_insert(SERVICES, ROWS)


def downgrade() -> None:
    op.execute(SERVICES.delete().where(SERVICES.c.name.in_([row["name"] for row in ROWS])))
