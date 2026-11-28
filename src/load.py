"""Load step: write the protected data to two destinations.

1. Parquet files (data/curated/)  -> for analytics: columnar, typed, compressed
2. MongoDB (healthcare.patients)  -> for applications: one document per patient,
                                     with appointments, lab results and notes embedded

Both loads are idempotent: re-running gives the same result, never duplicates.
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient, ReplaceOne

load_dotenv()
CURATED = Path("data/curated")
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "healthcare")


# ---------------------------------------------------------------- 1. Parquet
def write_parquet(datasets: dict) -> pd.DataFrame:
    """Write one Parquet file per dataset (overwritten each run). Returns a size comparison with CSV."""
    CURATED.mkdir(parents=True, exist_ok=True)
    sizes = []
    for name, df in datasets.items():
        parquet_path = CURATED / f"{name}.parquet"
        df.to_parquet(parquet_path, index=False)               # pyarrow engine, snappy compression
        csv_bytes = len(df.to_csv(index=False).encode("utf-8"))  # same data as CSV, for comparison only
        sizes.append({"dataset": name, "rows": len(df),
                      "csv_kb": round(csv_bytes / 1024, 1),
                      "parquet_kb": round(parquet_path.stat().st_size / 1024, 1)})
    return pd.DataFrame(sizes)


# ---------------------------------------------------------------- 2. MongoDB
def _to_records(df: pd.DataFrame, drop=()) -> list:
    """DataFrame -> list of dicts MongoDB can store (no NaN/NA, no numpy types)."""
    df = df.drop(columns=[c for c in drop if c in df.columns])
    records = []
    for row in df.to_dict("records"):
        clean = {}
        for key, value in row.items():
            if value is None or (not isinstance(value, (list, dict, str)) and pd.isna(value)):
                continue                                         # leave missing fields out of the document
            if isinstance(value, np.generic):
                value = value.item()                             # numpy int/float -> plain Python
            if isinstance(value, pd.Timestamp):
                value = value.to_pydatetime()
            clean[key] = value
        records.append(clean)
    return records


def build_patient_documents(datasets: dict) -> list:
    """One document per patient, with their appointments, lab results and notes embedded as arrays."""
    meta = ["_source_file"]
    children = {
        "appointments": datasets["appointments"].sort_values("scheduled_at"),
        "lab_results": datasets["lab_results"].sort_values("collected_on"),
        "notes": datasets["notes"].sort_values("note_date"),
    }
    grouped = {name: {key: _to_records(group, drop=meta + ["patient_key"])
                      for key, group in df.groupby("patient_key")}
               for name, df in children.items()}

    documents = []
    for patient in _to_records(datasets["patients"], drop=meta):
        key = patient.pop("patient_key")
        doc = {"_id": key, **patient}                            # patient_key becomes MongoDB's _id
        for name in children:
            doc[name] = grouped[name].get(key, [])
        documents.append(doc)
    return documents


def load_mongodb(datasets: dict, uri: str = MONGO_URI, db_name: str = MONGO_DB) -> dict:
    """Upsert every patient document (insert new, replace existing) and remove patients no longer present."""
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    collection = client[db_name]["patients"]
    documents = build_patient_documents(datasets)

    result = collection.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in documents])
    removed = collection.delete_many({"_id": {"$nin": [d["_id"] for d in documents]}}).deleted_count

    # indexes for the queries an application would run (the _id index exists automatically)
    collection.create_index([("age_group", ASCENDING)])
    collection.create_index([("lab_results.result_flag", ASCENDING)])
    collection.create_index([("appointments.doctor_department", ASCENDING)])

    summary = {"documents": collection.count_documents({}),
               "inserted": result.upserted_count, "replaced": result.modified_count,
               "unchanged": result.matched_count - result.modified_count, "removed": removed}
    client.close()
    return summary


if __name__ == "__main__":
    from extract import extract_all
    from pii import known_pii_from, mask_all
    from transform import transform_all
    from validate import validate_all

    raw = extract_all()
    protected = mask_all(transform_all(validate_all(raw)), known_pii_from(raw["patients"]))

    print("Parquet vs CSV size:")
    print(write_parquet(protected).to_string(index=False))

    print("\nMongoDB load:", load_mongodb(protected))
