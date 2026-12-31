"""Versioned, idempotent additive schema migrations safe for live PostgreSQL and SQLite."""
from sqlalchemy import inspect, text

from dining_app.models import (
    Dish,
    MenuTemplate,
    SchemaMigration,
    SurveyRound,
    db,
    get_active_survey_round,
    seed_default_dishes,
    seed_default_menu_templates,
)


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


def _mig_006_survey_rounds():
    if not _column_exists("feedback", "survey_round_id"):
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("ALTER TABLE feedback ADD COLUMN IF NOT EXISTS survey_round_id INTEGER NULL REFERENCES survey_rounds(id) ON DELETE SET NULL"))
        else:
            db.session.execute(text("ALTER TABLE feedback ADD COLUMN survey_round_id INTEGER NULL"))
    if not _column_exists("anonymous_submissions", "survey_round_id"):
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("ALTER TABLE anonymous_submissions ADD COLUMN IF NOT EXISTS survey_round_id INTEGER NULL REFERENCES survey_rounds(id) ON DELETE SET NULL"))
        else:
            db.session.execute(text("ALTER TABLE anonymous_submissions ADD COLUMN survey_round_id INTEGER NULL"))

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
    from dining_app.catalog import DEFAULT_DISH_TAGS

    if not _column_exists("dishes", "tags"):
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("ALTER TABLE dishes ADD COLUMN IF NOT EXISTS tags VARCHAR(160) NOT NULL DEFAULT ''"))
        else:
            db.session.execute(text("ALTER TABLE dishes ADD COLUMN tags VARCHAR(160) NOT NULL DEFAULT ''"))

    for col, col_type in (
        ("pinned_slugs_snapshot", "VARCHAR(1000) NOT NULL DEFAULT ''"),
        ("expected_participants", "TEXT NOT NULL DEFAULT ''"),
        ("responded_participants", "TEXT NOT NULL DEFAULT ''"),
    ):
        if not _column_exists("survey_rounds", col):
            if db.engine.dialect.name == "postgresql":
                db.session.execute(text(f"ALTER TABLE survey_rounds ADD COLUMN IF NOT EXISTS {col} {col_type}"))
            else:
                db.session.execute(text(f"ALTER TABLE survey_rounds ADD COLUMN {col} {col_type}"))

    # Populate helpful default tags (vegetarian / gluten_free) on seeded dishes that have none yet.
    for dish in Dish.query.filter_by(tags="").all():
        default_tag = DEFAULT_DISH_TAGS.get(dish.slug)
        if default_tag:
            dish.tags = default_tag

    seed_default_menu_templates()


MIGRATIONS = [
    ("001_nullable_legacy_ratings", _mig_001_nullable_legacy_ratings),
    ("002_dish_rating_reason_tags", _mig_002_dish_rating_reason_tags),
    ("003_seed_dish_catalog", _mig_003_seed_dish_catalog),
    ("004_dish_pinned_date", _mig_004_dish_pinned_date),
    ("005_dish_suggestions_table", _mig_005_dish_suggestions_table),
    ("006_survey_rounds", _mig_006_survey_rounds),
    ("007_organizer_and_ux_upgrades", _mig_007_organizer_and_ux_upgrades),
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
    # Always verify catalog typo fixes and ensure dishes/templates exist on fresh test DBs.
    seed_default_dishes()
    seed_default_menu_templates()
