# Healthcare Data Integration Pipeline

A Python ETL pipeline that brings together patient data from four hospital systems, each in a different format, validates and cleans it, **discovers and protects personal information (PII)**, and loads it into **Parquet** and **MongoDB**. A data catalog and lineage record are generated automatically on every run.

> All data is **synthetic** (generated with Faker). No real patient information is used anywhere.

---

## The problem

A hospital's patient data is scattered across systems that don't agree on formats:

| Source system | Format | Problems in the data |
|---|---|---|
| Registration desk | `patients.csv` | duplicate rows, 3 date formats, gender written 6 ways, invalid emails, missing phones, impossible birth dates |
| Booking app | `appointments.json` (nested) | appointments for patients who don't exist, missing vitals |
| Lab system | `lab_results.xml` | non-numeric values ("N/A"), results with no patient |
| Doctors' notes | `doctor_notes.txt` (free text) | names, phone numbers and emails written inside sentences |

The pipeline turns this into one clean, consistent, privacy-safe dataset, and records exactly what it did.

## Architecture

```
patients.csv ─────┐
appointments.json ┤                                              ┌─> data/curated/*.parquet
lab_results.xml ──┼─> extract ─> validate ─> transform ─> protect ┼─> MongoDB: healthcare.patients
doctor_notes.txt ─┘                │                        PII   └─> docs/data_catalog.md, lineage.json
                                   └─> data/rejected/*.csv (rows that failed, with the reason)

run_pipeline.sh  →  checks .env and MongoDB  →  src/run_pipeline.py (7 logged stages)  →  logs/
```

## What each stage does

| Stage | Module | What happens |
|---|---|---|
| **Extract** | `src/extract.py` | Reads CSV, nested JSON (flattened with `json_normalize`), XML (`read_xml` with XPath) and unstructured text (regex) into DataFrames. Everything is read as text so nothing is silently converted (e.g. leading zeros in phone numbers). |
| **Validate** | `src/validate.py` | Critical problems **reject** the row into `data/rejected/` with a `reject_reason`; minor problems are **kept and flagged** in `dq_warnings`. Child records are checked against valid patients (referential integrity). No row is ever dropped silently. |
| **Transform** | `src/transform.py` | Removes duplicates; standardises dates, gender codes and phone numbers (`+91XXXXXXXXXX`); fixes data types. Enriches with age and age group, blood-pressure category, and LOW / NORMAL / HIGH flags on lab results. |
| **Protect PII** | `src/pii.py` | **Discovers** PII by scanning column values and names, and classifies every column (direct identifier, quasi-identifier, sensitive health data, non-PII). Applies **pseudonymisation** (salted SHA-256), **masking**, **removal** and **generalisation**. **Redacts** names, phones and emails inside free text. A **leak check** then searches the output for any original PII; if anything is found, the pipeline stops before loading. |
| **Load** | `src/load.py` | Writes Parquet files (up to 4× smaller than the same data as CSV). Loads MongoDB with one document per patient, with appointments, lab results and notes embedded, using **idempotent upserts** and indexes. |
| **Catalog & lineage** | `src/catalog.py` | Generates a data catalog (types, null %, distinct values, PII class, protection applied) and a lineage record (row counts at every stage, and a check that every source row is accounted for). |

## Results (one run)

| Source | Extracted | Rejected | Duplicates removed | Loaded |
|---|---|---|---|---|
| patients | 520 | 5 | 20 | 495 |
| appointments | 1,500 | 39 | 0 | 1,461 |
| lab_results | 2,000 | 69 | 0 | 1,931 |
| notes | 300 | 8 | 0 | 292 |

- Rejected appointments, labs and notes include those belonging to the 5 rejected patients: rejection cascades through referential integrity.
- **0 PII values** remain in the output (verified by the leak check).
- See the generated [data catalog](docs/data_catalog.md) and [lineage](docs/lineage.json).

## Privacy design

| Data | Technique | Example |
|---|---|---|
| patient ID, insurance ID | pseudonymisation (salted hash) | `P0001` → `96cb8b495c9cc67f` |
| phone | masking | `+913218196001` → `+91XXXXXX6001` |
| email | masking | `virajtiwari@example.net` → `v****@example.net` |
| full name | removal | not in the output |
| date of birth | generalisation | `2022-01-10` → `2022` |
| doctors' notes | free-text redaction | `…call Kritika Rau on +911779717751` → `…call [NAME] on [PHONE]` |

The salt is read from `.env` (never committed). The same patient gets the same key in every table, so data still joins without exposing identity.

## Issues found and fixed during development

- **Non-reproducible test data.** "Now"-based dates in the generator changed the data on every run; fixed date ranges made it reproducible, which the regression test depends on.
- **PII leak.** The leak check found two malformed emails (no `@`) in doctors' notes that the email pattern missed. Fixed by adding dictionary-based redaction of known values alongside pattern matching.
- **Greedy regex.** A unit test showed the email pattern swallowed the full stop ending a sentence. Fixed the pattern.

## Testing

```bash
pytest -v
```

- **17 unit tests** for validation rules, cleaning, enrichment and every PII technique (including a guard for the leak above).
- **1 regression test** that runs the pipeline and compares row counts, value distributions and a fingerprint of the full output with a saved snapshot (`tests/expected_summary.json`), so any unexpected change in output fails.

## How to run

**Requirements:** Python 3.10+, MongoDB running on `localhost:27017`, Git Bash (on Windows) for the shell script.

```bash
python -m venv .venv
source .venv/Scripts/activate        # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                  # then set PII_SALT to a random value

./run_pipeline.sh                     # run the pipeline
./run_pipeline.sh --test              # run the tests first; the pipeline only runs if they pass
./run_pipeline.sh --generate          # regenerate the synthetic source data first
```

## Tech stack

Python · pandas · pyarrow (Parquet) · lxml (XML) · pymongo / MongoDB · Faker · pytest · Bash · Git

## Project structure

```
├── data/raw/              synthetic source files (CSV, JSON, XML, text)
├── docs/                  generated data catalog and lineage
├── src/
│   ├── generate_data.py   synthetic data with deliberate quality problems
│   ├── extract.py         read all four formats
│   ├── validate.py        reject or flag rows, quarantine rejects
│   ├── transform.py       clean and enrich
│   ├── pii.py             discover, classify, protect and leak-check PII
│   ├── load.py            Parquet and MongoDB
│   ├── catalog.py         data catalog and lineage
│   └── run_pipeline.py    runs every stage with logging
├── tests/                 unit and regression tests
├── run_pipeline.sh        one-command runner
└── .env.example           configuration template
```

## Limitations and next steps

- **Re-identification risk:** city, exact age and gender together can still single out a patient (246 cities for 495 patients). Next: generalise city to state and keep only age group, measured with k-anonymity.
- **Name detection** in free text uses the patient register. For unknown names, an NLP model (named-entity recognition, e.g. spaCy) would be needed.
- **Schemas** are enforced in code. Next: define them formally (JSON Schema or Apache Avro).
- Full-refresh loads only; a real feed would need incremental loading.
- Runs locally; next would be scheduling (cron or Airflow) and cloud storage.
