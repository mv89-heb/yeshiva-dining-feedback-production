"""Regression tests for anonymous, per-browser/per-meal submission limits.

Run with: python -m unittest discover -s tests -v
"""
import os
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from app import app, db, Feedback, AnonymousSubmission, AdminUser, Dish, DishRating, PortionRating, SchemaMigration, WeeklyMenuDish, DailyMenuOverride, DailyMenuDish, limiter, run_schema_migrations
from werkzeug.security import generate_password_hash


class AnonymousSubmissionLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_database_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = "sqlite-test-configured"
        app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            SQLALCHEMY_DATABASE_URI="sqlite://",
            SQLALCHEMY_ENGINE_OPTIONS={},
            RATELIMIT_ENABLED=False,
        )
        with app.app_context():
            db.create_all()

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.remove()
            db.drop_all()
        if cls.original_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = cls.original_database_url

    def setUp(self):
        limiter.reset()
        with app.app_context():
            db.session.remove()
            db.drop_all()
            db.create_all()
        self.client = app.test_client()
        self.today = datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()
        self.client.get("/feedback")  # issues the anonymous browser token

    def submit(self, client, meal_type="lunch"):
        return client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": meal_type,
            "food_rating": "4",
            "taste_rating": "4",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "portion_rating": "4",
            "dish_name": "שניצלים",
            "dish_rating": "4",
            "comments": "",
        }, follow_redirects=False)

    def test_liveness_and_readiness_endpoints(self):
        live = self.client.get("/live")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.get_json(), {"status": "alive"})
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["status"], "ok")
        self.assertIn("commit", health.get_json())
        self.assertIn("branch", health.get_json())

        ready = self.client.get("/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.get_json(), {"status": "ready", "database": "ok"})
        ready_rules = [rule for rule in app.url_map.iter_rules() if rule.rule == "/ready"]
        self.assertEqual(len(ready_rules), 1)

        original = os.environ.pop("DATABASE_URL", None)
        try:
            not_ready = self.client.get("/ready")
            self.assertEqual(not_ready.status_code, 503)
            self.assertEqual(not_ready.get_json()["status"], "not_ready")
        finally:
            if original is not None:
                os.environ["DATABASE_URL"] = original

    def test_server_side_meal_type_matches_israel_time_windows(self):
        from app import current_meal_type
        tz = ZoneInfo("Asia/Jerusalem")
        self.assertEqual(current_meal_type(datetime(2026, 12, 30, 8, 30, tzinfo=tz)), "breakfast")
        self.assertEqual(current_meal_type(datetime(2026, 12, 30, 13, 0, tzinfo=tz)), "lunch")
        self.assertEqual(current_meal_type(datetime(2026, 12, 30, 19, 15, tzinfo=tz)), "dinner")
        self.assertEqual(current_meal_type(datetime(2026, 12, 30, 2, 0, tzinfo=tz)), "dinner")
        page = self.client.get("/feedback")
        self.assertIn(f'name="meal_type" value="{current_meal_type()}"'.encode("utf-8"), page.data)

    def test_same_browser_cannot_submit_same_meal_twice(self):
        first = self.submit(self.client, "lunch")
        second = self.submit(self.client, "lunch")
        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 409)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 1)
            self.assertEqual(AnonymousSubmission.query.count(), 1)

    def test_same_browser_can_submit_different_meals(self):
        self.assertEqual(self.submit(self.client, "breakfast").status_code, 302)
        self.assertEqual(self.submit(self.client, "lunch").status_code, 302)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 2)
            self.assertEqual(AnonymousSubmission.query.count(), 2)

    def test_another_browser_has_an_independent_anonymous_limit(self):
        self.assertEqual(self.submit(self.client, "dinner").status_code, 302)
        other_client = app.test_client()
        other_client.get("/feedback")  # receives a different token
        self.assertEqual(self.submit(other_client, "dinner").status_code, 302)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 2)

    def test_post_without_browser_token_is_rejected(self):
        client_without_token = app.test_client()
        response = self.submit(client_without_token, "lunch")
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)

    def test_non_today_meal_is_rejected(self):
        from datetime import timedelta
        yesterday = (datetime.now(ZoneInfo("Asia/Jerusalem")).date() - timedelta(days=1)).isoformat()
        response = self.client.post("/feedback", data={
            "meal_date": yesterday,
            "meal_type": "lunch",
            "food_rating": "4",
            "taste_rating": "4",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "comments": "",
        })
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)

    def test_invalid_rating_rolls_back_and_does_not_block_valid_retry(self):
        invalid = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "food_rating": "6",
            "taste_rating": "4",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "comments": "",
        })
        self.assertEqual(invalid.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)

        valid = self.submit(self.client, "lunch")
        self.assertEqual(valid.status_code, 302)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 1)
            self.assertEqual(AnonymousSubmission.query.count(), 1)


    def test_portion_and_dish_ratings_are_persisted_without_javascript(self):
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "food_rating": "4",
            "taste_rating": "5",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "portion_rating": "2",
            "dish_name": "שניצלים",
            "dish_rating": "5",
            "comments": "Very tasty",
        })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            saved = Feedback.query.one()
            self.assertIn("Very tasty", saved.comments)
            self.assertIn("Portion size: 2/5", saved.comments)
            self.assertIn("Dish feedback: שניצלים — 5/5", saved.comments)

    def test_dish_only_feedback_is_saved_without_aggregate_ratings(self):
        from app import MENU_DISHES
        slug = MENU_DISHES[0][0]
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "dish_slug": slug,
            "dish_rating_" + slug: "5",
        })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            saved = Feedback.query.one()
            self.assertIsNone(saved.food_rating)
            self.assertIsNone(saved.taste_rating)
            self.assertIsNone(saved.variety_rating)
            self.assertIsNone(saved.cleanliness_rating)
            self.assertEqual(saved.comments, "")
            self.assertEqual(DishRating.query.one().rating, 5)
            self.assertEqual(PortionRating.query.count(), 0)

    def test_feedback_without_selected_dishes_is_rejected(self):
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
        })
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(DishRating.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)

    def test_selected_dish_without_rating_is_rejected_with_clear_message(self):
        from app import MENU_DISHES
        slug = MENU_DISHES[0][0]
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "dish_slug": slug,
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Rate every selected dish", response.data)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(DishRating.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)
    def test_unknown_menu_dish_is_rejected_without_saving(self):
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "food_rating": "4",
            "taste_rating": "4",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "portion_rating": "4",
            "dish_name": "מנה שלא קיימת בתפריט",
            "dish_rating": "4",
            "comments": "",
        })
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)

    def test_incomplete_dish_feedback_is_rejected_without_saving(self):
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "food_rating": "4",
            "taste_rating": "4",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "portion_rating": "4",
            "dish_name": "Schnitzel",
            "comments": "",
        })
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)

    def test_invalid_portion_rating_is_rejected_without_saving(self):
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "food_rating": "4",
            "taste_rating": "4",
            "variety_rating": "3",
            "cleanliness_rating": "5",
            "portion_rating": "9",
            "dish_name": "שניצלים",
            "dish_rating": "4",
            "comments": "",
        })
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)


    def test_multiple_selected_dishes_are_saved_as_independent_ratings(self):
        from app import MENU_DISHES
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "food_rating": "4", "taste_rating": "5", "variety_rating": "3",
            "cleanliness_rating": "5", "portion_rating": "4",
            "dish_slug": [MENU_DISHES[0][0], MENU_DISHES[1][0]],
            "dish_rating_" + MENU_DISHES[0][0]: "5",
            "dish_rating_" + MENU_DISHES[1][0]: "2",
            "comments": "Both tasted different.",
        })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertEqual(DishRating.query.count(), 2)
            self.assertEqual(sorted(r.rating for r in DishRating.query.all()), [2, 5])
            self.assertTrue(all(r.category == "dish" for r in DishRating.query.all()))
            self.assertEqual(PortionRating.query.one().rating, 4)
            self.assertEqual(Feedback.query.one().comments, "Both tasted different.")

    def test_dish_catalog_is_independent_of_weekly_menu_and_daily_override(self):
        from app import MENU_DISHES, menu_items_for
        target = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        with app.app_context():
            db.session.add(WeeklyMenuDish(weekday=target.weekday(), meal_type="lunch",
                                          dish_slug=MENU_DISHES[0][0], category="main"))
            override = DailyMenuOverride(meal_date=target, meal_type="lunch")
            db.session.add(override)
            db.session.flush()
            db.session.add(DailyMenuDish(menu_id=override.id, dish_slug=MENU_DISHES[1][0], category="side"))
            db.session.commit()
            result = menu_items_for(target, "lunch")
            self.assertEqual([x["slug"] for x in result], [dish[0] for dish in MENU_DISHES])
            self.assertTrue(all(x["category"] == "dish" for x in result))
    def test_student_menu_api_always_returns_full_catalog(self):
        from app import MENU_DISHES
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        with app.app_context():
            db.session.add(WeeklyMenuDish(weekday=today.weekday(), meal_type="lunch",
                                          dish_slug=MENU_DISHES[0][0], category="main"))
            db.session.add(DailyMenuOverride(meal_date=today, meal_type="lunch"))
            db.session.commit()
        response = self.client.get("/api/menu?date=" + self.today + "&meal_type=lunch")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["configured"])
        self.assertEqual([x["slug"] for x in payload["dishes"]], [dish[0] for dish in MENU_DISHES])
        self.assertTrue(all(x["category"] == "dish" for x in payload["dishes"]))
    def test_student_can_rate_any_catalog_dish_without_menu_configuration(self):
        from app import MENU_DISHES
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        with app.app_context():
            db.session.add(WeeklyMenuDish(weekday=today.weekday(), meal_type="lunch",
                                          dish_slug=MENU_DISHES[0][0], category="main"))
            db.session.commit()
        response = self.client.post("/feedback", data={
            "meal_date": self.today, "meal_type": "lunch",
            "food_rating": "4", "taste_rating": "5", "variety_rating": "3",
            "cleanliness_rating": "5", "portion_rating": "4",
            "dish_slug": MENU_DISHES[1][0],
            "dish_rating_" + MENU_DISHES[1][0]: "4",
        })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertEqual(DishRating.query.count(), 1)
            self.assertEqual(DishRating.query.one().dish_slug, MENU_DISHES[1][0])
            self.assertEqual(DishRating.query.one().category, "dish")
    def test_empty_daily_override_does_not_hide_master_dish_catalog(self):
        from app import MENU_DISHES
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        with app.app_context():
            db.session.add(WeeklyMenuDish(weekday=today.weekday(), meal_type="lunch",
                                          dish_slug=MENU_DISHES[0][0], category="main"))
            db.session.add(DailyMenuOverride(meal_date=today, meal_type="lunch"))
            db.session.commit()
        response = self.client.get("/api/menu?date=" + self.today + "&meal_type=lunch")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual([x["slug"] for x in payload["dishes"]], [dish[0] for dish in MENU_DISHES])
    def test_portion_rating_is_required_by_server(self):
        from app import MENU_DISHES
        response = self.client.post("/feedback", data={
            "meal_date": self.today, "meal_type": "lunch",
            "food_rating": "4", "taste_rating": "4", "variety_rating": "4",
            "cleanliness_rating": "4",
            "dish_slug": MENU_DISHES[0][0],
            "dish_rating_" + MENU_DISHES[0][0]: "4",
        })
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(Feedback.query.count(), 0)
            self.assertEqual(AnonymousSubmission.query.count(), 0)

    def test_admin_menu_data_requires_manager_permission(self):
        response = self.client.get("/api/admin/menu?scope=weekly&weekday=0&meal_type=lunch")
        self.assertEqual(response.status_code, 302)

    def test_language_switch_rejects_backslash_redirect(self):
        response = self.client.post("/language", data={
            "language": "he",
            "next": "/\\\\evil.example",
        }, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

    def test_language_switch_allows_safe_local_redirect(self):
        response = self.client.post("/language", data={
            "language": "he",
            "next": "/feedback",
        }, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/feedback")

    def test_public_templates_render(self):
        for path in ("/", "/feedback", "/feedback/thanks", "/admin/login"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<!doctype html>", response.data.lower())
                if path == "/":
                    self.assertIn(b"dishes you ate today", response.data)
                    self.assertNotIn(b"dining hall cleanliness", response.data)
                if path == "/feedback":
                    self.assertIn(b"student-feedback-form", response.data)
                    self.assertIn(b"emoji-rating", response.data)
                    self.assertIn(b'id="dish-list"', response.data)
                    self.assertIn(b'id="dish-search"', response.data)
                    self.assertIn(b'name="dish_slug"', response.data)
                    self.assertIn(b'name="dish_rating_thai-meat-noodles"', response.data)
                    self.assertNotIn(b'weekly menu', response.data.lower())
                    self.assertIn(b"student-feedback.js", response.data)
                    self.assertIn(b"meal_type", response.data)
                    self.assertIn(b'href="/admin/login"', response.data)
                    self.assertIn(b'rel="nofollow"', response.data)
                if path == "/admin/login":
                    self.assertEqual(response.headers.get("X-Robots-Tag"), "noindex, nofollow")
                    self.assertIn(b'href="/feedback"', response.data)
                if path == "/feedback/thanks":
                    self.assertIn(b"FEEDBACK RECEIVED", response.data)

    def test_admin_dashboard_template_renders_after_login(self):
        with app.app_context():
            db.session.add(AdminUser(
                username="design-admin",
                password_hash=generate_password_hash("LongSecurePassword123!"),
                role="superadmin",
                is_active=True,
                can_view_feedback=True,
                can_manage_users=True,
            ))
            db.session.commit()

        with self.client.session_transaction() as session:
            session["admin_user_id"] = 1
            session["admin_username"] = "design-admin"
        dashboard = self.client.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"User and permission management", dashboard.data)

    def test_low_rating_saves_valid_reason_tags_and_ignores_reasons_on_high_ratings(self):
        from app import MENU_DISHES
        low_slug = MENU_DISHES[0][0]
        high_slug = MENU_DISHES[1][0]
        response = self.client.post("/feedback", data={
            "meal_date": self.today,
            "meal_type": "lunch",
            "dish_slug": [low_slug, high_slug],
            f"dish_rating_{low_slug}": "2",
            f"dish_reason_{low_slug}": ["cold", "dry", "not_a_real_reason"],
            f"dish_rating_{high_slug}": "5",
            f"dish_reason_{high_slug}": ["cold"],
        })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            low_row = DishRating.query.filter_by(dish_slug=low_slug).one()
            high_row = DishRating.query.filter_by(dish_slug=high_slug).one()
            self.assertEqual(low_row.reason_tags, "cold,dry")
            self.assertEqual(high_row.reason_tags, "")

    def test_schema_migrations_are_idempotent_and_fix_legacy_typos(self):
        with app.app_context():
            db.session.add(Dish(
                slug="bolognese", name_he="בלונז", name_en="Bolognese",
                diet_type="meat", is_active=True, sort_order=10,
            ))
            db.session.commit()
            run_schema_migrations()
            run_schema_migrations()
            self.assertGreaterEqual(SchemaMigration.query.count(), 3)
            self.assertEqual(Dish.query.filter_by(slug="bolognese").one().name_he, "בולונז")

    def test_today_rated_dishes_automatically_surface_to_top_in_sync_with_menu_api(self):
        import re
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        with app.app_context():
            for _ in range(2):
                fb = Feedback(meal_date=today, meal_type="lunch")
                db.session.add(fb)
                db.session.flush()
                db.session.add(DishRating(feedback_id=fb.id, dish_slug="shawarma", category="dish", rating=5))
            db.session.commit()

        menu = self.client.get(f"/api/menu?date={self.today}&meal_type=lunch").get_json()
        self.assertEqual(menu["dishes"][0]["slug"], "shawarma")
        self.assertTrue(menu["dishes"][0]["featured"])

        page = self.client.get("/feedback")
        self.assertEqual(page.status_code, 200)
        rendered_slugs = [m.decode("utf-8") for m in re.findall(rb'name="dish_slug" value="([^"]+)"', page.data)]
        self.assertEqual(rendered_slugs, [d["slug"] for d in menu["dishes"]])
        self.assertEqual(rendered_slugs[0], "shawarma")
        self.assertIn(b"2 rated today", page.data)

        thanks = self.client.get("/feedback/thanks")
        self.assertEqual(thanks.status_code, 200)
        self.assertIn(b"Shawarma", thanks.data)
        self.assertIn(b"2 votes this week", thanks.data)

    def test_pwa_manifest_and_icon_are_served(self):
        with self.client.get("/static/manifest.webmanifest") as manifest:
            self.assertEqual(manifest.status_code, 200)
            self.assertIn(b'"start_url": "/feedback"', manifest.data)
        with self.client.get("/static/icon.svg") as icon:
            self.assertEqual(icon.status_code, 200)
            self.assertIn(b"<svg", icon.data)

    def test_self_hosted_heebo_font_is_served_with_cache_headers(self):
        with self.client.get("/static/fonts/heebo.css") as css:
            self.assertEqual(css.status_code, 200)
            self.assertIn(b"Heebo", css.data)
            self.assertIn("immutable", css.headers.get("Cache-Control", ""))
        with self.client.get("/static/fonts/heebo-hebrew.woff2") as font:
            self.assertEqual(font.status_code, 200)
            self.assertGreater(len(font.data), 5000)
            self.assertIn("immutable", font.headers.get("Cache-Control", ""))

    def test_legacy_pre_007_database_upgrades_cleanly_for_admin_and_ready(self):
        from sqlalchemy import text
        from dining_app.migrations import verify_required_schema

        with app.app_context():
            # Simulate an existing production database stuck at migration 006 (before 007 columns & menu_templates).
            db.session.execute(text("DROP TABLE IF EXISTS menu_templates"))
            db.session.execute(text("DROP TABLE IF EXISTS dishes"))
            db.session.execute(text("DROP TABLE IF EXISTS survey_rounds"))
            db.session.execute(text(
                "CREATE TABLE dishes (id INTEGER PRIMARY KEY, slug VARCHAR(80) NOT NULL UNIQUE, "
                "name_he VARCHAR(160) NOT NULL, name_en VARCHAR(160) NOT NULL, "
                "diet_type VARCHAR(20) NOT NULL DEFAULT 'meat', is_active BOOLEAN NOT NULL DEFAULT 1, "
                "sort_order INTEGER NOT NULL DEFAULT 100, pinned_date DATE NULL, created_at DATETIME NOT NULL)"
            ))
            db.session.execute(text(
                "CREATE TABLE survey_rounds (id INTEGER PRIMARY KEY, label VARCHAR(120) NOT NULL DEFAULT '', "
                "starts_at DATETIME NOT NULL, ends_at DATETIME NULL, is_active BOOLEAN NOT NULL DEFAULT 1, "
                "strict_single_vote BOOLEAN NOT NULL DEFAULT 0, created_at DATETIME NOT NULL, closed_at DATETIME NULL)"
            ))
            db.session.execute(text("DELETE FROM schema_migrations WHERE version = '007_organizer_and_ux_upgrades'"))
            db.session.commit()

            run_schema_migrations()
            verify_required_schema()

        ready = self.client.get("/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.get_json(), {"status": "ready", "database": "ok"})

if __name__ == "__main__":
    unittest.main()
