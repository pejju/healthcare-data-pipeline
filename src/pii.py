"""PII step: discover and classify personal data, then protect it before anything is published.

1. classify_columns()  scans every column (by name AND by looking at the values) and labels it:
       DIRECT_IDENTIFIER   identifies a person on its own        (name, email, phone, IDs)
       QUASI_IDENTIFIER    identifies a person when combined      (date of birth, gender, city, age)
       SENSITIVE_HEALTH    confidential but not identifying       (lab values, vitals, notes)
       NON_PII             safe
2. mask_all()          applies the right technique per column:
       pseudonymisation (salted hash), masking, removal, generalisation
3. redact_text()       removes names, phone numbers and emails from inside free-text notes
4. leak_check()        scans the protected output to prove no known PII is left in it

The salt comes from the PII_SALT environment variable (.env file), never from code or git.
"""
import hashlib
import os
import re

import pandas as pd
from dotenv import load_dotenv

load_dotenv()

# domain = word parts joined by dots, so a full stop ending a sentence is NOT swallowed into the email
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"\+91\d{10}|\b0\d{10}\b|\b\d{10}\b")

NAME_HINTS = {
    "full_name": ("DIRECT_IDENTIFIER", "PERSON_NAME"),
    "patient_id": ("DIRECT_IDENTIFIER", "INTERNAL_ID"),
    "insurance_id": ("DIRECT_IDENTIFIER", "INSURANCE_ID"),
    "date_of_birth": ("QUASI_IDENTIFIER", "DATE_OF_BIRTH"),
    "gender": ("QUASI_IDENTIFIER", "GENDER"),
    "city": ("QUASI_IDENTIFIER", "LOCATION"),
    "age": ("QUASI_IDENTIFIER", "AGE"),
    "age_group": ("QUASI_IDENTIFIER", "AGE"),
}
HEALTH_HINTS = ("vitals_", "bp_category", "value", "result_flag", "test_name", "note_text", "ref_", "blood_group")


# ---------------------------------------------------------------- 1. discovery & classification
def _share_matching(series: pd.Series, pattern: re.Pattern, full: bool = True) -> float:
    """Share of non-empty values that match a pattern (whole value, or anywhere in the text)."""
    values = series.dropna().astype(str)
    if values.empty:
        return 0.0
    test = (lambda v: bool(pattern.fullmatch(v))) if full else (lambda v: bool(pattern.search(v)))
    return values.map(test).mean()


def classify_column(name: str, series: pd.Series) -> dict:
    # value-based detection first: it catches PII even in columns nobody labelled
    if _share_matching(series, EMAIL_RE) > 0.8:
        return {"pii_class": "DIRECT_IDENTIFIER", "pii_type": "EMAIL", "detected_by": "values"}
    if _share_matching(series, PHONE_RE) > 0.8:
        return {"pii_class": "DIRECT_IDENTIFIER", "pii_type": "PHONE", "detected_by": "values"}
    if series.dtype == object and (_share_matching(series, EMAIL_RE, full=False) > 0
                                   or _share_matching(series, PHONE_RE, full=False) > 0):
        return {"pii_class": "DIRECT_IDENTIFIER", "pii_type": "PII_IN_FREE_TEXT", "detected_by": "values"}
    # name-based detection
    if name in NAME_HINTS:
        cls, typ = NAME_HINTS[name]
        return {"pii_class": cls, "pii_type": typ, "detected_by": "column name"}
    if name.startswith(HEALTH_HINTS):
        return {"pii_class": "SENSITIVE_HEALTH", "pii_type": "HEALTH_DATA", "detected_by": "column name"}
    return {"pii_class": "NON_PII", "pii_type": "", "detected_by": ""}


def classify_columns(datasets: dict) -> pd.DataFrame:
    rows = []
    for dataset, df in datasets.items():
        for col in df.columns:
            if col.startswith("_") or col == "dq_warnings":
                continue                                        # pipeline metadata, not source data
            rows.append({"dataset": dataset, "column": col, **classify_column(col, df[col])})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 2. masking techniques
def _salt() -> str:
    salt = os.getenv("PII_SALT")
    if not salt or salt.startswith("change_me"):
        raise RuntimeError("PII_SALT is not set. Copy .env.example to .env and set a random value.")
    return salt


def pseudonymise(series: pd.Series, salt: str) -> pd.Series:
    """Salted SHA-256 hash: the same input always gives the same key, but it can't be reversed."""
    return series.map(lambda v: None if pd.isna(v) else hashlib.sha256((salt + str(v)).encode()).hexdigest()[:16])


def mask_phone(series: pd.Series) -> pd.Series:
    """+913218196001 -> +91XXXXXX6001 (keep last 4 digits)."""
    return series.map(lambda v: None if pd.isna(v) else v[:3] + "X" * (len(v) - 7) + v[-4:])


def mask_email(series: pd.Series) -> pd.Series:
    """virajtiwari@example.net -> v****@example.net (keep first letter and domain)."""
    def _mask(v):
        if pd.isna(v) or "@" not in v:
            return None
        user, domain = v.split("@", 1)
        return user[0] + "****@" + domain
    return series.map(_mask)


# ---------------------------------------------------------------- 3. free-text redaction
def _alternation(values) -> re.Pattern:
    """One regex matching any of the given strings (longest first, so 'Ravi Kumar' wins over 'Ravi')."""
    items = sorted({v for v in values if isinstance(v, str) and v}, key=len, reverse=True)
    return re.compile("|".join(re.escape(v) for v in items)) if items else None


def redact_text(series: pd.Series, known_pii: dict) -> pd.Series:
    """Replace PII inside free text, using two methods:
    1. dictionary matching: exact values known from the patient register (catches malformed values
       such as an email with no '@', which no pattern would recognise)
    2. pattern matching: anything that LOOKS like an email or phone number (catches unknown values)
    """
    dictionaries = [(label, _alternation(values)) for label, values in known_pii.items()]

    def _redact(text):
        if pd.isna(text):
            return text
        for label, pattern in dictionaries:
            if pattern:
                text = pattern.sub(f"[{label}]", text)
        text = EMAIL_RE.sub("[EMAIL]", text)
        text = PHONE_RE.sub("[PHONE]", text)
        return text
    return series.map(_redact)


# ---------------------------------------------------------------- apply to every dataset
def mask_all(clean: dict, known_pii: dict) -> dict:
    """known_pii: {"NAME": [...], "EMAIL": [...], "PHONE": [...]} from the original patient register."""
    salt = _salt()
    out = {}

    p = clean["patients"].copy()
    p.insert(0, "patient_key", pseudonymise(p["patient_id"], salt))       # pseudonymisation
    p["insurance_key"] = pseudonymise(p["insurance_id"], salt)
    p["phone_masked"] = mask_phone(p["phone"])                             # masking
    p["email_masked"] = mask_email(p["email"])
    p["birth_year"] = p["date_of_birth"].dt.year.astype("Int64")           # generalisation
    out["patients"] = p.drop(columns=["patient_id", "insurance_id", "full_name",   # removal
                                      "phone", "email", "date_of_birth"])

    for name in ["appointments", "lab_results", "notes"]:
        df = clean[name].copy()
        df.insert(0, "patient_key", pseudonymise(df["patient_id"], salt))
        out[name] = df.drop(columns=["patient_id"])

    out["notes"]["note_text"] = redact_text(out["notes"]["note_text"], known_pii)
    return out


def known_pii_from(raw_patients: pd.DataFrame) -> dict:
    """Collect every original name, email and phone (including malformed ones) for dictionary redaction."""
    return {
        "NAME": raw_patients["full_name"].dropna().tolist(),
        "EMAIL": raw_patients["email"].dropna().tolist(),
        "PHONE": raw_patients["phone"].dropna().tolist(),
    }


# ---------------------------------------------------------------- 4. leak check
def leak_check(masked: dict, raw_patients: pd.DataFrame) -> dict:
    """Search the protected output for any original name, phone, email or patient ID. Returns leak counts."""
    sensitive = set()
    for col in ["full_name", "phone", "email", "patient_id", "insurance_id"]:
        sensitive |= {str(v) for v in raw_patients[col].dropna()}
    leaks = {}
    for name, df in masked.items():
        text_cols = df.select_dtypes(include="object")
        values = text_cols.astype(str).to_numpy().ravel()
        found = sum(1 for v in values if v in sensitive)                       # whole-value leaks
        if name == "notes":                                                     # leaks inside sentences
            found += sum(1 for t in df["note_text"] for s in sensitive if len(s) > 5 and s in t)
        leaks[name] = found
    return leaks


if __name__ == "__main__":
    from extract import extract_all
    from transform import transform_all
    from validate import validate_all

    raw = extract_all()
    clean = transform_all(validate_all(raw))

    classification = classify_columns(clean)
    print("PII classification (patients):")
    print(classification[classification.dataset == "patients"].to_string(index=False))
    print("\nColumns per class (all datasets):", classification["pii_class"].value_counts().to_dict())

    masked = mask_all(clean, known_pii_from(raw["patients"]))
    print("\nProtected patients (first 3):")
    print(masked["patients"][["patient_key", "gender", "birth_year", "age_group",
                              "phone_masked", "email_masked", "city"]].head(3).to_string(index=False))

    notes_before = clean["notes"]["note_text"]
    changed = notes_before != masked["notes"]["note_text"]
    print(f"\nNotes redacted: {int(changed.sum())} of {len(changed)}")
    i = changed.idxmax()
    print("  before:", notes_before[i])
    print("  after: ", masked["notes"]["note_text"][i])

    print("\nLeak check (original PII values found in protected output):", leak_check(masked, raw["patients"]))
