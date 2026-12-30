import csv
import hashlib
import hmac
import io
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from functools import wraps
from urllib.parse import urlsplit

import qrcode
from flask import Flask, Response, abort, flash, make_response, redirect, render_template, request, send_file, session, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import UniqueConstraint, func, text
from sqlalchemy.exc import IntegrityError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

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
db = SQLAlchemy(app)
csrf = CSRFProtect(app)
limiter = Limiter(get_remote_address, app=app, default_limits=[], storage_uri="memory://")

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "").rstrip("/")
RESPONDENT_COOKIE = "dining_respondent"
RESPONDENT_COOKIE_MAX_AGE = 60 * 60 * 24 * 365
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60
DUMMY_PASSWORD_HASH = generate_password_hash("dummy-timing-guard-not-a-real-password")

MENU_DISHES = [
    [
        "thai-meat-noodles",
        "בשר עם נודלס בסגנון תיאלנדי",
        "Thai-style meat with noodles"
    ],
    [
        "sweet-chili-shnitzel",
        "שניצלונים ברוטב צילי מתוק",
        "Chicken schnitzel bites in sweet chili sauce"
    ],
    [
        "sweet-sour-chicken",
        "רצועות חזה עוף ברוטב חמוץ מתוק",
        "Chicken breast strips in sweet and sour sauce"
    ],
    [
        "chicken-mushrooms",
        "רצועות חזה עוף מוקפצות עם פטריות",
        "Stir-fried chicken breast strips with mushrooms"
    ],
    [
        "chicken-onion",
        "חזה עוף עם בצל",
        "Chicken breast with onion"
    ],
    [
        "bbq-chicken",
        "חזה עוף ברוטב ברביקיו",
        "Chicken breast in barbecue sauce"
    ],
    [
        "turkey-mushroom",
        "חזה הודו ברוטב פטריות",
        "Turkey breast in mushroom sauce"
    ],
    [
        "sliced-meat-sauces",
        "גושי בשר בחיתוך של הטבחים עם רטבים",
        "Chef-cut meat pieces with sauces"
    ],
    [
        "bolognese",
        "בלונז",
        "Bolognese"
    ],
    [
        "hamburger",
        "המבורגר",
        "Hamburger"
    ],
    [
        "schnitzel",
        "שניצלים",
        "Schnitzel"
    ],
    [
        "chicken-on-bone",
        "עוף עם עצם ברוטב",
        "Bone-in chicken in sauce"
    ],
    [
        "shawarma",
        "שווארמה",
        "Shawarma"
    ],
    [
        "beef-goulash",
        "גולאש בשר",
        "Beef goulash"
    ],
    [
        "deli",
        "דלי",
        "Deli"
    ],
    [
        "chinese-chicken",
        "רצועות עוף מוקפצות בסגנון סיני",
        "Chinese-style stir-fried chicken strips"
    ],
    [
        "meat-focaccia",
        "פוקצ'ה עם בשר",
        "Focaccia with meat"
    ],
    [
        "grilled-pargit",
        "פרגית בגריל",
        "Grilled pargit (boneless chicken thigh)"
    ],
    [
        "shnitzel-bites",
        "שניצלונים",
        "Chicken schnitzel bites"
    ],
    [
        "roast-beef-mushroom",
        "צלי בשר ברוטב פטריות",
        "Roast beef in mushroom sauce"
    ],
    [
        "cholent",
        "צ'ולנט",
        "Cholent"
    ],
    [
        "deli-roll",
        "דלי רול",
        "Deli roll"
    ],
    [
        "kube",
        "קובה",
        "Kubeh"
    ],
    [
        "chicken-lettuce-salad",
        "סלט חסה ועוף",
        "Chicken and lettuce salad"
    ],
    [
        "potato-kugel",
        "קוגל תפוחי אדמה",
        "Potato kugel"
    ],
    [
        "meat-borekas",
        "בורקס בשר",
        "Meat bourekas"
    ],
    [
        "pizza",
        "פיצה",
        "Pizza"
    ],
    [
        "pasta-sauces",
        "פסטה ורטבים",
        "Pasta with choice of sauces"
    ],
    [
        "falafel",
        "פלאפל",
        "Falafel"
    ],
    [
        "lasagna",
        "לזניה",
        "Lasagna"
    ],
    [
        "salmon",
        "סלמון",
        "Salmon"
    ],
    [
        "eggroll",
        "אגרול",
        "Egg roll"
    ],
    [
        "fish-chips",
        "פיש אנד צ'יפס",
        "Fish and chips"
    ],
    [
        "grilled-cheese",
        "גריל טוסט",
        "Grilled cheese toastie"
    ],
    [
        "pizza-pockets",
        "כיס פיצה",
        "Pizza pockets"
    ],
    [
        "baked-ziti",
        "בייקד זיטי",
        "Baked ziti"
    ],
    [
        "ravioli",
        "רביולי",
        "Ravioli"
    ],
    [
        "sushi-bowl",
        "סושי פתוח",
        "Sushi bowl"
    ]
]


class Feedback(db.Model):
    id = db.Column(db.Integer, primary_key=True)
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
    __table_args__ = (UniqueConstraint("feedback_id", "dish_slug", name="uq_feedback_dish_rating"),)

class PortionRating(db.Model):
    __tablename__ = "portion_ratings"
    id = db.Column(db.Integer, primary_key=True)
    feedback_id = db.Column(db.Integer, db.ForeignKey("feedback.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    rating = db.Column(db.Integer, nullable=False)


class AnonymousSubmission(db.Model):
    __tablename__ = "anonymous_submissions"
    id = db.Column(db.Integer, primary_key=True)
    respondent_hash = db.Column(db.String(64), nullable=False)
    meal_date = db.Column(db.Date, nullable=False)
    meal_type = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        UniqueConstraint("respondent_hash", "meal_date", "meal_type", name="uq_anonymous_respondent_meal"),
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


def current_admin_user():
    user_id = session.get("admin_user_id")
    if not user_id:
        return None
    user = db.session.get(AdminUser, user_id)
    if user is None or not user.is_active:
        session.clear()
        return None
    return user


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if current_admin_user() is None:
            flash(translate("Please sign in to access the admin dashboard.", "יש להתחבר כדי להיכנס ללוח הניהול."), "error")
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapped


def permission_required(permission):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user = current_admin_user()
            if user is None:
                flash(translate("Please sign in to access the admin dashboard.", "יש להתחבר כדי להיכנס ללוח הניהול."), "error")
                return redirect(url_for("admin_login"))
            if not user.is_superadmin and not getattr(user, permission, False):
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator


def respondent_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _login_scope_keys(username):
    ip_hash = hashlib.sha256((get_remote_address() or "unknown").encode("utf-8")).hexdigest()[:32]
    keys = [f"ip:{ip_hash}"]
    normalized = (username or "").strip().lower()
    if normalized:
        keys.append(f"user:{normalized[:100]}")
    return keys


def _is_login_locked(keys, now):
    attempts = AdminLoginAttempt.query.filter(AdminLoginAttempt.scope_key.in_(keys)).all()
    for attempt in attempts:
        locked_until = _as_utc(attempt.locked_until)
        if locked_until and locked_until > now:
            return True
    return False


def _record_failed_login(keys, now):
    locked = False
    window_start = now - timedelta(seconds=LOGIN_LOCKOUT_SECONDS)
    existing = {
        row.scope_key: row
        for row in AdminLoginAttempt.query.filter(AdminLoginAttempt.scope_key.in_(keys)).all()
    }
    for key in keys:
        row = existing.get(key)
        if row is None:
            row = AdminLoginAttempt(scope_key=key, failed_count=1, first_failed_at=now, locked_until=None)
            db.session.add(row)
        else:
            first_failed = _as_utc(row.first_failed_at)
            locked_until = _as_utc(row.locked_until)
            if (locked_until and locked_until <= now) or (first_failed and first_failed < window_start):
                row.failed_count = 1
                row.first_failed_at = now
                row.locked_until = None
            else:
                row.failed_count += 1
        if row.failed_count >= LOGIN_MAX_ATTEMPTS:
            row.locked_until = now + timedelta(seconds=LOGIN_LOCKOUT_SECONDS)
            locked = True
    return locked


def _clear_failed_logins(keys):
    AdminLoginAttempt.query.filter(AdminLoginAttempt.scope_key.in_(keys)).delete(synchronize_session=False)


def current_meal_type(now=None):
    local_now = now or datetime.now(ZoneInfo("Asia/Jerusalem"))
    hour = local_now.hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 17:
        return "lunch"
    return "dinner"


def csv_safe_cell(value):
    text_value = "" if value is None else str(value)
    if text_value and text_value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text_value
    return text_value


def admin_audit(action, actor_name=None):
    if os.environ.get("DATABASE_URL"):
        db.session.add(AdminAudit(admin_email=actor_name or session.get("admin_username", ADMIN_USERNAME or "admin"), action=action[:100]))


def attach_respondent_cookie(response, token):
    response.set_cookie(
        RESPONDENT_COOKIE,
        token,
        max_age=RESPONDENT_COOKIE_MAX_AGE,
        httponly=True,
        secure=bool(os.environ.get("RENDER")) or os.environ.get("FLASK_ENV") == "production",
        samesite="Lax",
        path="/",
    )
    return response


@app.after_request
def secure_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'")
    response.headers.setdefault("Cache-Control", "no-store")
    if request.path.startswith(("/admin", "/api/admin")):
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    return response


@app.get("/live")
def liveness_check():
    """Lightweight process liveness probe; deliberately independent of PostgreSQL."""
    return {"status": "alive"}, 200


@app.get("/ready")
def readiness_check():
    """Verify the database dependency required to serve feedback and admin pages."""
    if not os.environ.get("DATABASE_URL"):
        return {"status": "not_ready", "reason": "DATABASE_URL is not configured"}, 503
    try:
        db.session.execute(text("SELECT 1"))
        return {"status": "ready", "database": "ok"}, 200
    except Exception:
        db.session.rollback()
        app.logger.exception("Readiness probe failed: database unavailable.")
        return {"status": "not_ready", "database": "unavailable"}, 503


def translate(en, he):
    return he if session.get("language", "en") == "he" else en


@app.context_processor
def common_template_values():
    today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
    language = session.get("language", "en")
    translations = {
        "site_name": "Yeshiva Dining" if language == "en" else "חדר האוכל בישיבה",
        "admin_dashboard": "Admin dashboard" if language == "en" else "לוח ניהול",
        "admin_users": "User management" if language == "en" else "ניהול משתמשים",
        "manage_users": "Manage users and permissions" if language == "en" else "ניהול משתמשים והרשאות",
        "home_tagline": "YOUR VOICE HELPS US IMPROVE" if language == "en" else "המשוב שלכם עוזר לנו להשתפר",
        "home_title": "How was your meal?" if language == "en" else "איך הייתה הארוחה?",
        "home_intro": "Choose the dishes you ate today and rate each one in seconds. Your honest ratings help the kitchen team make every meal better." if language == "en" else "בחרו את המנות שאכלתם היום ודרגו כל מנה בתוך שניות. הדירוגים הכנים שלכם עוזרים לצוות המטבח לשפר כל ארוחה.",
        "give_feedback": "Give feedback" if language == "en" else "שליחת משוב",
        "quick_simple": "Quick and simple" if language == "en" else "מהיר ופשוט",
        "quick_simple_desc": "Pick the dishes you ate and tap a 1–5 rating right from your phone." if language == "en" else "בחרו את המנות שאכלתם וסמנו דירוג מ־1 עד 5 ישירות מהטלפון.",
        "help_improve": "Help us improve" if language == "en" else "עוזרים לנו להשתפר",
        "help_improve_desc": "Your dish ratings help the kitchen team see what students love and what needs attention." if language == "en" else "דירוגי המנות שלכם עוזרים לצוות המטבח להבין אילו מנות אהובות ומה דורש שיפור.",
        "feature_note_1": "01 · A minute of your time" if language == "en" else "01 · פחות מדקה מהזמן שלכם",
        "feature_note_2": "02 · A better meal for everyone" if language == "en" else "02 · ארוחה טובה יותר לכולם",
        "feedback_kicker": "DINING HALL · STUDENT FEEDBACK" if language == "en" else "חדר האוכל · משוב תלמידים",
        "feedback_title": "Tell us about your meal" if language == "en" else "ספרו לנו על הארוחה",
        "feedback_intro": "Select each dish you ate and rate it from 1 (poor) to 5 (excellent). No name, email, or student ID is requested. This form uses an anonymous browser token to discourage duplicate submissions for the same meal." if language == "en" else "בחרו כל מנה שאכלתם ודרגו אותה מ־1 (גרוע) עד 5 (מצוין). אין צורך בשם, בדוא״ל או במספר תלמיד. נעשה שימוש במזהה דפדפן אנונימי כדי לצמצם שליחת משובים כפולים לאותה ארוחה.",
        "meal_date": "Meal date" if language == "en" else "תאריך הארוחה",
        "which_meal": "Which meal?" if language == "en" else "איזו ארוחה?",
        "choose_meal": "Choose a meal" if language == "en" else "בחרו ארוחה",
        "breakfast": "Breakfast" if language == "en" else "ארוחת בוקר",
        "lunch": "Lunch" if language == "en" else "ארוחת צהריים",
        "dinner": "Dinner" if language == "en" else "ארוחת ערב",
        "food_quality": "Overall food quality" if language == "en" else "איכות האוכל הכללית",
        "taste": "Taste" if language == "en" else "טעם",
        "variety": "Variety of dishes" if language == "en" else "מגוון המנות",
        "cleanliness": "Dining hall cleanliness" if language == "en" else "ניקיון חדר האוכל",
        "poor_excellent": "1 = Poor · 5 = Excellent" if language == "en" else "1 = גרוע · 5 = מצוין",
        "comments_label": "Additional comments (optional)" if language == "en" else "הערות נוספות (לא חובה)",
        "comments_placeholder": "What did you like? What could be better?" if language == "en" else "מה אהבתם? מה אפשר לשפר?",
        "submit_feedback": "Submit feedback" if language == "en" else "שליחת המשוב",
        "thanks_title": "Thank you!" if language == "en" else "תודה רבה!",
        "thanks_message": "Your feedback has been received. Your voice helps improve our dining experience." if language == "en" else "המשוב שלכם התקבל. בזכותכם נוכל לשפר את חוויית הארוחות.",
        "rate_another": "Rate another meal" if language == "en" else "דירוג ארוחה נוספת",
        "admin_login": "Manager sign in" if language == "en" else "כניסת מנהלים",
        "admin_login_intro": "Only authorized managers can access the dashboard." if language == "en" else "הכניסה ללוח הניהול מוגבלת למנהלים בלבד.",
        "username": "Username" if language == "en" else "שם משתמש",
        "password": "Password" if language == "en" else "סיסמה",
        "sign_in": "Sign in" if language == "en" else "כניסה למערכת",
        "management": "Dining hall management" if language == "en" else "ניהול חדר האוכל",
        "connected_as": "Signed in as:" if language == "en" else "מחובר/ת:",
        "logout": "Sign out" if language == "en" else "התנתקות",
        "qr_title": "Student feedback QR code" if language == "en" else "QR למשוב התלמידים",
        "qr_desc": "Students can scan this code with their phone camera to open the form. No Google account or individual code is required." if language == "en" else "התלמידים סורקים את הקוד במצלמת הטלפון ונכנסים ישירות לטופס. אין צורך בחשבון Google או בקוד אישי.",
        "qr_alt": "QR code for anonymous dining feedback" if language == "en" else "קוד QR למשוב אנונימי על חדר האוכל",
        "download_qr": "Download QR for printing" if language == "en" else "הורדת QR להדפסה",
        "duplicate_limit": "The system blocks repeat submissions from the same browser for the same meal and date. This is anonymous, but cannot reliably identify someone who switches devices or browsers." if language == "en" else "המערכת מגבילה שליחה חוזרת מאותו דפדפן לאותה ארוחה ותאריך. ההגבלה אנונימית, אך אינה יכולה לזהות בוודאות אדם שעובר למכשיר או לדפדפן אחר.",
        "total_feedback": "Total feedback submissions" if language == "en" else "מספר משובים כולל",
        "latest_feedback": "Latest feedback" if language == "en" else "משובים אחרונים",
        "latest_desc": "Showing up to the latest 100 submissions. No student identity details are stored here." if language == "en" else "מוצגים עד 100 משובים אחרונים. אין כאן פרטי זהות של תלמידים.",
        "meal_date_col": "Meal date" if language == "en" else "תאריך הארוחה",
        "meal_col": "Meal" if language == "en" else "ארוחה",
        "quality_col": "Quality" if language == "en" else "איכות",
        "taste_col": "Taste" if language == "en" else "טעם",
        "variety_col": "Variety" if language == "en" else "מגוון",
        "cleanliness_col": "Cleanliness" if language == "en" else "ניקיון",
        "comments_col": "Comments" if language == "en" else "הערות",
        "submitted_col": "Submitted at" if language == "en" else "נשלח בתאריך",
        "no_feedback": "No feedback has been received yet." if language == "en" else "עדיין לא התקבלו משובים.",
        "something_wrong": "Something went wrong" if language == "en" else "משהו השתבש",
        "return_home": "Return home" if language == "en" else "חזרה לדף הראשי",
        "setup_title": "Setup required" if language == "en" else "נדרשת הגדרה",
        "setup_message": "The action cannot be completed. A required setting is missing:" if language == "en" else "לא ניתן להשלים את הפעולה. חסרה הגדרה נדרשת:",
        "setup_hint": "Please complete the environment variables in Render. Do not enter secrets in this form." if language == "en" else "יש להשלים את משתני הסביבה ב-Render. אין להזין סודות בטופס זה.",
        "language_label": "Language" if language == "en" else "שפה",
        "switch_language": "עברית" if language == "en" else "English",
    }
    current_user = current_admin_user() if session.get("admin_user_id") else None
    return {
        "current_admin_user": current_user,
        "admin_logged_in": current_user is not None,
        "can_manage_users": bool(current_user and (current_user.is_superadmin or current_user.can_manage_users)),
        "current_year": today.year,
        "current_date": today,
        "current_meal_type": current_meal_type(),
        "language": language,
        "is_hebrew": language == "he",
        "t": translations,
        "menu_dishes": MENU_DISHES,
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "database_configured": bool(os.environ.get("DATABASE_URL")),
        "commit": os.environ.get("RENDER_GIT_COMMIT"),
        "branch": os.environ.get("RENDER_GIT_BRANCH"),
    }, 200


@app.get("/")
def index():
    return render_template("index.html")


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


@app.route("/feedback", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def feedback():
    if request.method == "GET":
        response = make_response(render_template("feedback.html"))
        token = request.cookies.get(RESPONDENT_COOKIE, "")
        if len(token) < 32 or len(token) > 128:
            token = secrets.token_urlsafe(32)
        return attach_respondent_cookie(response, token)

    if not os.environ.get("DATABASE_URL"):
        flash(translate("The feedback service is not configured yet. Please try again later.", "שירות המשוב עדיין אינו מוגדר. נסו שוב מאוחר יותר."), "error")
        return render_template("feedback.html"), 503
    if request.form.get("website", "").strip():
        return redirect(url_for("feedback_thanks"))

    respondent_token = request.cookies.get(RESPONDENT_COOKIE, "")
    if len(respondent_token) < 32 or len(respondent_token) > 128:
        flash(translate("Please scan the dining hall QR code again before submitting.", "סרקו שוב את קוד ה־QR של חדר האוכל לפני שליחת המשוב."), "error")
        return redirect(url_for("feedback"))

    try:
        meal_type = request.form.get("meal_type", "").strip().lower()
        meal_date = datetime.strptime(request.form.get("meal_date", ""), "%Y-%m-%d").date()
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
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
                legacy = next((d for d in MENU_DISHES if legacy_name in {d[1], d[2]}), None)
                if legacy is None:
                    raise ValueError("A selected dish is not in the catalog")
                legacy_mode = True
                selected_slugs = [legacy[0]]
        if not selected_slugs:
            raise ValueError("At least one dish must be selected")
        if len(selected_slugs) != len(set(selected_slugs)):
            raise ValueError("A dish cannot be selected more than once")
        valid_slugs = {dish[0] for dish in MENU_DISHES}
        if any(slug not in valid_slugs for slug in selected_slugs):
            raise ValueError("A selected dish is not in the catalog")
        # Dish selection is optional. Students may rate any subset of the master catalog,
        # independent of weekly menus or date-specific overrides.
        dish_ratings = [
            (slug, "dish", rating("dish_rating") if legacy_mode else rating("dish_rating_" + slug))
            for slug in selected_slugs
        ]
        if legacy_mode:
            comments = (comments + ("\n\n" if comments else "") + f"Portion size: {portion_value}/5\nDish feedback: {next(d[1] for d in MENU_DISHES if d[0] == selected_slugs[0])} — {dish_ratings[0][2]}/5").strip()
        if len(comments) > 1200:
            raise ValueError("Comments are too long")

        respondent_hash = respondent_digest(respondent_token)
        duplicate = AnonymousSubmission.query.filter_by(
            respondent_hash=respondent_hash,
            meal_date=meal_date,
            meal_type=meal_type,
        ).first()
        if duplicate is not None:
            flash(translate("A response from this browser has already been recorded for this meal.", "כבר התקבל משוב מדפדפן זה עבור ארוחה זו."), "error")
            return render_template("feedback.html"), 409

        db.session.add(AnonymousSubmission(
            respondent_hash=respondent_hash,
            meal_date=meal_date,
            meal_type=meal_type,
        ))
        feedback_record = Feedback(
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
        for slug, category, value in dish_ratings:
            db.session.add(DishRating(feedback_id=feedback_record.id, dish_slug=slug, category=category, rating=value))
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
            message = translate("This form is for today's meals only. Refresh the page and try again.", "הטופס מיועד לארוחות של היום בלבד. רעננו את הדף ונסו שוב.")
        elif reason == "Invalid meal type":
            message = translate("The meal could not be identified. Refresh the page and try again.", "לא הצלחנו לזהות את הארוחה. רעננו את הדף ונסו שוב.")
        else:
            message = translate("Please check the selected dishes and ratings, then try again.", "בדקו את המנות והדירוגים שבחרתם ונסו שוב.")
        flash(message, "error")
        return render_template("feedback.html"), 400
    except IntegrityError:
        db.session.rollback()
        flash(translate("A response from this browser has already been recorded for this meal.", "כבר התקבל משוב מדפדפן זה עבור ארוחה זו."), "error")
        return render_template("feedback.html"), 409
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not save feedback")
        flash(translate("We could not save your feedback. Please try again later.", "לא הצלחנו לשמור את המשוב. נסו שוב מאוחר יותר."), "error")
        return render_template("feedback.html"), 503



def menu_items_for(meal_date=None, meal_type=None):
    """Return the complete dish catalog; availability is no longer scheduled by week/day."""
    return [
        {"slug": slug, "he": hebrew_name, "en": english_name, "category": "dish"}
        for slug, hebrew_name, english_name in MENU_DISHES
    ]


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
    """Retain the old URL for bookmarks, but retire weekly and daily menu management."""
    flash(translate(
        "Weekly menu scheduling has been retired. Students can choose any dishes from the full catalog.",
        "ניהול התפריט השבועי בוטל. התלמידים יכולים לבחור כל מנה מתוך הרשימה המלאה."
    ), "info")
    return redirect(url_for("admin_dashboard"))


@app.get("/feedback/thanks")
def feedback_thanks():
    return render_template("thanks.html")


@app.route("/admin/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def admin_login():
    if not os.environ.get("DATABASE_URL"):
        return render_template("setup_required.html", missing="DATABASE_URL in Render environment variables"), 503
    existing_user = current_admin_user()
    if request.method == "GET" and existing_user is not None:
        return redirect(url_for("admin_dashboard") if (existing_user.is_superadmin or existing_user.can_view_feedback or existing_user.can_manage_users) else url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        now = datetime.now(timezone.utc)
        scope_keys = _login_scope_keys(username)
        if _is_login_locked(scope_keys, now):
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
            _clear_failed_logins(scope_keys)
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

        locked_now = _record_failed_login(scope_keys, now)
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


def _parse_dashboard_filters():
    date_from_raw = request.args.get("date_from", "").strip()
    date_to_raw = request.args.get("date_to", "").strip()
    meal_filter = request.args.get("meal_type", "").strip().lower()
    try:
        date_from = datetime.strptime(date_from_raw, "%Y-%m-%d").date() if date_from_raw else None
        date_to = datetime.strptime(date_to_raw, "%Y-%m-%d").date() if date_to_raw else None
    except ValueError:
        abort(400, description="Invalid dashboard date filter.")
    if date_from and date_to and date_from > date_to:
        abort(400, description="The start date must not be after the end date.")
    if meal_filter not in {"", "breakfast", "lunch", "dinner"}:
        abort(400, description="Invalid meal filter.")
    return date_from_raw, date_to_raw, date_from, date_to, meal_filter


def dashboard_response():
    if not os.environ.get("DATABASE_URL"):
        abort(503, description="DATABASE_URL is not configured.")
    actor = current_admin_user()
    can_view = bool(actor and (actor.is_superadmin or actor.can_view_feedback))
    can_manage = bool(actor and (actor.is_superadmin or actor.can_manage_users))

    date_from_raw, date_to_raw, date_from, date_to, meal_filter = _parse_dashboard_filters()

    feedback_query = Feedback.query
    if date_from:
        feedback_query = feedback_query.filter(Feedback.meal_date >= date_from)
    if date_to:
        feedback_query = feedback_query.filter(Feedback.meal_date <= date_to)
    if meal_filter:
        feedback_query = feedback_query.filter(Feedback.meal_type == meal_filter)

    total = feedback_query.count() if can_view else 0
    averages = {}
    recent = []
    dish_results = []
    recent_portions = {}
    recent_dishes = {}
    dish_rating_count = 0
    dish_rating_avg = None
    if can_view:
        dish_totals_query = db.session.query(
            func.count(DishRating.id),
            func.avg(DishRating.rating),
        ).join(Feedback, Feedback.id == DishRating.feedback_id)
        if date_from:
            dish_totals_query = dish_totals_query.filter(Feedback.meal_date >= date_from)
        if date_to:
            dish_totals_query = dish_totals_query.filter(Feedback.meal_date <= date_to)
        if meal_filter:
            dish_totals_query = dish_totals_query.filter(Feedback.meal_type == meal_filter)
        dish_rating_count, dish_rating_avg = dish_totals_query.one()

        averages = {
            translate("Food quality", "איכות האוכל"): feedback_query.with_entities(func.avg(Feedback.food_rating)).scalar(),
            translate("Taste", "טעם"): feedback_query.with_entities(func.avg(Feedback.taste_rating)).scalar(),
            translate("Variety", "מגוון"): feedback_query.with_entities(func.avg(Feedback.variety_rating)).scalar(),
            translate("Cleanliness", "ניקיון"): feedback_query.with_entities(func.avg(Feedback.cleanliness_rating)).scalar(),
        }
        portion_query = db.session.query(func.avg(PortionRating.rating)).join(
            Feedback, Feedback.id == PortionRating.feedback_id
        )
        if date_from:
            portion_query = portion_query.filter(Feedback.meal_date >= date_from)
        if date_to:
            portion_query = portion_query.filter(Feedback.meal_date <= date_to)
        if meal_filter:
            portion_query = portion_query.filter(Feedback.meal_type == meal_filter)
        averages[translate("Portion size", "כמות וגודל המנות")] = portion_query.scalar()

        recent = feedback_query.order_by(Feedback.created_at.desc()).limit(100).all()
        feedback_ids = [item.id for item in recent]
        if feedback_ids:
            portion_rows = PortionRating.query.filter(PortionRating.feedback_id.in_(feedback_ids)).all()
            recent_portions = {row.feedback_id: row.rating for row in portion_rows}
            dish_rows = DishRating.query.filter(DishRating.feedback_id.in_(feedback_ids)).all()
            dish_labels = {dish[0]: (dish[1], dish[2]) for dish in MENU_DISHES}
            for row in dish_rows:
                labels = dish_labels.get(row.dish_slug, (row.dish_slug, row.dish_slug))
                label = labels[1] if session.get("language", "en") != "he" else labels[0]
                recent_dishes.setdefault(row.feedback_id, []).append(f"{label} ({row.rating}/5)")
            recent_dishes = {key: ", ".join(values) for key, values in recent_dishes.items()}

        dish_query = db.session.query(
            DishRating.dish_slug,
            DishRating.category,
            func.avg(DishRating.rating),
            func.count(DishRating.id),
        ).join(Feedback, Feedback.id == DishRating.feedback_id)
        if date_from:
            dish_query = dish_query.filter(Feedback.meal_date >= date_from)
        if date_to:
            dish_query = dish_query.filter(Feedback.meal_date <= date_to)
        if meal_filter:
            dish_query = dish_query.filter(Feedback.meal_type == meal_filter)
        dish_stats = dish_query.group_by(
            DishRating.dish_slug, DishRating.category
        ).order_by(func.avg(DishRating.rating).desc()).all()
        dish_labels = {dish[0]: (dish[1], dish[2]) for dish in MENU_DISHES}
        dish_results = [
            {
                "name": (
                    dish_labels.get(slug, ("", slug))[1]
                    if session.get("language", "en") != "he"
                    else dish_labels.get(slug, ("", slug))[0]
                ),
                "category": category,
                "average": average,
                "count": count,
            }
            for slug, category, average, count in dish_stats
        ]

    users = AdminUser.query.order_by(AdminUser.role.desc(), AdminUser.username.asc()).all() if can_manage else []
    return render_template(
        "admin.html",
        total=total,
        averages=averages,
        dish_rating_count=dish_rating_count or 0,
        dish_rating_avg=dish_rating_avg,
        recent=recent,
        users=users,
        can_view_feedback=can_view,
        can_manage_users=can_manage,
        dish_results=dish_results,
        recent_portions=recent_portions,
        recent_dishes=recent_dishes,
        date_from=date_from_raw,
        date_to=date_to_raw,
        meal_filter=meal_filter,
    )


@app.get("/admin/export.csv")
@permission_required("can_view_feedback")
def admin_export_csv():
    if not os.environ.get("DATABASE_URL"):
        abort(503, description="DATABASE_URL is not configured.")
    _, _, date_from, date_to, meal_filter = _parse_dashboard_filters()
    feedback_query = Feedback.query
    if date_from:
        feedback_query = feedback_query.filter(Feedback.meal_date >= date_from)
    if date_to:
        feedback_query = feedback_query.filter(Feedback.meal_date <= date_to)
    if meal_filter:
        feedback_query = feedback_query.filter(Feedback.meal_type == meal_filter)

    rows = feedback_query.order_by(Feedback.created_at.desc()).limit(5000).all()
    feedback_ids = [item.id for item in rows]
    portions_by_id = {}
    dishes_by_id = {}
    if feedback_ids:
        portions_by_id = {
            row.feedback_id: row.rating
            for row in PortionRating.query.filter(PortionRating.feedback_id.in_(feedback_ids)).all()
        }
        dish_labels = {dish[0]: (dish[1], dish[2]) for dish in MENU_DISHES}
        is_he = session.get("language", "en") == "he"
        for row in DishRating.query.filter(DishRating.feedback_id.in_(feedback_ids)).all():
            labels = dish_labels.get(row.dish_slug, (row.dish_slug, row.dish_slug))
            label = labels[0] if is_he else labels[1]
            dishes_by_id.setdefault(row.feedback_id, []).append(f"{label} ({row.rating}/5)")

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow([
        "Meal Date",
        "Meal",
        "Submitted At (UTC)",
        "Dishes & Ratings",
        "Food Quality",
        "Taste",
        "Variety",
        "Cleanliness",
        "Portion",
        "Comments",
    ])
    for item in rows:
        writer.writerow([
            item.meal_date.isoformat(),
            item.meal_type,
            item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else "",
            csv_safe_cell(", ".join(dishes_by_id.get(item.id, []))),
            item.food_rating if item.food_rating is not None else "",
            item.taste_rating if item.taste_rating is not None else "",
            item.variety_rating if item.variety_rating is not None else "",
            item.cleanliness_rating if item.cleanliness_rating is not None else "",
            portions_by_id.get(item.id, ""),
            csv_safe_cell(item.comments),
        ])

    admin_audit("exported feedback csv")
    db.session.commit()
    return Response(
        buffer.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="yeshiva-dining-feedback.csv"'},
    )

@app.get("/admin")
@admin_required
def admin_dashboard():
    actor = current_admin_user()
    if actor and not (actor.is_superadmin or actor.can_view_feedback or actor.can_manage_users):
        abort(403)
    return dashboard_response()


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
            return redirect(url_for("admin_dashboard"))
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
        return redirect(url_for("admin_dashboard"))
    if actor and actor.id == user.id and request.form.get("is_active") != "on":
        flash(translate("You cannot deactivate your own account.", "לא ניתן להשבית את החשבון שלך בזמן שאתה מחובר."), "error")
        return redirect(url_for("admin_dashboard"))
    if actor and actor.id == user.id and request.form.get("can_view_feedback") != "on" and request.form.get("can_manage_users") != "on":
        flash(translate("Keep at least one permission on your own account.", "יש להשאיר לפחות הרשאה אחת בחשבון שלך."), "error")
        return redirect(url_for("admin_dashboard"))
    new_password = request.form.get("new_password", "")
    if new_password and len(new_password) < 12:
        flash(translate("New passwords must be at least 12 characters.", "סיסמה חדשה חייבת להכיל לפחות 12 תווים."), "error")
        return redirect(url_for("admin_dashboard"))
    user.can_view_feedback = request.form.get("can_view_feedback") == "on"
    user.can_manage_users = request.form.get("can_manage_users") == "on"
    user.is_active = request.form.get("is_active") == "on"
    if new_password:
        user.password_hash = generate_password_hash(new_password)
    admin_audit("updated user " + user.username)
    db.session.commit()
    flash(translate("User permissions updated.", "הרשאות המשתמש עודכנו."), "success")
    return redirect(url_for("admin_dashboard"))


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


@app.errorhandler(413)
def too_large(_error):
    return "Request too large.", 413


@app.errorhandler(429)
def rate_limited(_error):
    return render_template("error.html", code=429, message=translate("Too many requests. Please wait and try again.", "נשלחו יותר מדי בקשות. המתינו ונסו שוב.")), 429


@app.cli.command("init-db")
def init_db():
    """Create tables without deleting existing data."""
    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("Set DATABASE_URL before initializing the database.")
    with app.app_context():
        db.create_all()
    print("Database tables are ready.")


# create_all adds missing tables and does not delete existing rows. Seed the permanent
# bootstrap administrator once; subsequent password/permission changes live in the database.
if os.environ.get("DATABASE_URL"):
    with app.app_context():
        try:
            db.create_all()
            # Preserve historical scores while allowing new dish-only feedback rows.
            if db.engine.dialect.name == "postgresql":
                for column in ("food_rating", "taste_rating", "variety_rating", "cleanliness_rating"):
                    db.session.execute(text(f"ALTER TABLE feedback ALTER COLUMN {column} DROP NOT NULL"))
                db.session.commit()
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
            app.logger.info("Database schema is available.")
        except Exception:
            db.session.rollback()
            app.logger.exception("Database schema bootstrap failed; readiness will report the issue.")
