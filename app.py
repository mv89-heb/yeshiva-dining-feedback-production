import io
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

import qrcode
from flask import Flask, Response, abort, flash, make_response, redirect, render_template, request, send_file, session, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from dining_app.analytics import (
    build_feedback_csv,
    build_reminder_message,
    build_whatsapp_summary,
    compute_dashboard_analytics,
    compute_survey_history,
    compute_weekly_leaderboard,
    parse_dashboard_filters,
)
from dining_app.catalog import (
    DIET_TYPES,
    DISH_CATALOG_SEED,
    DISH_EXTRA_TAG_MAP,
    DISH_EXTRA_TAGS,
    DISH_GROUPS,
    DISH_REASON_MAP,
    DISH_REASON_TAGS,
    MENU_DISHES,
    dish_group_for,
    dish_search_text,
)
from dining_app.i18n import (
    ISRAEL_TZ,
    build_translations,
    current_israel_now,
    current_meal_type,
    format_israel_datetime,
    translate,
)
from dining_app.migrations import run_schema_migrations, verify_required_schema
from dining_app.models import (
    AdminAudit,
    AdminLoginAttempt,
    AdminUser,
    AnonymousSubmission,
    DailyMenuDish,
    DailyMenuOverride,
    Dish,
    DishRating,
    DishSuggestion,
    Feedback,
    MenuTemplate,
    PortionRating,
    SchemaMigration,
    SurveyRound,
    WeeklyMenuDish,
    db,
    get_active_dishes,
    get_active_survey_round,
    get_all_dish_labels,
    get_today_dish_activity,
    parse_name_lines,
    round_participation_status,
    seed_default_dishes,
    seed_default_menu_templates,
    survey_round_state,
)
from dining_app.security import (
    DUMMY_PASSWORD_HASH,
    LOGIN_LOCKOUT_SECONDS,
    LOGIN_MAX_ATTEMPTS,
    RESPONDENT_COOKIE,
    RESPONDENT_COOKIE_MAX_AGE,
    active_lockouts,
    admin_audit as _admin_audit,
    admin_required,
    attach_respondent_cookie,
    clear_failed_logins,
    csv_safe_cell,
    current_admin_user,
    is_login_locked,
    login_scope_keys,
    permission_required,
    record_failed_login,
    respondent_digest,
    superadmin_required,
)

app = Flask(__name__)
database_url = os.environ.get("DATABASE_URL", "").strip()
if database_url.startswith("postgres://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgres://"):]
elif database_url.startswith("postgresql://") and "+psycopg" not in database_url:
    database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
secret_key = os.environ.get("SECRET_KEY", "").strip()
if not secret_key and (os.environ.get("RENDER") or os.environ.get("FLASK_ENV") == "production"):
    raise RuntimeError("SECRET_KEY must be configured in production.")

app.config.update(
    SECRET_KEY=secret_key or "dev-only-change-this-secret",
    SQLALCHEMY_DATABASE_URI=database_url or "sqlite:///local-dev.db",
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 300} if database_url else {},
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")) or os.environ.get("FLASK_ENV") == "production",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
    MAX_CONTENT_LENGTH=32 * 1024,
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
db.init_app(app)
csrf = CSRFProtect(app)
limiter = Limiter(get_remote_address, app=app, default_limits=[], storage_uri="memory://")

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "").rstrip("/")


def admin_audit(action, actor_name=None):
    _admin_audit(action, actor_name=actor_name, default_admin=ADMIN_USERNAME or "admin")


def _slugify_dish(name_en):
    slug = re.sub(r"[^a-z0-9]+", "-", (name_en or "").strip().lower()).strip("-")[:64]
    if not slug:
        slug = "dish-" + secrets.token_hex(4)
    candidate = slug
    counter = 2
    while Dish.query.filter_by(slug=candidate).first() is not None:
        candidate = f"{slug[:56]}-{counter}"
        counter += 1
    return candidate


@app.after_request
def secure_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'",
    )
    if request.path.startswith("/static/fonts/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response.headers.setdefault("Cache-Control", "no-store")
    if request.path.startswith(("/admin", "/api/admin")):
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    return response


@app.get("/live")
def liveness_check():
    """Lightweight process liveness probe; deliberately independent of PostgreSQL."""
    return {"status": "alive"}, 200


_SCHEMA_READY = False


def _bootstrap_database_once():
    """Run idempotent schema migrations and ensure the bootstrap superadmin exists."""
    global _SCHEMA_READY
    if not os.environ.get("DATABASE_URL"):
        return False
    run_schema_migrations()
    if ADMIN_PASSWORD and not AdminUser.query.filter_by(username=ADMIN_USERNAME).first():
        db.session.add(AdminUser(
            username=ADMIN_USERNAME or "admin",
            password_hash=generate_password_hash(ADMIN_PASSWORD),
            role="superadmin",
            is_active=True,
            can_view_feedback=True,
            can_manage_users=True,
            created_by="environment-bootstrap",
        ))
        db.session.commit()
        app.logger.info("Bootstrap administrator created from Render environment settings.")
    verify_required_schema()
    _SCHEMA_READY = True
    return True


def ensure_schema_ready():
    """Self-heal schema if startup migration failed (e.g. Neon cold-start or worker contention)."""
    global _SCHEMA_READY
    if _SCHEMA_READY or not os.environ.get("DATABASE_URL"):
        return _SCHEMA_READY
    try:
        return _bootstrap_database_once()
    except Exception:
        db.session.rollback()
        app.logger.exception("On-demand schema verification/migration failed.")
        return False


@app.before_request
def auto_heal_schema_for_db_routes():
    if not _SCHEMA_READY and os.environ.get("DATABASE_URL") and request.path != "/live" and not request.path.startswith("/static/"):
        ensure_schema_ready()


@app.get("/ready")
def readiness_check():
    """Verify the database and required schema tables/columns are ready."""
    if not os.environ.get("DATABASE_URL"):
        return {"status": "not_ready", "reason": "DATABASE_URL is not configured"}, 503
    try:
        ensure_schema_ready()
        db.session.execute(text("SELECT 1"))
        verify_required_schema()
        return {"status": "ready", "database": "ok"}, 200
    except Exception:
        db.session.rollback()
        app.logger.exception("Readiness probe failed: database or schema unavailable.")
        return {"status": "not_ready", "database": "unavailable"}, 503


@app.get("/health")
def health():
    return {
        "status": "ok",
        "database_configured": bool(os.environ.get("DATABASE_URL")),
        "commit": os.environ.get("RENDER_GIT_COMMIT"),
        "branch": os.environ.get("RENDER_GIT_BRANCH"),
    }, 200


@app.context_processor
def common_template_values():
    today = current_israel_now().date()
    language = session.get("language", "en")
    current_user = current_admin_user() if session.get("admin_user_id") else None
    active_dishes = get_active_dishes()
    return {
        "current_admin_user": current_user,
        "admin_logged_in": current_user is not None,
        "is_superadmin": bool(current_user and current_user.is_superadmin),
        "can_manage_users": bool(current_user and (current_user.is_superadmin or current_user.can_manage_users)),
        "current_year": today.year,
        "current_date": today,
        "current_meal_type": current_meal_type(),
        "language": language,
        "is_hebrew": language == "he",
        "t": build_translations(language),
        "menu_dishes": [
            {
                "slug": d["slug"],
                "he": d["he"],
                "en": d["en"],
                "diet_type": d["diet_type"],
                "group": dish_group_for(d["slug"], d["diet_type"]),
                "search": dish_search_text(d["slug"], d["he"], d["en"]),
                "featured": bool(d.get("featured")),
                "pinned": bool(d.get("pinned")),
                "today_count": int(d.get("today_count", 0)),
            }
            for d in active_dishes
        ],
        "has_featured_dishes": any(d.get("featured") for d in active_dishes),
        "dish_groups": DISH_GROUPS,
        "dish_reason_tags": DISH_REASON_TAGS,
        "dish_extra_tags": DISH_EXTRA_TAGS,
        "dish_extra_tag_map": DISH_EXTRA_TAG_MAP,
        "diet_types": DIET_TYPES,
    }


@app.get("/")
def index():
    ctx = _survey_context()
    leaderboard = compute_weekly_leaderboard() if os.environ.get("DATABASE_URL") else {"weekly_responses": 0, "top_dishes": []}
    return render_template("index.html", leaderboard=leaderboard, **ctx)


@app.get("/s/<int:round_id>")
def direct_survey_link(round_id):
    """Short, passwordless direct link to the voting page for sharing on WhatsApp."""
    return redirect(url_for("feedback"))


@app.post("/language")
def set_language():
    language = request.form.get("language", "en").strip().lower()
    if language in {"en", "he"}:
        session["language"] = language
    next_path = request.form.get("next", "/")
    # Accept only same-origin absolute paths; browsers may interpret backslashes as slashes.
    parsed_next = urlsplit(next_path)
    if (
        not next_path.startswith("/")
        or next_path.startswith("//")
        or "\\" in next_path
        or parsed_next.scheme
        or parsed_next.netloc
    ):
        next_path = "/"
    return redirect(next_path)


def _survey_context():
    active_round = get_active_survey_round(create_if_missing=True) if os.environ.get("DATABASE_URL") else None
    state, starts_utc, ends_utc = survey_round_state(active_round)
    return {
        "survey_round": active_round,
        "survey_state": state,
        "survey_starts_str": format_israel_datetime(starts_utc) if starts_utc else None,
        "survey_ends_str": format_israel_datetime(ends_utc) if ends_utc else None,
    }


@app.route("/feedback", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def feedback():
    ctx = _survey_context()
    if request.method == "GET":
        response = make_response(render_template("feedback.html", **ctx))
        token = request.cookies.get(RESPONDENT_COOKIE, "")
        if len(token) < 32 or len(token) > 128:
            token = secrets.token_urlsafe(32)
        return attach_respondent_cookie(response, token)

    if not os.environ.get("DATABASE_URL"):
        flash(translate("The feedback service is not configured yet. Please try again later.", "שירות המשוב עדיין אינו מוגדר. נסו שוב מאוחר יותר."), "error")
        return render_template("feedback.html", **ctx), 503
    if request.form.get("website", "").strip():
        return redirect(url_for("feedback_thanks"))

    if ctx["survey_state"] == "scheduled":
        flash(translate(
            f"The survey is not open yet. It opens at {ctx['survey_starts_str']}.",
            f"הסקר עדיין לא נפתח. מועד הפתיחה: {ctx['survey_starts_str']}.",
        ), "error")
        return render_template("feedback.html", **ctx), 403
    if ctx["survey_state"] == "closed":
        flash(translate(
            "This survey window has closed. Please wait for the next survey.",
            "זמן הסקר הסתיים. המתינו לפתיחת הסקר הבא.",
        ), "error")
        return render_template("feedback.html", **ctx), 403

    respondent_token = request.cookies.get(RESPONDENT_COOKIE, "")
    if len(respondent_token) < 32 or len(respondent_token) > 128:
        flash(translate("Please scan the dining hall QR code again before submitting.", "סרקו שוב את קוד ה־QR של חדר האוכל לפני שליחת המשוב."), "error")
        return redirect(url_for("feedback"))

    try:
        meal_type = request.form.get("meal_type", "").strip().lower()
        meal_date = datetime.strptime(request.form.get("meal_date", ""), "%Y-%m-%d").date()
        today = current_israel_now().date()
        if meal_date != today:
            raise ValueError("Feedback is accepted only for today's meals.")
        if meal_type not in {"breakfast", "lunch", "dinner"}:
            raise ValueError("Invalid meal type")

        def rating(name):
            value = int(request.form.get(name, ""))
            if not 1 <= value <= 5:
                raise ValueError("Ratings must be between 1 and 5")
            return value

        comments = request.form.get("comments", "").strip()
        if len(comments) > 1000:
            raise ValueError("Comments are too long")

        active_dishes = get_active_dishes()
        valid_slugs = {d["slug"] for d in active_dishes}

        legacy_fields = ("food_rating", "taste_rating", "variety_rating", "cleanliness_rating")
        has_legacy_ratings = any(name in request.form for name in legacy_fields)
        legacy_values = {name: rating(name) for name in legacy_fields} if has_legacy_ratings else {
            "food_rating": None, "taste_rating": None, "variety_rating": None, "cleanliness_rating": None
        }
        portion_value = rating("portion_rating") if has_legacy_ratings else None
        selected_slugs = request.form.getlist("dish_slug")
        legacy_mode = False
        if not selected_slugs:
            legacy_name = request.form.get("dish_name", "").strip()
            if legacy_name:
                legacy = next((d for d in active_dishes if legacy_name in {d["he"], d["en"]}), None)
                if legacy is None:
                    raise ValueError("A selected dish is not in the catalog")
                legacy_mode = True
                selected_slugs = [legacy["slug"]]
        if not selected_slugs:
            raise ValueError("At least one dish must be selected")
        if len(selected_slugs) != len(set(selected_slugs)):
            raise ValueError("A dish cannot be selected more than once")
        if any(slug not in valid_slugs for slug in selected_slugs):
            raise ValueError("A selected dish is not in the catalog")

        dish_ratings = []
        for slug in selected_slugs:
            val = rating("dish_rating") if legacy_mode else rating("dish_rating_" + slug)
            raw_reasons = request.form.getlist("dish_reason_" + slug) if val <= 2 else []
            clean_reasons = []
            for code in raw_reasons:
                if code in DISH_REASON_MAP and code not in clean_reasons:
                    clean_reasons.append(code)
            dish_ratings.append((slug, "dish", val, ",".join(clean_reasons)))

        if legacy_mode:
            he_name = next(d["he"] for d in active_dishes if d["slug"] == selected_slugs[0])
            comments = (
                comments
                + ("\n\n" if comments else "")
                + f"Portion size: {portion_value}/5\nDish feedback: {he_name} — {dish_ratings[0][2]}/5"
            ).strip()
        if len(comments) > 1200:
            raise ValueError("Comments are too long")

        active_round = ctx["survey_round"]
        round_id = active_round.id if active_round else None
        single_vote_round = bool(active_round and (active_round.strict_single_vote or active_round.ends_at is not None))
        respondent_hash = respondent_digest(respondent_token)

        if single_vote_round:
            starts_utc = active_round.starts_at
            if starts_utc and starts_utc.tzinfo is None:
                starts_utc = starts_utc.replace(tzinfo=timezone.utc)
            anon_date = starts_utc.astimezone(ISRAEL_TZ).date() if starts_utc else today
            anon_meal = "round"
            duplicate = AnonymousSubmission.query.filter_by(
                respondent_hash=respondent_hash,
                survey_round_id=round_id,
            ).first()
        else:
            anon_date = meal_date
            anon_meal = meal_type
            duplicate = AnonymousSubmission.query.filter_by(
                respondent_hash=respondent_hash,
                survey_round_id=round_id,
                meal_date=meal_date,
                meal_type=meal_type,
            ).first()

        if duplicate is not None:
            flash(translate(
                "A response from this browser has already been recorded for this survey.",
                "כבר הצבעת מדפדפן זה בסקר הנוכחי.",
            ), "error")
            return render_template("feedback.html", **ctx), 409

        db.session.add(AnonymousSubmission(
            survey_round_id=round_id,
            respondent_hash=respondent_hash,
            meal_date=anon_date,
            meal_type=anon_meal,
        ))
        feedback_record = Feedback(
            survey_round_id=round_id,
            meal_date=meal_date,
            meal_type=meal_type,
            food_rating=legacy_values["food_rating"],
            taste_rating=legacy_values["taste_rating"],
            variety_rating=legacy_values["variety_rating"],
            cleanliness_rating=legacy_values["cleanliness_rating"],
            comments=comments,
        )
        db.session.add(feedback_record)
        db.session.flush()
        if portion_value is not None:
            db.session.add(PortionRating(feedback_id=feedback_record.id, rating=portion_value))
        for slug, category, value, reason_tags in dish_ratings:
            db.session.add(DishRating(
                feedback_id=feedback_record.id,
                dish_slug=slug,
                category=category,
                rating=value,
                reason_tags=reason_tags,
            ))
        db.session.commit()
        return redirect(url_for("feedback_thanks"))
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        reason = str(exc)
        app.logger.warning("Feedback validation failed: %s", reason)
        if reason == "At least one dish must be selected":
            message = translate("Select at least one dish before submitting.", "יש לבחור לפחות מנה אחת לפני השליחה.")
        elif reason.startswith("invalid literal") or "Ratings must be between" in reason:
            message = translate("Rate every selected dish from 1 to 5 before submitting.", "יש לדרג כל מנה שנבחרה בציון שבין 1 ל־5 לפני השליחה.")
        elif reason == "Feedback is accepted only for today's meals.":
            message = translate("This form is for today's dishes only. Refresh the page and try again.", "הטופס מיועד למנות של היום בלבד. רעננו את הדף ונסו שוב.")
        elif reason == "Invalid meal type":
            message = translate("The form context could not be identified. Refresh the page and try again.", "לא הצלחנו לזהות את נתוני הטופס. רעננו את הדף ונסו שוב.")
        else:
            message = translate("Please check the selected dishes and ratings, then try again.", "בדקו את המנות והדירוגים שבחרתם ונסו שוב.")
        flash(message, "error")
        return render_template("feedback.html", **ctx), 400
    except IntegrityError:
        db.session.rollback()
        flash(translate(
            "A response from this browser has already been recorded for this survey.",
            "כבר הצבעת מדפדפן זה בסקר הנוכחי.",
        ), "error")
        return render_template("feedback.html", **ctx), 409
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save feedback")
        flash(translate("We could not save your feedback. Please try again later.", "לא הצלחנו לשמור את המשוב. נסו שוב מאוחר יותר."), "error")
        return render_template("feedback.html", **ctx), 503


def menu_items_for(meal_date=None, meal_type=None):
    """Return the active dish catalog; availability is independent of weekly/daily schedules."""
    return get_active_dishes()


@app.get("/api/menu")
@limiter.limit("60 per minute")
def public_meal_menu():
    try:
        meal_date = datetime.strptime(request.args.get("date", ""), "%Y-%m-%d").date()
        meal_type = request.args.get("meal_type", "").strip().lower()
        if meal_type not in {"breakfast", "lunch", "dinner"}:
            raise ValueError()
    except ValueError:
        return {"error": "Invalid date or meal"}, 400
    items = menu_items_for()
    return {"date": meal_date.isoformat(), "meal_type": meal_type, "configured": True, "dishes": items}


@app.get("/api/admin/menu")
@permission_required("can_manage_users")
def admin_menu_data():
    scope = request.args.get("scope", "weekly")
    meal_type = request.args.get("meal_type", "").strip().lower()
    if meal_type not in {"breakfast", "lunch", "dinner"}:
        return {"error": "Invalid meal"}, 400
    if scope == "weekly":
        try:
            weekday = int(request.args.get("weekday", "-1"))
            if weekday not in range(7):
                raise ValueError()
        except ValueError:
            return {"error": "Invalid weekday"}, 400
        rows = WeeklyMenuDish.query.filter_by(weekday=weekday, meal_type=meal_type).all()
        return {"override": False, "dishes": [{"slug": x.dish_slug, "category": x.category} for x in rows]}
    if scope == "daily":
        try:
            target_date = datetime.strptime(request.args.get("date", ""), "%Y-%m-%d").date()
        except ValueError:
            return {"error": "Invalid date"}, 400
        override = DailyMenuOverride.query.filter_by(meal_date=target_date, meal_type=meal_type).first()
        if override is None:
            rows = WeeklyMenuDish.query.filter_by(weekday=target_date.weekday(), meal_type=meal_type).all()
            return {"override": False, "dishes": [{"slug": x.dish_slug, "category": x.category} for x in rows]}
        return {"override": True, "dishes": [{"slug": x.dish_slug, "category": x.category} for x in override.dishes]}
    return {"error": "Invalid scope"}, 400


@app.route("/admin/menu", methods=["GET", "POST"])
@permission_required("can_manage_users")
def admin_menu():
    """Retain the old URL for bookmarks, redirecting managers to the dashboard."""
    flash(translate(
        "Weekly menu scheduling has been retired. You can manage the full dish catalog directly from the dashboard.",
        "ניהול התפריט השבועי בוטל. ניתן לנהל את רשימת המנות ישירות מתוך לוח הניהול."
    ), "info")
    return redirect(url_for("admin_dashboard"))


@app.get("/feedback/thanks")
def feedback_thanks():
    return render_template("thanks.html", leaderboard=compute_weekly_leaderboard())


@app.post("/suggest-dish")
@limiter.limit("5 per minute")
def suggest_dish():
    next_path = request.form.get("next", "/feedback").strip()
    if next_path not in {"/feedback", "/feedback/thanks"}:
        next_path = "/feedback"
    if not os.environ.get("DATABASE_URL"):
        flash(translate("The service is not configured yet.", "השירות עדיין אינו מוגדר."), "error")
        return redirect(next_path)
    if request.form.get("website", "").strip():
        return redirect(next_path)
    dish_name = request.form.get("dish_name", "").strip()
    diet_type = request.form.get("diet_type", "meat").strip().lower()
    if diet_type not in DIET_TYPES:
        diet_type = "meat"
    if len(dish_name) < 2 or len(dish_name) > 100:
        flash(translate("Please enter a dish name between 2 and 100 characters.", "יש להזין שם מנה באורך 2 עד 100 תווים."), "error")
        return redirect(next_path)
    db.session.add(DishSuggestion(dish_name=dish_name, diet_type=diet_type, status="pending"))
    db.session.commit()
    flash(translate("Thanks! Your dish suggestion was sent to the kitchen team.", "תודה! ההצעה שלך למנה חדשה נשלחה לצוות המטבח."), "success")
    return redirect(next_path)


@app.route("/admin/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def admin_login():
    if not os.environ.get("DATABASE_URL"):
        return render_template("setup_required.html", missing="DATABASE_URL in Render environment variables"), 503
    existing_user = current_admin_user()
    if request.method == "GET" and existing_user is not None:
        return redirect(
            url_for("admin_dashboard")
            if (existing_user.is_superadmin or existing_user.can_view_feedback or existing_user.can_manage_users)
            else url_for("index")
        )
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        now = datetime.now(timezone.utc)
        scope_keys = login_scope_keys(username)
        if is_login_locked(scope_keys, now):
            admin_audit(f"login_locked:{username[:60] or 'empty'}", actor_name=username[:100] or "anonymous")
            db.session.commit()
            flash(translate(
                "Too many failed sign-in attempts. Please wait 15 minutes and try again.",
                "בוצעו יותר מדי ניסיונות התחברות כושלים. יש להמתין 15 דקות ולנסות שוב.",
            ), "error")
            return render_template("admin_login.html"), 429

        user = AdminUser.query.filter_by(username=username, is_active=True).first()
        password_ok = check_password_hash(user.password_hash if user else DUMMY_PASSWORD_HASH, password)
        if user and password_ok and (user.is_superadmin or user.can_view_feedback or user.can_manage_users):
            clear_failed_logins(scope_keys)
            preferred_language = session.get("language", "en")
            session.clear()
            session["language"] = preferred_language
            session.permanent = True
            session["admin_authenticated"] = True
            session["admin_user_id"] = user.id
            session["admin_username"] = user.username
            admin_audit("login")
            db.session.commit()
            return redirect(url_for("admin_dashboard") if (user.is_superadmin or user.can_view_feedback) else url_for("admin_users"))

        locked_now = record_failed_login(scope_keys, now)
        audit_prefix = "login_locked" if locked_now else "failed_login"
        admin_audit(f"{audit_prefix}:{username[:60] or 'empty'}", actor_name=username[:100] or "anonymous")
        db.session.commit()
        if locked_now:
            flash(translate(
                "Too many failed sign-in attempts. Please wait 15 minutes and try again.",
                "בוצעו יותר מדי ניסיונות התחברות כושלים. יש להמתין 15 דקות ולנסות שוב.",
            ), "error")
            return render_template("admin_login.html"), 429
        flash(translate("The username or password is incorrect.", "שם המשתמש או הסיסמה אינם נכונים."), "error")
        return render_template("admin_login.html"), 401
    return render_template("admin_login.html")


@app.post("/admin/logout")
@admin_required
def admin_logout():
    admin_audit("logout")
    if os.environ.get("DATABASE_URL"):
        db.session.commit()
    preferred_language = session.get("language", "en")
    session.clear()
    session["language"] = preferred_language
    return redirect(url_for("index"))


def dashboard_response():
    if not os.environ.get("DATABASE_URL"):
        abort(503, description="DATABASE_URL is not configured.")
    actor = current_admin_user()
    can_view = bool(actor and (actor.is_superadmin or actor.can_view_feedback))
    can_manage = bool(actor and (actor.is_superadmin or actor.can_manage_users))
    is_super = bool(actor and actor.is_superadmin)

    filters = parse_dashboard_filters()
    analytics = compute_dashboard_analytics(filters) if can_view else {
        "total": 0, "averages": {}, "dish_rating_count": 0, "dish_rating_avg": None,
        "dish_results": [], "top_dishes": [], "attention_dishes": [],
        "kitchen_exceptions": {"dietary_summary": [], "issue_summary": [], "special_notes": [], "total_notes": 0},
        "quality_drops": [], "trend_days": [],
        "trend_delta": None, "recent": [], "recent_portions": {}, "recent_dishes": {},
        "recent_times": {}, "has_legacy_rows": False, "page": 1, "total_pages": 1,
        "preset_today": current_israel_now().date().isoformat(), "preset_7d": "", "preset_30d": "",
    }

    if can_manage and Dish.query.first() is None:
        seed_default_dishes()
    if can_manage and MenuTemplate.query.first() is None:
        seed_default_menu_templates()
    managed_dishes = Dish.query.order_by(Dish.is_active.desc(), Dish.sort_order.asc(), Dish.id.asc()).all() if can_manage else []
    today_pinned_slugs, today_dish_counts = get_today_dish_activity() if can_manage else (set(), {})
    is_he = session.get("language", "en") == "he"
    all_labels = get_all_dish_labels()
    pin_dish_options = [
        {
            "slug": d.slug,
            "name": d.name_he if is_he else d.name_en,
            "pinned": d.slug in today_pinned_slugs,
            "today_count": today_dish_counts.get(d.slug, 0),
        }
        for d in managed_dishes
        if d.is_active
    ]

    menu_templates = []
    if can_manage:
        for tpl in MenuTemplate.query.order_by(MenuTemplate.id.asc()).all():
            slugs = [s for s in (tpl.dish_slugs or "").split(",") if s]
            dish_names = [
                (all_labels[s][0] if is_he else all_labels[s][1]) if s in all_labels else s
                for s in slugs
            ]
            menu_templates.append({
                "id": tpl.id,
                "name": tpl.name,
                "slugs": slugs,
                "dish_names": dish_names,
                "default_duration": tpl.default_duration or "unlimited",
            })

    active_round = get_active_survey_round(create_if_missing=True)
    active_state, active_starts, active_ends = survey_round_state(active_round)
    active_round_votes = Feedback.query.filter_by(survey_round_id=active_round.id).count() if active_round else 0
    survey_history = compute_survey_history() if can_view else []
    active_starts_input = active_starts.astimezone(ISRAEL_TZ).strftime("%Y-%m-%dT%H:%M") if active_starts else ""
    active_ends_input = active_ends.astimezone(ISRAEL_TZ).strftime("%Y-%m-%dT%H:%M") if active_ends else ""
    active_ends_iso = active_ends.isoformat() if active_ends else ""
    direct_survey_url = public_feedback_url()
    participation = round_participation_status(active_round) if can_manage else {"expected": [], "responded": [], "pending": [], "pct": 0}
    ends_display = format_israel_datetime(active_ends) if active_ends else None
    reminder_message = build_reminder_message(
        participation["pending"],
        direct_survey_url,
        round_label=active_round.label if active_round else "",
        ends_str=ends_display,
        is_he=is_he,
    ) if can_manage else ""
    reminder_whatsapp_url = ("https://wa.me/?text=" + quote(reminder_message)) if reminder_message else ""
    filter_dish_options = [
        (slug, labels[0] if is_he else labels[1])
        for slug, labels in all_labels.items()
    ]
    filter_dish_options.sort(key=lambda item: item[1])

    pending_suggestions = []
    if can_manage:
        pending_suggestions = [
            {
                "id": s.id,
                "dish_name": s.dish_name,
                "diet_type": s.diet_type,
                "time": format_israel_datetime(s.created_at),
            }
            for s in DishSuggestion.query.filter_by(status="pending").order_by(DishSuggestion.created_at.desc()).limit(50).all()
        ]

    whatsapp_summary = build_whatsapp_summary(analytics, filters, is_he=is_he) if can_view else ""
    whatsapp_url = ("https://wa.me/?text=" + quote(whatsapp_summary)) if whatsapp_summary else ""

    users = AdminUser.query.order_by(AdminUser.role.desc(), AdminUser.username.asc()).all() if can_manage else []
    audit_logs = []
    lockout_rows = []
    if is_super:
        raw_audits = AdminAudit.query.order_by(AdminAudit.created_at.desc()).limit(50).all()
        audit_logs = [
            {
                "actor": row.admin_email,
                "action": row.action,
                "time": format_israel_datetime(row.created_at),
            }
            for row in raw_audits
        ]
        lockout_rows = [
            {
                "id": row.id,
                "scope_key": row.scope_key,
                "failed_count": row.failed_count,
                "locked_until": format_israel_datetime(row.locked_until),
            }
            for row in active_lockouts()
        ]

    return render_template(
        "admin.html",
        **analytics,
        users=users,
        managed_dishes=managed_dishes,
        pin_dish_options=pin_dish_options,
        today_pinned_count=len(today_pinned_slugs),
        menu_templates=menu_templates,
        pending_suggestions=pending_suggestions,
        whatsapp_summary=whatsapp_summary,
        whatsapp_url=whatsapp_url,
        direct_survey_url=direct_survey_url,
        participation=participation,
        reminder_message=reminder_message,
        reminder_whatsapp_url=reminder_whatsapp_url,
        active_round=active_round,
        active_round_state=active_state,
        active_round_starts_str=format_israel_datetime(active_starts) if active_starts else None,
        active_round_ends_str=ends_display,
        active_round_ends_iso=active_ends_iso,
        active_round_starts_input=active_starts_input,
        active_round_ends_input=active_ends_input,
        active_round_votes=active_round_votes,
        survey_history=survey_history,
        filter_dish_options=filter_dish_options,
        audit_logs=audit_logs,
        lockout_rows=lockout_rows,
        can_view_feedback=can_view,
        can_manage_users=can_manage,
        date_from=filters["date_from_raw"],
        date_to=filters["date_to_raw"],
        meal_filter=filters["meal_filter"],
        dish_filter=filters["dish_filter"],
        round_filter=filters["round_filter"],
        sort_by=filters["sort_by"],
        show_legacy=filters["show_legacy"],
    )


@app.get("/admin")
@admin_required
def admin_dashboard():
    actor = current_admin_user()
    if actor and not (actor.is_superadmin or actor.can_view_feedback or actor.can_manage_users):
        abort(403)
    return dashboard_response()


@app.get("/admin/export.csv")
@permission_required("can_view_feedback")
def admin_export_csv():
    if not os.environ.get("DATABASE_URL"):
        abort(503, description="DATABASE_URL is not configured.")
    filters = parse_dashboard_filters()
    payload = build_feedback_csv(filters)
    admin_audit("exported feedback csv")
    db.session.commit()
    return Response(
        payload,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="yeshiva-dining-feedback.csv"'},
    )


@app.get("/admin/report")
@permission_required("can_view_feedback")
def admin_printable_report():
    if not os.environ.get("DATABASE_URL"):
        abort(503, description="DATABASE_URL is not configured.")
    filters = parse_dashboard_filters()
    analytics = compute_dashboard_analytics(filters)
    return render_template(
        "admin_report.html",
        **analytics,
        date_from=filters["date_from_raw"],
        date_to=filters["date_to_raw"],
        generated_at=format_israel_datetime(datetime.now(timezone.utc)),
    )


@app.post("/admin/suggestions/<int:suggestion_id>/approve")
@permission_required("can_manage_users")
def approve_dish_suggestion(suggestion_id):
    suggestion = db.session.get(DishSuggestion, suggestion_id)
    if suggestion is None:
        abort(404)
    if Dish.query.first() is None:
        seed_default_dishes()
    name_he = request.form.get("name_he", suggestion.dish_name).strip()
    name_en = request.form.get("name_en", suggestion.dish_name).strip()
    diet_type = request.form.get("diet_type", suggestion.diet_type).strip().lower()
    if diet_type not in DIET_TYPES:
        diet_type = "meat"
    if not name_he or not name_en or len(name_he) > 160 or len(name_en) > 160:
        flash(translate("Provide valid Hebrew and English dish names.", "יש להזין שמות מנה תקינים בעברית ובאנגלית."), "error")
        return redirect(url_for("admin_dashboard") + "#suggestions")
    slug = _slugify_dish(name_en)
    max_order = db.session.query(db.func.max(Dish.sort_order)).scalar() or 0
    db.session.add(Dish(
        slug=slug,
        name_he=name_he,
        name_en=name_en,
        diet_type=diet_type,
        is_active=True,
        sort_order=max_order + 10,
    ))
    suggestion.status = "approved"
    admin_audit("approved suggestion " + slug)
    db.session.commit()
    flash(translate("Suggestion approved and added to the dish catalog.", "ההצעה אושרה ונוספה לקטלוג המנות."), "success")
    return redirect(url_for("admin_dashboard") + "#suggestions")


@app.post("/admin/suggestions/<int:suggestion_id>/dismiss")
@permission_required("can_manage_users")
def dismiss_dish_suggestion(suggestion_id):
    suggestion = db.session.get(DishSuggestion, suggestion_id)
    if suggestion is None:
        abort(404)
    suggestion.status = "dismissed"
    admin_audit(f"dismissed suggestion #{suggestion.id}")
    db.session.commit()
    flash(translate("Suggestion dismissed.", "ההצעה נדחתה."), "info")
    return redirect(url_for("admin_dashboard") + "#suggestions")


@app.get("/api/admin/live-status")
@permission_required("can_view_feedback")
def admin_live_status():
    """Lightweight JSON endpoint for live auto-refresh on the admin dashboard."""
    if not os.environ.get("DATABASE_URL"):
        return {"error": "unconfigured"}, 503
    active_round = get_active_survey_round(create_if_missing=True)
    state, _starts, ends = survey_round_state(active_round)
    active_votes = Feedback.query.filter_by(survey_round_id=active_round.id).count() if active_round else 0
    total_feedback = Feedback.query.count()
    rating_count, rating_avg = db.session.query(db.func.count(DishRating.id), db.func.avg(DishRating.rating)).one()
    part = round_participation_status(active_round)
    return {
        "round_id": active_round.id if active_round else None,
        "state": state,
        "active_round_votes": int(active_votes),
        "total_feedback": int(total_feedback),
        "dish_rating_count": int(rating_count or 0),
        "dish_rating_avg": round(float(rating_avg), 2) if rating_avg is not None else None,
        "pending_count": len(part["pending"]),
        "expected_count": len(part["expected"]),
        "ends_iso": ends.isoformat() if ends else "",
    }


@app.post("/admin/dishes/pin-today")
@permission_required("can_manage_users")
def pin_today_dishes():
    """Pin selected dishes to the top of today's student survey (auto-expires at midnight Israel time)."""
    if Dish.query.first() is None:
        seed_default_dishes()
    today = current_israel_now().date()
    selected = set(request.form.getlist("pinned_slug"))
    pinned_slugs = []
    for dish in Dish.query.order_by(Dish.sort_order.asc(), Dish.id.asc()).all():
        if dish.is_active and dish.slug in selected:
            dish.pinned_date = today
            pinned_slugs.append(dish.slug)
        elif dish.pinned_date is not None:
            dish.pinned_date = None
    active_round = get_active_survey_round(create_if_missing=True)
    if active_round is not None:
        active_round.pinned_slugs_snapshot = ",".join(pinned_slugs)[:1000]
    pinned_count = len(pinned_slugs)
    admin_audit(f"pinned {pinned_count} dishes for {today.isoformat()}")
    db.session.commit()
    if pinned_count:
        flash(translate(
            f"Pinned {pinned_count} dishes to the top of today's survey.",
            f"הוצמדו {pinned_count} מנות לראש הסקר של היום.",
        ), "success")
    else:
        flash(translate(
            "Cleared today's pinned dishes. Trending dishes will still appear automatically.",
            "הצמדות היום נוקו. מנות שידורגו היום עדיין יעלו אוטומטית לראש הסקר.",
        ), "info")
    return redirect(url_for("admin_dashboard") + "#today-pins")


def _clean_dish_tags(raw_tags):
    clean = []
    for tag in raw_tags:
        code = (tag or "").strip().lower()
        if code in DISH_EXTRA_TAG_MAP and code not in clean:
            clean.append(code)
    return ",".join(clean)


@app.post("/admin/dishes")
@permission_required("can_manage_users")
def create_admin_dish():
    if Dish.query.first() is None:
        seed_default_dishes()
    name_he = request.form.get("name_he", "").strip()
    name_en = request.form.get("name_en", "").strip()
    diet_type = request.form.get("diet_type", "meat").strip().lower()
    tags_str = _clean_dish_tags(request.form.getlist("dish_tags"))
    if not name_he or not name_en or len(name_he) > 160 or len(name_en) > 160:
        flash(translate("Provide both Hebrew and English dish names (up to 160 characters).", "יש להזין שם מנה בעברית ובאנגלית (עד 160 תווים)."), "error")
        return redirect(url_for("admin_dashboard") + "#dish-catalog")
    if diet_type not in DIET_TYPES:
        diet_type = "meat"
    slug = _slugify_dish(name_en)
    max_order = db.session.query(db.func.max(Dish.sort_order)).scalar() or 0
    db.session.add(Dish(
        slug=slug,
        name_he=name_he,
        name_en=name_en,
        diet_type=diet_type,
        tags=tags_str,
        is_active=True,
        sort_order=max_order + 10,
    ))
    admin_audit("created dish " + slug)
    db.session.commit()
    flash(translate("Dish added to the catalog.", "המנה נוספה לקטלוג בהצלחה."), "success")
    return redirect(url_for("admin_dashboard") + "#dish-catalog")


@app.post("/admin/dishes/<int:dish_id>/update")
@permission_required("can_manage_users")
def update_admin_dish(dish_id):
    dish = db.session.get(Dish, dish_id)
    if dish is None:
        abort(404)
    name_he = request.form.get("name_he", "").strip()
    name_en = request.form.get("name_en", "").strip()
    diet_type = request.form.get("diet_type", dish.diet_type).strip().lower()
    if not name_he or not name_en or len(name_he) > 160 or len(name_en) > 160:
        flash(translate("Dish names cannot be empty.", "שמות המנה אינם יכולים להיות ריקים."), "error")
        return redirect(url_for("admin_dashboard") + "#dish-catalog")
    if diet_type not in DIET_TYPES:
        diet_type = dish.diet_type
    dish.name_he = name_he
    dish.name_en = name_en
    dish.diet_type = diet_type
    if "tags_submitted" in request.form:
        dish.tags = _clean_dish_tags(request.form.getlist("dish_tags"))
    dish.is_active = request.form.get("is_active") == "on"
    admin_audit("updated dish " + dish.slug)
    db.session.commit()
    flash(translate("Dish updated.", "פרטי המנה עודכנו."), "success")
    return redirect(url_for("admin_dashboard") + "#dish-catalog")


@app.post("/admin/account/password")
@admin_required
def change_own_password():
    actor = current_admin_user()
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")
    if not check_password_hash(actor.password_hash, current_password):
        flash(translate("Your current password is incorrect.", "הסיסמה הנוכחית שגויה."), "error")
        return redirect(url_for("admin_dashboard") + "#security")
    if len(new_password) < 12:
        flash(translate("New passwords must be at least 12 characters.", "סיסמה חדשה חייבת להכיל לפחות 12 תווים."), "error")
        return redirect(url_for("admin_dashboard") + "#security")
    if new_password != confirm_password:
        flash(translate("The new password confirmation does not match.", "אימות הסיסמה החדשה אינו תואם."), "error")
        return redirect(url_for("admin_dashboard") + "#security")
    actor.password_hash = generate_password_hash(new_password)
    admin_audit("changed own password")
    db.session.commit()
    flash(translate("Your password has been updated.", "הסיסמה שלך עודכנה בהצלחה."), "success")
    return redirect(url_for("admin_dashboard") + "#security")


def _compute_preset_window(preset, now_utc):
    now_il = now_utc.astimezone(ISRAEL_TZ)
    if preset == "30m":
        return now_utc, now_utc + timedelta(minutes=30)
    if preset == "60m":
        return now_utc, now_utc + timedelta(minutes=60)
    if preset == "120m":
        return now_utc, now_utc + timedelta(minutes=120)
    if preset == "today":
        end_il = now_il.replace(hour=23, minute=59, second=59, microsecond=0)
        return now_utc, end_il.astimezone(timezone.utc)
    if preset == "unlimited":
        return now_utc, None
    return None, None


@app.post("/admin/survey/schedule")
@permission_required("can_manage_users")
def update_survey_schedule():
    """Configure the active survey time window (Israel local time) and enforce 1 vote per person."""
    active_round = get_active_survey_round(create_if_missing=True)
    now_utc = datetime.now(timezone.utc)
    preset = request.form.get("preset", "").strip().lower()
    label = request.form.get("label", "").strip()[:120]

    if preset in {"30m", "60m", "120m", "today", "unlimited"}:
        starts_utc, ends_utc = _compute_preset_window(preset, now_utc)
    else:
        starts_raw = request.form.get("starts_at", "").strip()
        ends_raw = request.form.get("ends_at", "").strip()
        try:
            starts_local = datetime.strptime(starts_raw, "%Y-%m-%dT%H:%M").replace(tzinfo=ISRAEL_TZ) if starts_raw else now_utc.astimezone(ISRAEL_TZ)
            ends_local = datetime.strptime(ends_raw, "%Y-%m-%dT%H:%M").replace(tzinfo=ISRAEL_TZ) if ends_raw else None
        except ValueError:
            flash(translate("Invalid date/time format for survey schedule.", "פורמט תאריך או שעה לא תקין להגדרת זמן הסקר."), "error")
            return redirect(url_for("admin_dashboard") + "#survey-control")
        if ends_local is not None and ends_local <= starts_local:
            flash(translate("The survey end time must be after the start time.", "זמן הסיום של הסקר חייב להיות אחרי זמן ההתחלה."), "error")
            return redirect(url_for("admin_dashboard") + "#survey-control")
        starts_utc = starts_local.astimezone(timezone.utc)
        ends_utc = ends_local.astimezone(timezone.utc) if ends_local else None

    active_round.starts_at = starts_utc
    active_round.ends_at = ends_utc
    active_round.strict_single_vote = True
    if label or "label" in request.form:
        active_round.label = label
    admin_audit(f"updated survey schedule round #{active_round.id}")
    db.session.commit()
    flash(translate(
        "Survey time window updated. Each student can vote once during this window.",
        "זמן הסקר עודכן. בזמן המוגדר כל תלמיד יכול להצביע פעם אחת בלבד.",
    ), "success")
    return redirect(url_for("admin_dashboard") + "#survey-control")


@app.post("/admin/survey/reset")
@permission_required("can_manage_users")
def reset_survey_round():
    """Start a fresh survey round while preserving 100% of historical surveys and ratings."""
    now_utc = datetime.now(timezone.utc)
    label = request.form.get("label", "").strip()[:120]
    duration = request.form.get("duration", "unlimited").strip().lower()
    starts_utc, ends_utc = _compute_preset_window(duration if duration in {"30m", "60m", "120m", "today", "unlimited"} else "unlimited", now_utc)

    today_pinned, _ = get_today_dish_activity()
    pinned_snapshot = ",".join(sorted(today_pinned))[:1000]

    for prev in SurveyRound.query.filter_by(is_active=True).all():
        prev.is_active = False
        prev.closed_at = now_utc

    new_round = SurveyRound(
        label=label,
        starts_at=starts_utc,
        ends_at=ends_utc,
        is_active=True,
        strict_single_vote=True,
        pinned_slugs_snapshot=pinned_snapshot,
    )
    db.session.add(new_round)
    db.session.flush()
    admin_audit(f"reset survey -> round #{new_round.id}")
    db.session.commit()
    flash(translate(
        f"Survey reset: round #{new_round.id} is now active. All previous survey history is preserved.",
        f"הסקר אופס ונפתח סבב חדש (#{new_round.id}). כל ההיסטוריה של הסקרים הקודמים נשמרה.",
    ), "success")
    return redirect(url_for("admin_dashboard", round_id=new_round.id) + "#survey-control")


def _apply_pinned_slugs(slugs):
    today = current_israel_now().date()
    selected = set(slugs)
    applied = []
    for dish in Dish.query.order_by(Dish.sort_order.asc(), Dish.id.asc()).all():
        if dish.is_active and dish.slug in selected:
            dish.pinned_date = today
            applied.append(dish.slug)
        elif dish.pinned_date is not None:
            dish.pinned_date = None
    return applied


@app.post("/admin/survey/<int:round_id>/clone")
@permission_required("can_manage_users")
def clone_survey_round(round_id):
    """Duplicate a previous survey round (label, pinned dishes, and roster) into a fresh active round."""
    source = db.session.get(SurveyRound, round_id)
    if source is None:
        abort(404)
    now_utc = datetime.now(timezone.utc)
    ends_utc = None
    if source.starts_at and source.ends_at:
        src_start = source.starts_at if source.starts_at.tzinfo else source.starts_at.replace(tzinfo=timezone.utc)
        src_end = source.ends_at if source.ends_at.tzinfo else source.ends_at.replace(tzinfo=timezone.utc)
        if src_end > src_start:
            ends_utc = now_utc + (src_end - src_start)

    for prev in SurveyRound.query.filter_by(is_active=True).all():
        prev.is_active = False
        prev.closed_at = now_utc

    pinned_slugs = [s for s in (source.pinned_slugs_snapshot or "").split(",") if s]
    applied_slugs = _apply_pinned_slugs(pinned_slugs) if pinned_slugs else []

    new_round = SurveyRound(
        label=source.label,
        starts_at=now_utc,
        ends_at=ends_utc,
        is_active=True,
        strict_single_vote=True,
        pinned_slugs_snapshot=",".join(applied_slugs)[:1000],
        expected_participants=source.expected_participants or "",
        responded_participants="",
    )
    db.session.add(new_round)
    db.session.flush()
    admin_audit(f"cloned survey round #{source.id} -> #{new_round.id}")
    db.session.commit()
    flash(translate(
        f"Cloned round #{source.id} into new active round #{new_round.id}.",
        f"סבב #{source.id} שוכפל לסבב פעיל חדש (#{new_round.id}).",
    ), "success")
    return redirect(url_for("admin_dashboard", round_id=new_round.id) + "#survey-control")


@app.post("/admin/survey/participants")
@permission_required("can_manage_users")
def update_survey_participants():
    """Save the optional participant roster for tracking who has not voted yet in the active round."""
    active_round = get_active_survey_round(create_if_missing=True)
    raw = request.form.get("expected_participants", "")
    names = parse_name_lines(raw)[:300]
    active_round.expected_participants = "\n".join(names)
    # Keep only responded names still in the roster
    valid_keys = {n.casefold() for n in names}
    kept_responded = [n for n in parse_name_lines(active_round.responded_participants) if n.casefold() in valid_keys]
    active_round.responded_participants = "\n".join(kept_responded)
    admin_audit(f"updated participant roster ({len(names)} names) round #{active_round.id}")
    db.session.commit()
    flash(translate(
        f"Saved participant list ({len(names)} people) for round #{active_round.id}.",
        f"רשימת המשתתפים נשמרה ({len(names)} שמות) עבור סבב #{active_round.id}.",
    ), "success")
    return redirect(url_for("admin_dashboard") + "#participation-tracker")


@app.post("/admin/survey/participants/toggle")
@permission_required("can_manage_users")
def toggle_survey_participant():
    """Mark or unmark a participant as having voted in the active round."""
    active_round = get_active_survey_round(create_if_missing=True)
    target = " ".join(request.form.get("participant_name", "").split()).strip()[:80]
    expected = parse_name_lines(active_round.expected_participants)
    matched = next((n for n in expected if n.casefold() == target.casefold()), None)
    if matched is None:
        flash(translate("Participant not found in this round.", "המשתתף לא נמצא ברשימת הסבב."), "error")
        return redirect(url_for("admin_dashboard") + "#participation-tracker")
    responded = parse_name_lines(active_round.responded_participants)
    if any(n.casefold() == matched.casefold() for n in responded):
        responded = [n for n in responded if n.casefold() != matched.casefold()]
    else:
        responded.append(matched)
    active_round.responded_participants = "\n".join(responded)
    admin_audit(f"toggled participant status round #{active_round.id}")
    db.session.commit()
    return redirect(url_for("admin_dashboard") + "#participation-tracker")


@app.post("/admin/menu-templates")
@permission_required("can_manage_users")
def create_menu_template():
    """Save selected or currently pinned dishes as a reusable menu template."""
    name = " ".join(request.form.get("template_name", "").split()).strip()[:120]
    duration = request.form.get("default_duration", "120m").strip().lower()
    if duration not in {"30m", "60m", "120m", "today", "unlimited"}:
        duration = "120m"
    selected = request.form.getlist("template_slug")
    if not selected:
        today_pinned, _ = get_today_dish_activity()
        selected = sorted(today_pinned)
    valid_slugs = {d.slug for d in Dish.query.filter_by(is_active=True).all()}
    clean_slugs = [s for s in selected if s in valid_slugs]
    if len(name) < 2:
        flash(translate("Give the menu template a name (at least 2 characters).", "יש להזין שם לתבנית (לפחות 2 תווים)."), "error")
        return redirect(url_for("admin_dashboard") + "#menu-templates")
    if not clean_slugs:
        flash(translate("Pin or select at least one dish before saving a template.", "יש להצמיד או לבחור לפחות מנה אחת לפני שמירת תבנית."), "error")
        return redirect(url_for("admin_dashboard") + "#menu-templates")
    existing = MenuTemplate.query.filter_by(name=name).first()
    if existing:
        existing.dish_slugs = ",".join(clean_slugs)[:1000]
        existing.default_duration = duration
    else:
        db.session.add(MenuTemplate(
            name=name,
            dish_slugs=",".join(clean_slugs)[:1000],
            default_duration=duration,
        ))
    admin_audit(f"saved menu template {name[:60]}")
    db.session.commit()
    flash(translate(f"Menu template '{name}' saved.", f"התבנית '{name}' נשמרה בהצלחה."), "success")
    return redirect(url_for("admin_dashboard") + "#menu-templates")


@app.post("/admin/menu-templates/<int:template_id>/apply")
@permission_required("can_manage_users")
def apply_menu_template(template_id):
    """Apply a reusable menu template: pin its dishes today and optionally start a fresh round."""
    tpl = db.session.get(MenuTemplate, template_id)
    if tpl is None:
        abort(404)
    if Dish.query.first() is None:
        seed_default_dishes()
    slugs = [s for s in (tpl.dish_slugs or "").split(",") if s]
    applied = _apply_pinned_slugs(slugs)
    start_round = request.form.get("start_round") == "1"
    if start_round:
        now_utc = datetime.now(timezone.utc)
        starts_utc, ends_utc = _compute_preset_window(
            tpl.default_duration if tpl.default_duration in {"30m", "60m", "120m", "today", "unlimited"} else "unlimited",
            now_utc,
        )
        for prev in SurveyRound.query.filter_by(is_active=True).all():
            prev.is_active = False
            prev.closed_at = now_utc
        new_round = SurveyRound(
            label=tpl.name,
            starts_at=starts_utc,
            ends_at=ends_utc,
            is_active=True,
            strict_single_vote=True,
            pinned_slugs_snapshot=",".join(applied)[:1000],
        )
        db.session.add(new_round)
        db.session.flush()
        admin_audit(f"applied template #{tpl.id} -> new round #{new_round.id}")
        db.session.commit()
        flash(translate(
            f"Applied template '{tpl.name}' ({len(applied)} dishes) and opened round #{new_round.id}.",
            f"התבנית '{tpl.name}' הופעלה ({len(applied)} מנות) ונפתח סבב חדש (#{new_round.id}).",
        ), "success")
        return redirect(url_for("admin_dashboard", round_id=new_round.id) + "#survey-control")

    active_round = get_active_survey_round(create_if_missing=True)
    if active_round is not None:
        active_round.pinned_slugs_snapshot = ",".join(applied)[:1000]
    admin_audit(f"applied template #{tpl.id} ({len(applied)} dishes)")
    db.session.commit()
    flash(translate(
        f"Applied template '{tpl.name}' — pinned {len(applied)} dishes for today.",
        f"התבנית '{tpl.name}' הוחלה — הוצמדו {len(applied)} מנות להיום.",
    ), "success")
    return redirect(url_for("admin_dashboard") + "#today-pins")


@app.post("/admin/menu-templates/<int:template_id>/delete")
@permission_required("can_manage_users")
def delete_menu_template(template_id):
    tpl = db.session.get(MenuTemplate, template_id)
    if tpl is None:
        abort(404)
    name = tpl.name
    db.session.delete(tpl)
    admin_audit(f"deleted menu template {name[:60]}")
    db.session.commit()
    flash(translate(f"Deleted template '{name}'.", f"התבנית '{name}' נמחקה."), "info")
    return redirect(url_for("admin_dashboard") + "#menu-templates")


@app.post("/admin/security/unlock/<int:attempt_id>")
@superadmin_required
def unlock_login_attempt(attempt_id):
    attempt = db.session.get(AdminLoginAttempt, attempt_id)
    if attempt is None:
        abort(404)
    scope_key = attempt.scope_key
    db.session.delete(attempt)
    admin_audit("unlocked " + scope_key)
    db.session.commit()
    flash(translate("Lockout cleared.", "הנעילה שוחררה."), "success")
    return redirect(url_for("admin_dashboard") + "#security")


@app.route("/admin/users", methods=["GET", "POST"])
@permission_required("can_manage_users")
def admin_users():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", username):
            flash(translate("Username must be 3–100 characters using letters, numbers, dot, underscore, or hyphen.", "שם המשתמש חייב להכיל 3–100 תווים באנגלית, מספרים, נקודה, קו תחתון או מקף."), "error")
        elif len(password) < 12:
            flash(translate("Use a password of at least 12 characters.", "יש לבחור סיסמה באורך 12 תווים לפחות."), "error")
        elif AdminUser.query.filter_by(username=username).first():
            flash(translate("That username already exists.", "שם המשתמש כבר קיים."), "error")
        else:
            user = AdminUser(
                username=username,
                password_hash=generate_password_hash(password),
                role="manager",
                is_active=True,
                can_view_feedback=request.form.get("can_view_feedback") == "on",
                can_manage_users=request.form.get("can_manage_users") == "on",
                created_by=session.get("admin_username", "admin"),
            )
            db.session.add(user)
            admin_audit("created user " + username)
            db.session.commit()
            flash(translate("User created.", "המשתמש נוצר בהצלחה."), "success")
            return redirect(url_for("admin_dashboard") + "#user-management")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/users/<int:user_id>/update")
@permission_required("can_manage_users")
def update_admin_user(user_id):
    user = db.session.get(AdminUser, user_id)
    if user is None:
        abort(404)
    actor = current_admin_user()
    if user.is_superadmin:
        flash(translate("The permanent super administrator cannot be changed here.", "לא ניתן לשנות כאן את מנהל-העל הקבוע."), "error")
        return redirect(url_for("admin_dashboard") + "#user-management")
    if actor and actor.id == user.id and request.form.get("is_active") != "on":
        flash(translate("You cannot deactivate your own account.", "לא ניתן להשבית את החשבון שלך בזמן שאתה מחובר."), "error")
        return redirect(url_for("admin_dashboard") + "#user-management")
    if actor and actor.id == user.id and request.form.get("can_view_feedback") != "on" and request.form.get("can_manage_users") != "on":
        flash(translate("Keep at least one permission on your own account.", "יש להשאיר לפחות הרשאה אחת בחשבון שלך."), "error")
        return redirect(url_for("admin_dashboard") + "#user-management")
    new_password = request.form.get("new_password", "")
    if new_password and len(new_password) < 12:
        flash(translate("New passwords must be at least 12 characters.", "סיסמה חדשה חייבת להכיל לפחות 12 תווים."), "error")
        return redirect(url_for("admin_dashboard") + "#user-management")
    user.can_view_feedback = request.form.get("can_view_feedback") == "on"
    user.can_manage_users = request.form.get("can_manage_users") == "on"
    user.is_active = request.form.get("is_active") == "on"
    if new_password:
        user.password_hash = generate_password_hash(new_password)
    admin_audit("updated user " + user.username)
    db.session.commit()
    flash(translate("User permissions updated.", "הרשאות המשתמש עודכנו."), "success")
    return redirect(url_for("admin_dashboard") + "#user-management")


def public_feedback_url():
    return (APP_BASE_URL or request.url_root.rstrip("/")) + url_for("feedback")


@app.get("/admin/qr.png")
@permission_required("can_view_feedback")
def admin_qr_code():
    qr_image = qrcode.make(public_feedback_url())
    image_buffer = io.BytesIO()
    qr_image.save(image_buffer, format="PNG")
    image_buffer.seek(0)
    return send_file(image_buffer, mimetype="image/png", download_name="yeshiva-dining-feedback-qr.png", max_age=0)


@app.get("/admin/qr-flyer")
@permission_required("can_view_feedback")
def admin_qr_flyer():
    return render_template(
        "admin_qr_flyer.html",
        feedback_url=public_feedback_url(),
    )


@app.errorhandler(CSRFError)
def handle_csrf_error(_error):
    flash(translate(
        "Your form session expired. Please refresh and submit again.",
        "פג תוקף אסימון האבטחה של הטופס. רעננו את הדף ונסו שוב.",
    ), "error")
    target = request.referrer if request.referrer and urlsplit(request.referrer).netloc == request.host else url_for("index")
    return redirect(target), 302


@app.errorhandler(413)
def too_large(_error):
    return "Request too large.", 413


@app.errorhandler(429)
def rate_limited(_error):
    return render_template("error.html", code=429, message=translate("Too many requests. Please wait and try again.", "נשלחו יותר מדי בקשות. המתינו ונסו שוב.")), 429


@app.errorhandler(500)
def internal_server_error(error):
    db.session.rollback()
    app.logger.exception("Unhandled server error on %s: %s", request.path, error)
    return render_template(
        "error.html",
        code=500,
        message=translate(
            "Something unexpected happened while loading this page. Please refresh and try again.",
            "אירעה תקלה זמנית בטעינת הדף. נסו לרענן ולנסות שוב בעוד רגע.",
        ),
    ), 500


@app.cli.command("init-db")
def init_db():
    """Create tables and run additive migrations without deleting existing data."""
    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("Set DATABASE_URL before initializing the database.")
    with app.app_context():
        run_schema_migrations()
    print("Database tables and migrations are ready.")


@app.cli.command("migrate-db")
def migrate_db():
    """Run any pending versioned additive schema migrations."""
    with app.app_context():
        run_schema_migrations()
    print("Schema migrations applied.")


@app.cli.command("reset-superadmin-password")
def reset_superadmin_password():
    """Reset the bootstrap superadmin password from ADMIN_PASSWORD."""
    password = os.environ.get("ADMIN_PASSWORD", "")
    username = os.environ.get("ADMIN_USERNAME", "admin").strip() or "admin"
    if len(password) < 12:
        raise RuntimeError("ADMIN_PASSWORD must be set to at least 12 characters.")
    with app.app_context():
        user = AdminUser.query.filter_by(username=username, role="superadmin").first()
        if user is None:
            raise RuntimeError(f"Superadmin '{username}' was not found.")
        user.password_hash = generate_password_hash(password)
        db.session.commit()
    print(f"Password updated for superadmin '{username}'.")


@app.cli.command("clear-feedback")
def clear_feedback_cli():
    """Delete all feedback, dish ratings, portion ratings, and anonymous tokens."""
    with app.app_context():
        ratings = DishRating.query.delete(synchronize_session=False)
        PortionRating.query.delete(synchronize_session=False)
        feedbacks = Feedback.query.delete(synchronize_session=False)
        AnonymousSubmission.query.delete(synchronize_session=False)
        db.session.commit()
    print(f"Cleared {feedbacks} feedback records and {ratings} dish ratings.")


# Apply additive schema migrations on startup and seed the permanent bootstrap admin once.
if os.environ.get("DATABASE_URL"):
    with app.app_context():
        try:
            _bootstrap_database_once()
            app.logger.info("Database schema and migrations are available.")
        except Exception:
            db.session.rollback()
            app.logger.exception("Database schema bootstrap failed; on-demand self-heal will retry.")
