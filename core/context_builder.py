"""
context_builder.py — Builds a structured, privacy-safe context dict
for injection into the Claude prompt. Never sends raw DB rows to the API.
"""

import json
from datetime import datetime, timedelta
from collections import defaultdict

from core.database import get_workouts, get_metrics, get_profile, get_latest_biomarkers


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
    Return latest biomarkers with age-in-days and a flagged list of out-of-range values.
    """
    rows = get_latest_biomarkers()
    if not rows:
        return {}

    today = datetime.today()
    markers = []
    flagged = []
    for r in rows:
        test_date = r["test_date"]
        age_days = (today - datetime.strptime(test_date, "%Y-%m-%d")).days
        entry = {
            "marker": r["marker_name"],
            "value": r["value"],
            "unit": r["unit"],
            "test_date": test_date,
            "age_days": age_days,
        }
        if r.get("reference_low") is not None:
            entry["ref_low"] = r["reference_low"]
        if r.get("reference_high") is not None:
            entry["ref_high"] = r["reference_high"]
        if r.get("notes"):
            entry["notes"] = r["notes"]

        # Flag out-of-range
        val = r["value"]
        if val is not None:
            low = r.get("reference_low")
            high = r.get("reference_high")
            if (low is not None and val < low) or (high is not None and val > high):
                direction = "low" if (low is not None and val < low) else "high"
                flagged.append({"marker": r["marker_name"], "value": val, "direction": direction})

        markers.append(entry)

    return {"markers": markers, "flagged": flagged}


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
            "weight_kg": profile.get("weight_kg"),
            "height_cm": profile.get("height_cm"),
            "goals": profile.get("goals"),
            "preferences": profile.get("preferences"),
        }

    return {
        "period": f"Last {days} days",
        "workouts": _build_workout_summary(days),
        "metrics": _build_metrics_summary(days),
        "trends": _build_trends(days),
        "biomarkers": _build_biomarker_summary(),
        "profile": profile_summary,
    }


def context_to_json(days: int = 14) -> str:
    """Return the context dict serialized as a compact JSON string."""
    return json.dumps(build_context(days), indent=2)
