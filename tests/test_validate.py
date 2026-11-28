"""Unit tests for the validation step (src/validate.py)."""
import pandas as pd
from validate import parse_mixed_date, validate_appointments, validate_lab_results, validate_patients


def test_all_three_date_formats_are_understood():
    parsed = parse_mixed_date(pd.Series(["1976-01-27", "27/01/1976", "27-Jan-1976", "not a date"]))
    assert parsed[:3].dt.strftime("%Y-%m-%d").tolist() == ["1976-01-27"] * 3
    assert pd.isna(parsed[3])


def _patients(rows):
    cols = ["patient_id", "full_name", "date_of_birth", "gender", "phone", "email", "city",
            "blood_group", "insurance_id", "_source_file"]
    return pd.DataFrame(rows, columns=cols)


def test_future_birth_date_is_rejected_with_reason():
    df = _patients([
        ["P0001", "A", "1990-05-05", "M", "0123456789", "a@x.com", "Pune", "O+", "I1", "f"],
        ["P0002", "B", "2031-01-01", "F", "0123456789", "b@x.com", "Pune", "O+", "I2", "f"],
    ])
    valid, rejected = validate_patients(df)
    assert valid["patient_id"].tolist() == ["P0001"]
    assert rejected["reject_reason"].tolist() == ["date_of_birth in the future"]


def test_invalid_email_is_a_warning_not_a_rejection():
    df = _patients([["P0001", "A", "1990-05-05", "M", "0123456789", "aexample.com", "Pune", "O+", "I1", "f"]])
    valid, rejected = validate_patients(df)
    assert len(valid) == 1 and len(rejected) == 0          # the patient is kept...
    assert pd.isna(valid.iloc[0]["email"])                 # ...but the bad email is removed
    assert "invalid email removed" in valid.iloc[0]["dq_warnings"]


def test_appointment_for_unknown_patient_is_rejected():
    df = pd.DataFrame({"appointment_id": ["A1", "A2"], "patient_id": ["P0001", "P9999"],
                       "scheduled_at": ["2025-01-01T10:00:00"] * 2, "status": ["completed"] * 2,
                       "vitals_pulse": [70, 70]})
    valid, rejected = validate_appointments(df, valid_patient_ids={"P0001"})
    assert valid["appointment_id"].tolist() == ["A1"]
    assert rejected["reject_reason"].tolist() == ["unknown patient_id"]


def test_non_numeric_lab_value_is_rejected():
    df = pd.DataFrame({"result_id": ["L1", "L2"], "patient_id": ["P0001", "P0001"],
                       "value": ["5.2", "N/A"], "collected_on": ["2025-01-01"] * 2})
    valid, rejected = validate_lab_results(df, valid_patient_ids={"P0001"})
    assert valid["result_id"].tolist() == ["L1"]
    assert rejected["reject_reason"].tolist() == ["non-numeric value"]
