"""SQLAlchemy models and dish catalog helpers."""
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint, func

from dining_app.catalog import DEFAULT_DISH_TAGS, DEFAULT_MENU_TEMPLATES, DISH_CATALOG_SEED, LEGACY_TYPO_FIXES
from dining_app.i18n import current_israel_now

db = SQLAlchemy()


class SchemaMigration(db.Model):
    __tablename__ = "schema_migrations"
    version = db.Column(db.String(80), primary_key=True)
    applied_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Dish(db.Model):
    __tablename__ = "dishes"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(80), nullable=False, unique=True, index=True)
    name_he = db.Column(db.String(160), nullable=False)
    name_en = db.Column(db.String(160), nullable=False)
    diet_type = db.Column(db.String(20), nullable=False, default="meat")
    tags = db.Column(db.String(160), nullable=False, default="")
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    sort_order = db.Column(db.Integer, nullable=False, default=100)
    pinned_date = db.Column(db.Date, nullable=True, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class SurveyRound(db.Model):
    __tablename__ = "survey_rounds"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(120), nullable=False, default="")
    starts_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    ends_at = db.Column(db.DateTime(timezone=True), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    strict_single_vote = db.Column(db.Boolean, nullable=False, default=False)
    pinned_slugs_snapshot = db.Column(db.String(1000), nullable=False, default="")
    expected_participants = db.Column(db.Text, nullable=False, default="")
    responded_participants = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    closed_at = db.Column(db.DateTime(timezone=True), nullable=True)


class MenuTemplate(db.Model):
    __tablename__ = "menu_templates"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    dish_slugs = db.Column(db.String(1000), nullable=False, default="")
    default_duration = db.Column(db.String(20), nullable=False, default="unlimited")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    survey_round_id = db.Column(db.Integer, db.ForeignKey("survey_rounds.id", ondelete="SET NULL"), nullable=True, index=True)
    meal_date = db.Column(db.Date, nullable=False, index=True)
    meal_type = db.Column(db.String(20), nullable=False, index=True)
    food_rating = db.Column(db.Integer, nullable=True)
    taste_rating = db.Column(db.Integer, nullable=True)
    variety_rating = db.Column(db.Integer, nullable=True)
    cleanliness_rating = db.Column(db.Integer, nullable=True)
    comments = db.Column(db.String(1200), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class WeeklyMenuDish(db.Model):
    __tablename__ = "weekly_menu_dishes"
    id = db.Column(db.Integer, primary_key=True)
    weekday = db.Column(db.Integer, nullable=False)
    meal_type = db.Column(db.String(20), nullable=False)
    dish_slug = db.Column(db.String(80), nullable=False)
    category = db.Column(db.String(20), nullable=False)
    __table_args__ = (UniqueConstraint("weekday", "meal_type", "dish_slug", name="uq_weekly_menu_dish"),)


class DailyMenuOverride(db.Model):
    __tablename__ = "daily_menu_overrides"
    id = db.Column(db.Integer, primary_key=True)
    meal_date = db.Column(db.Date, nullable=False)
    meal_type = db.Column(db.String(20), nullable=False)
    dishes = db.relationship("DailyMenuDish", cascade="all, delete-orphan", backref="menu")
    __table_args__ = (UniqueConstraint("meal_date", "meal_type", name="uq_daily_menu_override"),)


class DailyMenuDish(db.Model):
    __tablename__ = "daily_menu_dishes"
    id = db.Column(db.Integer, primary_key=True)
    menu_id = db.Column(db.Integer, db.ForeignKey("daily_menu_overrides.id", ondelete="CASCADE"), nullable=False)
    dish_slug = db.Column(db.String(80), nullable=False)
    category = db.Column(db.String(20), nullable=False)
    __table_args__ = (UniqueConstraint("menu_id", "dish_slug", name="uq_daily_menu_dish"),)


class DishRating(db.Model):
    __tablename__ = "dish_ratings"
    id = db.Column(db.Integer, primary_key=True)
    feedback_id = db.Column(db.Integer, db.ForeignKey("feedback.id", ondelete="CASCADE"), nullable=False, index=True)
    dish_slug = db.Column(db.String(80), nullable=False, index=True)
    category = db.Column(db.String(20), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    reason_tags = db.Column(db.String(160), nullable=False, default="")
    __table_args__ = (UniqueConstraint("feedback_id", "dish_slug", name="uq_feedback_dish_rating"),)


class PortionRating(db.Model):
    __tablename__ = "portion_ratings"
    id = db.Column(db.Integer, primary_key=True)
    feedback_id = db.Column(db.Integer, db.ForeignKey("feedback.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    rating = db.Column(db.Integer, nullable=False)


class AnonymousSubmission(db.Model):
    __tablename__ = "anonymous_submissions"
    id = db.Column(db.Integer, primary_key=True)
    survey_round_id = db.Column(db.Integer, db.ForeignKey("survey_rounds.id", ondelete="SET NULL"), nullable=True, index=True)
    respondent_hash = db.Column(db.String(64), nullable=False)
    meal_date = db.Column(db.Date, nullable=False)
    meal_type = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        UniqueConstraint(
            "respondent_hash",
            "survey_round_id",
            "meal_date",
            "meal_type",
            name="uq_anonymous_respondent_round_meal",
        ),
    )


class AdminAudit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    admin_email = db.Column(db.String(320), nullable=False, index=True)
    action = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class AdminLoginAttempt(db.Model):
    __tablename__ = "admin_login_attempts"
    id = db.Column(db.Integer, primary_key=True)
    scope_key = db.Column(db.String(120), nullable=False, unique=True, index=True)
    failed_count = db.Column(db.Integer, nullable=False, default=0)
    first_failed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    locked_until = db.Column(db.DateTime(timezone=True), nullable=True)


class DishSuggestion(db.Model):
    __tablename__ = "dish_suggestions"
    id = db.Column(db.Integer, primary_key=True)
    dish_name = db.Column(db.String(120), nullable=False)
    diet_type = db.Column(db.String(20), nullable=False, default="meat")
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


class AdminUser(db.Model):
    __tablename__ = "admin_users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="manager")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    can_view_feedback = db.Column(db.Boolean, nullable=False, default=True)
    can_manage_users = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = db.Column(db.String(100), nullable=False, default="system")

    @property
    def is_superadmin(self):
        return self.role == "superadmin"


def parse_name_lines(raw_text):
    """Parse newline/comma separated participant names preserving unique order."""
    seen = set()
    names = []
    for line in (raw_text or "").replace(",", "\n").splitlines():
        clean = " ".join(line.split()).strip()[:80]
        if clean and clean.casefold() not in seen:
            seen.add(clean.casefold())
            names.append(clean)
    return names


def round_participation_status(survey_round):
    """Return dict with expected, responded, and pending participant lists for a round."""
    if survey_round is None:
        return {"expected": [], "responded": [], "pending": [], "pct": 0}
    expected = parse_name_lines(survey_round.expected_participants)
    responded_list = parse_name_lines(survey_round.responded_participants)
    responded_keys = {name.casefold() for name in responded_list}
    pending = [name for name in expected if name.casefold() not in responded_keys]
    responded_in_expected = [name for name in expected if name.casefold() in responded_keys]
    pct = int(round((len(responded_in_expected) / len(expected)) * 100)) if expected else 0
    return {
        "expected": expected,
        "responded": responded_in_expected,
        "pending": pending,
        "pct": pct,
    }


def seed_default_dishes():
    """Ensure the dishes table has the initial catalog and apply typo fixes safely."""
    existing = {row.slug: row for row in Dish.query.all()}
    changed = False
    if not existing:
        for idx, (slug, he, en, diet_type) in enumerate(DISH_CATALOG_SEED, start=1):
            db.session.add(Dish(
                slug=slug,
                name_he=he,
                name_en=en,
                diet_type=diet_type,
                tags=DEFAULT_DISH_TAGS.get(slug, ""),
                is_active=True,
                sort_order=idx * 10,
            ))
        changed = True
    else:
        for slug, (old_he, new_he) in LEGACY_TYPO_FIXES.items():
            dish = existing.get(slug)
            if dish and dish.name_he == old_he:
                dish.name_he = new_he
                changed = True
    if changed:
        db.session.commit()


def seed_default_menu_templates(commit=True):
    """Seed initial reusable menu templates idempotently (safe under concurrent workers)."""
    existing_names = {row.name for row in MenuTemplate.query.all()}
    added = False
    for name, slugs, duration in DEFAULT_MENU_TEMPLATES:
        if name not in existing_names:
            db.session.add(MenuTemplate(name=name, dish_slugs=slugs, default_duration=duration))
            added = True
    if added:
        if commit:
            db.session.commit()
        else:
            db.session.flush()


def get_today_dish_activity(today=None):
    """Return (pinned_slugs_set, today_counts_dict) for Israel today."""
    target_day = today or current_israel_now().date()
    pinned = set()
    counts = {}
    try:
        pinned = {
            row.slug
            for row in Dish.query.filter_by(is_active=True, pinned_date=target_day).all()
        }
        rows = (
            db.session.query(DishRating.dish_slug, func.count(DishRating.id))
            .join(Feedback, Feedback.id == DishRating.feedback_id)
            .filter(Feedback.meal_date == target_day)
            .group_by(DishRating.dish_slug)
            .all()
        )
        counts = {slug: int(cnt) for slug, cnt in rows}
    except Exception:
        db.session.rollback()
    return pinned, counts


def get_active_dishes(prioritize_today=True):
    """Return active dishes as dicts; promotes today's pinned & crowd-trending dishes to the top."""
    base_items = []
    try:
        if Dish.query.first() is not None:
            rows = Dish.query.filter_by(is_active=True).order_by(Dish.sort_order.asc(), Dish.id.asc()).all()
            base_items = [
                {
                    "slug": row.slug,
                    "he": row.name_he,
                    "en": row.name_en,
                    "category": "dish",
                    "diet_type": row.diet_type,
                    "tags": [t for t in (row.tags or "").split(",") if t],
                }
                for row in rows
            ]
        else:
            base_items = [
                {
                    "slug": slug,
                    "he": he,
                    "en": en,
                    "category": "dish",
                    "diet_type": diet_type,
                    "tags": [t for t in DEFAULT_DISH_TAGS.get(slug, "").split(",") if t],
                }
                for slug, he, en, diet_type in DISH_CATALOG_SEED
            ]
    except Exception:
        db.session.rollback()
        base_items = [
            {
                "slug": slug,
                "he": he,
                "en": en,
                "category": "dish",
                "diet_type": diet_type,
                "tags": [t for t in DEFAULT_DISH_TAGS.get(slug, "").split(",") if t],
            }
            for slug, he, en, diet_type in DISH_CATALOG_SEED
        ]

    if not prioritize_today:
        return base_items

    pinned, counts = get_today_dish_activity()
    if not pinned and not counts:
        for item in base_items:
            item["featured"] = False
            item["pinned"] = False
            item["today_count"] = 0
        return base_items

    # Promote up to 6 dishes: pinned first, then most-rated today.
    featured_order = []
    for item in base_items:
        if item["slug"] in pinned:
            featured_order.append(item["slug"])
    trending = sorted(
        (slug for slug in counts if slug not in pinned),
        key=lambda s: -counts[s],
    )
    for slug in trending:
        if len(featured_order) >= 6:
            break
        featured_order.append(slug)

    featured_rank = {slug: idx for idx, slug in enumerate(featured_order)}
    for idx, item in enumerate(base_items):
        slug = item["slug"]
        item["featured"] = slug in featured_rank
        item["pinned"] = slug in pinned
        item["today_count"] = counts.get(slug, 0)
        item["_orig_idx"] = idx

    base_items.sort(key=lambda item: (0 if item["featured"] else 1, featured_rank.get(item["slug"], item["_orig_idx"])))
    for item in base_items:
        item.pop("_orig_idx", None)
    return base_items


def get_active_survey_round(create_if_missing=True):
    """Return the currently active SurveyRound, creating the initial open round if needed."""
    try:
        current = SurveyRound.query.filter_by(is_active=True).order_by(SurveyRound.id.desc()).first()
        if current is None and create_if_missing:
            current = SurveyRound(
                label="",
                starts_at=datetime.now(timezone.utc),
                ends_at=None,
                is_active=True,
                strict_single_vote=False,
            )
            db.session.add(current)
            db.session.commit()
        return current
    except Exception:
        db.session.rollback()
        return None


def survey_round_state(survey_round, now=None):
    """Return ('open'|'scheduled'|'closed', starts_utc, ends_utc) for a SurveyRound."""
    if survey_round is None:
        return "open", None, None
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)
    starts = survey_round.starts_at
    if starts and starts.tzinfo is None:
        starts = starts.replace(tzinfo=timezone.utc)
    ends = survey_round.ends_at
    if ends and ends.tzinfo is None:
        ends = ends.replace(tzinfo=timezone.utc)
    if not survey_round.is_active:
        return "closed", starts, ends
    if starts and current_utc < starts:
        return "scheduled", starts, ends
    if ends and current_utc > ends:
        return "closed", starts, ends
    return "open", starts, ends


def get_all_dish_labels():
    """Map slug -> (hebrew_name, english_name, diet_type) including inactive and seed dishes."""
    labels = {slug: (he, en, diet_type) for slug, he, en, diet_type in DISH_CATALOG_SEED}
    try:
        for row in Dish.query.all():
            labels[row.slug] = (row.name_he, row.name_en, row.diet_type)
    except Exception:
        db.session.rollback()
    return labels
