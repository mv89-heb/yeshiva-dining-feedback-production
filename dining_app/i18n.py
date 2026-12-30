"""Internationalization strings and Israel-timezone display helpers."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import session

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


def translate(en, he):
    return he if session.get("language", "en") == "he" else en


def current_israel_now():
    return datetime.now(ISRAEL_TZ)


def current_meal_type(now=None):
    local_now = now or current_israel_now()
    hour = local_now.hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 17:
        return "lunch"
    return "dinner"


def format_israel_datetime(dt, fmt="%d/%m/%Y %H:%M"):
    if dt is None:
        return "—"
    aware = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return aware.astimezone(ISRAEL_TZ).strftime(fmt)


def build_translations(language):
    is_en = language == "en"
    return {
        "site_name": "Yeshiva Dining" if is_en else "חדר האוכל בישיבה",
        "admin_dashboard": "Admin dashboard" if is_en else "לוח ניהול",
        "admin_users": "User management" if is_en else "ניהול משתמשים",
        "manage_users": "Manage users and permissions" if is_en else "ניהול משתמשים והרשאות",
        "home_tagline": "YOUR VOICE SHAPES THE KITCHEN" if is_en else "הקול שלכם קובע במטבח",
        "home_title": "How were today’s dishes?" if is_en else "איך היו המנות היום?",
        "home_intro": (
            "Choose the dishes you ate today and rate each one in seconds. Your honest ratings tell the kitchen what hits the mark."
            if is_en
            else "בחרו את המנות שאכלתם היום ודרגו כל מנה בכמה שניות. הדירוגים הכנים שלכם מראים למטבח מה באמת אהבתם."
        ),
        "give_feedback": "Rate today’s dishes" if is_en else "לדירוג המנות של היום",
        "quick_simple": "One-tap rating" if is_en else "דירוג בנגיעה אחת",
        "quick_simple_desc": (
            "Tap 1 to 5 stars on the dishes you ate — takes under 30 seconds on your phone."
            if is_en
            else "לוחצים על 1 עד 5 כוכבים למנות שאכלתם — פחות מ־30 שניות מהטלפון."
        ),
        "help_improve": "Your vote counts" if is_en else "הדירוג שלכם משפיע",
        "help_improve_desc": (
            "Top-rated favorites stay on the menu, and low scores help the kitchen fix what needs love."
            if is_en
            else "המנות הכי אהובות נשארות בתפריט, והדירוגים הנמוכים עוזרים למטבח לשפר."
        ),
        "feature_note_1": "Under 30 seconds · No sign-in" if is_en else "פחות מ־30 שניות · בלי הרשמה",
        "feature_note_2": "100% anonymous · Direct to kitchen" if is_en else "אנונימי לגמרי · ישירות למטבח",
        "feedback_kicker": "DINING HALL · STUDENT FEEDBACK" if is_en else "חדר האוכל · משוב תלמידים",
        "feedback_title": "Tell us about your meal" if is_en else "ספרו לנו על הארוחה",
        "feedback_intro": (
            "Select each dish you ate and rate it from 1 (poor) to 5 (excellent). No name, email, or student ID is requested. This form uses an anonymous browser token to discourage duplicate submissions for the same meal."
            if is_en
            else "בחרו כל מנה שאכלתם ודרגו אותה מ־1 (גרוע) עד 5 (מצוין). אין צורך בשם, בדוא״ל או במספר תלמיד. נעשה שימוש במזהה דפדפן אנונימי כדי לצמצם שליחת משובים כפולים לאותה ארוחה."
        ),
        "meal_date": "Meal date" if is_en else "תאריך הארוחה",
        "which_meal": "Which meal?" if is_en else "איזו ארוחה?",
        "choose_meal": "Choose a meal" if is_en else "בחרו ארוחה",
        "breakfast": "Breakfast" if is_en else "ארוחת בוקר",
        "lunch": "Lunch" if is_en else "ארוחת צהריים",
        "dinner": "Dinner" if is_en else "ארוחת ערב",
        "food_quality": "Overall food quality" if is_en else "איכות האוכל הכללית",
        "taste": "Taste" if is_en else "טעם",
        "variety": "Variety of dishes" if is_en else "מגוון המנות",
        "cleanliness": "Dining hall cleanliness" if is_en else "ניקיון חדר האוכל",
        "poor_excellent": "1 = Poor · 5 = Excellent" if is_en else "1 = גרוע · 5 = מצוין",
        "comments_label": "Additional comments (optional)" if is_en else "הערות נוספות (לא חובה)",
        "comments_placeholder": "What did you like? What could be better?" if is_en else "מה אהבתם? מה אפשר לשפר?",
        "submit_feedback": "Submit feedback" if is_en else "שליחת המשוב",
        "thanks_title": "Thank you!" if is_en else "תודה רבה!",
        "thanks_message": (
            "Your feedback has been received. Your voice helps improve our dining experience."
            if is_en
            else "המשוב שלכם התקבל. בזכותכם נוכל לשפר את חוויית הארוחות."
        ),
        "rate_another": "Rate another meal" if is_en else "דירוג ארוחה נוספת",
        "admin_login": "Manager sign in" if is_en else "כניסת מנהלים",
        "admin_login_intro": (
            "Only authorized managers can access the dashboard."
            if is_en
            else "הכניסה ללוח הניהול מוגבלת למנהלים בלבד."
        ),
        "username": "Username" if is_en else "שם משתמש",
        "password": "Password" if is_en else "סיסמה",
        "sign_in": "Sign in" if is_en else "כניסה למערכת",
        "management": "Dining hall management" if is_en else "ניהול חדר האוכל",
        "connected_as": "Signed in as:" if is_en else "מחובר/ת:",
        "logout": "Sign out" if is_en else "התנתקות",
        "qr_title": "Student feedback QR code" if is_en else "QR למשוב התלמידים",
        "qr_desc": (
            "Students can scan this code with their phone camera to open the form. No Google account or individual code is required."
            if is_en
            else "התלמידים סורקים את הקוד במצלמת הטלפון ונכנסים ישירות לטופס. אין צורך בחשבון Google או בקוד אישי."
        ),
        "qr_alt": "QR code for anonymous dining feedback" if is_en else "קוד QR למשוב אנונימי על חדר האוכל",
        "download_qr": "Download QR for printing" if is_en else "הורדת QR להדפסה",
        "duplicate_limit": (
            "The system blocks repeat submissions from the same browser for the same meal and date. This is anonymous, but cannot reliably identify someone who switches devices or browsers."
            if is_en
            else "המערכת מגבילה שליחה חוזרת מאותו דפדפן לאותה ארוחה ותאריך. ההגבלה אנונימית, אך אינה יכולה לזהות בוודאות אדם שעובר למכשיר או לדפדפן אחר."
        ),
        "total_feedback": "Total feedback submissions" if is_en else "מספר משובים כולל",
        "latest_feedback": "Latest feedback" if is_en else "משובים אחרונים",
        "latest_desc": (
            "No student identity details are stored here. Times are shown in Israel local time."
            if is_en
            else "אין כאן פרטי זהות של תלמידים. השעות מוצגות לפי שעון ישראל."
        ),
        "meal_date_col": "Date" if is_en else "תאריך",
        "meal_col": "Meal" if is_en else "ארוחה",
        "quality_col": "Quality" if is_en else "איכות",
        "taste_col": "Taste" if is_en else "טעם",
        "variety_col": "Variety" if is_en else "מגוון",
        "cleanliness_col": "Cleanliness" if is_en else "ניקיון",
        "comments_col": "Comments" if is_en else "הערות",
        "submitted_col": "Submitted at" if is_en else "נשלח בתאריך",
        "no_feedback": "No feedback has been received yet." if is_en else "עדיין לא התקבלו משובים.",
        "something_wrong": "Something went wrong" if is_en else "משהו השתבש",
        "return_home": "Return home" if is_en else "חזרה לדף הראשי",
        "setup_title": "Setup required" if is_en else "נדרשת הגדרה",
        "setup_message": (
            "The action cannot be completed. A required setting is missing:"
            if is_en
            else "לא ניתן להשלים את הפעולה. חסרה הגדרה נדרשת:"
        ),
        "setup_hint": (
            "Please complete the environment variables in Render. Do not enter secrets in this form."
            if is_en
            else "יש להשלים את משתני הסביבה ב-Render. אין להזין סודות בטופס זה."
        ),
        "language_label": "Language" if is_en else "שפה",
        "switch_language": "עברית" if is_en else "English",
    }
