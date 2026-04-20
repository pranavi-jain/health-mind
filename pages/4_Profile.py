"""
4_Profile.py — User goals and preferences setup.
Profile data is always included in the Claude context.
"""

import streamlit as st
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from datetime import datetime

from core.database import get_profile, save_profile, get_biomarkers, get_biomarker_report_dates

st.set_page_config(page_title="Profile — HealthMind", page_icon="👤", layout="centered")

try:
    from app import render_sidebar
    render_sidebar()
except Exception:
    pass

st.title("👤 Your Profile")
st.caption("This information is always included in the context sent to Claude so it can personalize advice.")

GOAL_OPTIONS = ["Strength", "Fat Loss", "Endurance", "Recovery", "General Health"]
GENDER_OPTIONS = ["", "Female", "Male", "Non-binary", "Prefer not to say"]
MARKET_OPTIONS = [
    "",
    "Well-stocked local markets",
    "Limited options",
    "Primarily online",
]
CLIMATE_OPTIONS = ["", "tropical", "arid", "temperate", "continental", "polar", "mediterranean"]

# Load existing profile
try:
    profile = get_profile() or {}
except Exception as exc:
    st.error(f"Could not load profile: {exc}")
    profile = {}


def parse_goals(goals_str: str | None) -> list[str]:
    """Parse a comma-separated goals string into a list."""
    if not goals_str:
        return []
    return [g.strip() for g in goals_str.split(",") if g.strip() in GOAL_OPTIONS]


def _safe_index(options: list[str], value: str | None) -> int:
    try:
        return options.index(value or "")
    except ValueError:
        return 0


with st.form("profile_form"):
    st.subheader("Personal Details")
    col1, col2 = st.columns(2)
    with col1:
        name = st.text_input("Name", value=profile.get("name") or "")
        age = st.number_input("Age", min_value=10, max_value=120,
                              value=int(profile.get("age") or 25), step=1)
        gender = st.selectbox("Gender", GENDER_OPTIONS,
                              index=_safe_index(GENDER_OPTIONS, profile.get("gender")))
    with col2:
        weight_kg = st.number_input("Weight (kg)", min_value=20.0, max_value=300.0,
                                    value=float(profile.get("weight_kg") or 70.0), step=0.5)
        height_cm = st.number_input("Height (cm)", min_value=100.0, max_value=250.0,
                                    value=float(profile.get("height_cm") or 170.0), step=0.5)

    st.subheader("Location & Environment")
    loc1, loc2, loc3 = st.columns(3)
    with loc1:
        city = st.text_input("City", value=profile.get("city") or "",
                             placeholder="e.g. College Park")
    with loc2:
        country = st.text_input("Country", value=profile.get("country") or "",
                                placeholder="e.g. USA")
    with loc3:
        climate_zone = st.selectbox("Climate zone", CLIMATE_OPTIONS,
                                    index=_safe_index(CLIMATE_OPTIONS, profile.get("climate_zone")))

    market_access = st.selectbox(
        "Local market access", MARKET_OPTIONS,
        index=_safe_index(MARKET_OPTIONS, profile.get("local_market_access")),
    )

    st.subheader("Goals")
    current_goals = parse_goals(profile.get("goals"))
    selected_goals = st.multiselect(
        "Primary goals",
        options=GOAL_OPTIONS,
        default=current_goals,
    )

    st.subheader("Health & Dietary")
    known_allergies = st.text_area(
        "Known allergies",
        value=profile.get("known_allergies") or "",
        height=80,
        placeholder="e.g. peanuts, shellfish, lactose intolerance…",
    )
    preferences = st.text_area(
        "Preferences, injuries, schedule, diet",
        value=profile.get("preferences") or "",
        height=120,
        placeholder="e.g. Bad left knee, prefer morning workouts, train 4x per week, vegetarian diet…",
    )

    submitted = st.form_submit_button("💾 Save Profile", use_container_width=True)

if submitted:
    try:
        save_profile(
            {
                "name": name.strip() or None,
                "age": int(age),
                "gender": gender or None,
                "weight_kg": float(weight_kg),
                "height_cm": float(height_cm),
                "city": city.strip() or None,
                "country": country.strip() or None,
                "climate_zone": climate_zone or None,
                "local_market_access": market_access or None,
                "goals": ", ".join(selected_goals) if selected_goals else None,
                "preferences": preferences.strip() or None,
                "known_allergies": known_allergies.strip() or None,
            }
        )
        st.success("Profile saved! Your trainer will use this in future conversations.")
    except Exception as exc:
        st.error(f"Could not save profile: {exc}")

# Display current profile summary
if profile:
    st.divider()
    st.subheader("Current Profile")
    cols = st.columns(4)
    cols[0].metric("Age", profile.get("age") or "—")
    cols[1].metric("Weight", f"{profile.get('weight_kg') or '—'} kg")
    cols[2].metric("Height", f"{profile.get('height_cm') or '—'} cm")
    cols[3].metric("Goals", str(len(parse_goals(profile.get("goals")))))
    if profile.get("goals"):
        st.caption(f"**Goals:** {profile['goals']}")
    if profile.get("preferences"):
        st.caption(f"**Notes:** {profile['preferences']}")

# ---------------------------------------------------------------------------
# Biomarkers (read-only display)
# ---------------------------------------------------------------------------

st.divider()
st.subheader("🩸 Bloodwork / Biomarkers")
st.caption("To add new biomarker data, upload a bloodwork PDF on the **Import Data** page.")

try:
    all_biomarkers = get_biomarkers()
    report_dates = get_biomarker_report_dates()
except Exception as exc:
    st.error(f"Could not load biomarkers: {exc}")
    all_biomarkers = []
    report_dates = []

if not all_biomarkers:
    st.info("No biomarker data yet. Upload a bloodwork PDF to get started.")
else:
    # Staleness warning based on most recent report
    latest_date = report_dates[0]
    try:
        age_days = (datetime.today() - datetime.strptime(latest_date, "%Y-%m-%d")).days
        if age_days > 180:
            st.warning(f"⚠️ Your last bloodwork is **{age_days} days old** ({latest_date}). Consider a retest.")
        else:
            st.caption(f"Last bloodwork: **{latest_date}** ({age_days} days ago)")
    except ValueError:
        pass

    # Group by test_date
    for report_date in report_dates:
        report_rows = [r for r in all_biomarkers if r["test_date"] == report_date]
        flagged = sum(1 for r in report_rows if r.get("status") and r["status"] != "normal")
        header = f"📅 Report — {report_date} ({len(report_rows)} markers"
        if flagged:
            header += f", {flagged} flagged"
        header += ")"

        with st.expander(header, expanded=(report_date == report_dates[0])):
            df = pd.DataFrame(report_rows)
            display_cols = [c for c in ["marker_name", "value", "unit", "reference_low", "reference_high", "status"] if c in df.columns]

            def _highlight(row):
                if row.get("status") in ("below_range", "above_range"):
                    return ["background-color: rgba(231, 76, 60, 0.25)"] * len(row)
                return [""] * len(row)

            styled = df[display_cols].style.apply(_highlight, axis=1)
            st.dataframe(styled, use_container_width=True, hide_index=True)
