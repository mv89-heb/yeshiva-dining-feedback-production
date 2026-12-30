"""Versioned, idempotent additive schema migrations safe for live PostgreSQL and SQLite."""
from sqlalchemy import inspect, text

from dining_app.models import SchemaMigration, db, seed_default_dishes


def _column_exists(table_name, column_name):
    inspector = inspect(db.engine)
    if not inspector.has_table(table_name):
        return False
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def _mig_001_nullable_legacy_ratings():
    if db.engine.dialect.name == "postgresql":
        for column in ("food_rating", "taste_rating", "variety_rating", "cleanliness_rating"):
            db.session.execute(text(f"ALTER TABLE feedback ALTER COLUMN {column} DROP NOT NULL"))


def _mig_002_dish_rating_reason_tags():
    if not _column_exists("dish_ratings", "reason_tags"):
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("ALTER TABLE dish_ratings ADD COLUMN IF NOT EXISTS reason_tags VARCHAR(160) NOT NULL DEFAULT ''"))
        else:
            db.session.execute(text("ALTER TABLE dish_ratings ADD COLUMN reason_tags VARCHAR(160) NOT NULL DEFAULT ''"))


def _mig_003_seed_dish_catalog():
    seed_default_dishes()


def _mig_004_dish_pinned_date():
    if not _column_exists("dishes", "pinned_date"):
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("ALTER TABLE dishes ADD COLUMN IF NOT EXISTS pinned_date DATE NULL"))
        else:
            db.session.execute(text("ALTER TABLE dishes ADD COLUMN pinned_date DATE NULL"))


def _mig_005_dish_suggestions_table():
    # Table creation is handled idempotently by db.create_all() before migrations run.
    pass


MIGRATIONS = [
    ("001_nullable_legacy_ratings", _mig_001_nullable_legacy_ratings),
    ("002_dish_rating_reason_tags", _mig_002_dish_rating_reason_tags),
    ("003_seed_dish_catalog", _mig_003_seed_dish_catalog),
    ("004_dish_pinned_date", _mig_004_dish_pinned_date),
    ("005_dish_suggestions_table", _mig_005_dish_suggestions_table),
]


def run_schema_migrations():
    """Create missing tables and apply any unapplied additive migrations."""
    db.create_all()
    applied = {row.version for row in SchemaMigration.query.all()}
    for version, fn in MIGRATIONS:
        if version in applied:
            continue
        fn()
        db.session.add(SchemaMigration(version=version))
        db.session.commit()
    # Always verify catalog typo fixes and ensure dishes exist on fresh test DBs.
    seed_default_dishes()
