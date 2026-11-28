"""Generate fake healthcare data in 4 formats, with deliberate data quality problems.

Output (in data/raw/):
    patients.csv        registration desk   (CSV)
    appointments.json   booking app         (nested JSON)
    lab_results.xml     lab system          (XML)
    doctor_notes.txt    doctors' notes      (unstructured text containing PII)

All data is fake (Faker). The seeds make it identical on every run.
"""
import json
import random
from datetime import date, datetime
from pathlib import Path
import xml.etree.ElementTree as ET

import pandas as pd
from faker import Faker

fake = Faker("en_IN")      # Indian names, phone numbers and cities
Faker.seed(42)             # same fake data on every run (needed for regression tests)
random.seed(42)

RAW = Path("data/raw")

# Fixed date range (not "now"), so the data is identical on every run and every day
START, END = date(2025, 1, 1), date(2025, 12, 31)

DEPARTMENTS = ["Cardiology", "General Medicine", "Orthopaedics", "Paediatrics", "Dermatology", "Neurology"]

# test name -> (unit, normal low, normal high, typical min, typical max)
LAB_TESTS = {
    "Haemoglobin":        ("g/dL",   12.0, 17.0,  8.0,  19.0),
    "Fasting Glucose":    ("mg/dL",  70.0, 100.0, 60.0, 220.0),
    "Total Cholesterol":  ("mg/dL", 125.0, 200.0, 110.0, 300.0),
    "Creatinine":         ("mg/dL",   0.6,  1.3,  0.4,   3.0),
    "TSH":                ("mIU/L",   0.4,  4.0,  0.1,   9.0),
}


def messy_date(d):
    """Write the same date in different formats, like different hospital systems do."""
    return random.choice([d.strftime("%Y-%m-%d"), d.strftime("%d/%m/%Y"), d.strftime("%d-%b-%Y")])


# ---------------------------------------------------------------- 1. patients.csv
def generate_patients(n=500):
    rows = []
    for i in range(1, n + 1):
        dob = fake.date_between(start_date=date(1935, 1, 1), end_date=date(2024, 12, 31))   # fixed range, not "age from today"
        rows.append({
            "patient_id": f"P{i:04d}",                    # P0001, P0002, ...
            "full_name": fake.name(),
            "date_of_birth": messy_date(dob),
            "gender": random.choice(["M", "Male", "male", "F", "Female", "female"]),
            "phone": fake.phone_number(),
            "email": fake.email(),
            "city": fake.city(),
            "blood_group": random.choice(["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]),
            "insurance_id": fake.bothify("INS-####-????").upper(),
        })
    df = pd.DataFrame(rows)

    # --- deliberate data quality problems ---
    bad_email = df.sample(15, random_state=1).index
    df.loc[bad_email, "email"] = df.loc[bad_email, "email"].str.replace("@", "", regex=False)  # invalid emails
    df.loc[df.sample(20, random_state=2).index, "phone"] = None                                # missing phones
    df.loc[df.sample(5, random_state=3).index, "date_of_birth"] = "2031-01-01"                 # impossible future DOB
    df = pd.concat([df, df.sample(20, random_state=4)])                                        # 20 exact duplicates
    return df


# ---------------------------------------------------------------- 2. appointments.json
def generate_appointments(patient_ids, n=1500):
    # a fixed pool of 12 doctors, so the same doctor appears on many appointments
    doctors = [
        {"doctor_id": f"D{i:03d}", "name": "Dr. " + fake.name(), "department": random.choice(DEPARTMENTS)}
        for i in range(1, 13)
    ]
    appointments = []
    for i in range(1, n + 1):
        appt = {
            "appointment_id": f"A{i:05d}",
            "patient_id": random.choice(patient_ids),
            "scheduled_at": fake.date_time_between(start_date=datetime(2025, 1, 1), end_date=datetime(2025, 12, 31, 23, 59)).isoformat(),
            "status": random.choice(["completed", "completed", "completed", "cancelled", "no-show"]),
            "doctor": random.choice(doctors),                 # nested object
            "vitals": {                                       # nested object
                "bp_systolic": random.randint(95, 175),
                "bp_diastolic": random.randint(60, 110),
                "pulse": random.randint(55, 120),
            },
        }
        if appt["status"] != "completed":
            appt["vitals"] = None                             # no vitals if the visit didn't happen
        appointments.append(appt)

    # --- deliberate data quality problems ---
    for appt in random.sample(appointments, 30):
        appt["patient_id"] = "P9999"                          # patient that doesn't exist (orphan)
    for appt in random.sample(appointments, 25):
        appt["vitals"] = None                                 # vitals missing even for some completed visits
    return appointments


# ---------------------------------------------------------------- 3. lab_results.xml
def generate_lab_results(patient_ids, n=2000):
    root = ET.Element("lab_results", system="LabSys v2")
    for i in range(1, n + 1):
        test = random.choice(list(LAB_TESTS))
        unit, ref_low, ref_high, vmin, vmax = LAB_TESTS[test]
        value = str(round(random.uniform(vmin, vmax), 1))
        patient_id = random.choice(patient_ids)

        # --- deliberate data quality problems ---
        if random.random() < 0.02:
            value = "N/A"                                     # value not recorded
        if random.random() < 0.01:
            patient_id = ""                                   # missing patient reference

        r = ET.SubElement(root, "result", id=f"L{i:05d}")
        ET.SubElement(r, "patient_id").text = patient_id
        ET.SubElement(r, "test_name").text = test
        ET.SubElement(r, "value").text = value
        ET.SubElement(r, "unit").text = unit
        ET.SubElement(r, "ref_low").text = str(ref_low)
        ET.SubElement(r, "ref_high").text = str(ref_high)
        ET.SubElement(r, "collected_on").text = fake.date_between(start_date=START, end_date=END).isoformat()
    return ET.ElementTree(root)


# ---------------------------------------------------------------- 4. doctor_notes.txt
def generate_notes(patients_df, n=300):
    templates = [
        "Patient {name} reported chest discomfort for 3 days. Advised ECG and follow-up. Contact: {phone}.",
        "{name} came in for a routine check-up. Vitals normal. Results will be emailed to {email}.",
        "Follow-up call scheduled with {name} on {phone} to discuss lab results.",
        "Patient complains of persistent headaches. Referred to Neurology. Family contact {phone}.",
        "{name} requested a copy of the prescription. Sent to {email}. No further concerns.",
        "Mild fever and cough. Prescribed rest and fluids. Review in one week.",
    ]
    patients = patients_df.drop_duplicates("patient_id").to_dict("records")
    blocks = []
    for i in range(1, n + 1):
        p = random.choice(patients)
        text = random.choice(templates).format(
            name=p["full_name"], phone=p["phone"] or fake.phone_number(), email=p["email"]
        )
        note_date = fake.date_between(start_date=START, end_date=END).isoformat()
        blocks.append(f"NOTE {i:04d} | patient {p['patient_id']} | {note_date}\n{text}")
    return "\n---\n".join(blocks) + "\n"


# ---------------------------------------------------------------- main
if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)

    patients = generate_patients()
    patients.to_csv(RAW / "patients.csv", index=False)
    print("patients.csv:", len(patients), "rows")

    ids = sorted(patients["patient_id"].unique())

    appointments = generate_appointments(ids)
    with open(RAW / "appointments.json", "w", encoding="utf-8") as f:
        json.dump(appointments, f, indent=2)
    print("appointments.json:", len(appointments), "appointments")

    tree = generate_lab_results(ids)
    ET.indent(tree)                                           # pretty-print the XML
    tree.write(RAW / "lab_results.xml", encoding="utf-8", xml_declaration=True)
    print("lab_results.xml:", len(tree.getroot()), "results")

    notes = generate_notes(patients)
    (RAW / "doctor_notes.txt").write_text(notes, encoding="utf-8")
    print("doctor_notes.txt:", notes.count("NOTE "), "notes")