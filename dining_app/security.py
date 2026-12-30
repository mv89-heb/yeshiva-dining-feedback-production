"""Authentication, authorization, brute-force lockout, audit logging, and cookie helpers."""
import hashlib
import os
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import abort, flash, redirect, session, url_for
from flask_limiter.util import get_remote_address
from werkzeug.security import generate_password_hash

from dining_app.i18n import translate
from dining_app.models import AdminAudit, AdminLoginAttempt, AdminUser, db

RESPONDENT_COOKIE = "dining_respondent"
RESPONDENT_COOKIE_MAX_AGE = 60 * 60 * 24 * 365
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60
DUMMY_PASSWORD_HASH = generate_password_hash("dummy-timing-guard-not-a-real-password")


def as_utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def respondent_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def csv_safe_cell(value):
    text_value = "" if value is None else str(value)
    if text_value and text_value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text_value
    return text_value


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


def superadmin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_admin_user()
        if user is None:
            flash(translate("Please sign in to access the admin dashboard.", "יש להתחבר כדי להיכנס ללוח הניהול."), "error")
            return redirect(url_for("admin_login"))
        if not user.is_superadmin:
            abort(403)
        return fn(*args, **kwargs)
    return wrapped


def login_scope_keys(username):
    ip_hash = hashlib.sha256((get_remote_address() or "unknown").encode("utf-8")).hexdigest()[:32]
    keys = [f"ip:{ip_hash}"]
    normalized = (username or "").strip().lower()
    if normalized:
        keys.append(f"user:{normalized[:100]}")
    return keys


def is_login_locked(keys, now):
    attempts = AdminLoginAttempt.query.filter(AdminLoginAttempt.scope_key.in_(keys)).all()
    for attempt in attempts:
        locked_until = as_utc(attempt.locked_until)
        if locked_until and locked_until > now:
            return True
    return False


def record_failed_login(keys, now):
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
            first_failed = as_utc(row.first_failed_at)
            locked_until = as_utc(row.locked_until)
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


def clear_failed_logins(keys):
    AdminLoginAttempt.query.filter(AdminLoginAttempt.scope_key.in_(keys)).delete(synchronize_session=False)


def active_lockouts(now=None):
    current = now or datetime.now(timezone.utc)
    rows = AdminLoginAttempt.query.filter(AdminLoginAttempt.locked_until.isnot(None)).order_by(AdminLoginAttempt.locked_until.desc()).all()
    return [row for row in rows if as_utc(row.locked_until) and as_utc(row.locked_until) > current]


def admin_audit(action, actor_name=None, default_admin="admin"):
    if os.environ.get("DATABASE_URL"):
        db.session.add(AdminAudit(
            admin_email=actor_name or session.get("admin_username", default_admin),
            action=action[:100],
        ))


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
