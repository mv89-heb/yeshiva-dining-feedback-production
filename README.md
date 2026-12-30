# Yeshiva Dining Feedback

Flask application for anonymous dining-hall dish ratings with Neon PostgreSQL and a bilingual (English / Hebrew RTL) mobile-first interface. Students do not need Google accounts, registration, or individual access codes.

## Features
- **Dish-only student survey (`/feedback`):** Students scan a shared QR code, search or browse the 38-dish catalog (server-rendered for full JS-free resilience), choose the dishes they ate today, and rate each from 1 to 5.
- **Automatic meal detection:** Meal type (`breakfast`, `lunch`, `dinner`) is calculated from Israel time (`Asia/Jerusalem`) both server-side and client-side.
- **Anonymous anti-duplicate protection:** No student name, email, or ID is collected. A random HTTP-only browser cookie (`dining_respondent`) is hashed with SHA-256 and constrained to one submission per meal type and date.
- **Secure manager access from the survey:** A discreet `Manager sign in` link on the survey opens `/admin/login` without exposing any admin data. Login is protected by CSRF tokens, per-IP rate limits, timing-safe password verification, database-backed brute-force lockout (5 failed attempts → 15-minute lockout across workers), audit logging, `X-Robots-Tag: noindex, nofollow`, and secure HTTP-only sessions.
- **Admin dashboard (`/admin`):**
  - Role & permission management (`superadmin`, `can_view_feedback`, `can_manage_users`).
  - Overview metrics (total submissions, dish rating count, average dish rating, and historical legacy metrics when present), per-dish rating averages, and the latest 100 submissions.
  - Date range and meal-type filters plus **UTF-8 CSV export** (`/admin/export.csv`) with spreadsheet formula-injection protection.
  - Downloadable QR image (`/admin/qr.png`) and printable bilingual A4 QR flyer (`/admin/qr-flyer`).
- **Health probes:** `/live` (process liveness), `/ready` (PostgreSQL connectivity & configuration check), and `/health` (service and deployed commit metadata).

## Required Render environment variables
- `SECRET_KEY`: long random secret (generated automatically via `render.yaml`).
- `DATABASE_URL`: Neon PostgreSQL connection string with TLS enabled.
- `ADMIN_USERNAME`: bootstrap superadmin username (default: `admin`).
- `ADMIN_PASSWORD`: strong, unique bootstrap superadmin password.
- `APP_BASE_URL`: exact public HTTPS URL for the Render service; used as the QR destination.

Never commit real credentials or share the Neon connection string.

## Setup and operation
1. Set the environment variables above in Render.
2. Neon schema bootstrap runs additively on startup when `DATABASE_URL` is configured, creating missing tables without deleting existing tables or rows.
3. Verify `/live`, `/health`, and `/ready` return HTTP 200.
4. Sign in at `/admin/login` (also reachable via the manager link at the bottom of the survey).
5. Print or display the QR code or bilingual flyer from `/admin/qr-flyer`.

## Privacy and abuse limits
- Feedback records are not linked to student identity or respondent tokens. A separate `anonymous_submissions` table stores only a SHA-256 digest of the anonymous cookie, meal date, and meal type.
- This is a practical anonymous deterrent rather than proof of one submission per human (clearing browser storage or switching devices/browsers creates a new token).
- Flask-Limiter uses per-process memory storage as a first layer; admin login brute-force lockout is persisted in PostgreSQL (`admin_login_attempts`) so it applies across all Gunicorn workers and restarts.
- Render request logs may include network metadata independent of what this application stores in the feedback database.

## Local development & tests
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Set DATABASE_URL, SECRET_KEY, ADMIN_USERNAME, and ADMIN_PASSWORD
flask --app app init-db
flask --app app run --debug
```

Run the regression and mobile viewport test suite:
```powershell
python -m compileall -q app.py tests
python -m unittest discover -s tests -v
```

Production uses Gunicorn via `render.yaml`. Free Render services may sleep while idle.
