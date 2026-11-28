"""Regression test: does the pipeline still produce exactly the same output as the saved "known good" run?

How it works
    1. Run extract -> validate -> transform -> protect PII on the committed raw data (no MongoDB needed).
    2. Summarise the protected output: row counts, columns, key value counts, and a fingerprint (hash)
       of the full contents.
    3. Compare with tests/expected_summary.json.

Any difference fails the test, even if every unit test passes. The raw data is reproducible
(fixed seeds and dates), and a fixed TEST salt is used, so the output is identical on every run.

If you change the pipeline ON PURPOSE, review the differences, then refresh the snapshot:
    PowerShell:  $env:UPDATE_SNAPSHOT="1"; pytest tests/test_regression.py; Remove-Item Env:UPDATE_SNAPSHOT
    Git Bash:    UPDATE_SNAPSHOT=1 pytest tests/test_regression.py
"""
import hashlib
import json
import os
from pathlib import Path

from extract import extract_all
from pii import known_pii_from, mask_all
from transform import transform_all
from validate import validate_all

SNAPSHOT = Path(__file__).parent / "expected_summary.json"


def summarise(protected: dict) -> dict:
    summary = {}
    for name, df in protected.items():
        content = df.drop(columns=["_source_file"]).astype(str).to_csv(index=False)
        summary[name] = {
            "rows": len(df),
            "columns": list(df.columns),
            "fingerprint": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }
    summary["patients"]["gender"] = protected["patients"]["gender"].value_counts().sort_index().to_dict()
    summary["patients"]["age_group"] = protected["patients"]["age_group"].value_counts().sort_index().to_dict()
    summary["appointments"]["bp_category"] = (protected["appointments"]["bp_category"]
                                              .fillna("none").value_counts().sort_index().to_dict())
    summary["lab_results"]["result_flag"] = protected["lab_results"]["result_flag"].value_counts().sort_index().to_dict()
    summary["notes"]["redacted_notes"] = int(protected["notes"]["note_text"].str.contains(r"\[(?:NAME|EMAIL|PHONE)\]").sum())
    return summary


def test_pipeline_output_matches_snapshot(monkeypatch):
    monkeypatch.setenv("PII_SALT", "fixed-test-salt")      # never the real secret, and always the same
    raw = extract_all()
    protected = mask_all(transform_all(validate_all(raw)), known_pii_from(raw["patients"]))
    actual = summarise(protected)

    if os.getenv("UPDATE_SNAPSHOT") == "1" or not SNAPSHOT.exists():
        SNAPSHOT.write_text(json.dumps(actual, indent=2), encoding="utf-8")

    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert actual == expected
