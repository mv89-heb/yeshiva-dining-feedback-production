"""Dashboard analytics, trend calculation, filtering, pagination, and CSV export."""
import csv
import io
import math
from collections import Counter
from datetime import datetime, timedelta

from flask import abort, request, session
from sqlalchemy import func

from dining_app.catalog import DIET_TYPES, DISH_REASON_MAP
from dining_app.i18n import current_israel_now, format_israel_datetime, translate
from dining_app.models import DishRating, Feedback, PortionRating, SurveyRound, db, get_all_dish_labels, survey_round_state
from dining_app.security import csv_safe_cell

RECENT_PER_PAGE = 25


def parse_dashboard_filters():
    date_from_raw = request.args.get("date_from", "").strip()
    date_to_raw = request.args.get("date_to", "").strip()
    meal_filter = request.args.get("meal_type", "").strip().lower()
    dish_filter = request.args.get("dish_slug", "").strip()
    round_filter_raw = request.args.get("round_id", "").strip()
    sort_by = request.args.get("sort", "avg_desc").strip().lower()
    show_legacy = request.args.get("show_legacy", "") == "1"

    round_filter = None
    if round_filter_raw:
        try:
            round_filter = int(round_filter_raw)
            if round_filter <= 0:
                raise ValueError()
        except ValueError:
            abort(400, description="Invalid survey round filter.")

    try:
        date_from = datetime.strptime(date_from_raw, "%Y-%m-%d").date() if date_from_raw else None
        date_to = datetime.strptime(date_to_raw, "%Y-%m-%d").date() if date_to_raw else None
    except ValueError:
        abort(400, description="Invalid dashboard date filter.")
    if date_from and date_to and date_from > date_to:
        abort(400, description="The start date must not be after the end date.")
    if meal_filter not in {"", "breakfast", "lunch", "dinner"}:
        abort(400, description="Invalid meal filter.")
    if sort_by not in {"avg_desc", "avg_asc", "count_desc"}:
        sort_by = "avg_desc"

    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    return {
        "date_from_raw": date_from_raw,
        "date_to_raw": date_to_raw,
        "date_from": date_from,
        "date_to": date_to,
        "meal_filter": meal_filter,
        "dish_filter": dish_filter,
        "round_filter": round_filter,
        "round_filter_raw": round_filter_raw,
        "sort_by": sort_by,
        "show_legacy": show_legacy,
        "page": page,
    }


def _apply_feedback_filters(query, filters):
    if filters.get("round_filter"):
        query = query.filter(Feedback.survey_round_id == filters["round_filter"])
    if filters["date_from"]:
        query = query.filter(Feedback.meal_date >= filters["date_from"])
    if filters["date_to"]:
        query = query.filter(Feedback.meal_date <= filters["date_to"])
    if filters["meal_filter"]:
        query = query.filter(Feedback.meal_type == filters["meal_filter"])
    if filters["dish_filter"]:
        query = query.filter(
            Feedback.id.in_(
                db.session.query(DishRating.feedback_id).filter(DishRating.dish_slug == filters["dish_filter"])
            )
        )
    return query


def _format_reason_label(code, is_he):
    pair = DISH_REASON_MAP.get(code)
    if not pair:
        return code
    return pair[1] if is_he else pair[0]


def _format_dish_reasons(reason_tags_str, is_he):
    if not reason_tags_str:
        return []
    return [_format_reason_label(code, is_he) for code in reason_tags_str.split(",") if code]


EXCEPTION_KEYWORD_GROUPS = [
    ("vegetarian", "Vegetarian", "צמחוני", ("צמחונ", "vegetar")),
    ("vegan", "Vegan", "טבעוני", ("טבעונ", "vegan")),
    ("gluten_free", "Gluten-free", "ללא גלוטן", ("גלוטן", "צליאק", "gluten", "celiac")),
    ("allergy", "Allergy / Sensitivity", "רגישות / אלרגיה", ("אלרג", "רגישות", "בוטנ", "אגוז", "לקטוז", "allerg", "lactose", "nut")),
    ("kosher", "Kashrut note", "הערת כשרות", ("כשרות", "בד\"ץ", "בדץ", "מהדרין", "גלאט", "kosher", "glatt")),
    ("sauce_side", "Sauce / Spice note", "רוטב / חריפות", ("רוטב בצד", "חריף", "פיקנטי", "בלי רוטב", "sauce on side", "spicy")),
]


def _summarize_kitchen_exceptions(feedback_query, dish_base, dish_labels, is_he):
    """Aggregate special dietary notes, student comments, and reported dish issues."""
    comment_rows = (
        feedback_query.filter(Feedback.comments != "")
        .order_by(Feedback.created_at.desc())
        .limit(100)
        .all()
    )
    keyword_counts = Counter()
    special_notes = []
    comment_ids = [r.id for r in comment_rows]
    dishes_by_fb = {}
    if comment_ids:
        for dr in DishRating.query.filter(DishRating.feedback_id.in_(comment_ids)).all():
            he_name, en_name, _diet = dish_labels.get(dr.dish_slug, (dr.dish_slug, dr.dish_slug, "meat"))
            dishes_by_fb.setdefault(dr.feedback_id, []).append(he_name if is_he else en_name)

    for row in comment_rows:
        text = (row.comments or "").strip()
        if not text:
            continue
        low = text.lower()
        matched_labels = []
        for code, en_lbl, he_lbl, needles in EXCEPTION_KEYWORD_GROUPS:
            if any(needle in low for needle in needles):
                keyword_counts[code] += 1
                matched_labels.append(he_lbl if is_he else en_lbl)
        special_notes.append({
            "date": row.meal_date.strftime("%d/%m/%Y"),
            "dishes": ", ".join(dishes_by_fb.get(row.id, [])),
            "text": text,
            "tags": matched_labels,
        })

    issue_counts = Counter()
    for (reason_tags,) in dish_base.filter(DishRating.reason_tags != "").with_entities(DishRating.reason_tags).all():
        for code in reason_tags.split(","):
            if code in DISH_REASON_MAP:
                issue_counts[code] += 1

    dietary_summary = [
        {
            "code": code,
            "label": he_lbl if is_he else en_lbl,
            "count": keyword_counts[code],
        }
        for code, en_lbl, he_lbl, _needles in EXCEPTION_KEYWORD_GROUPS
        if keyword_counts[code] > 0
    ]
    issue_summary = [
        {
            "code": code,
            "label": _format_reason_label(code, is_he),
            "count": count,
        }
        for code, count in issue_counts.most_common()
    ]
    return {
        "dietary_summary": dietary_summary,
        "issue_summary": issue_summary,
        "special_notes": special_notes,
        "total_notes": len(special_notes),
    }


def compute_quality_drops(dish_labels, is_he=True):
    """Detect dishes whose average dropped >= 0.5 stars in the latest round vs the prior round."""
    rounds = SurveyRound.query.order_by(SurveyRound.id.desc()).limit(2).all()
    if len(rounds) < 2:
        return []
    curr_round, prev_round = rounds[0], rounds[1]

    def _round_stats(rid):
        rows = (
            db.session.query(
                DishRating.dish_slug,
                func.avg(DishRating.rating),
                func.count(DishRating.id),
            )
            .join(Feedback, Feedback.id == DishRating.feedback_id)
            .filter(Feedback.survey_round_id == rid)
            .group_by(DishRating.dish_slug)
            .all()
        )
        return {slug: (float(avg), int(cnt)) for slug, avg, cnt in rows}

    curr_map = _round_stats(curr_round.id)
    prev_map = _round_stats(prev_round.id)
    drops = []
    for slug, (curr_avg, curr_cnt) in curr_map.items():
        if slug not in prev_map:
            continue
        prev_avg, prev_cnt = prev_map[slug]
        delta = round(curr_avg - prev_avg, 2)
        if delta <= -0.5:
            he_name, en_name, _diet = dish_labels.get(slug, (slug, slug, "meat"))
            reason_rows = (
                db.session.query(DishRating.reason_tags)
                .join(Feedback, Feedback.id == DishRating.feedback_id)
                .filter(
                    Feedback.survey_round_id == curr_round.id,
                    DishRating.dish_slug == slug,
                    DishRating.reason_tags != "",
                )
                .all()
            )
            reason_counter = Counter()
            for (rtags,) in reason_rows:
                for code in rtags.split(","):
                    if code in DISH_REASON_MAP:
                        reason_counter[code] += 1
            top_reason = (
                _format_reason_label(reason_counter.most_common(1)[0][0], is_he)
                if reason_counter
                else ""
            )
            drops.append({
                "slug": slug,
                "name": he_name if is_he else en_name,
                "prev_avg": prev_avg,
                "curr_avg": curr_avg,
                "delta": delta,
                "curr_count": curr_cnt,
                "prev_count": prev_cnt,
                "top_reason": top_reason,
                "curr_round_id": curr_round.id,
                "prev_round_id": prev_round.id,
            })
    drops.sort(key=lambda item: (item["delta"], -item["curr_count"]))
    return drops[:5]


def compute_dashboard_analytics(filters):
    """Compute filtered overview metrics, dish insights, 7-day trends, and paginated submissions."""
    is_he = session.get("language", "en") == "he"
    dish_labels = get_all_dish_labels()
    feedback_query = _apply_feedback_filters(Feedback.query, filters)
    total = feedback_query.count()

    # Filtered DishRating query (joined to Feedback for date/meal/round filters)
    dish_base = db.session.query(DishRating).join(Feedback, Feedback.id == DishRating.feedback_id)
    if filters.get("round_filter"):
        dish_base = dish_base.filter(Feedback.survey_round_id == filters["round_filter"])
    if filters["date_from"]:
        dish_base = dish_base.filter(Feedback.meal_date >= filters["date_from"])
    if filters["date_to"]:
        dish_base = dish_base.filter(Feedback.meal_date <= filters["date_to"])
    if filters["meal_filter"]:
        dish_base = dish_base.filter(Feedback.meal_type == filters["meal_filter"])
    if filters["dish_filter"]:
        dish_base = dish_base.filter(DishRating.dish_slug == filters["dish_filter"])

    dish_rating_count, dish_rating_avg = dish_base.with_entities(
        func.count(DishRating.id),
        func.avg(DishRating.rating),
    ).one()

    averages = {
        translate("Food quality", "איכות האוכל"): feedback_query.with_entities(func.avg(Feedback.food_rating)).scalar(),
        translate("Taste", "טעם"): feedback_query.with_entities(func.avg(Feedback.taste_rating)).scalar(),
        translate("Variety", "מגוון"): feedback_query.with_entities(func.avg(Feedback.variety_rating)).scalar(),
        translate("Cleanliness", "ניקיון"): feedback_query.with_entities(func.avg(Feedback.cleanliness_rating)).scalar(),
    }
    portion_query = db.session.query(func.avg(PortionRating.rating)).join(
        Feedback, Feedback.id == PortionRating.feedback_id
    )
    if filters["date_from"]:
        portion_query = portion_query.filter(Feedback.meal_date >= filters["date_from"])
    if filters["date_to"]:
        portion_query = portion_query.filter(Feedback.meal_date <= filters["date_to"])
    if filters["meal_filter"]:
        portion_query = portion_query.filter(Feedback.meal_type == filters["meal_filter"])
    if filters["dish_filter"]:
        portion_query = portion_query.filter(
            Feedback.id.in_(
                db.session.query(DishRating.feedback_id).filter(DishRating.dish_slug == filters["dish_filter"])
            )
        )
    averages[translate("Portion size", "כמות וגודל המנות")] = portion_query.scalar()

    # Aggregate dish stats & reason tag counts
    dish_stats = (
        dish_base.with_entities(
            DishRating.dish_slug,
            func.avg(DishRating.rating),
            func.count(DishRating.id),
        )
        .group_by(DishRating.dish_slug)
        .all()
    )

    reason_counters = {}
    for slug, reason_tags in dish_base.filter(DishRating.reason_tags != "").with_entities(
        DishRating.dish_slug, DishRating.reason_tags
    ).all():
        counter = reason_counters.setdefault(slug, Counter())
        for code in reason_tags.split(","):
            if code in DISH_REASON_MAP:
                counter[code] += 1

    dish_results = []
    for slug, average, count in dish_stats:
        he_name, en_name, diet_type = dish_labels.get(slug, (slug, slug, "meat"))
        diet_pair = DIET_TYPES.get(diet_type, ("Meat", "בשרי"))
        top_reasons = [
            f"{_format_reason_label(code, is_he)} ({n})"
            for code, n in reason_counters.get(slug, Counter()).most_common(3)
        ]
        dish_results.append({
            "slug": slug,
            "name": he_name if is_he else en_name,
            "diet_type": diet_type,
            "diet_label": diet_pair[1] if is_he else diet_pair[0],
            "average": float(average),
            "pct": max(0, min(100, int(round((float(average) / 5.0) * 100)))),
            "count": int(count),
            "top_reasons": ", ".join(top_reasons),
        })

    if filters["sort_by"] == "avg_asc":
        dish_results.sort(key=lambda item: (item["average"], -item["count"]))
    elif filters["sort_by"] == "count_desc":
        dish_results.sort(key=lambda item: (-item["count"], -item["average"]))
    else:
        dish_results.sort(key=lambda item: (-item["average"], -item["count"]))

    # Actionable insights: Top dishes & Needs attention (prefer >=2 responses to avoid 1-vote noise)
    qualified = [item for item in dish_results if item["count"] >= 2]
    pool = qualified if qualified else dish_results
    top_dishes = sorted(pool, key=lambda item: (-item["average"], -item["count"]))[:3]
    attention_candidates = [item for item in pool if item["average"] <= 3.5]
    attention_dishes = sorted(attention_candidates, key=lambda item: (item["average"], -item["count"]))[:3]

    # 7-day trend (always anchored to Israel today, honoring optional meal/dish filters)
    today = current_israel_now().date()
    start_7d = today - timedelta(days=6)
    prev_7d_start = today - timedelta(days=13)
    prev_7d_end = today - timedelta(days=7)

    trend_query = db.session.query(
        Feedback.meal_date,
        func.avg(DishRating.rating),
        func.count(DishRating.id),
    ).join(Feedback, Feedback.id == DishRating.feedback_id).filter(
        Feedback.meal_date >= start_7d,
        Feedback.meal_date <= today,
    )
    if filters["meal_filter"]:
        trend_query = trend_query.filter(Feedback.meal_type == filters["meal_filter"])
    if filters["dish_filter"]:
        trend_query = trend_query.filter(DishRating.dish_slug == filters["dish_filter"])
    by_day = {
        day: (float(avg), int(cnt))
        for day, avg, cnt in trend_query.group_by(Feedback.meal_date).all()
    }
    trend_days = []
    for offset in range(7):
        day = start_7d + timedelta(days=offset)
        avg, cnt = by_day.get(day, (None, 0))
        trend_days.append({
            "date": day.isoformat(),
            "label": day.strftime("%d/%m"),
            "average": avg,
            "count": cnt,
            "pct": int(round((avg / 5.0) * 100)) if avg is not None else 0,
        })

    def _window_avg(d_start, d_end):
        q = db.session.query(func.avg(DishRating.rating)).join(
            Feedback, Feedback.id == DishRating.feedback_id
        ).filter(Feedback.meal_date >= d_start, Feedback.meal_date <= d_end)
        if filters["meal_filter"]:
            q = q.filter(Feedback.meal_type == filters["meal_filter"])
        if filters["dish_filter"]:
            q = q.filter(DishRating.dish_slug == filters["dish_filter"])
        val = q.scalar()
        return float(val) if val is not None else None

    current_7d_avg = _window_avg(start_7d, today)
    prev_7d_avg = _window_avg(prev_7d_start, prev_7d_end)
    trend_delta = (
        round(current_7d_avg - prev_7d_avg, 2)
        if current_7d_avg is not None and prev_7d_avg is not None
        else None
    )

    # Paginated recent feedback
    total_pages = max(1, math.ceil(total / RECENT_PER_PAGE)) if total else 1
    page = min(filters["page"], total_pages)
    recent = (
        feedback_query.order_by(Feedback.created_at.desc())
        .offset((page - 1) * RECENT_PER_PAGE)
        .limit(RECENT_PER_PAGE)
        .all()
    )

    feedback_ids = [item.id for item in recent]
    recent_portions = {}
    recent_dishes = {}
    recent_times = {item.id: format_israel_datetime(item.created_at) for item in recent}
    if feedback_ids:
        portion_rows = PortionRating.query.filter(PortionRating.feedback_id.in_(feedback_ids)).all()
        recent_portions = {row.feedback_id: row.rating for row in portion_rows}
        dish_rows = DishRating.query.filter(DishRating.feedback_id.in_(feedback_ids)).all()
        for row in dish_rows:
            he_name, en_name, _diet = dish_labels.get(row.dish_slug, (row.dish_slug, row.dish_slug, "meat"))
            label = he_name if is_he else en_name
            reasons = _format_dish_reasons(row.reason_tags, is_he)
            suffix = f" · {', '.join(reasons)}" if reasons else ""
            recent_dishes.setdefault(row.feedback_id, []).append(f"{label} ({row.rating}/5{suffix})")
        recent_dishes = {key: ", ".join(values) for key, values in recent_dishes.items()}

    has_legacy_rows = any(
        item.food_rating is not None
        or item.taste_rating is not None
        or item.variety_rating is not None
        or item.cleanliness_rating is not None
        or item.id in recent_portions
        for item in recent
    )

    kitchen_exceptions = _summarize_kitchen_exceptions(feedback_query, dish_base, dish_labels, is_he)
    quality_drops = compute_quality_drops(dish_labels, is_he=is_he)

    return {
        "total": total,
        "averages": averages,
        "dish_rating_count": int(dish_rating_count or 0),
        "dish_rating_avg": float(dish_rating_avg) if dish_rating_avg is not None else None,
        "dish_results": dish_results,
        "top_dishes": top_dishes,
        "attention_dishes": attention_dishes,
        "kitchen_exceptions": kitchen_exceptions,
        "quality_drops": quality_drops,
        "trend_days": trend_days,
        "trend_delta": trend_delta,
        "recent": recent,
        "recent_portions": recent_portions,
        "recent_dishes": recent_dishes,
        "recent_times": recent_times,
        "has_legacy_rows": has_legacy_rows,
        "page": page,
        "total_pages": total_pages,
        "preset_today": today.isoformat(),
        "preset_7d": start_7d.isoformat(),
        "preset_30d": (today - timedelta(days=29)).isoformat(),
    }


def build_feedback_csv(filters):
    """Build a UTF-8 BOM CSV string for filtered feedback submissions."""
    is_he = session.get("language", "en") == "he"
    dish_labels = get_all_dish_labels()
    feedback_query = _apply_feedback_filters(Feedback.query, filters)
    rows = feedback_query.order_by(Feedback.created_at.desc()).limit(5000).all()
    feedback_ids = [item.id for item in rows]

    portions_by_id = {}
    dishes_by_id = {}
    reasons_by_id = {}
    if feedback_ids:
        portions_by_id = {
            row.feedback_id: row.rating
            for row in PortionRating.query.filter(PortionRating.feedback_id.in_(feedback_ids)).all()
        }
        for row in DishRating.query.filter(DishRating.feedback_id.in_(feedback_ids)).all():
            he_name, en_name, _diet = dish_labels.get(row.dish_slug, (row.dish_slug, row.dish_slug, "meat"))
            label = he_name if is_he else en_name
            dishes_by_id.setdefault(row.feedback_id, []).append(f"{label} ({row.rating}/5)")
            if row.reason_tags:
                reasons = _format_dish_reasons(row.reason_tags, is_he)
                if reasons:
                    reasons_by_id.setdefault(row.feedback_id, []).append(f"{label}: {', '.join(reasons)}")

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow([
        "Date",
        "Submitted At (Israel)",
        "Dishes & Ratings",
        "Low-Rating Reasons",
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
            format_israel_datetime(item.created_at, "%Y-%m-%d %H:%M:%S") if item.created_at else "",
            csv_safe_cell(", ".join(dishes_by_id.get(item.id, []))),
            csv_safe_cell("; ".join(reasons_by_id.get(item.id, []))),
            item.food_rating if item.food_rating is not None else "",
            item.taste_rating if item.taste_rating is not None else "",
            item.variety_rating if item.variety_rating is not None else "",
            item.cleanliness_rating if item.cleanliness_rating is not None else "",
            portions_by_id.get(item.id, ""),
            csv_safe_cell(item.comments),
        ])
    return buffer.getvalue()


def build_whatsapp_summary(analytics, filters, is_he=True):
    """Build a practical, ready-to-share kitchen & order summary for WhatsApp."""
    date_from = filters.get("date_from_raw")
    date_to = filters.get("date_to_raw")
    if date_from and date_to:
        period = date_from if date_from == date_to else f"{date_from} – {date_to}"
    elif date_from:
        period = f"מ־{date_from}" if is_he else f"From {date_from}"
    elif date_to:
        period = f"עד {date_to}" if is_he else f"Up to {date_to}"
    else:
        period = "כל התקופה" if is_he else "All time"

    total = analytics["total"]
    dish_count = analytics["dish_rating_count"]
    avg = analytics["dish_rating_avg"]
    avg_str = f"{avg:.2f}/5" if avg is not None else "—"
    dish_results = sorted(analytics.get("dish_results", []), key=lambda item: (-item["count"], -item["average"]))
    exceptions = analytics.get("kitchen_exceptions") or {}

    if is_he:
        lines = [
            f"*סיכום להזמנה ולמטבח — חדר האוכל בישיבה* ({period})",
            f"{total} מצביעים · {dish_count} דירוגי מנות · ממוצע כללי: *{avg_str}*",
        ]
        if dish_results:
            lines.append("")
            lines.append("*פירוט כמויות ודירוגים לפי מנה:*")
            for item in dish_results:
                lines.append(f"- {item['name']} – {item['count']} (ממוצע {item['average']:.1f}/5)")
        if analytics["attention_dishes"]:
            lines.append("")
            lines.append("*דורש תשומת לב:*")
            for item in analytics["attention_dishes"]:
                reasons = f" — {item['top_reasons']}" if item.get("top_reasons") else ""
                lines.append(f"- {item['name']}: {item['average']:.2f}/5 ({item['count']}){reasons}")
        if exceptions.get("dietary_summary") or exceptions.get("special_notes"):
            lines.append("")
            lines.append("*חריגות והערות מיוחדות:*")
            if exceptions.get("dietary_summary"):
                summary_parts = [f"{item['label']}: {item['count']}" for item in exceptions["dietary_summary"]]
                lines.append("ריכוז: " + " · ".join(summary_parts))
            for note in exceptions.get("special_notes", [])[:10]:
                prefix = f"[{note['dishes']}] " if note.get("dishes") else ""
                lines.append(f"- {prefix}{note['text']}")
        if not dish_results:
            lines.append("")
            lines.append("עדיין אין דירוגי מנות בטווח שנבחר.")
    else:
        lines = [
            f"*Kitchen & Order Summary — Yeshiva Dining* ({period})",
            f"{total} voters · {dish_count} dish ratings · Overall avg: *{avg_str}*",
        ]
        if dish_results:
            lines.append("")
            lines.append("*Dish totals & ratings:*")
            for item in dish_results:
                lines.append(f"- {item['name']} – {item['count']} (avg {item['average']:.1f}/5)")
        if analytics["attention_dishes"]:
            lines.append("")
            lines.append("*Needs attention:*")
            for item in analytics["attention_dishes"]:
                reasons = f" — {item['top_reasons']}" if item.get("top_reasons") else ""
                lines.append(f"- {item['name']}: {item['average']:.2f}/5 ({item['count']}){reasons}")
        if exceptions.get("dietary_summary") or exceptions.get("special_notes"):
            lines.append("")
            lines.append("*Special requests & exceptions:*")
            if exceptions.get("dietary_summary"):
                summary_parts = [f"{item['label']}: {item['count']}" for item in exceptions["dietary_summary"]]
                lines.append("Summary: " + " · ".join(summary_parts))
            for note in exceptions.get("special_notes", [])[:10]:
                prefix = f"[{note['dishes']}] " if note.get("dishes") else ""
                lines.append(f"- {prefix}{note['text']}")
        if not dish_results:
            lines.append("")
            lines.append("No dish ratings recorded in this range yet.")
    return "\n".join(lines)


def build_reminder_message(pending_names, survey_url, round_label="", ends_str=None, is_he=True):
    """Build a targeted WhatsApp reminder addressed only to people who have not voted yet."""
    if not pending_names:
        return ""
    names_str = ", ".join(pending_names)
    if is_he:
        title = f"תזכורת קצרה לסקר {round_label}" if round_label else "תזכורת קצרה לסקר האוכל"
        closing = f" (נסגר ב־{ends_str})" if ends_str else ""
        return (
            f"היי {names_str},\n"
            f"{title}{closing} — לוקח פחות מ־30 שניות:\n"
            f"{survey_url}"
        )
    title = f"Quick reminder for {round_label}" if round_label else "Quick reminder for the dining survey"
    closing = f" (closes at {ends_str})" if ends_str else ""
    return (
        f"Hi {names_str},\n"
        f"{title}{closing} — takes under 30 seconds:\n"
        f"{survey_url}"
    )


def compute_survey_history():
    """Return all survey rounds (newest first) with vote counts, averages, and Israel timestamps."""
    rounds = SurveyRound.query.order_by(SurveyRound.id.desc()).limit(100).all()
    if not rounds:
        return []
    round_ids = [r.id for r in rounds]
    vote_counts = {
        rid: int(cnt)
        for rid, cnt in db.session.query(Feedback.survey_round_id, func.count(Feedback.id))
        .filter(Feedback.survey_round_id.in_(round_ids))
        .group_by(Feedback.survey_round_id)
        .all()
    }
    avg_by_round = {
        rid: (float(avg), int(cnt))
        for rid, avg, cnt in db.session.query(
            Feedback.survey_round_id,
            func.avg(DishRating.rating),
            func.count(DishRating.id),
        )
        .join(DishRating, DishRating.feedback_id == Feedback.id)
        .filter(Feedback.survey_round_id.in_(round_ids))
        .group_by(Feedback.survey_round_id)
        .all()
    }
    history = []
    for r in rounds:
        state, starts, ends = survey_round_state(r)
        avg, rating_cnt = avg_by_round.get(r.id, (None, 0))
        history.append({
            "id": r.id,
            "label": r.label,
            "is_active": r.is_active,
            "state": state,
            "starts_str": format_israel_datetime(starts),
            "ends_str": format_israel_datetime(ends) if ends else None,
            "closed_str": format_israel_datetime(r.closed_at) if r.closed_at else None,
            "votes": vote_counts.get(r.id, 0),
            "rating_count": rating_cnt,
            "average": avg,
        })
    return history


def compute_weekly_leaderboard():
    """Return positive weekly highlights (top 3 dishes + total weekly responses) for the thanks screen."""
    is_he = session.get("language", "en") == "he"
    today = current_israel_now().date()
    start_7d = today - timedelta(days=6)
    try:
        weekly_responses = Feedback.query.filter(
            Feedback.meal_date >= start_7d,
            Feedback.meal_date <= today,
        ).count()
        rows = (
            db.session.query(
                DishRating.dish_slug,
                func.avg(DishRating.rating),
                func.count(DishRating.id),
            )
            .join(Feedback, Feedback.id == DishRating.feedback_id)
            .filter(Feedback.meal_date >= start_7d, Feedback.meal_date <= today)
            .group_by(DishRating.dish_slug)
            .all()
        )
    except Exception:
        db.session.rollback()
        return {"weekly_responses": 0, "top_dishes": []}

    dish_labels = get_all_dish_labels()
    items = []
    for slug, avg, cnt in rows:
        he_name, en_name, _diet_type = dish_labels.get(slug, (slug, slug, "meat"))
        items.append({
            "slug": slug,
            "name": he_name if is_he else en_name,
            "average": float(avg),
            "count": int(cnt),
        })
    qualified = [i for i in items if i["count"] >= 2]
    pool = qualified if qualified else items
    top = sorted(pool, key=lambda i: (-i["average"], -i["count"]))[:3]
    return {"weekly_responses": int(weekly_responses), "top_dishes": top}
