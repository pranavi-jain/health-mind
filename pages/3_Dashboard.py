"""
3_Dashboard.py — Charts and trends page.
All data comes from local SQLite; no external calls are made.
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.database import get_workouts, get_metrics

st.set_page_config(page_title="Dashboard — HealthMind", page_icon="📊", layout="wide")

try:
    from app import render_sidebar
    render_sidebar()
except Exception:
    pass

st.title("📊 Health & Fitness Dashboard")

# Time range selector
days = st.selectbox("Time range", [14, 30, 60, 90, 180], index=1, key="dash_days")


@st.cache_data(ttl=60)
def load_workouts(d: int) -> pd.DataFrame:
    """Load and return workout data as a DataFrame."""
    rows = get_workouts(days=d)
    return pd.DataFrame(rows) if rows else pd.DataFrame()


@st.cache_data(ttl=60)
def load_metrics(d: int) -> pd.DataFrame:
    """Load and return health metrics as a DataFrame."""
    rows = get_metrics(days=d)
    return pd.DataFrame(rows) if rows else pd.DataFrame()


workout_df = load_workouts(days)
metric_df = load_metrics(days)

# ---------------------------------------------------------------------------
# 1. Workout Volume Over Time (sets per week)
# ---------------------------------------------------------------------------

st.subheader("🏋️ Weekly Workout Volume")
if not workout_df.empty:
    df = workout_df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df["week"] = df["date"].dt.to_period("W").astype(str)
    weekly = df.groupby("week").size().reset_index(name="total_sets")
    fig = px.bar(weekly, x="week", y="total_sets", labels={"week": "Week", "total_sets": "Total Sets"})
    fig.update_layout(xaxis_tickangle=-45, showlegend=False)
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No workout data available. Import Hevy data to see this chart.")

# ---------------------------------------------------------------------------
# 2. Weight Progression per Exercise
# ---------------------------------------------------------------------------

st.subheader("📈 Weight Progression")
if not workout_df.empty and "weight_kg" in workout_df.columns:
    exercises = sorted(workout_df["exercise_name"].dropna().unique().tolist())
    selected = st.selectbox("Select exercise", exercises, key="exercise_select")
    if selected:
        ex_df = workout_df[workout_df["exercise_name"] == selected].copy()
        ex_df["date"] = pd.to_datetime(ex_df["date"])
        ex_df = ex_df.dropna(subset=["weight_kg"])
        if not ex_df.empty:
            daily_max = ex_df.groupby("date")["weight_kg"].max().reset_index()
            fig2 = px.line(
                daily_max, x="date", y="weight_kg",
                labels={"date": "Date", "weight_kg": "Max Weight (kg)"},
                markers=True,
            )
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info(f"No weight data for {selected}.")
else:
    st.info("No exercise weight data available.")

# ---------------------------------------------------------------------------
# 3. Resting Heart Rate Trend
# ---------------------------------------------------------------------------

st.subheader("❤️ Resting Heart Rate")
if not metric_df.empty:
    hr_df = metric_df[metric_df["metric_type"] == "resting_hr"].copy()
    if not hr_df.empty:
        hr_df["date"] = pd.to_datetime(hr_df["date"])
        fig3 = px.line(
            hr_df.sort_values("date"), x="date", y="value",
            labels={"date": "Date", "value": "Resting HR (bpm)"},
            markers=True,
        )
        fig3.update_traces(line_color="#e74c3c")
        st.plotly_chart(fig3, use_container_width=True)
    else:
        st.info("No resting heart rate data. Import Samsung Health data.")
else:
    st.info("No health metrics imported yet.")

# ---------------------------------------------------------------------------
# 4. Sleep Duration + Quality (dual axis)
# ---------------------------------------------------------------------------

st.subheader("😴 Sleep Trends")
if not metric_df.empty:
    sleep_h = metric_df[metric_df["metric_type"] == "sleep_hours"].copy()
    sleep_s = metric_df[metric_df["metric_type"] == "sleep_score"].copy()

    if not sleep_h.empty or not sleep_s.empty:
        fig4 = go.Figure()
        if not sleep_h.empty:
            sleep_h["date"] = pd.to_datetime(sleep_h["date"])
            fig4.add_trace(
                go.Bar(x=sleep_h["date"], y=sleep_h["value"], name="Duration (hrs)", yaxis="y1",
                       marker_color="#3498db", opacity=0.7)
            )
        if not sleep_s.empty:
            sleep_s["date"] = pd.to_datetime(sleep_s["date"])
            fig4.add_trace(
                go.Scatter(x=sleep_s["date"], y=sleep_s["value"], name="Sleep Score",
                           yaxis="y2", mode="lines+markers", line=dict(color="#9b59b6"))
            )
        fig4.update_layout(
            yaxis=dict(title="Duration (hrs)"),
            yaxis2=dict(title="Sleep Score", overlaying="y", side="right"),
            legend=dict(orientation="h"),
        )
        st.plotly_chart(fig4, use_container_width=True)
    else:
        st.info("No sleep data. Import Samsung Health data.")
else:
    st.info("No health metrics imported yet.")

# ---------------------------------------------------------------------------
# 5. Steps Per Day
# ---------------------------------------------------------------------------

st.subheader("👟 Daily Steps")
if not metric_df.empty:
    steps_df = metric_df[metric_df["metric_type"] == "steps"].copy()
    if not steps_df.empty:
        steps_df["date"] = pd.to_datetime(steps_df["date"])
        fig5 = px.bar(
            steps_df.sort_values("date"), x="date", y="value",
            labels={"date": "Date", "value": "Steps"},
            color="value",
            color_continuous_scale="Greens",
        )
        fig5.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig5, use_container_width=True)
    else:
        st.info("No step count data. Import Samsung Health data.")
else:
    st.info("No health metrics imported yet.")
