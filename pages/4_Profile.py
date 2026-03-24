"""
4_Profile.py — User goals and preferences setup.
Profile data is always included in the Claude context.
"""

import streamlit as st
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.database import get_profile, save_profile

st.set_page_config(page_title="Profile — HealthMind", page_icon="👤", layout="centered")

try:
    from app import render_sidebar
    render_sidebar()
except Exception:
    pass

st.title("👤 Your Profile")
st.caption("This information is always included in the context sent to Claude so it can personalize advice.")

GOAL_OPTIONS = ["Strength", "Fat Loss", "Endurance", "Recovery", "General Health"]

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


with st.form("profile_form"):
    st.subheader("Personal Details")
    col1, col2 = st.columns(2)
    with col1:
        name = st.text_input("Name", value=profile.get("name") or "")
        age = st.number_input("Age", min_value=10, max_value=120,
                              value=int(profile.get("age") or 25), step=1)
    with col2:
        weight_kg = st.number_input("Weight (kg)", min_value=20.0, max_value=300.0,
                                    value=float(profile.get("weight_kg") or 70.0), step=0.5)
        height_cm = st.number_input("Height (cm)", min_value=100.0, max_value=250.0,
                                    value=float(profile.get("height_cm") or 170.0), step=0.5)

    st.subheader("Goals")
    current_goals = parse_goals(profile.get("goals"))
    selected_goals = st.multiselect(
        "Primary goals",
        options=GOAL_OPTIONS,
        default=current_goals,
    )

    st.subheader("Preferences & Notes")
    preferences = st.text_area(
        "Any injuries, preferences, schedule, or other info for your trainer",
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
                "weight_kg": float(weight_kg),
                "height_cm": float(height_cm),
                "goals": ", ".join(selected_goals) if selected_goals else None,
                "preferences": preferences.strip() or None,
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
