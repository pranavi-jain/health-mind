"""
2_Upload.py — Data import page for Hevy and Samsung Health CSV exports.
Shows a preview before committing rows to the database.
"""

import streamlit as st
import pandas as pd
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.normalizer import parse_hevy_csv, parse_samsung_csv
from core.bloodwork_parser import parse_bloodwork_pdf
from core.database import insert_workouts, insert_metrics, insert_biomarkers, get_workouts, get_metrics

st.set_page_config(page_title="Import Data — HealthMind", page_icon="📤", layout="wide")

try:
    from app import render_sidebar
    render_sidebar()
except Exception:
    pass

st.title("📤 Import Health Data")

# ---------------------------------------------------------------------------
# Import history helpers
# ---------------------------------------------------------------------------

def _show_import_history() -> None:
    """Display last 5 import dates and row counts per source."""
    st.subheader("Import History")
    col1, col2 = st.columns(2)
    with col1:
        st.caption("**Hevy (last 5 dates)**")
        try:
            rows = get_workouts(days=365)
            if rows:
                df = pd.DataFrame(rows)
                summary = (
                    df.groupby("date")
                    .size()
                    .reset_index(name="sets")
                    .sort_values("date", ascending=False)
                    .head(5)
                )
                st.dataframe(summary, use_container_width=True, hide_index=True)
            else:
                st.info("No Hevy data imported yet.")
        except Exception as exc:
            st.warning(str(exc))

    with col2:
        st.caption("**Samsung Health (last 5 dates)**")
        try:
            rows = get_metrics(days=365)
            if rows:
                df = pd.DataFrame(rows)
                summary = (
                    df.groupby("date")
                    .size()
                    .reset_index(name="metrics")
                    .sort_values("date", ascending=False)
                    .head(5)
                )
                st.dataframe(summary, use_container_width=True, hide_index=True)
            else:
                st.info("No Samsung Health data imported yet.")
        except Exception as exc:
            st.warning(str(exc))


# ---------------------------------------------------------------------------
# Hevy upload section
# ---------------------------------------------------------------------------

st.subheader("🏋️ Hevy Workout Export")

weight_unit = st.radio(
    "Weight unit in your Hevy export",
    options=["kg", "lbs"],
    horizontal=True,
    key="hevy_weight_unit",
)

hevy_file = st.file_uploader(
    "Upload Hevy CSV export", type=["csv"], key="hevy_uploader"
)

if hevy_file:
    with st.spinner("Parsing…"):
        try:
            rows = parse_hevy_csv(hevy_file, weight_unit=weight_unit)
        except Exception as exc:
            st.error(f"Failed to parse Hevy CSV: {exc}")
            rows = []

    if rows:
        st.success(f"Parsed **{len(rows)}** sets from the file.")
        st.dataframe(pd.DataFrame(rows).head(20), use_container_width=True, hide_index=True)

        if st.button("✅ Confirm & Import Hevy Data", key="hevy_confirm"):
            try:
                inserted = insert_workouts(rows)
                st.success(f"Imported **{inserted}** new sets (duplicates skipped).")
            except Exception as exc:
                st.error(f"Database error: {exc}")
    else:
        st.warning("No rows parsed — check that the CSV matches the Hevy export format.")

st.divider()

# ---------------------------------------------------------------------------
# Samsung Health upload section
# ---------------------------------------------------------------------------

st.subheader("📱 Samsung Health Export")
st.caption(
    "Samsung Health exports one CSV per data type. Upload multiple files at once. "
    "Supported: heart_rate, sleep (with stage breakdown), step_count, stress, calories, spo2, exercise."
)

samsung_files = st.file_uploader(
    "Upload Samsung Health CSV files",
    type=["csv"],
    accept_multiple_files=True,
    key="samsung_uploader",
)

if samsung_files:
    all_rows: list[dict] = []
    errors: list[str] = []

    for f in samsung_files:
        try:
            parsed = parse_samsung_csv(f, filename=f.name)
            all_rows.extend(parsed)
            st.info(f"**{f.name}**: {len(parsed)} rows parsed.")
        except Exception as exc:
            errors.append(f"{f.name}: {exc}")

    for err in errors:
        st.error(err)

    if all_rows:
        st.success(f"Total parsed: **{len(all_rows)}** metric rows across all files.")
        st.dataframe(pd.DataFrame(all_rows).head(30), use_container_width=True, hide_index=True)

        if st.button("✅ Confirm & Import Samsung Health Data", key="samsung_confirm"):
            try:
                inserted = insert_metrics(all_rows)
                st.success(f"Imported **{inserted}** new metric entries (duplicates skipped).")
            except Exception as exc:
                st.error(f"Database error: {exc}")

st.divider()

# ---------------------------------------------------------------------------
# Bloodwork PDF upload section
# ---------------------------------------------------------------------------

st.subheader("🩸 Bloodwork PDF")
st.caption(
    "Upload your lab report PDF. Claude will extract all markers, values, and reference ranges. "
    "Requires poppler installed on your system (pdf2image dependency)."
)

bloodwork_file = st.file_uploader(
    "Upload bloodwork PDF", type=["pdf"], key="bloodwork_uploader"
)

if bloodwork_file:
    pdf_bytes = bloodwork_file.read()

    with st.spinner("Extracting markers from PDF (this may take 30–60s)…"):
        try:
            rows = parse_bloodwork_pdf(pdf_bytes, filename=bloodwork_file.name)
        except Exception as exc:
            st.error(f"Failed to parse PDF: {exc}")
            rows = []

    if rows:
        # Pre-compute status for preview
        def _row_status(r):
            v, lo, hi = r.get("value"), r.get("reference_low"), r.get("reference_high")
            if v is None:
                return "normal"
            if lo is not None and v < lo:
                return "below_range"
            if hi is not None and v > hi:
                return "above_range"
            return "normal"

        preview_rows = [{**r, "status": _row_status(r)} for r in rows]
        flagged_count = sum(1 for r in preview_rows if r["status"] != "normal")

        st.success(f"Extracted **{len(rows)}** markers from the PDF.")
        if flagged_count:
            st.warning(f"⚠️ **{flagged_count}** marker(s) outside reference range.")

        preview_df = pd.DataFrame(preview_rows)
        # Show a clean ordering of columns
        preferred = ["marker_name", "value", "unit", "reference_low", "reference_high", "status", "test_date"]
        cols = [c for c in preferred if c in preview_df.columns]
        st.dataframe(preview_df[cols], use_container_width=True, hide_index=True)

        if st.button("✅ Confirm & Import Biomarkers", key="bloodwork_confirm"):
            try:
                inserted = insert_biomarkers(rows)
                st.success(f"Imported **{inserted}** markers. **{flagged_count}** flagged as out-of-range.")
            except Exception as exc:
                st.error(f"Database error: {exc}")
    else:
        st.warning("No markers extracted. The PDF may be unreadable or not a bloodwork report.")

st.divider()
_show_import_history()
