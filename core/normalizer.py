"""
normalizer.py — CSV parsers for Hevy and Samsung Health exports.
Returns lists of dicts ready for database insertion.
"""

import pandas as pd
import io
from datetime import datetime


# ---------------------------------------------------------------------------
# Hevy
# ---------------------------------------------------------------------------

HEVY_REQUIRED_COLS = {"Exercise Name", "Set Order"}


def parse_hevy_csv(file_obj, weight_unit: str = "kg") -> list[dict]:
    """
    Parse a Hevy workout CSV export.

    Args:
        file_obj: File-like object (from st.file_uploader or open()).
        weight_unit: 'kg' or 'lbs'. If 'lbs', weights are converted to kg.

    Returns:
        List of workout dicts ready for database insertion.
    """
    try:
        df = pd.read_csv(file_obj)
    except Exception as exc:
        raise ValueError(f"Could not read CSV: {exc}") from exc

    df.columns = df.columns.str.strip()

    missing = HEVY_REQUIRED_COLS - set(df.columns)
    if missing:
        raise ValueError(f"Hevy CSV missing expected columns: {missing}")

    # Normalise column names (Hevy sometimes ships slightly different headers)
    col_map = {
        "Date": "date",
        "Workout Name": "workout_name",
        "Exercise Name": "exercise_name",
        "Set Order": "set_number",
        "Weight": "weight_raw",
        "Reps": "reps",
        "Duration": "duration_mins",
        "Notes": "notes",
    }
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    # Parse date — Hevy uses ISO-ish formats
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    else:
        df["date"] = datetime.today().strftime("%Y-%m-%d")

    # Weight conversion
    weight_col = "weight_raw" if "weight_raw" in df.columns else None
    if weight_col:
        df["weight_kg"] = pd.to_numeric(df[weight_col], errors="coerce")
        if weight_unit.lower() == "lbs":
            df["weight_kg"] = (df["weight_kg"] * 0.453592).round(3)
    else:
        df["weight_kg"] = None

    df["reps"] = pd.to_numeric(df.get("reps", pd.Series(dtype=float)), errors="coerce").where(
        df.get("reps", pd.Series(dtype=float)).notna(), None
    )
    df["duration_mins"] = pd.to_numeric(
        df.get("duration_mins", pd.Series(dtype=float)), errors="coerce"
    ).where(df.get("duration_mins", pd.Series(dtype=float)).notna(), None)

    df["set_number"] = pd.to_numeric(df.get("set_number", pd.Series(dtype=float)), errors="coerce")
    df["notes"] = df.get("notes", pd.Series(dtype=str)).fillna("")

    rows = []
    for _, row in df.iterrows():
        if pd.isna(row.get("exercise_name")):
            continue
        rows.append(
            {
                "date": row.get("date") or datetime.today().strftime("%Y-%m-%d"),
                "source": "hevy",
                "exercise_name": str(row["exercise_name"]).strip(),
                "set_number": int(row["set_number"]) if pd.notna(row.get("set_number")) else None,
                "weight_kg": float(row["weight_kg"]) if pd.notna(row.get("weight_kg")) else None,
                "reps": int(row["reps"]) if pd.notna(row.get("reps")) else None,
                "duration_mins": float(row["duration_mins"]) if pd.notna(row.get("duration_mins")) else None,
                "notes": str(row.get("notes", "")).strip(),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Samsung Health
# ---------------------------------------------------------------------------

# Map filename fragments → (metric_type, value_column, unit)
SAMSUNG_FILE_MAP = {
    "heart_rate": ("resting_hr", "heart_rate", "bpm"),
    "sleep": ("sleep_hours", "sleep_duration", "hours"),
    "step_count": ("steps", "count", "steps"),
    "stress": ("stress_score", "stress_score", "score"),
    "calories": ("calories_burned", "calorie", "kcal"),
    "spo2": ("spo2", "spo2", "%"),
    "oxygen_saturation": ("spo2", "spo2", "%"),
}


def _detect_samsung_type(filename: str, columns: list[str]) -> tuple[str, str, str] | None:
    """
    Detect Samsung Health CSV type from the filename or column names.
    Returns (metric_type, value_column_hint, unit) or None if unknown.
    """
    fname = filename.lower()
    for key, mapping in SAMSUNG_FILE_MAP.items():
        if key in fname:
            return mapping

    col_str = " ".join(c.lower() for c in columns)
    for key, mapping in SAMSUNG_FILE_MAP.items():
        if key.replace("_", " ") in col_str or key in col_str:
            return mapping
    return None


def parse_samsung_csv(file_obj, filename: str = "") -> list[dict]:
    """
    Parse a Samsung Health CSV export file.

    Args:
        file_obj: File-like object (from st.file_uploader or open()).
        filename: Original filename, used to detect the data type.

    Returns:
        List of health_metric dicts ready for database insertion.
    """
    # Samsung Health sometimes prepends metadata rows; skip rows starting with '#'
    raw = file_obj.read()
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")

    lines = [l for l in raw.splitlines() if not l.startswith("#")]
    if not lines:
        return []

    try:
        df = pd.read_csv(io.StringIO("\n".join(lines)))
    except Exception as exc:
        raise ValueError(f"Could not parse Samsung CSV: {exc}") from exc

    df.columns = df.columns.str.strip().str.lower()

    detected = _detect_samsung_type(filename, list(df.columns))
    if detected is None:
        raise ValueError(
            f"Could not detect Samsung Health data type from filename '{filename}' "
            f"or columns {list(df.columns)}. "
            "Supported types: heart_rate, sleep, step_count, stress, calories, spo2."
        )

    metric_type, value_col_hint, unit = detected

    # Find the date column
    date_col = next(
        (c for c in df.columns if "start_time" in c or "date" in c or "time" in c),
        None,
    )
    if date_col is None:
        raise ValueError("Could not find a date/time column in Samsung Health CSV.")

    # Find the value column (flexible matching)
    value_col = next(
        (c for c in df.columns if value_col_hint in c),
        None,
    )
    if value_col is None:
        # Fall back to first numeric column that isn't the date
        numeric_cols = df.select_dtypes(include="number").columns.tolist()
        value_col = numeric_cols[0] if numeric_cols else None
    if value_col is None:
        raise ValueError(f"Could not find value column for metric '{metric_type}'.")

    df["_date"] = pd.to_datetime(df[date_col], errors="coerce").dt.strftime("%Y-%m-%d")
    df["_value"] = pd.to_numeric(df[value_col], errors="coerce")

    # For sleep: Samsung stores duration in milliseconds → convert to hours
    if metric_type == "sleep_hours" and df["_value"].max() > 1440:
        df["_value"] = (df["_value"] / 3_600_000).round(2)

    # Aggregate to daily averages / sums where appropriate
    agg_func = "sum" if metric_type in ("steps", "calories_burned") else "mean"
    daily = df.dropna(subset=["_date", "_value"]).groupby("_date")["_value"].agg(agg_func).reset_index()
    daily.columns = ["date", "value"]

    rows = []
    for _, row in daily.iterrows():
        if pd.isna(row["value"]):
            continue
        rows.append(
            {
                "date": row["date"],
                "source": "samsung",
                "metric_type": metric_type,
                "value": round(float(row["value"]), 3),
                "unit": unit,
            }
        )
    return rows
