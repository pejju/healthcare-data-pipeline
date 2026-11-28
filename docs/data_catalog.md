# Data Catalog

Generated automatically on 2026-11-28T20:57:42.

## patients

- Rows: 495
- Locations: data/curated/patients.parquet, mongodb: healthcare.patients
- Columns removed for privacy: full_name, patient_id, insurance_id, phone, email, date_of_birth

| Column | Type | Null % | Distinct | PII class | Protection | Examples |
|---|---|---|---|---|---|---|
| patient_key | object | 0.0 | 495 | DIRECT_IDENTIFIER | pseudonymised (salted SHA-256) | 96cb8b495c9cc67f, bcf3c72a5542c351, 6a1bbe572ce4e8b5 |
| gender | object | 0.0 | 2 | QUASI_IDENTIFIER | none | M, F |
| city | object | 0.0 | 246 | QUASI_IDENTIFIER | none | Kishanganj, Vijayawada, Nadiad |
| blood_group | object | 0.0 | 8 | SENSITIVE_HEALTH | none | A+, B-, A- |
| _source_file | object | 0.0 | 1 | PIPELINE_METADATA | none | patients.csv |
| dq_warnings | object | 0.0 | 3 | PIPELINE_METADATA | none | , missing phone, invalid email removed |
| age | Int64 | 0.0 | 90 | QUASI_IDENTIFIER | none | 3, 90, 84 |
| age_group | object | 0.0 | 4 | QUASI_IDENTIFIER | none | 0-17, 60+, 18-39 |
| insurance_key | object | 0.0 | 495 | DIRECT_IDENTIFIER | pseudonymised (salted SHA-256) | 58b34cb45b7924bc, debad2e93d696bde, 474a04ed7608c6d7 |
| phone_masked | object | 4.0 | 466 | DIRECT_IDENTIFIER | masked (last 4 digits kept) | +91XXXXXX6001, +91XXXXXX5534, +91XXXXXX7242 |
| email_masked | object | 3.0 | 77 | DIRECT_IDENTIFIER | masked (first letter + domain kept) | v****@example.net, c****@example.org, g****@example.org |
| birth_year | Int64 | 0.0 | 90 | QUASI_IDENTIFIER | generalised (year only) | 2022, 1935, 1941 |

## appointments

- Rows: 1461
- Locations: data/curated/appointments.parquet, mongodb: healthcare.patients.appointments
- Columns removed for privacy: patient_id

| Column | Type | Null % | Distinct | PII class | Protection | Examples |
|---|---|---|---|---|---|---|
| patient_key | object | 0.0 | 473 | DIRECT_IDENTIFIER | pseudonymised (salted SHA-256) | 20ef9cd56b4b069e, 2ac4d206d159ac72, c8e06734a420845a |
| appointment_id | object | 0.0 | 1461 | NON_PII | none | A00001, A00002, A00003 |
| scheduled_at | datetime64[ns] | 0.0 | 1461 | NON_PII | none | 2025-01-06 19:14:11, 2025-05-16 09:48:23, 2025-12-15 10:24:17 |
| status | object | 0.0 | 3 | NON_PII | none | completed, cancelled, no-show |
| doctor_doctor_id | object | 0.0 | 12 | NON_PII | none | D009, D012, D006 |
| doctor_name | object | 0.0 | 12 | NON_PII | none | Dr. Ayush Singhal, Dr. Nakul Chaudhry, Dr. Samar Mohan |
| doctor_department | object | 0.0 | 5 | NON_PII | none | Paediatrics, Cardiology, Orthopaedics |
| vitals_bp_systolic | Int64 | 43.7 | 81 | SENSITIVE_HEALTH | none | 166, 168, 174 |
| vitals_bp_diastolic | Int64 | 43.7 | 51 | SENSITIVE_HEALTH | none | 102, 87, 89 |
| vitals_pulse | Int64 | 43.7 | 66 | SENSITIVE_HEALTH | none | 100, 106, 101 |
| _source_file | object | 0.0 | 1 | PIPELINE_METADATA | none | appointments.json |
| dq_warnings | object | 0.0 | 2 | PIPELINE_METADATA | none | , completed visit without vitals |
| bp_category | object | 43.7 | 3 | SENSITIVE_HEALTH | none | High, Normal, Elevated |

## lab_results

- Rows: 1931
- Locations: data/curated/lab_results.parquet, mongodb: healthcare.patients.lab_results
- Columns removed for privacy: patient_id

| Column | Type | Null % | Distinct | PII class | Protection | Examples |
|---|---|---|---|---|---|---|
| patient_key | object | 0.0 | 485 | DIRECT_IDENTIFIER | pseudonymised (salted SHA-256) | 8753e25699fe7701, f8c17b9557df7154, b817c51167364dde |
| result_id | object | 0.0 | 1931 | NON_PII | none | L00001, L00002, L00003 |
| test_name | object | 0.0 | 5 | SENSITIVE_HEALTH | none | Creatinine, Total Cholesterol, TSH |
| value | float64 | 0.0 | 848 | SENSITIVE_HEALTH | none | 1.0, 118.3, 4.5 |
| unit | object | 0.0 | 3 | NON_PII | none | mg/dL, mIU/L, g/dL |
| ref_low | float64 | 0.0 | 5 | SENSITIVE_HEALTH | none | 0.6, 125.0, 0.4 |
| ref_high | float64 | 0.0 | 5 | SENSITIVE_HEALTH | none | 1.3, 200.0, 4.0 |
| collected_on | datetime64[ns] | 0.0 | 363 | NON_PII | none | 2025-11-28, 2025-02-04, 2025-05-02 |
| _source_file | object | 0.0 | 1 | PIPELINE_METADATA | none | lab_results.xml |
| result_flag | object | 0.0 | 3 | SENSITIVE_HEALTH | none | NORMAL, LOW, HIGH |

## notes

- Rows: 292
- Locations: data/curated/notes.parquet, mongodb: healthcare.patients.notes
- Columns removed for privacy: patient_id

| Column | Type | Null % | Distinct | PII class | Protection | Examples |
|---|---|---|---|---|---|---|
| patient_key | object | 0.0 | 223 | DIRECT_IDENTIFIER | pseudonymised (salted SHA-256) | 08631df1270b82bb, 24c651042ddaca5d, fe346b539d49dea9 |
| note_id | object | 0.0 | 292 | NON_PII | none | N0001, N0002, N0003 |
| note_date | datetime64[ns] | 0.0 | 201 | NON_PII | none | 2025-10-02, 2025-12-22, 2025-03-03 |
| note_text | object | 0.0 | 6 | DIRECT_IDENTIFIER | redacted ([NAME] / [EMAIL] / [PHONE]) | Mild fever and cough. Prescribed rest..., Patient [NAME] reported chest discomf..., Patient complains of persistent heada... |
| _source_file | object | 0.0 | 1 | PIPELINE_METADATA | none | doctor_notes.txt |
