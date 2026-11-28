"""Validate step: check every row against rules.

Critical problems  -> the row is REJECTED and written to data/rejected/ with the reason.
Warnings           -> the row is KEPT; the problem is recorded in a `dq_warnings` column.

Rows are never dropped silently: every row ends up either in the valid output or in a rejected file.
"""
from datetime import datetime
from pathlib import Path

import pandas as pd

REJECTED = Path("data/rejected")

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y"]     # the 3 formats the source systems use
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
VALID_STATUSES = {"completed", "cancelled", "no-show"}
TODAY = pd.Timestamp(datetime.now().date())


def parse_mixed_date(series: pd.Series) -> pd.Series:
    """Parse dates written in any of the known formats. Unreadable values become NaT (not-a-time)."""
    result = pd.Series(pd.NaT, index=series.index)
    for fmt in DATE_FORMATS:
        parsed = pd.to_datetime(series, format=fmt, errors="coerce")
        result = result.fillna(parsed)          # keep the first format that works
    return result


def _split(df: pd.DataFrame, reasons: pd.Series):
    """Rows with an empty reason are valid; the rest are rejected (with the reason attached)."""
    is_bad = reasons != ""
    rejected = df[is_bad].copy()
    rejected["reject_reason"] = reasons[is_bad].str.rstrip("; ")
    return df[~is_bad].copy(), rejected


def _add(reasons: pd.Series, condition: pd.Series, text: str) -> pd.Series:
    """Append `text` to the reason of every row where `condition` is True."""
    return reasons.where(~condition, reasons + text + "; ")


# ---------------------------------------------------------------- patients
def validate_patients(df: pd.DataFrame):
    df = df.copy()
    reasons = pd.Series("", index=df.index)
    dob = parse_mixed_date(df["date_of_birth"])

    # critical
    reasons = _add(reasons, ~df["patient_id"].fillna("").str.fullmatch(r"P\d{4}"), "invalid patient_id")
    reasons = _add(reasons, df["full_name"].isna(), "missing name")
    reasons = _add(reasons, dob.isna(), "unreadable date_of_birth")
    reasons = _add(reasons, dob > TODAY, "date_of_birth in the future")

    # warnings (row kept)
    warnings = pd.Series("", index=df.index)
    bad_email = df["email"].notna() & ~df["email"].fillna("").str.match(EMAIL_PATTERN)
    warnings = _add(warnings, bad_email, "invalid email removed")
    df.loc[bad_email, "email"] = None
    warnings = _add(warnings, df["phone"].isna(), "missing phone")
    df["dq_warnings"] = warnings.str.rstrip("; ")

    return _split(df, reasons)


# ---------------------------------------------------------------- appointments
def validate_appointments(df: pd.DataFrame, valid_patient_ids: set):
    df = df.copy()
    reasons = pd.Series("", index=df.index)
    reasons = _add(reasons, ~df["patient_id"].isin(valid_patient_ids), "unknown patient_id")
    reasons = _add(reasons, ~df["status"].isin(VALID_STATUSES), "invalid status")
    reasons = _add(reasons, pd.to_datetime(df["scheduled_at"], errors="coerce").isna(), "unreadable scheduled_at")

    warnings = pd.Series("", index=df.index)
    no_vitals = (df["status"] == "completed") & df["vitals_pulse"].isna()
    df["dq_warnings"] = _add(warnings, no_vitals, "completed visit without vitals").str.rstrip("; ")

    return _split(df, reasons)


# ---------------------------------------------------------------- lab results
def validate_lab_results(df: pd.DataFrame, valid_patient_ids: set):
    df = df.copy()
    reasons = pd.Series("", index=df.index)
    reasons = _add(reasons, df["patient_id"].isna(), "missing patient_id")
    reasons = _add(reasons, df["patient_id"].notna() & ~df["patient_id"].isin(valid_patient_ids), "unknown patient_id")
    reasons = _add(reasons, pd.to_numeric(df["value"], errors="coerce").isna(), "non-numeric value")
    reasons = _add(reasons, pd.to_datetime(df["collected_on"], errors="coerce").isna(), "unreadable collected_on")
    return _split(df, reasons)


# ---------------------------------------------------------------- notes
def validate_notes(df: pd.DataFrame, valid_patient_ids: set):
    df = df.copy()
    reasons = pd.Series("", index=df.index)
    reasons = _add(reasons, ~df["patient_id"].isin(valid_patient_ids), "unknown patient_id")
    reasons = _add(reasons, pd.to_datetime(df["note_date"], errors="coerce").isna(), "unreadable note_date")
    return _split(df, reasons)


# ---------------------------------------------------------------- all
def validate_all(raw: dict) -> dict:
    """Validate every source. Patients first, because the others are checked against valid patients."""
    REJECTED.mkdir(parents=True, exist_ok=True)
    valid = {}

    valid["patients"], rejected = validate_patients(raw["patients"])
    rejected.to_csv(REJECTED / "patients_rejected.csv", index=False)
    patient_ids = set(valid["patients"]["patient_id"])

    for name, func in [("appointments", validate_appointments),
                       ("lab_results", validate_lab_results),
                       ("notes", validate_notes)]:
        valid[name], rejected = func(raw[name], patient_ids)
        rejected.to_csv(REJECTED / f"{name}_rejected.csv", index=False)

    return valid


if __name__ == "__main__":
    from extract import extract_all

    raw = extract_all()
    valid = validate_all(raw)
    print(f"{'source':<14}{'raw':>6}{'valid':>7}{'rejected':>10}")
    for name in raw:
        print(f"{name:<14}{len(raw[name]):>6}{len(valid[name]):>7}{len(raw[name]) - len(valid[name]):>10}")

    print("\nReject reasons:")
    for name in raw:
        rej = pd.read_csv(REJECTED / f"{name}_rejected.csv")
        if len(rej):
            print(f"  {name}: {rej['reject_reason'].value_counts().to_dict()}")

    print("\nWarnings (rows kept):")
    for name in ["patients", "appointments"]:
        w = valid[name]["dq_warnings"]
        print(f"  {name}: {w[w != ''].str.split('; ').explode().value_counts().to_dict()}")
