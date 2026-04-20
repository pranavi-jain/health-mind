"""
context_builder.py — Builds a structured, privacy-safe context dict
for injection into the Claude prompt. Never sends raw DB rows to the API.
"""

import json
from datetime import datetime, timedelta
from collections import defaultdict

from core.database import get_workouts, get_metrics, get_profile, get_latest_biomarker_report

# st.cache_data is only safe inside a Streamlit runtime — fall back to identity otherwise
try:
    import streamlit as st
    _weather_cache = st.cache_data(ttl=10800, show_spinner=False)
except Exception:  # pragma: no cover
    def _weather_cache(fn):
        return fn


# ---------------------------------------------------------------------------
# Seasonal produce lookup — covers US and India at minimum
# Keys are (country, month_int) with wildcard country "*" as fallback.
# ---------------------------------------------------------------------------

SEASONAL_PRODUCE: dict = {
    "USA": {
        1:  ["kale", "citrus", "cabbage", "winter squash", "leeks"],
        2:  ["citrus", "brussels sprouts", "kale", "cabbage", "beets"],
        3:  ["asparagus", "artichokes", "spinach", "peas", "radishes"],
        4:  ["strawberries", "asparagus", "spinach", "peas", "radishes"],
        5:  ["strawberries", "asparagus", "rhubarb", "spinach", "lettuce"],
        6:  ["blueberries", "cherries", "zucchini", "tomatoes", "corn"],
        7:  ["tomatoes", "corn", "peaches", "blueberries", "watermelon"],
        8:  ["tomatoes", "peppers", "corn", "peaches", "melons"],
        9:  ["apples", "pears", "grapes", "squash", "pumpkins"],
        10: ["apples", "pumpkins", "squash", "sweet potatoes", "brussels sprouts"],
        11: ["sweet potatoes", "winter squash", "cranberries", "kale", "pears"],
        12: ["citrus", "winter squash", "kale", "cabbage", "pomegranate"],
    },
    "India": {
        1:  ["spinach", "fenugreek", "carrots", "cauliflower", "guava"],
        2:  ["spinach", "carrots", "strawberries", "peas", "beetroot"],
        3:  ["mango (early)", "watermelon", "cucumber", "bottle gourd", "papaya"],
        4:  ["mango", "watermelon", "litchi", "jackfruit", "cucumber"],
        5:  ["mango", "litchi", "jamun", "okra", "watermelon"],
        6:  ["mango", "jamun", "okra", "ridge gourd", "plums"],
        7:  ["peaches", "plums", "lotus stem", "corn", "cucumber"],
        8:  ["apples", "pears", "peaches", "bitter gourd", "corn"],
        9:  ["pomegranate", "apples", "pears", "guava", "sweet potato"],
        10: ["pomegranate", "apples", "guava", "beetroot", "custard apple"],
        11: ["oranges", "guava", "custard apple", "spinach", "cauliflower"],
        12: ["oranges", "guava", "spinach", "carrots", "cauliflower"],
    },
}


def _month_to_season(month: int, hemisphere: str = "north") -> str:
    """Map month integer → season name. Defaults to northern hemisphere."""
    if hemisphere == "south":
        mapping = {12: "summer", 1: "summer", 2: "summer",
                   3: "autumn", 4: "autumn", 5: "autumn",
                   6: "winter", 7: "winter", 8: "winter",
                   9: "spring", 10: "spring", 11: "spring"}
    else:
        mapping = {12: "winter", 1: "winter", 2: "winter",
                   3: "spring", 4: "spring", 5: "spring",
                   6: "summer", 7: "summer", 8: "summer",
                   9: "autumn", 10: "autumn", 11: "autumn"}
    return mapping.get(month, "unknown")


@_weather_cache
def _fetch_weather(city: str) -> dict | None:
    """
    Fetch current weather from wttr.in (no key needed). Returns a small dict or None.
    Never raises — failures return None so callers can continue.
    """
    if not city:
        return None
    try:
        import requests
        resp = requests.get(f"https://wttr.in/{city}", params={"format": "j1"}, timeout=5)
        if resp.status_code != 200:
            return None
        data = resp.json()
        current = (data.get("current_condition") or [{}])[0]
        temp_c = current.get("temp_C")
        humidity = current.get("humidity")
        condition = (current.get("weatherDesc") or [{}])[0].get("value")
        return {
            "temp_c": int(temp_c) if temp_c is not None else None,
            "condition": (condition or "").strip().lower() or None,
            "humidity_pct": int(humidity) if humidity is not None else None,
            "season": _month_to_season(datetime.today().month),
        }
    except Exception:
        return None


def _build_environment(profile: dict | None) -> dict:
    """Assemble environment context: location, weather, climate, seasonal produce."""
    if not profile:
        return {}

    city = (profile.get("city") or "").strip()
    country = (profile.get("country") or "").strip()
    env: dict = {}
    if city:
        env["city"] = city
    if country:
        env["country"] = country
    if profile.get("climate_zone"):
        env["climate_zone"] = profile["climate_zone"]

    weather = _fetch_weather(city) if city else None
    if weather:
        env["weather"] = weather

    # Seasonal produce lookup
    month = datetime.today().month
    country_key = country if country in SEASONAL_PRODUCE else None
    # Simple fuzzy match for common variants
    if not country_key:
        cl = country.lower()
        if cl in {"united states", "us", "u.s.", "u.s.a.", "america"}:
            country_key = "USA"
        elif cl in {"bharat", "हिंदुस्तान"}:
            country_key = "India"
    if country_key:
        env["seasonal_produce"] = SEASONAL_PRODUCE[country_key].get(month, [])

    return env


def _week_label(date_str: str) -> str:
    """Return ISO week string like '2024-W12' for a date string."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"


def _build_workout_summary(days: int) -> dict:
    """
    Aggregate workout rows into per-exercise summaries.
    Returns a dict keyed by exercise name.
    """
    rows = get_workouts(days)
    if not rows:
        return {}

    exercises: dict[str, dict] = defaultdict(lambda: {
        "sets": [],
        "weights": [],
        "dates": set(),
    })

    for r in rows:
        name = r["exercise_name"]
        exercises[name]["dates"].add(r["date"])
        if r.get("set_number") is not None:
            exercises[name]["sets"].append(r["set_number"])
        if r.get("weight_kg") is not None:
            exercises[name]["weights"].append(r["weight_kg"])

    summary = {}
    for name, data in exercises.items():
        weights = data["weights"]
        summary[name] = {
            "total_sets": len(data["sets"]),
            "sessions": len(data["dates"]),
            "avg_weight_kg": round(sum(weights) / len(weights), 2) if weights else None,
            "max_weight_kg": round(max(weights), 2) if weights else None,
        }
    return summary


def _build_metrics_summary(days: int) -> dict:
    """
    Compute averages for each metric type over the period.
    """
    rows = get_metrics(days)
    if not rows:
        return {}

    by_type: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        if r.get("value") is not None:
            by_type[r["metric_type"]].append(r["value"])

    return {
        mtype: {
            "avg": round(sum(vals) / len(vals), 2),
            "min": round(min(vals), 2),
            "max": round(max(vals), 2),
            "data_points": len(vals),
        }
        for mtype, vals in by_type.items()
    }


def _build_trends(days: int) -> dict:
    """
    Compute simple week-over-week deltas for key metrics.
    Compares the most recent 7 days vs the 7 days before that.
    """
    recent_rows = get_metrics(days=7)
    prior_rows = get_metrics(days=days)

    # Prior = rows in the first half of the window
    cutoff = (datetime.today() - timedelta(days=7)).strftime("%Y-%m-%d")
    prior_rows = [r for r in prior_rows if r["date"] <= cutoff]

    def avg_by_type(rows: list[dict]) -> dict[str, float]:
        acc: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            if r.get("value") is not None:
                acc[r["metric_type"]].append(r["value"])
        return {k: round(sum(v) / len(v), 2) for k, v in acc.items()}

    recent_avgs = avg_by_type(recent_rows)
    prior_avgs = avg_by_type(prior_rows)

    trends = {}
    for mtype in set(list(recent_avgs.keys()) + list(prior_avgs.keys())):
        r_val = recent_avgs.get(mtype)
        p_val = prior_avgs.get(mtype)
        if r_val is not None and p_val is not None and p_val != 0:
            delta_pct = round(((r_val - p_val) / p_val) * 100, 1)
            direction = "up" if delta_pct > 0 else "down" if delta_pct < 0 else "flat"
            trends[mtype] = {
                "recent_avg": r_val,
                "prior_avg": p_val,
                "delta_pct": delta_pct,
                "direction": direction,
            }
    return trends


def _build_biomarker_summary() -> dict:
    """
    Return the most recent bloodwork report: full marker list, flagged out-of-range
    entries, test date, and report age in days so Claude can flag staleness.
    """
    rows = get_latest_biomarker_report()
    if not rows:
        return {}

    report_date = rows[0]["test_date"]
    try:
        age_days = (datetime.today() - datetime.strptime(report_date, "%Y-%m-%d")).days
    except ValueError:
        age_days = None

    markers = []
    flagged = []
    for r in rows:
        entry = {
            "marker": r["marker_name"],
            "value": r["value"],
            "unit": r.get("unit"),
            "status": r.get("status") or "normal",
        }
        if r.get("reference_low") is not None:
            entry["ref_low"] = r["reference_low"]
        if r.get("reference_high") is not None:
            entry["ref_high"] = r["reference_high"]
        markers.append(entry)

        if entry["status"] != "normal":
            flagged.append({
                "marker": r["marker_name"],
                "value": r["value"],
                "unit": r.get("unit"),
                "status": entry["status"],
                "ref_low": r.get("reference_low"),
                "ref_high": r.get("reference_high"),
            })

    return {
        "report_date": report_date,
        "report_age_days": age_days,
        "markers": markers,
        "flagged": flagged,
    }


def build_context(days: int = 14) -> dict:
    """
    Build a structured context dict for Claude injection.

    Args:
        days: Number of days of history to include (default 14).

    Returns:
        A dict with keys: period, workouts, metrics, trends, profile.
        This is serialized to JSON and embedded in the system prompt —
        never contains raw DB rows.
    """
    profile = get_profile()
    profile_summary: dict = {}
    if profile:
        profile_summary = {
            "name": profile.get("name"),
            "age": profile.get("age"),
            "gender": profile.get("gender"),
            "weight_kg": profile.get("weight_kg"),
            "height_cm": profile.get("height_cm"),
            "goals": profile.get("goals"),
            "preferences": profile.get("preferences"),
            "known_allergies": profile.get("known_allergies"),
            "local_market_access": profile.get("local_market_access"),
        }

    return {
        "period": f"Last {days} days",
        "workouts": _build_workout_summary(days),
        "metrics": _build_metrics_summary(days),
        "trends": _build_trends(days),
        "biomarkers": _build_biomarker_summary(),
        "environment": _build_environment(profile),
        "profile": profile_summary,
    }


def context_to_json(days: int = 14) -> str:
    """Return the context dict serialized as a compact JSON string."""
    return json.dumps(build_context(days), indent=2)
