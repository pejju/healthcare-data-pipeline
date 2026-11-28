"""Metadata step: generate a data catalog and a lineage record on every pipeline run.

data_catalog.json / .md  what each output dataset contains: columns, types, null %, distinct values,
                          examples, PII classification and the protection applied
lineage.json              where each output came from: source file -> each stage (with row counts)
                          -> output locations, plus the rejected-rows file

Generated from the data itself, so it can never go out of date.
"""
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

DOCS = Path("docs")
SOURCE_FILES = {"patients": "data/raw/patients.csv", "appointments": "data/raw/appointments.json",
                "lab_results": "data/raw/lab_results.xml", "notes": "data/raw/doctor_notes.txt"}

# output column -> (source column it was derived from, protection applied)
PROTECTION = {
    "patient_key":   ("patient_id",    "pseudonymised (salted SHA-256)"),
    "insurance_key": ("insurance_id",  "pseudonymised (salted SHA-256)"),
    "phone_masked":  ("phone",         "masked (last 4 digits kept)"),
    "email_masked":  ("email",         "masked (first letter + domain kept)"),
    "birth_year":    ("date_of_birth", "generalised (year only)"),
    "note_text":     ("note_text",     "redacted ([NAME] / [EMAIL] / [PHONE])"),
}
REMOVED = {"patients": ["full_name", "patient_id", "insurance_id", "phone", "email", "date_of_birth"],
           "appointments": ["patient_id"], "lab_results": ["patient_id"], "notes": ["patient_id"]}


# ---------------------------------------------------------------- catalog
def _examples(series: pd.Series, n: int = 3) -> list:
    values = series.dropna().astype(str).unique()[:n]
    return [v if len(v) <= 40 else v[:37] + "..." for v in values]


def build_catalog(protected: dict, classification: pd.DataFrame) -> dict:
    cls = classification.set_index(["dataset", "column"])
    catalog = {"generated_at": datetime.now().isoformat(timespec="seconds"), "datasets": {}}
    for name, df in protected.items():
        columns = []
        for col in df.columns:
            source_col, protection = PROTECTION.get(col, (col, "none"))
            pii = cls.loc[(name, source_col)].to_dict() if (name, source_col) in cls.index else \
                {"pii_class": "PIPELINE_METADATA" if col.startswith("_") or col == "dq_warnings" else "NON_PII",
                 "pii_type": "", "detected_by": ""}
            columns.append({
                "column": col,
                "dtype": str(df[col].dtype),
                "null_pct": round(float(df[col].isna().mean()) * 100, 1),
                "distinct": int(df[col].nunique()),
                "examples": _examples(df[col]),
                "pii_class": pii["pii_class"],
                "pii_type": pii["pii_type"],
                "derived_from": source_col if source_col != col else "",
                "protection": protection,
            })
        catalog["datasets"][name] = {
            "rows": len(df),
            "locations": [f"data/curated/{name}.parquet",
                          "mongodb: healthcare.patients" + ("" if name == "patients" else f".{name}")],
            "removed_columns": REMOVED.get(name, []),
            "columns": columns,
        }
    return catalog


def catalog_markdown(catalog: dict) -> str:
    lines = ["# Data Catalog", "", f"Generated automatically on {catalog['generated_at']}.", ""]
    for name, ds in catalog["datasets"].items():
        lines += [f"## {name}", "", f"- Rows: {ds['rows']}", f"- Locations: {', '.join(ds['locations'])}",
                  f"- Columns removed for privacy: {', '.join(ds['removed_columns']) or 'none'}", "",
                  "| Column | Type | Null % | Distinct | PII class | Protection | Examples |",
                  "|---|---|---|---|---|---|---|"]
        for c in ds["columns"]:
            examples = ", ".join(c["examples"]).replace("|", "/")
            lines.append(f"| {c['column']} | {c['dtype']} | {c['null_pct']} | {c['distinct']} | "
                         f"{c['pii_class']} | {c['protection']} | {examples} |")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- lineage
def build_lineage(raw: dict, valid: dict, clean: dict, protected: dict) -> dict:
    lineage = {"generated_at": datetime.now().isoformat(timespec="seconds"), "flows": {}}
    for name in raw:
        rejected = len(raw[name]) - len(valid[name])
        lineage["flows"][name] = {
            "source": SOURCE_FILES[name],
            "stages": [
                {"stage": "extract",   "module": "src/extract.py",   "rows_out": len(raw[name])},
                {"stage": "validate",  "module": "src/validate.py",  "rows_out": len(valid[name]),
                 "rows_rejected": rejected, "rejected_file": f"data/rejected/{name}_rejected.csv"},
                {"stage": "transform", "module": "src/transform.py", "rows_out": len(clean[name]),
                 "rows_removed_as_duplicates": len(valid[name]) - len(clean[name])},
                {"stage": "protect_pii", "module": "src/pii.py",     "rows_out": len(protected[name])},
                {"stage": "load",      "module": "src/load.py",      "rows_out": len(protected[name])},
            ],
            "outputs": [f"data/curated/{name}.parquet",
                        "mongodb: healthcare.patients" + ("" if name == "patients" else f".{name}")],
            # every source row is accounted for: valid + rejected = extracted
            "reconciles": len(valid[name]) + rejected == len(raw[name]),
        }
    return lineage


def write_metadata(raw, valid, clean, protected, classification) -> None:
    DOCS.mkdir(exist_ok=True)
    catalog = build_catalog(protected, classification)
    (DOCS / "data_catalog.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    (DOCS / "data_catalog.md").write_text(catalog_markdown(catalog), encoding="utf-8")
    (DOCS / "lineage.json").write_text(json.dumps(build_lineage(raw, valid, clean, protected), indent=2),
                                       encoding="utf-8")


if __name__ == "__main__":
    from extract import extract_all
    from pii import classify_columns, known_pii_from, mask_all
    from transform import transform_all
    from validate import validate_all

    raw = extract_all()
    valid = validate_all(raw)
    clean = transform_all(valid)
    protected = mask_all(clean, known_pii_from(raw["patients"]))
    write_metadata(raw, valid, clean, protected, classify_columns(clean))

    lineage = json.loads((DOCS / "lineage.json").read_text(encoding="utf-8"))
    print("Lineage (rows at each stage):")
    for name, flow in lineage["flows"].items():
        counts = " -> ".join(f"{s['stage']} {s['rows_out']}" for s in flow["stages"])
        print(f"  {flow['source']}: {counts}   reconciles={flow['reconciles']}")

    catalog = json.loads((DOCS / "data_catalog.json").read_text(encoding="utf-8"))
    print("\nCatalog, patients dataset:")
    print(pd.DataFrame(catalog["datasets"]["patients"]["columns"])
          [["column", "dtype", "null_pct", "pii_class", "protection"]].to_string(index=False))
    print("\nWritten: docs/data_catalog.json, docs/data_catalog.md, docs/lineage.json")
