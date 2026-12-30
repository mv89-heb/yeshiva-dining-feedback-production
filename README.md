# Yeshiva Dining Feedback

Flask application for anonymous dining-hall dish ratings with Neon PostgreSQL and a bilingual (English / Hebrew RTL) mobile-first interface. Students do not need Google accounts, registration, or individual access codes.

## Features
- **One-tap dish survey (`/feedback`):** Students scan a shared QR code, filter by diet type (Meat / Dairy / Parve) or search in Hebrew/English, and tap 1–5 stars directly on any dish they ate (server-rendered for full JS-free resilience).
- **Quick low-rating reasons (1–2 stars):** When a dish receives 1 or 2 stars, optional one-tap reason chips appear (*Too cold*, *Too salty / bland*, *Dry / overcooked*, *Small portion*, *Not fresh*) so the kitchen gets actionable feedback without slowing down the form.
- **Anonymous anti-duplicate protection:** No student name, email, or ID is collected. A random HTTP-only browser cookie (`dining_respondent`) is hashed with SHA-256 and constrained to one submission per meal type and date.
- **Secure manager access from the survey:** A discreet `Manager sign in` link on the survey opens `/admin/login`. Login is protected by CSRF tokens, per-IP rate limits, timing-safe password verification, database-backed brute-force lockout (5 failed attempts → 15-minute lockout across workers), audit logging, `X-Robots-Tag: noindex, nofollow`, and secure HTTP-only sessions.
- **Admin dashboard (`/admin`):**
  - **Actionable insights & 7-day trend:** Top-rated dishes, dishes needing attention (with top reported reasons), and a 7-day daily average bar chart with week-over-week comparison.
  - **Dish catalog management (`#dish-catalog`):** Add new dishes, edit Hebrew/English names and diet types, or hide dishes without deleting historical ratings.
  - **Filtering, sorting, pagination & CSV export:** Quick date presets (*Today*, *7 days*, *30 days*, *All time*), dish filter, sort by highest/lowest/most rated, Israel local timestamps, optional legacy-columns toggle, 25-per-page pagination, and UTF-8 CSV export (`/admin/export.csv`) with spreadsheet formula-injection protection.
  - **Account & security management (`#security`):** Self-service password change for all admins, plus active login lockout management (one-click unlock) and a 50-event security audit log for superadmins.
  - **QR & printable flyer:** Downloadable QR image (`/admin/qr.png`) and printable bilingual A4 flyer (`/admin/qr-flyer`).
- **Health probes & keep-alive:** `/live` (DB-free liveness probe, pinged during Sun–Fri dining hours via `.github/workflows/keep-alive.yml`), `/ready` (PostgreSQL readiness check), and `/health` (service and deployed commit metadata).

## Project structure
- `app.py` — Flask app setup, routes, and CLI commands (`init-db`, `migrate-db`, `reset-superadmin-password`).
- `dining_app/catalog.py` — Initial dish catalog seed, diet classifications, typo fixes, and reason tag definitions.
- `dining_app/models.py` — SQLAlchemy models and active/historical dish catalog helpers.
- `dining_app/migrations.py` — Versioned, idempotent additive schema migrations (`schema_migrations` table).
- `dining_app/security.py` — Auth decorators, DB-backed brute-force lockout, audit logging, and CSV cell sanitization.
- `dining_app/analytics.py` — Dashboard aggregations, 7-day trends, pagination, and CSV export builder.
- `dining_app/i18n.py` — Bilingual EN/HE copy and Israel timezone formatting.
- `templates/` & `static/` — Mobile-first Jinja templates and CSP-safe vanilla JS.
- `tests/` — Unit, permission, security, analytics, and Playwright Chromium real mobile viewport tests.

## Required Render environment variables
- `SECRET_KEY`: long random secret (generated automatically via `render.yaml`).
- `DATABASE_URL`: Neon PostgreSQL connection string with TLS enabled.
- `ADMIN_USERNAME`: bootstrap superadmin username (default: `admin`).
- `ADMIN_PASSWORD`: strong, unique bootstrap superadmin password.
- `APP_BASE_URL`: exact public HTTPS URL for the Render service; used as the QR destination.

Never commit real credentials or share the Neon connection string.

## Local development & tests
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Set DATABASE_URL, SECRET_KEY, ADMIN_USERNAME, and ADMIN_PASSWORD
flask --app app migrate-db
flask --app app run --debug
```

Run the compile, regression, and mobile viewport test suite:
```powershell
python -m compileall -q app.py dining_app tests
python -m unittest discover -s tests -v
```

Production uses Gunicorn via `render.yaml`. Free Render services may sleep while idle; `.github/workflows/keep-alive.yml` pings `/live` during dining hours (Sun–Fri) without waking Neon PostgreSQL.
