"""Regression tests for persistent admin accounts and per-user permissions."""
import os
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app import app, db, AdminAudit, AdminLoginAttempt, AdminUser, Dish, Feedback, PortionRating, DishRating, limiter
from werkzeug.security import generate_password_hash


class AdminPermissionTests(unittest.TestCase):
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
            db.session.add_all([
                AdminUser(username="admin", password_hash=generate_password_hash("StrongTestPassword1!"),
                          role="superadmin", is_active=True, can_view_feedback=True,
                          can_manage_users=True, created_by="test"),
                AdminUser(username="viewer", password_hash=generate_password_hash("ViewerTestPassword1!"),
                          role="manager", is_active=True, can_view_feedback=True,
                          can_manage_users=False, created_by="test"),
                AdminUser(username="disabled", password_hash=generate_password_hash("DisabledTestPassword1!"),
                          role="manager", is_active=False, can_view_feedback=True,
                          can_manage_users=False, created_by="test"),
            ])
            db.session.commit()
        self.client = app.test_client()

    def login(self, username, password):
        return self.client.post("/admin/login", data={"username": username, "password": password},
                                follow_redirects=False)


    def test_legacy_menu_management_url_redirects_to_dashboard(self):
        self.login("admin", "StrongTestPassword1!")
        response = self.client.get("/admin/menu", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/admin")
        dashboard = self.client.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotIn(b"Manage menus", dashboard.data)
        self.assertNotIn("ניהול תפריטים".encode("utf-8"), dashboard.data)

    def test_qr_flyer_is_protected_bilingual_and_uses_live_qr_endpoint(self):
        denied = self.client.get("/admin/qr-flyer", follow_redirects=False)
        self.assertEqual(denied.status_code, 302)
        self.assertIn("/admin/login", denied.headers["Location"])

        self.login("admin", "StrongTestPassword1!")
        flyer = self.client.get("/admin/qr-flyer")
        self.assertEqual(flyer.status_code, 200)
        self.assertIn(b"How was your meal?", flyer.data)
        self.assertIn("איך הייתה הארוחה שלכם?".encode("utf-8"), flyer.data)
        self.assertIn(b"/admin/qr.png", flyer.data)
        self.assertIn(b"print-flyer", flyer.data)

        qr = self.client.get("/admin/qr.png")
        self.assertEqual(qr.status_code, 200)
        self.assertTrue(qr.mimetype.startswith("image/png"))

    def test_admin_dashboard_has_clear_section_navigation_and_flyer_link(self):
        self.login("admin", "StrongTestPassword1!")
        dashboard = self.client.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'class="admin-shortcuts"', dashboard.data)
        self.assertIn(b'href="#recent-feedback"', dashboard.data)
        self.assertIn(b"/admin/qr-flyer", dashboard.data)
        self.assertIn(b"@media(max-width:700px)", dashboard.data)
        self.assertIn(b"One coherent phone layout", dashboard.data)
        self.assertIn(b"data-label=", dashboard.data)
        self.assertIn(b"New password", dashboard.data)
        self.assertIn(b"overflow-x:clip", dashboard.data)
        self.assertIn(b"flex-wrap:wrap", dashboard.data)
        self.assertIn(b".admin-page tbody{display:grid", dashboard.data)
        self.assertIn(b"min-width:0", dashboard.data)

    def test_mobile_layout_rules_cover_shared_header_admin_and_student_pages(self):
        self.login("admin", "StrongTestPassword1!")
        dashboard = self.client.get("/admin")
        self.assertEqual(dashboard.status_code, 200)
        for rule in (
            b".nav{display:flex;flex-direction:column;align-items:stretch",
            b"main{display:block;width:auto",
            b".admin-page .admin-hero{display:flex;flex-direction:column",
            b".admin-page .qr-card{display:grid;grid-template-columns:minmax(0,1fr)",
            b".admin-page .admin-filters{display:grid;grid-template-columns:minmax(0,1fr)",
        ):
            self.assertIn(rule, dashboard.data)

        student = self.client.get("/feedback")
        self.assertEqual(student.status_code, 200)
        self.assertIn(b".dish-list{grid-template-columns:minmax(0,1fr)", student.data)
        self.assertIn(b".emoji-rating{grid-template-columns:repeat(5,minmax(0,1fr))", student.data)

    def test_dashboard_filters_feedback_by_date_and_meal(self):
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        yesterday = today - timedelta(days=1)
        with app.app_context():
            lunch = Feedback(
                meal_date=today, meal_type="lunch",
                food_rating=5, taste_rating=5, variety_rating=4,
                cleanliness_rating=5, comments="filter-lunch-only",
            )
            dinner = Feedback(
                meal_date=yesterday, meal_type="dinner",
                food_rating=1, taste_rating=2, variety_rating=1,
                cleanliness_rating=2, comments="filter-dinner-only",
            )
            db.session.add_all([lunch, dinner])
            db.session.flush()
            db.session.add(PortionRating(feedback_id=lunch.id, rating=5))
            db.session.add(DishRating(
                feedback_id=lunch.id, dish_slug="schnitzel",
                category="main", rating=5,
            ))
            db.session.commit()

        self.login("admin", "StrongTestPassword1!")
        response = self.client.get(
            f"/admin?date_from={today.isoformat()}&date_to={today.isoformat()}&meal_type=lunch"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"filter-lunch-only", response.data)
        self.assertNotIn(b"filter-dinner-only", response.data)
        self.assertIn(b"5.00", response.data)

    def test_dashboard_rejects_invalid_filter_ranges(self):
        self.login("admin", "StrongTestPassword1!")
        self.assertEqual(self.client.get("/admin?meal_type=brunch").status_code, 400)
        self.assertEqual(self.client.get("/admin?date_from=2026-11-17&date_to=2026-11-16").status_code, 400)

    def test_superadmin_can_open_user_management(self):
        self.login("admin", "StrongTestPassword1!")
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"User and permission management", response.data)

    def test_viewer_can_see_feedback_but_cannot_manage_users(self):
        self.login("viewer", "ViewerTestPassword1!")
        self.assertEqual(self.client.get("/admin").status_code, 200)
        self.assertEqual(self.client.get("/admin/users").status_code, 403)
        self.assertEqual(self.client.get("/admin").status_code, 200)

    def test_disabled_user_cannot_log_in(self):
        response = self.login("disabled", "DisabledTestPassword1!")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/admin").status_code, 302)

    def test_superadmin_is_not_editable_through_user_update(self):
        self.login("admin", "StrongTestPassword1!")
        with app.app_context():
            admin_id = AdminUser.query.filter_by(username="admin").one().id
        response = self.client.post(f"/admin/users/{admin_id}/update", data={
            "can_view_feedback": "on", "can_manage_users": "on", "is_active": "on"
        }, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            admin = AdminUser.query.filter_by(username="admin").one()
            self.assertTrue(admin.is_active)
            self.assertEqual(admin.role, "superadmin")

    def test_viewer_cannot_change_another_users_permissions(self):
        self.login("viewer", "ViewerTestPassword1!")
        with app.app_context():
            disabled_id = AdminUser.query.filter_by(username="disabled").one().id

        response = self.client.post(f"/admin/users/{disabled_id}/update", data={
            "can_view_feedback": "on",
            "can_manage_users": "on",
            "is_active": "on",
        }, follow_redirects=False)
        self.assertEqual(response.status_code, 403)

        with app.app_context():
            disabled = AdminUser.query.filter_by(username="disabled").one()
            self.assertFalse(disabled.is_active)
            self.assertFalse(disabled.can_manage_users)

    def test_survey_admin_link_requires_authentication_and_switches_when_logged_in(self):
        guest_survey = self.client.get("/feedback")
        self.assertEqual(guest_survey.status_code, 200)
        self.assertIn(b'href="/admin/login"', guest_survey.data)
        self.assertNotIn(b'href="/admin"', guest_survey.data)

        denied = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(denied.status_code, 302)
        self.assertIn("/admin/login", denied.headers["Location"])

        self.login("admin", "StrongTestPassword1!")
        admin_survey = self.client.get("/feedback")
        self.assertEqual(admin_survey.status_code, 200)
        self.assertIn(b'href="/admin"', admin_survey.data)

        already_logged_in = self.client.get("/admin/login", follow_redirects=False)
        self.assertEqual(already_logged_in.status_code, 302)
        self.assertEqual(already_logged_in.headers["Location"], "/admin")

    def test_admin_login_locks_out_after_repeated_failures_and_audits(self):
        for _ in range(4):
            res = self.login("admin", "WrongPassword123!")
            self.assertEqual(res.status_code, 401)
        fifth = self.login("admin", "WrongPassword123!")
        self.assertEqual(fifth.status_code, 429)

        # Even after clearing in-memory rate limits, the DB lockout blocks a valid password.
        limiter.reset()
        blocked_valid = self.login("admin", "StrongTestPassword1!")
        self.assertEqual(blocked_valid.status_code, 429)
        self.assertEqual(self.client.get("/admin", follow_redirects=False).status_code, 302)

        with app.app_context():
            self.assertGreaterEqual(AdminLoginAttempt.query.count(), 1)
            actions = [row.action for row in AdminAudit.query.all()]
            self.assertTrue(any(action.startswith("failed_login:admin") for action in actions))
            self.assertTrue(any(action.startswith("login_locked:admin") for action in actions))

    def test_admin_csv_export_is_protected_filtered_and_formula_safe(self):
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        yesterday = today - timedelta(days=1)
        with app.app_context():
            lunch = Feedback(
                meal_date=today, meal_type="lunch",
                comments="=CMD|' /C calc'!A0",
            )
            dinner = Feedback(
                meal_date=yesterday, meal_type="dinner",
                comments="yesterday-entry",
            )
            db.session.add_all([lunch, dinner])
            db.session.flush()
            db.session.add(DishRating(
                feedback_id=lunch.id, dish_slug="schnitzel",
                category="dish", rating=5,
            ))
            db.session.commit()

        unauth = self.client.get("/admin/export.csv", follow_redirects=False)
        self.assertEqual(unauth.status_code, 302)
        self.assertIn("/admin/login", unauth.headers["Location"])

        self.login("viewer", "ViewerTestPassword1!")
        resp = self.client.get(f"/admin/export.csv?date_from={today.isoformat()}&meal_type=lunch")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp.content_type)
        self.assertEqual(resp.headers.get("X-Robots-Tag"), "noindex, nofollow")
        body = resp.get_data(as_text=True)
        self.assertTrue(body.startswith("\ufeff"))
        self.assertIn("Schnitzel (5/5)", body)
        self.assertIn("'=CMD|", body)
        self.assertNotIn("yesterday-entry", body)

    def test_admin_can_create_edit_and_hide_dishes_while_preserving_history(self):
        self.login("viewer", "ViewerTestPassword1!")
        denied = self.client.post("/admin/dishes", data={
            "name_he": "קוסקוס", "name_en": "Couscous", "diet_type": "parve",
        })
        self.assertEqual(denied.status_code, 403)

        self.login("admin", "StrongTestPassword1!")
        created = self.client.post("/admin/dishes", data={
            "name_he": "קוסקוס ירקות", "name_en": "Vegetable couscous", "diet_type": "parve",
        }, follow_redirects=False)
        self.assertEqual(created.status_code, 302)

        with app.app_context():
            dish = Dish.query.filter_by(slug="vegetable-couscous").one()
            self.assertTrue(dish.is_active)
            dish_id = dish.id

        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()
        menu = self.client.get(f"/api/menu?date={today}&meal_type=lunch").get_json()
        self.assertIn("vegetable-couscous", [d["slug"] for d in menu["dishes"]])

        # Record a rating for the new dish, then hide it from the student survey.
        with app.app_context():
            fb = Feedback(meal_date=datetime.now(ZoneInfo("Asia/Jerusalem")).date(), meal_type="lunch")
            db.session.add(fb)
            db.session.flush()
            db.session.add(DishRating(feedback_id=fb.id, dish_slug="vegetable-couscous", category="dish", rating=4))
            db.session.commit()

        updated = self.client.post(f"/admin/dishes/{dish_id}/update", data={
            "name_he": "קוסקוס עם ירקות", "name_en": "Veggie couscous", "diet_type": "parve",
        }, follow_redirects=False)
        self.assertEqual(updated.status_code, 302)

        menu_after = self.client.get(f"/api/menu?date={today}&meal_type=lunch").get_json()
        self.assertNotIn("vegetable-couscous", [d["slug"] for d in menu_after["dishes"]])

        # Historical ratings still render the updated dish name in the dashboard.
        dash = self.client.get("/admin")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"Veggie couscous", dash.data)

    def test_admin_dashboard_insights_dish_filter_sorting_and_pagination(self):
        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date()
        with app.app_context():
            for idx in range(27):
                fb = Feedback(meal_date=today, meal_type="lunch")
                db.session.add(fb)
                db.session.flush()
                if idx < 3:
                    db.session.add(DishRating(
                        feedback_id=fb.id, dish_slug="pizza", category="dish",
                        rating=2, reason_tags="cold",
                    ))
                else:
                    db.session.add(DishRating(
                        feedback_id=fb.id, dish_slug="schnitzel", category="dish",
                        rating=5, reason_tags="",
                    ))
            db.session.commit()

        self.login("admin", "StrongTestPassword1!")
        page1 = self.client.get("/admin?sort=avg_asc")
        self.assertEqual(page1.status_code, 200)
        self.assertIn(b"Too cold (3)", page1.data)
        self.assertIn(b"Page 1 of 2", page1.data)

        page2 = self.client.get("/admin?page=2")
        self.assertEqual(page2.status_code, 200)
        self.assertIn(b"Page 2 of 2", page2.data)

        filtered_csv = self.client.get("/admin/export.csv?dish_slug=pizza").get_data(as_text=True)
        self.assertIn("Pizza (2/5)", filtered_csv)
        self.assertIn("Too cold", filtered_csv)
        self.assertNotIn("Schnitzel (5/5)", filtered_csv)

    def test_admin_can_change_own_password_and_superadmin_can_unlock_and_view_audit(self):
        self.login("viewer", "ViewerTestPassword1!")
        changed = self.client.post("/admin/account/password", data={
            "current_password": "ViewerTestPassword1!",
            "new_password": "BrandNewViewerPassword2!",
            "confirm_password": "BrandNewViewerPassword2!",
        }, follow_redirects=False)
        self.assertEqual(changed.status_code, 302)
        self.client.post("/admin/logout")
        self.assertEqual(self.login("viewer", "ViewerTestPassword1!").status_code, 401)
        self.assertEqual(self.login("viewer", "BrandNewViewerPassword2!").status_code, 302)

        # Create a locked attempt and verify viewer cannot unlock, while superadmin can.
        with app.app_context():
            from datetime import timezone
            attempt = AdminLoginAttempt(
                scope_key="user:locked-manager",
                failed_count=5,
                first_failed_at=datetime.now(timezone.utc),
                locked_until=datetime.now(timezone.utc) + timedelta(minutes=15),
            )
            db.session.add(attempt)
            db.session.commit()
            attempt_id = attempt.id

        self.assertEqual(self.client.post(f"/admin/security/unlock/{attempt_id}").status_code, 403)

        self.login("admin", "StrongTestPassword1!")
        dash = self.client.get("/admin")
        self.assertIn(b"user:locked-manager", dash.data)
        self.assertIn(b"Security &amp; activity audit log", dash.data)

        unlocked = self.client.post(f"/admin/security/unlock/{attempt_id}", follow_redirects=False)
        self.assertEqual(unlocked.status_code, 302)
        with app.app_context():
            self.assertIsNone(db.session.get(AdminLoginAttempt, attempt_id))

    def test_survey_time_window_single_vote_reset_and_preserved_history(self):
        from app import AnonymousSubmission, SurveyRound, seed_default_dishes
        today_str = datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()
        with app.app_context():
            seed_default_dishes()

        # Viewer without manage permission cannot configure schedule or reset survey.
        self.login("viewer", "ViewerTestPassword1!")
        self.assertEqual(self.client.post("/admin/survey/schedule", data={"preset": "60m"}).status_code, 403)
        self.assertEqual(self.client.post("/admin/survey/reset", data={"duration": "60m"}).status_code, 403)

        self.login("admin", "StrongTestPassword1!")
        dash = self.client.get("/admin")
        self.assertNotIn(b'name="meal_type"', dash.data)
        self.assertIn(b"survey-control", dash.data)
        self.assertIn(b"survey-history", dash.data)
        self.assertIn(b"admin-sidebar", dash.data)
        self.assertIn(b'data-view-panel="summary"', dash.data)
        self.assertNotIn(b"reset-feedback", dash.data)

        # Configure a 60-minute survey window.
        sched = self.client.post("/admin/survey/schedule", data={"preset": "60m"}, follow_redirects=False)
        self.assertEqual(sched.status_code, 302)

        student = app.test_client()
        page = student.get("/feedback")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("🍕".encode("utf-8"), page.data)
        self.assertNotIn(b"dish-emoji", page.data)
        self.assertIn(b"notes-accordion", page.data)
        self.assertIn(b'name="comments"', page.data)

        # Student votes once in Round #1 -> succeeds.
        v1 = student.post("/feedback", data={
            "meal_date": today_str, "meal_type": "lunch",
            "dish_slug": "pizza", "dish_rating_pizza": "5",
        })
        self.assertEqual(v1.status_code, 302)

        # Second vote from same browser during the same survey window is blocked (even with different meal_type!).
        v2 = student.post("/feedback", data={
            "meal_date": today_str, "meal_type": "dinner",
            "dish_slug": "schnitzel", "dish_rating_schnitzel": "4",
        })
        self.assertEqual(v2.status_code, 409)

        # Manager resets survey to start Round #2 -> history from Round #1 is preserved!
        reset_resp = self.client.post("/admin/survey/reset", data={
            "label": "Round Two", "duration": "60m",
        }, follow_redirects=False)
        self.assertEqual(reset_resp.status_code, 302)

        # Same student browser can now vote once in Round #2, then is blocked again.
        v3 = student.post("/feedback", data={
            "meal_date": today_str, "meal_type": "lunch",
            "dish_slug": "schnitzel", "dish_rating_schnitzel": "5",
        })
        self.assertEqual(v3.status_code, 302)
        v4 = student.post("/feedback", data={
            "meal_date": today_str, "meal_type": "lunch",
            "dish_slug": "falafel", "dish_rating_falafel": "4",
        })
        self.assertEqual(v4.status_code, 409)

        # Verify BOTH rounds and ALL feedback history remain intact!
        with app.app_context():
            rounds = SurveyRound.query.order_by(SurveyRound.id.asc()).all()
            self.assertEqual(len(rounds), 2)
            self.assertFalse(rounds[0].is_active)
            self.assertTrue(rounds[1].is_active)
            self.assertEqual(Feedback.query.count(), 2)
            self.assertEqual(DishRating.query.count(), 2)
            self.assertEqual(AnonymousSubmission.query.count(), 2)
            r1_id, r2_id = rounds[0].id, rounds[1].id

        # Dashboard can inspect Round #1, Round #2, or full history.
        r1_dash = self.client.get(f"/admin?round_id={r1_id}")
        self.assertIn(b"Pizza", r1_dash.data)
        self.assertNotIn(b"Schnitzel (5/5)", r1_dash.data)

        r2_dash = self.client.get(f"/admin?round_id={r2_id}")
        self.assertIn(b"Schnitzel (5/5)", r2_dash.data)
        self.assertNotIn(b"Pizza (5/5)", r2_dash.data)

        # Closed survey window blocks new votes with 403.
        now_il = datetime.now(ZoneInfo("Asia/Jerusalem"))
        past_start = (now_il - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
        past_end = (now_il - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        self.client.post("/admin/survey/schedule", data={
            "starts_at": past_start, "ends_at": past_end, "label": "Closed Test",
        })
        other_student = app.test_client()
        closed_page = other_student.get("/feedback")
        self.assertEqual(closed_page.status_code, 200)
        self.assertIn(b"currently closed", closed_page.data)
        blocked_post = other_student.post("/feedback", data={
            "meal_date": today_str, "meal_type": "lunch",
            "dish_slug": "pizza", "dish_rating_pizza": "5",
        })
        self.assertEqual(blocked_post.status_code, 403)

    def test_manager_can_pin_todays_dishes_to_top_of_survey(self):
        import re
        self.login("viewer", "ViewerTestPassword1!")
        self.assertEqual(self.client.post("/admin/dishes/pin-today", data={"pinned_slug": ["pizza"]}).status_code, 403)

        self.login("admin", "StrongTestPassword1!")
        resp = self.client.post("/admin/dishes/pin-today", data={
            "pinned_slug": ["pizza", "falafel"],
        }, follow_redirects=False)
        self.assertEqual(resp.status_code, 302)

        today = datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()
        menu = self.client.get(f"/api/menu?date={today}&meal_type=lunch").get_json()
        self.assertEqual([d["slug"] for d in menu["dishes"][:2]], ["pizza", "falafel"])

        survey = self.client.get("/feedback")
        self.assertEqual(survey.status_code, 200)
        rendered_slugs = [m.decode("utf-8") for m in re.findall(rb'name="dish_slug" value="([^"]+)"', survey.data)]
        self.assertEqual(rendered_slugs, [d["slug"] for d in menu["dishes"]])
        self.assertIn(b"Served today", survey.data)

        # Clearing pins restores default catalog order.
        self.client.post("/admin/dishes/pin-today", data={})
        with app.app_context():
            self.assertEqual(Dish.query.filter(Dish.pinned_date.isnot(None)).count(), 0)

    def test_student_dish_suggestions_workflow_whatsapp_and_printable_report(self):
        from app import DishSuggestion
        # Student submits two suggestions.
        r1 = self.client.post("/suggest-dish", data={"dish_name": "שקשוקה", "diet_type": "parve", "next": "/feedback"})
        r2 = self.client.post("/suggest-dish", data={"dish_name": "מנה לא קשורה", "diet_type": "meat", "next": "/feedback"})
        self.assertEqual(r1.status_code, 302)
        self.assertEqual(r2.status_code, 302)

        with app.app_context():
            sugs = DishSuggestion.query.order_by(DishSuggestion.id.asc()).all()
            self.assertEqual(len(sugs), 2)
            s1_id, s2_id = sugs[0].id, sugs[1].id

        # Unauthenticated report access is blocked.
        self.assertEqual(self.client.get("/admin/report", follow_redirects=False).status_code, 302)

        # Viewer can view report & WhatsApp summary, but cannot approve/dismiss suggestions.
        self.login("viewer", "ViewerTestPassword1!")
        self.assertEqual(self.client.get("/admin/report").status_code, 200)
        self.assertEqual(self.client.post(f"/admin/suggestions/{s1_id}/approve").status_code, 403)
        self.assertEqual(self.client.post(f"/admin/suggestions/{s2_id}/dismiss").status_code, 403)

        # Superadmin sees WhatsApp summary, approves s1 into catalog, and dismisses s2.
        self.login("admin", "StrongTestPassword1!")
        dash = self.client.get("/admin")
        self.assertIn(b"copy-whatsapp-btn", dash.data)
        self.assertIn(b"whatsapp-summary-text", dash.data)
        self.assertIn("שקשוקה".encode("utf-8"), dash.data)

        self.assertEqual(
            self.client.post(
                f"/admin/suggestions/{s1_id}/approve",
                data={"name_he": "שקשוקה", "name_en": "Shakshuka", "diet_type": "parve"},
            ).status_code,
            302,
        )
        self.assertEqual(self.client.post(f"/admin/suggestions/{s2_id}/dismiss").status_code, 302)

        with app.app_context():
            self.assertEqual(db.session.get(DishSuggestion, s1_id).status, "approved")
            self.assertEqual(db.session.get(DishSuggestion, s2_id).status, "dismissed")
            self.assertIsNotNone(Dish.query.filter_by(slug="shakshuka").first())

        csv_header = self.client.get("/admin/export.csv").get_data(as_text=True).splitlines()[0]
        self.assertNotIn(",Meal,", csv_header)

    def test_menu_templates_clone_roster_and_dish_tags(self):
        from app import MenuTemplate, SurveyRound

        # Direct short link redirects cleanly to /feedback without login.
        short = self.client.get("/s/1", follow_redirects=False)
        self.assertEqual(short.status_code, 302)
        self.assertTrue(short.headers["Location"].endswith("/feedback"))

        # Viewer cannot modify templates, roster, or clone rounds.
        self.login("viewer", "ViewerTestPassword1!")
        self.assertEqual(self.client.post("/admin/survey/participants", data={"expected_participants": "Yossi"}).status_code, 403)
        self.assertEqual(self.client.post("/admin/menu-templates", data={"template_name": "Test"}).status_code, 403)

        # Superadmin pins dishes, saves a reusable template, applies it into a new round, and clones it.
        self.login("admin", "StrongTestPassword1!")
        self.assertEqual(self.client.post("/admin/dishes/pin-today", data={"pinned_slug": ["schnitzel", "pizza"]}).status_code, 302)
        self.assertEqual(
            self.client.post("/admin/menu-templates", data={"template_name": "Friday Special", "default_duration": "60m"}).status_code,
            302,
        )
        with app.app_context():
            tpl = MenuTemplate.query.filter_by(name="Friday Special").one()
            self.assertIn("schnitzel", tpl.dish_slugs)
            self.assertIn("pizza", tpl.dish_slugs)
            tpl_id = tpl.id

        # Apply template & start a new round.
        self.assertEqual(self.client.post(f"/admin/menu-templates/{tpl_id}/apply", data={"start_round": "1"}).status_code, 302)
        with app.app_context():
            active = SurveyRound.query.filter_by(is_active=True).one()
            self.assertEqual(active.label, "Friday Special")
            self.assertIn("schnitzel", active.pinned_slugs_snapshot)
            active_id = active.id

        # Save participation roster and toggle one participant as responded.
        self.assertEqual(
            self.client.post("/admin/survey/participants", data={"expected_participants": "Yossi Cohen\nDavid Levi\nAvi Katz"}).status_code,
            302,
        )
        self.assertEqual(
            self.client.post("/admin/survey/participants/toggle", data={"participant_name": "Yossi Cohen"}).status_code,
            302,
        )
        dash = self.client.get("/admin")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"copy-reminder-btn", dash.data)
        self.assertIn(b"David Levi, Avi Katz", dash.data)
        self.assertNotIn(b"Yossi Cohen, David Levi", dash.data)

        # Clone round preserves label, pinned dishes, and roster (with fresh empty responded list).
        self.assertEqual(self.client.post(f"/admin/survey/{active_id}/clone").status_code, 302)
        with app.app_context():
            cloned = SurveyRound.query.filter_by(is_active=True).one()
            self.assertNotEqual(cloned.id, active_id)
            self.assertEqual(cloned.label, "Friday Special")
            self.assertIn("David Levi", cloned.expected_participants)
            self.assertEqual(cloned.responded_participants, "")

        # Delete custom template cleanly.
        self.assertEqual(self.client.post(f"/admin/menu-templates/{tpl_id}/delete").status_code, 302)
        with app.app_context():
            self.assertIsNone(db.session.get(MenuTemplate, tpl_id))

        # Dish tags creation & update.
        self.assertEqual(
            self.client.post("/admin/dishes", data={
                "name_he": "קציצות עדשים",
                "name_en": "Lentil patties",
                "diet_type": "parve",
                "dish_tags": ["vegetarian", "gluten_free"],
            }).status_code,
            302,
        )
        with app.app_context():
            dish = Dish.query.filter_by(name_en="Lentil patties").one()
            self.assertEqual(dish.tags, "vegetarian,gluten_free")

    def test_kitchen_exceptions_quality_drop_and_live_status_api(self):
        from datetime import date
        from app import DishRating, Feedback, SurveyRound

        # Unauthenticated live-status API redirects to login.
        self.assertEqual(self.client.get("/api/admin/live-status", follow_redirects=False).status_code, 302)

        with app.app_context():
            r1 = SurveyRound(label="Prev", is_active=False)
            r2 = SurveyRound(label="Curr", is_active=True)
            db.session.add_all([r1, r2])
            db.session.flush()
            today = date.today()
            fb1 = Feedback(survey_round_id=r1.id, meal_date=today, meal_type="lunch", comments="")
            fb2 = Feedback(survey_round_id=r2.id, meal_date=today, meal_type="lunch", comments="Need gluten free option please")
            db.session.add_all([fb1, fb2])
            db.session.flush()
            db.session.add(DishRating(feedback_id=fb1.id, dish_slug="schnitzel", category="dish", rating=5))
            db.session.add(DishRating(feedback_id=fb2.id, dish_slug="schnitzel", category="dish", rating=2, reason_tags="cold"))
            db.session.commit()

        self.login("admin", "StrongTestPassword1!")
        dash = self.client.get("/admin")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"quality-alerts", dash.data)
        self.assertIn(b"kitchen-exceptions", dash.data)
        self.assertIn(b"Need gluten free option please", dash.data)
        self.assertIn(b"theme-toggle-btn", dash.data)
        self.assertIn(b"copy-survey-link-btn", dash.data)

        report = self.client.get("/admin/report")
        self.assertEqual(report.status_code, 200)
        self.assertIn(b"Need gluten free option please", report.data)

        live = self.client.get("/api/admin/live-status")
        self.assertEqual(live.status_code, 200)
        payload = live.get_json()
        self.assertEqual(payload["active_round_votes"], 1)
        self.assertEqual(payload["total_feedback"], 2)


if __name__ == "__main__":
    unittest.main()
