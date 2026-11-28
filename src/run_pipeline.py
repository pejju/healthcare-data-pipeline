"""Run the whole pipeline once, in order, with logging and safety gates.

    extract -> validate -> transform -> protect PII -> leak check -> load -> catalog & lineage

Exit code 0 = success, 1 = failure (schedulers such as cron or Airflow use this to detect failures).
If the PII leak check finds anything, the run stops BEFORE loading: unprotected data never reaches
Parquet or MongoDB.
"""
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from catalog import write_metadata
from extract import extract_all
from load import load_mongodb, write_parquet
from pii import classify_columns, known_pii_from, leak_check, mask_all
from transform import transform_all
from validate import validate_all

LOGS = Path("logs")


def setup_logging() -> Path:
    LOGS.mkdir(exist_ok=True)
    log_file = LOGS / f"pipeline_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file, encoding="utf-8")],
    )
    return log_file


class Stage:
    """Context manager that logs the start, end and duration of a stage."""
    def __init__(self, number: int, name: str):
        self.label = f"[{number}/7] {name}"

    def __enter__(self):
        logging.info("%s ...", self.label)
        self.start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            logging.info("%s done in %.1fs", self.label, time.perf_counter() - self.start)


def main() -> int:
    log_file = setup_logging()
    logging.info("Healthcare data pipeline starting (log: %s)", log_file)
    started = time.perf_counter()
    try:
        with Stage(1, "extract"):
            raw = extract_all()
            for name, df in raw.items():
                logging.info("    %-13s %5d rows", name, len(df))

        with Stage(2, "validate"):
            valid = validate_all(raw)
            for name in raw:
                logging.info("    %-13s %5d valid, %3d rejected", name, len(valid[name]),
                             len(raw[name]) - len(valid[name]))

        with Stage(3, "transform"):
            clean = transform_all(valid)
            logging.info("    patients after de-duplication: %d", len(clean["patients"]))

        with Stage(4, "protect PII"):
            classification = classify_columns(clean)
            protected = mask_all(clean, known_pii_from(raw["patients"]))
            logging.info("    columns by class: %s", classification["pii_class"].value_counts().to_dict())

        with Stage(5, "PII leak check"):
            leaks = leak_check(protected, raw["patients"])
            if sum(leaks.values()) > 0:
                logging.error("    PII LEAK DETECTED %s - stopping before load", leaks)
                return 1
            logging.info("    no PII found in protected output")

        with Stage(6, "load"):
            sizes = write_parquet(protected)
            logging.info("    parquet: %d files, %.1f KB total", len(sizes), sizes["parquet_kb"].sum())
            logging.info("    mongodb: %s", load_mongodb(protected))

        with Stage(7, "catalog & lineage"):
            write_metadata(raw, valid, clean, protected, classification)
            logging.info("    docs/data_catalog.md, docs/lineage.json updated")

    except Exception:
        logging.exception("Pipeline FAILED")
        return 1

    logging.info("Pipeline finished successfully in %.1fs", time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
