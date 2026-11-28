"""Unit tests for the clean-and-enrich step (src/transform.py)."""
import pandas as pd
from transform import bp_category, calculate_age, clean_lab_results, clean_patients, standardise_phone


def test_phone_with_leading_zero():
    result = standardise_phone(pd.Series(["08692617964"]))
    assert result[0] == "+918692617964"


def test_phone_all_formats_become_the_same_standard():
    result = standardise_phone(pd.Series(["+912858842474", "5137098593", None]))
    assert result.tolist() == ["+912858842474", "+915137098593", None]


def test_age_counts_only_completed_birthdays():
    dob = pd.to_datetime(pd.Series(["2000-12-31", "2001-01-01"]))
    # reference date is 31 Dec 2025: the first turned 25 that day, the second is still 24
    assert calculate_age(dob).tolist() == [25, 24]


def test_bp_category_uses_standard_thresholds():
    systolic = pd.Series([110, 125, 135, 115, None], dtype="Int64")
    diastolic = pd.Series([70, 75, 70, 85, None], dtype="Int64")
    result = bp_category(systolic, diastolic)
    assert result[:4].tolist() == ["Normal", "Elevated", "High", "High"]
    assert pd.isna(result[4])                       # no reading -> no category (pandas shows it as NaN)


def _patients(rows):
    cols = ["patient_id", "full_name", "date_of_birth", "gender", "phone", "email", "city",
            "blood_group", "insurance_id", "_source_file", "dq_warnings"]
    return pd.DataFrame(rows, columns=cols)


def test_clean_patients_removes_duplicates_and_standardises():
    row = ["P0001", " ravi kumar ", "27-Jan-1976", "male", "08692617964", "Ravi@Example.com",
           "Pune", "O+", "INS-1", "patients.csv", ""]
    df = clean_patients(_patients([row, row]))          # same row twice
    assert len(df) == 1
    p = df.iloc[0]
    assert p["full_name"] == "Ravi Kumar"
    assert p["gender"] == "M"
    assert p["phone"] == "+918692617964"
    assert p["email"] == "ravi@example.com"
    assert str(p["date_of_birth"].date()) == "1976-01-27"
    assert p["age_group"] == "40-59"


def test_lab_result_flag_compares_value_with_reference_range():
    df = pd.DataFrame({
        "result_id": ["L1", "L2", "L3"], "patient_id": ["P0001"] * 3, "test_name": ["TSH"] * 3,
        "value": ["0.2", "2.0", "6.5"], "unit": ["mIU/L"] * 3, "ref_low": ["0.4"] * 3,
        "ref_high": ["4.0"] * 3, "collected_on": ["2025-01-01"] * 3, "_source_file": ["x"] * 3,
    })
    assert clean_lab_results(df)["result_flag"].tolist() == ["LOW", "NORMAL", "HIGH"]
