"""Extract step: read each source system's file into a pandas DataFrame.

One function per source, so a change in one source (e.g. XML -> API) only touches one function.
Everything is read as text (dtype=str): types are fixed deliberately in the transform step,
so pandas never silently changes values (e.g. dropping the leading 0 of a phone number).
"""
import json
import re
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")


def extract_patients(path=RAW / "patients.csv") -> pd.DataFrame:
    """Structured: CSV from the registration desk."""
    df = pd.read_csv(path, dtype=str)
    df["_source_file"] = Path(path).name
    return df


def extract_appointments(path=RAW / "appointments.json") -> pd.DataFrame:
    """Semi-structured: nested JSON from the booking app, flattened into columns."""
    with open(path, encoding="utf-8") as f:
        records = json.load(f)
    # {"doctor": {"name": "Dr. X"}}  ->  column "doctor_name"
    df = pd.json_normalize(records, sep="_")
    # Records with "vitals": null leave behind an empty "vitals" column; the real values are in vitals_*
    df = df.drop(columns=["vitals"], errors="ignore")
    df["_source_file"] = Path(path).name
    return df


def extract_lab_results(path=RAW / "lab_results.xml") -> pd.DataFrame:
    """Structured XML from the lab system. Each <result> element becomes one row."""
    df = pd.read_xml(path, xpath="//result", dtype=str)
    df = df.rename(columns={"id": "result_id"})
    df["_source_file"] = Path(path).name
    return df


# "NOTE 0001 | patient P0173 | 2025-10-02" on the first line, free text after it
NOTE_HEADER = re.compile(r"NOTE (\d+) \| patient (\S+) \| (\S+)\n(.*)", re.DOTALL)


def extract_notes(path=RAW / "doctor_notes.txt") -> pd.DataFrame:
    """Unstructured: free-text notes. Structure is created by splitting blocks and using a regex."""
    text = Path(path).read_text(encoding="utf-8")
    rows = []
    for block in text.strip().split("\n---\n"):
        match = NOTE_HEADER.match(block.strip())
        if match:
            note_no, patient_id, note_date, body = match.groups()
            rows.append({
                "note_id": f"N{note_no}",
                "patient_id": patient_id,
                "note_date": note_date,
                "note_text": body.strip(),
            })
    df = pd.DataFrame(rows)
    df["_source_file"] = Path(path).name
    return df


def extract_all() -> dict:
    """Read every source. Returns {name: DataFrame}."""
    return {
        "patients": extract_patients(),
        "appointments": extract_appointments(),
        "lab_results": extract_lab_results(),
        "notes": extract_notes(),
    }


if __name__ == "__main__":
    for name, df in extract_all().items():
        print(f"\n=== {name}: {len(df)} rows, {len(df.columns)} columns")
        print(list(df.columns))
        print(df.head(2).to_string())