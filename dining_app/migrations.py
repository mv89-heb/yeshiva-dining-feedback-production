"""Versioned, idempotent additive schema migrations safe for live PostgreSQL and SQLite."""
from sqlalchemy import inspect, text

from dining_app.catalog import DEFAULT_DISH_TAGS
from dining_app.models import (
    Dish,
    SchemaMigration,
    db,
    get_active_survey_round,
    seed_default_dishes,
    seed_default_menu_templates,
)

PG_MIGRATION_LOCK_KEY = 73829104


def _column_exists(table_name, column_name):
    inspector = inspect(db.session.connection())
    if not inspector.has_table(table_name):
        return False
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def _ensure_column(table_name, column_name, pg_ddl, sqlite_ddl):
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {column_name} {pg_ddl}"))
    elif not _column_exists(table_name, column_name):
        db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {sqlite_ddl}"))


def _mig_001_nullable_legacy_ratings():
    if db.engine.dialect.name == "postgresql":
        for column in ("food_rating", "taste_rating", "variety_rating", "cleanliness_rating"):
            db.session.execute(text(f"ALTER TABLE feedback ALTER COLUMN {column} DROP NOT NULL"))


def _mig_002_dish_rating_reason_tags():
    _ensure_column("dish_ratings", "reason_tags", "VARCHAR(160) NOT NULL DEFAULT ''", "VARCHAR(160) NOT NULL DEFAULT ''")


def _mig_003_seed_dish_catalog():
    seed_default_dishes()


def _mig_004_dish_pinned_date():
    _ensure_column("dishes", "pinned_date", "DATE NULL", "DATE NULL")


def _mig_005_dish_suggestions_table():
    # Table creation is handled idempotently by db.create_all() before migrations run.
    pass


def _mig_006_survey_rounds():
    _ensure_column(
        "feedback",
        "survey_round_id",
        "INTEGER NULL REFERENCES survey_rounds(id) ON DELETE SET NULL",
        "INTEGER NULL",
    )
    _ensure_column(
        "anonymous_submissions",
        "survey_round_id",
        "INTEGER NULL REFERENCES survey_rounds(id) ON DELETE SET NULL",
        "INTEGER NULL",
    )

    if db.engine.dialect.name == "postgresql":
        db.session.execute(text("ALTER TABLE anonymous_submissions DROP CONSTRAINT IF EXISTS uq_anonymous_respondent_meal"))
        db.session.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_anonymous_respondent_round_meal "
            "ON anonymous_submissions (respondent_hash, survey_round_id, meal_date, meal_type)"
        ))

    active_round = get_active_survey_round(create_if_missing=True)
    if active_round is not None:
        db.session.execute(
            text("UPDATE feedback SET survey_round_id = :rid WHERE survey_round_id IS NULL"),
            {"rid": active_round.id},
        )
        db.session.execute(
            text("UPDATE anonymous_submissions SET survey_round_id = :rid WHERE survey_round_id IS NULL"),
            {"rid": active_round.id},
        )


def _mig_007_organizer_and_ux_upgrades():
    _ensure_column("dishes", "tags", "VARCHAR(160) NOT NULL DEFAULT ''", "VARCHAR(160) NOT NULL DEFAULT ''")
    _ensure_column("survey_rounds", "pinned_slugs_snapshot", "VARCHAR(1000) NOT NULL DEFAULT ''", "VARCHAR(1000) NOT NULL DEFAULT ''")
    _ensure_column("survey_rounds", "expected_participants", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("survey_rounds", "responded_participants", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''")

    # Populate helpful default tags (vegetarian / gluten_free) on seeded dishes that have none yet.
    for dish in Dish.query.filter_by(tags="").all():
        default_tag = DEFAULT_DISH_TAGS.get(dish.slug)
        if default_tag:
            dish.tags = default_tag

    seed_default_menu_templates(commit=False)


def _ensure_latest_schema_columns():
    """Safety net ensuring all required additive columns exist even after interrupted deploys."""
    _ensure_column("dish_ratings", "reason_tags", "VARCHAR(160) NOT NULL DEFAULT ''", "VARCHAR(160) NOT NULL DEFAULT ''")
    _ensure_column("dishes", "pinned_date", "DATE NULL", "DATE NULL")
    _ensure_column("dishes", "tags", "VARCHAR(160) NOT NULL DEFAULT ''", "VARCHAR(160) NOT NULL DEFAULT ''")
    _ensure_column(
        "feedback",
        "survey_round_id",
        "INTEGER NULL REFERENCES survey_rounds(id) ON DELETE SET NULL",
        "INTEGER NULL",
    )
    _ensure_column(
        "anonymous_submissions",
        "survey_round_id",
        "INTEGER NULL REFERENCES survey_rounds(id) ON DELETE SET NULL",
        "INTEGER NULL",
    )
    _ensure_column("survey_rounds", "pinned_slugs_snapshot", "VARCHAR(1000) NOT NULL DEFAULT ''", "VARCHAR(1000) NOT NULL DEFAULT ''")
    _ensure_column("survey_rounds", "expected_participants", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("survey_rounds", "responded_participants", "TEXT NOT NULL DEFAULT ''", "TEXT NOT NULL DEFAULT ''")
    db.session.commit()


MIGRATIONS = [
    ("001_nullable_legacy_ratings", _mig_001_nullable_legacy_ratings),
    ("002_dish_rating_reason_tags", _mig_002_dish_rating_reason_tags),
    ("003_seed_dish_catalog", _mig_003_seed_dish_catalog),
    ("004_dish_pinned_date", _mig_004_dish_pinned_date),
    ("005_dish_suggestions_table", _mig_005_dish_suggestions_table),
    ("006_survey_rounds", _mig_006_survey_rounds),
    ("007_organizer_and_ux_upgrades", _mig_007_organizer_and_ux_upgrades),
]


def verify_required_schema():
    """Verify every table and column required by admin and student views is queryable."""
    checks = (
        "SELECT id, slug, tags, pinned_date FROM dishes LIMIT 1",
        "SELECT id, pinned_slugs_snapshot, expected_participants, responded_participants FROM survey_rounds LIMIT 1",
        "SELECT id, name, dish_slugs FROM menu_templates LIMIT 1",
        "SELECT id, survey_round_id FROM feedback LIMIT 1",
        "SELECT id, reason_tags FROM dish_ratings LIMIT 1",
        "SELECT id, username FROM admin_users LIMIT 1",
    )
    for sql in checks:
        db.session.execute(text(sql))


def run_schema_migrations():
    """Create missing tables and apply any unapplied additive migrations safely across workers."""
    is_pg = db.engine.dialect.name == "postgresql"
    lock_acquired = False
    try:
        if is_pg:
            db.session.execute(text("SELECT pg_advisory_lock(:key)"), {"key": PG_MIGRATION_LOCK_KEY})
            lock_acquired = True
        db.create_all()
        _ensure_latest_schema_columns()
        applied = {row.version for row in SchemaMigration.query.all()}
        for version, fn in MIGRATIONS:
            if version in applied:
                continue
            fn()
            if db.session.get(SchemaMigration, version) is None:
                db.session.add(SchemaMigration(version=version))
            db.session.commit()
        seed_default_dishes()
        seed_default_menu_templates()
    finally:
        if lock_acquired:
            try:
                db.session.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": PG_MIGRATION_LOCK_KEY})
                db.session.commit()
            except Exception:
                db.session.rollback()
