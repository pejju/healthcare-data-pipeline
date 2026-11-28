"""Transform step: clean the validated data (consistent values, correct types) and enrich it (new columns).

Cleaning  : remove duplicates, standardise dates / gender / phone numbers, fix data types.
Enrichment: age and age_group, blood-pressure category, LOW / NORMAL / HIGH flag on lab results.

Age is calculated as of a FIXED reference date (end of the data period), not "today",
so the output is identical on every run (needed for regression tests).
"""
import pandas as pd

from validate import parse_mixed_date

AS_OF = pd.Timestamp("2025-12-31")          # reference date for age calculations
GENDER_CODES = {"M": "M", "F": "F"}          # first letter of M/Male/male/F/Female/female


# ---------------------------------------------------------------- helpers
def standardise_phone(series: pd.Series) -> pd.Series:
    """+912858842474 / 08692617964 / 5137098593  ->  +91XXXXXXXXXX (None if not 10 digits)."""
    digits = series.fillna("").str.replace(r"\D", "", regex=True)   # keep digits only
    last10 = digits.str[-10:]                                        # drop country code / leading 0
    return ("+91" + last10).where(last10.str.len() == 10, None)


def calculate_age(dob: pd.Series, as_of: pd.Timestamp = AS_OF) -> pd.Series:
    """Age in whole years on the reference date (subtract 1 if the birthday hasn't happened yet)."""
    had_birthday = (dob.dt.month < as_of.month) | ((dob.dt.month == as_of.month) & (dob.dt.day <= as_of.day))
    return (as_of.year - dob.dt.year - (~had_birthday).astype(int)).astype("Int64")


def bp_category(systolic: pd.Series, diastolic: pd.Series) -> pd.Series:
    """Standard adult blood-pressure categories: Normal <120/<80, Elevated 120-129/<80, High >=130 or >=80."""
    category = pd.Series(None, index=systolic.index, dtype="object")
    has_bp = systolic.notna() & diastolic.notna()
    category[has_bp & (systolic < 120) & (diastolic < 80)] = "Normal"
    category[has_bp & systolic.between(120, 129) & (diastolic < 80)] = "Elevated"
    category[has_bp & ((systolic >= 130) | (diastolic >= 80))] = "High"
    return category


# ---------------------------------------------------------------- patients
def clean_patients(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates().copy()                                  # 20 exact duplicate rows
    df["full_name"] = df["full_name"].str.strip().str.title()
    df["date_of_birth"] = parse_mixed_date(df["date_of_birth"])       # 3 formats -> one date type
    df["gender"] = df["gender"].str.strip().str.upper().str[0].map(GENDER_CODES)
    df["phone"] = standardise_phone(df["phone"])
    df["email"] = df["email"].str.strip().str.lower()
    df["city"] = df["city"].str.strip()

    # enrichment
    df["age"] = calculate_age(df["date_of_birth"])
    df["age_group"] = pd.cut(df["age"].astype(float), bins=[-1, 17, 39, 59, 200],
                             labels=["0-17", "18-39", "40-59", "60+"]).astype(str)
    return df


# ---------------------------------------------------------------- appointments
def clean_appointments(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates().copy()
    df["scheduled_at"] = pd.to_datetime(df["scheduled_at"])
    for col in ["vitals_bp_systolic", "vitals_bp_diastolic", "vitals_pulse"]:
        df[col] = pd.to_numeric(df[col]).astype("Int64")              # 166.0 -> 166, missing stays <NA>

    # enrichment
    df["bp_category"] = bp_category(df["vitals_bp_systolic"], df["vitals_bp_diastolic"])
    return df


# ---------------------------------------------------------------- lab results
def clean_lab_results(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates().copy()
    for col in ["value", "ref_low", "ref_high"]:
        df[col] = pd.to_numeric(df[col])                              # text -> numbers
    df["collected_on"] = pd.to_datetime(df["collected_on"])

    # enrichment
    df["result_flag"] = "NORMAL"
    df.loc[df["value"] < df["ref_low"], "result_flag"] = "LOW"
    df.loc[df["value"] > df["ref_high"], "result_flag"] = "HIGH"
    return df


# ---------------------------------------------------------------- notes
def clean_notes(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates().copy()
    df["note_date"] = pd.to_datetime(df["note_date"])
    df["note_text"] = df["note_text"].str.strip()
    return df


def transform_all(valid: dict) -> dict:
    return {
        "patients": clean_patients(valid["patients"]),
        "appointments": clean_appointments(valid["appointments"]),
        "lab_results": clean_lab_results(valid["lab_results"]),
        "notes": clean_notes(valid["notes"]),
    }


if __name__ == "__main__":
    from extract import extract_all
    from validate import validate_all

    valid = validate_all(extract_all())
    clean = transform_all(valid)

    p = clean["patients"]
    print(f"patients: {len(valid['patients'])} valid rows -> {len(p)} after removing duplicates")
    print("  patient_id unique:", p["patient_id"].is_unique)
    print("  gender values:", p["gender"].value_counts().to_dict())
    print("  phone formats:", p["phone"].str[:3].value_counts(dropna=False).to_dict())
    print("  age groups:", p["age_group"].value_counts().sort_index().to_dict())
    print(p[["patient_id", "full_name", "date_of_birth", "age", "age_group", "gender", "phone"]].head(3).to_string())

    a = clean["appointments"]
    print("\nappointments bp_category:", a["bp_category"].value_counts(dropna=False).to_dict())
    print("  vitals dtype:", a["vitals_bp_systolic"].dtype)

    lab = clean["lab_results"]
    print("\nlab results flag:", lab["result_flag"].value_counts().to_dict())
    print(lab[["result_id", "test_name", "value", "ref_low", "ref_high", "result_flag"]].head(3).to_string())
