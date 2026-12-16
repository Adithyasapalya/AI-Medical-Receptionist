"""SQLite persistence and multi-department Harborview Hospital seed catalog."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator

from .config import settings


CAMPUSES = [
    {
        "campus_id": "main",
        "name": "Harborview Medical Center — Main Campus",
        "address": "420 Harborview Ave, Suite 100, Bayside, CA",
        "hours": "Mon–Fri 07:30 AM – 07:00 PM | Sat 08:30 AM – 03:00 PM | 24/7 Emergency & Trauma",
        "parking": "90-minute validated garage parking (Level B1/B2)",
    },
    {
        "campus_id": "northside",
        "name": "Harborview Northside Specialty Annex",
        "address": "118 Cedar Ridge Rd, Suite 2B, Bayside, CA",
        "hours": "Mon–Sat 08:00 AM – 05:00 PM | Sun Closed",
        "parking": "Free surface lot in front of Building B",
    },
]

TREATMENTS = [
    # General & Family Medicine
    {
        "treatment_id": "routine_checkup",
        "department": "General & Family Medicine",
        "label": "Routine Health Checkup",
        "duration_min": 20,
        "fee_estimate": "$95 (covered by most PPO/HMO plans)",
        "prep_note": "Bring photo ID, insurance card, and current medication list. Arrive 10 minutes early.",
        "requires_approval": False,
        "keywords": "checkup,annual physical,general doctor,primary care,fever,cold,cough,flu,headache,fatigue,wellness",
    },
    {
        "treatment_id": "new_patient_intake",
        "department": "General & Family Medicine",
        "label": "New Patient Registration & Intake",
        "duration_min": 25,
        "fee_estimate": "$120",
        "prep_note": "Arrive 15 minutes early with ID, insurance details, and prior medical summary. Early slots before 9:00 AM require staff approval.",
        "requires_approval": True,
        "keywords": "new patient,first visit,register,registration,intake",
    },
    {
        "treatment_id": "follow_up",
        "department": "General & Family Medicine",
        "label": "Follow-Up Consultation",
        "duration_min": 20,
        "fee_estimate": "$80",
        "prep_note": "Confirm prior doctor if continuing care; arrive 10 minutes early.",
        "requires_approval": False,
        "keywords": "follow up,followup,recheck,review visit,second visit",
    },
    {
        "treatment_id": "rx_renewal_admin",
        "department": "General & Family Medicine",
        "label": "Prescription Renewal Admin",
        "duration_min": 15,
        "fee_estimate": "$45",
        "prep_note": "Bring pharmacy name, address, and bottle/prescription label. Reception cannot alter medication dosages.",
        "requires_approval": False,
        "keywords": "prescription,refill,renewal,medicine refill,rx",
    },
    # Cardiology
    {
        "treatment_id": "cardiac_consult",
        "department": "Cardiology",
        "label": "Cardiology Consultation",
        "duration_min": 30,
        "fee_estimate": "$185",
        "prep_note": "Bring recent blood pressure log, ECGs, and list of heart medications. Note: chest pain or shortness of breath right now requires Emergency Care.",
        "requires_approval": False,
        "keywords": "cardiologist,cardiology,heart checkup,palpitations,blood pressure,hypertension,cholesterol",
    },
    {
        "treatment_id": "ecg_echo",
        "department": "Cardiology",
        "label": "ECG & Echocardiogram",
        "duration_min": 30,
        "fee_estimate": "$210",
        "prep_note": "Avoid caffeine and nicotine for 4 hours prior. Wear comfortable two-piece clothing.",
        "requires_approval": False,
        "keywords": "ecg,ekg,echocardiogram,echo,heart scan,electrocardiogram",
    },
    {
        "treatment_id": "cardiac_stress_test",
        "department": "Cardiology",
        "label": "Cardiac Treadmill Stress Test",
        "duration_min": 45,
        "fee_estimate": "$290",
        "prep_note": "Fast for 3 hours prior (water allowed), wear running shoes, and confirm beta-blocker instructions with front desk. Requires staff/referral approval.",
        "requires_approval": True,
        "keywords": "stress test,treadmill test,cardiac stress",
    },
    # Dermatology
    {
        "treatment_id": "skin_screening",
        "department": "Dermatology",
        "label": "Full Skin & Mole Screening",
        "duration_min": 25,
        "fee_estimate": "$150",
        "prep_note": "Do not apply heavy makeup, nail polish, or thick creams on the day of your skin exam.",
        "requires_approval": False,
        "keywords": "mole,skin check,skin cancer,screening,dermatology screening",
    },
    {
        "treatment_id": "derm_consult",
        "department": "Dermatology",
        "label": "Dermatology Rash / Acne Consultation",
        "duration_min": 20,
        "fee_estimate": "$135",
        "prep_note": "Bring a list or photos of skincare products and topical creams you currently use.",
        "requires_approval": False,
        "keywords": "dermatologist,skin,rash,acne,eczema,psoriasis,allergy skin,hair fall,hair loss",
    },
    # Orthopedics
    {
        "treatment_id": "ortho_consult",
        "department": "Orthopedics & Sports Medicine",
        "label": "Orthopedic & Joint Consultation",
        "duration_min": 30,
        "fee_estimate": "$165",
        "prep_note": "Bring any prior X-ray/MRI CDs or reports. Wear loose clothing exposing the affected joint.",
        "requires_approval": False,
        "keywords": "orthopedic,ortho,knee pain,back pain,shoulder,joint,sprain,sports injury,bone,ankle,hip,neck pain",
    },
    {
        "treatment_id": "ortho_followup",
        "department": "Orthopedics & Sports Medicine",
        "label": "Fracture & Post-Op Follow-Up",
        "duration_min": 20,
        "fee_estimate": "$110",
        "prep_note": "Bring discharge summary and brace/sling if issued.",
        "requires_approval": False,
        "keywords": "fracture,cast,post op,cast removal,ortho follow up",
    },
    # Pediatrics
    {
        "treatment_id": "pediatric_checkup",
        "department": "Pediatrics",
        "label": "Pediatric Wellness & Sick Visit",
        "duration_min": 25,
        "fee_estimate": "$115",
        "prep_note": "Bring child immunization booklet and parent/guardian photo ID.",
        "requires_approval": False,
        "keywords": "pediatric,pediatrician,child,kid,baby,toddler,infant,son,daughter,school physical",
    },
    {
        "treatment_id": "immunization_visit",
        "department": "Pediatrics",
        "label": "Immunization & Vaccine Clinic",
        "duration_min": 20,
        "fee_estimate": "$65 + vaccine cost",
        "prep_note": "Bring school/travel/work immunization record form if a signature is required.",
        "requires_approval": False,
        "keywords": "vaccine,vaccination,immunization,flu shot,booster,tetanus",
    },
    # Dental Care
    {
        "treatment_id": "dental_exam_cleaning",
        "department": "Dental Care",
        "label": "Comprehensive Dental Exam & Cleaning",
        "duration_min": 40,
        "fee_estimate": "$130",
        "prep_note": "Brush lightly before arrival; inform reception if you require antibiotic pre-medication.",
        "requires_approval": False,
        "keywords": "dentist,dental,cleaning,teeth,checkup dental,scaling,hygiene",
    },
    {
        "treatment_id": "dental_urgent",
        "department": "Dental Care",
        "label": "Urgent Toothache / Filling Assessment",
        "duration_min": 25,
        "fee_estimate": "$110",
        "prep_note": "Avoid aspirin directly on gums; bring a list of pain relievers already taken today.",
        "requires_approval": False,
        "keywords": "toothache,tooth pain,cavity,broken tooth,crown,root canal,wisdom tooth,gum pain",
    },
    # Diagnostics & Lab
    {
        "treatment_id": "fasting_blood_panel",
        "department": "Diagnostics & Lab",
        "label": "Fasting Blood Panel & Metabolic Lab",
        "duration_min": 15,
        "fee_estimate": "$75",
        "prep_note": "Fast for 8–12 hours prior (no food, coffee, or juice; plain water is encouraged).",
        "requires_approval": False,
        "keywords": "blood test,lab,blood work,cbc,thyroid,sugar test,cholesterol test,hba1c,diagnostic",
    },
    {
        "treatment_id": "ultrasound_scan",
        "department": "Diagnostics & Lab",
        "label": "Diagnostic Ultrasound Scan",
        "duration_min": 30,
        "fee_estimate": "$180",
        "prep_note": "Abdominal scan: fast 6 hours prior. Pelvic scan: drink 32 oz of water 1 hour before and do not empty bladder.",
        "requires_approval": False,
        "keywords": "ultrasound,sonography,usg,scan abdominal,pelvic scan",
    },
    {
        "treatment_id": "mri_ct_imaging",
        "department": "Diagnostics & Lab",
        "label": "MRI / CT Diagnostic Imaging",
        "duration_min": 45,
        "fee_estimate": "$420",
        "prep_note": "Remove all metallic jewelry/watches. Staff approval & pacemaker/implant safety screening required before confirmation.",
        "requires_approval": True,
        "keywords": "mri,ct scan,cat scan,radiology,brain scan,spine mri,knee mri",
    },
    # Physiotherapy & Rehab
    {
        "treatment_id": "physio_assessment",
        "department": "Physiotherapy & Rehab",
        "label": "Initial Physiotherapy Assessment",
        "duration_min": 45,
        "fee_estimate": "$125",
        "prep_note": "Wear comfortable athletic clothing and sneakers; bring surgical/imaging notes if applicable.",
        "requires_approval": False,
        "keywords": "physiotherapy,physio,physical therapy,rehab,mobility,stiffness,rehabilitation",
    },
    {
        "treatment_id": "physio_session",
        "department": "Physiotherapy & Rehab",
        "label": "Rehab & Mobility Therapy Session",
        "duration_min": 40,
        "fee_estimate": "$95",
        "prep_note": "Wear athletic attire and arrive 10 minutes early for warm-up setup.",
        "requires_approval": False,
        "keywords": "physio session,therapy session,exercise therapy,posture rehab",
    },
]

DOCTORS = [
    {
        "doctor_id": "doc-lin",
        "name": "Dr. Maya Lin",
        "department": "General & Family Medicine",
        "specialty": "Family Medicine",
        "campus": "Harborview Medical Center — Main Campus",
        "room": "Waterfront Room 201",
        "languages": "English, Mandarin",
        "bio": "14 years in comprehensive primary and preventive family care.",
        "delay_minutes": 0,
        "eligible_treatments": ["routine_checkup", "new_patient_intake", "follow_up", "rx_renewal_admin"],
    },
    {
        "doctor_id": "doc-mehta",
        "name": "Dr. Arjun Mehta",
        "department": "General & Family Medicine",
        "specialty": "Preventive & Chronic Care",
        "campus": "Harborview Medical Center — Main Campus",
        "room": "Waterfront Room 207",
        "languages": "English, Hindi",
        "bio": "Specialist in chronic disease management, metabolic prevention, and adult wellness.",
        "delay_minutes": 0,
        "eligible_treatments": ["routine_checkup", "follow_up", "rx_renewal_admin", "immunization_visit"],
    },
    {
        "doctor_id": "doc-okafor",
        "name": "Dr. Samuel Okafor",
        "department": "Cardiology",
        "specialty": "Interventional & Preventive Cardiology",
        "campus": "Harborview Medical Center — Main Campus",
        "room": "Cardiac Wing Room 304",
        "languages": "English",
        "bio": "16 years treating hypertension, arrhythmia, and preventive heart diagnostics.",
        "delay_minutes": 15,
        "eligible_treatments": ["cardiac_consult", "ecg_echo", "cardiac_stress_test", "follow_up"],
    },
    {
        "doctor_id": "doc-patel",
        "name": "Dr. Kavya Patel",
        "department": "Cardiology",
        "specialty": "Non-Invasive Cardiology",
        "campus": "Harborview Northside Specialty Annex",
        "room": "Northside Suite 210",
        "languages": "English, Hindi, Gujarati",
        "bio": "Focuses on echocardiography, women's heart health, and outpatient cardiac screening.",
        "delay_minutes": 0,
        "eligible_treatments": ["cardiac_consult", "ecg_echo", "cardiac_stress_test"],
    },
    {
        "doctor_id": "doc-chen",
        "name": "Dr. Sophia Chen",
        "department": "Dermatology",
        "specialty": "Clinical & Diagnostic Dermatology",
        "campus": "Harborview Northside Specialty Annex",
        "room": "Northside Suite 105",
        "languages": "English, Cantonese",
        "bio": "Board-certified dermatologist specializing in dermoscopy, eczema, and acne care.",
        "delay_minutes": 0,
        "eligible_treatments": ["skin_screening", "derm_consult", "follow_up"],
    },
    {
        "doctor_id": "doc-carter",
        "name": "Dr. Liam Carter",
        "department": "Orthopedics & Sports Medicine",
        "specialty": "Orthopedic & Joint Specialist",
        "campus": "Harborview Medical Center — Main Campus",
        "room": "Ortho Pavilion Room 112",
        "languages": "English, Spanish",
        "bio": "Sports injury specialist covering knee, shoulder, spine, and fracture recovery.",
        "delay_minutes": 0,
        "eligible_treatments": ["ortho_consult", "ortho_followup", "follow_up"],
    },
    {
        "doctor_id": "doc-rostova",
        "name": "Dr. Elena Rostova",
        "department": "Pediatrics",
        "specialty": "Pediatrics & Youth Care",
        "campus": "Harborview Medical Center — Main Campus",
        "room": "Waterfront Room 108",
        "languages": "English, Russian",
        "bio": "12 years caring for infants, children, and adolescents with gentle family-centered care.",
        "delay_minutes": 0,
        "eligible_treatments": ["pediatric_checkup", "immunization_visit", "new_patient_intake", "follow_up"],
    },
    {
        "doctor_id": "doc-fernandez",
        "name": "Dr. Marco Fernandez",
        "department": "Dental Care",
        "specialty": "General & Restorative Dentistry",
        "campus": "Harborview Northside Specialty Annex",
        "room": "Dental Bay 102",
        "languages": "English, Spanish",
        "bio": "Gentle preventive dentistry, restorative care, and urgent dental pain relief.",
        "delay_minutes": 0,
        "eligible_treatments": ["dental_exam_cleaning", "dental_urgent"],
    },
    {
        "doctor_id": "doc-nair",
        "name": "Dr. Vikram Nair",
        "department": "Diagnostics & Lab",
        "specialty": "Diagnostic Radiology & Pathology",
        "campus": "Harborview Medical Center — Main Campus",
        "room": "Imaging & Lab Suite B1",
        "languages": "English, Malayalam, Hindi",
        "bio": "Leads rapid outpatient diagnostics, ultrasound imaging, and MRI/CT coordination.",
        "delay_minutes": 0,
        "eligible_treatments": ["fasting_blood_panel", "ultrasound_scan", "mri_ct_imaging"],
    },
    {
        "doctor_id": "doc-kim",
        "name": "Dr. Hannah Kim",
        "department": "Physiotherapy & Rehab",
        "specialty": "Musculoskeletal Physiotherapy",
        "campus": "Harborview Northside Specialty Annex",
        "room": "Rehab Studio 118",
        "languages": "English, Korean",
        "bio": "Orthopedic rehabilitation, posture restoration, and post-surgical mobility plans.",
        "delay_minutes": 0,
        "eligible_treatments": ["physio_assessment", "physio_session"],
    },
]


def get_connection() -> sqlite3.Connection:
    db_path = Path(settings.database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if missing and seed multi-department hospital catalog & slots."""
    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS hospital_doctors (
                doctor_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT NOT NULL,
                specialty TEXT NOT NULL,
                campus TEXT NOT NULL,
                room TEXT NOT NULL,
                languages TEXT NOT NULL,
                bio TEXT NOT NULL,
                delay_minutes INTEGER NOT NULL DEFAULT 0,
                eligible_treatments_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hospital_treatments (
                treatment_id TEXT PRIMARY KEY,
                department TEXT NOT NULL,
                label TEXT NOT NULL,
                duration_min INTEGER NOT NULL,
                fee_estimate TEXT NOT NULL,
                prep_note TEXT NOT NULL,
                requires_approval INTEGER NOT NULL DEFAULT 0,
                keywords TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hospital_availability_slots (
                slot_id TEXT PRIMARY KEY,
                doctor_id TEXT NOT NULL,
                treatment_id TEXT NOT NULL,
                slot_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                campus TEXT NOT NULL,
                room TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'available',
                requires_staff_approval INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS hospital_appointments (
                appointment_ref TEXT PRIMARY KEY,
                patient_ref TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                patient_phone TEXT NOT NULL,
                patient_email TEXT DEFAULT '',
                doctor_id TEXT NOT NULL,
                treatment_id TEXT NOT NULL,
                slot_id TEXT NOT NULL,
                slot_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                campus TEXT NOT NULL,
                room TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'confirmed',
                prep_note TEXT DEFAULT '',
                previsit_completed INTEGER NOT NULL DEFAULT 0,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hospital_handoffs (
                handoff_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                patient_ref TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                reason TEXT NOT NULL,
                urgency TEXT NOT NULL,
                summary TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                assigned_staff TEXT NOT NULL DEFAULT 'Front Desk Pool',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hospital_queue_events (
                event_id TEXT PRIMARY KEY,
                token TEXT NOT NULL,
                appointment_ref TEXT,
                patient_name TEXT NOT NULL,
                doctor_id TEXT NOT NULL,
                campus TEXT NOT NULL,
                room TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting',
                estimated_wait_min INTEGER NOT NULL DEFAULT 10,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS hospital_interaction_outcomes (
                trace_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                intent TEXT NOT NULL,
                outcome TEXT NOT NULL,
                policy_decision TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS previsit_intakes (
                appointment_ref TEXT PRIMARY KEY,
                allergies TEXT NOT NULL,
                current_medications TEXT NOT NULL,
                has_metal_implants INTEGER NOT NULL DEFAULT 0,
                fasting_confirmed INTEGER NOT NULL DEFAULT 0,
                consent_signed INTEGER NOT NULL DEFAULT 1,
                insurance_provider TEXT NOT NULL,
                emergency_contact TEXT DEFAULT '',
                submitted_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_sessions (
                session_id TEXT PRIMARY KEY,
                patient_ref TEXT NOT NULL,
                patient_name TEXT DEFAULT '',
                patient_phone TEXT DEFAULT '',
                channel TEXT DEFAULT 'web_chat',
                human_takeover INTEGER NOT NULL DEFAULT 0,
                context_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            """
        )

        existing_docs = conn.execute("SELECT COUNT(*) FROM hospital_doctors").fetchone()[0]
        if existing_docs == 0:
            for d in DOCTORS:
                conn.execute(
                    """
                    INSERT INTO hospital_doctors
                    (doctor_id, name, department, specialty, campus, room, languages, bio, delay_minutes, eligible_treatments_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        d["doctor_id"],
                        d["name"],
                        d["department"],
                        d["specialty"],
                        d["campus"],
                        d["room"],
                        d["languages"],
                        d["bio"],
                        d["delay_minutes"],
                        json.dumps(d["eligible_treatments"]),
                    ),
                )

        existing_treatments = conn.execute("SELECT COUNT(*) FROM hospital_treatments").fetchone()[0]
        if existing_treatments == 0:
            for t in TREATMENTS:
                conn.execute(
                    """
                    INSERT INTO hospital_treatments
                    (treatment_id, department, label, duration_min, fee_estimate, prep_note, requires_approval, keywords)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        t["treatment_id"],
                        t["department"],
                        t["label"],
                        t["duration_min"],
                        t["fee_estimate"],
                        t["prep_note"],
                        1 if t["requires_approval"] else 0,
                        t["keywords"],
                    ),
                )

        existing_slots = conn.execute("SELECT COUNT(*) FROM hospital_availability_slots").fetchone()[0]
        if existing_slots == 0:
            for s in generate_seed_slots():
                conn.execute(
                    """
                    INSERT INTO hospital_availability_slots
                    (slot_id, doctor_id, treatment_id, slot_date, start_time, end_time, campus, room, status, requires_staff_approval)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'available', ?)
                    """,
                    (
                        s["slot_id"],
                        s["doctor_id"],
                        s["treatment_id"],
                        s["slot_date"],
                        s["start_time"],
                        s["end_time"],
                        s["campus"],
                        s["room"],
                        1 if s["requires_staff_approval"] else 0,
                    ),
                )


def generate_slots_for_date(slot_date: datetime.date, id_prefix: str = "date") -> list[dict]:  # type: ignore[name-defined]
    """Generate deterministic morning, afternoon, and evening slots for a given clinic date."""
    if slot_date.weekday() == 6:
        return []
    treatment_map = {t["treatment_id"]: t for t in TREATMENTS}
    time_windows = ["08:30", "09:30", "10:30", "11:30", "13:30", "14:30", "15:30", "16:30", "17:30"]
    date_str = slot_date.isoformat()
    date_compact = slot_date.strftime("%Y%m%d")
    day_offset = (slot_date - datetime(2026, 12, 15).date()).days
    slots: list[dict] = []

    seq = 100
    for doc_idx, doc in enumerate(DOCTORS):
        eligible = doc["eligible_treatments"]
        for w_idx, start_hm in enumerate(time_windows):
            if (day_offset + doc_idx + w_idx) % 2 != 0:
                continue
            if slot_date.weekday() == 5 and start_hm >= "15:00":
                continue
            if "Northside" in doc["campus"] and start_hm >= "17:00":
                continue

            t_id = eligible[(day_offset + w_idx) % len(eligible)]
            t_info = treatment_map[t_id]
            duration = t_info["duration_min"]
            start_dt = datetime.strptime(f"{date_str} {start_hm}", "%Y-%m-%d %H:%M")
            end_dt = start_dt + timedelta(minutes=duration)

            needs_approval = bool(t_info["requires_approval"])
            if t_id == "new_patient_intake" and start_hm >= "09:00":
                needs_approval = False

            seq += 1
            slot_id = f"SLT-{date_compact}-{seq}" if id_prefix == "date" else f"SLT-{seq}"
            slots.append(
                {
                    "slot_id": slot_id,
                    "doctor_id": doc["doctor_id"],
                    "treatment_id": t_id,
                    "slot_date": date_str,
                    "start_time": start_hm,
                    "end_time": end_dt.strftime("%H:%M"),
                    "campus": doc["campus"],
                    "room": doc["room"],
                    "status": "available",
                    "requires_staff_approval": needs_approval,
                }
            )
    return slots


def generate_seed_slots() -> list[dict]:
    """Generate initial 10-day seed slots for database/Datalake bootstrap."""
    treatment_map = {t["treatment_id"]: t for t in TREATMENTS}
    today = datetime.now().date()
    time_windows = ["08:30", "09:30", "10:30", "11:30", "13:30", "14:30", "15:30", "16:30", "17:30"]
    slots: list[dict] = []

    slot_counter = 100
    for day_offset in range(0, 10):
        slot_date = today + timedelta(days=day_offset)
        if slot_date.weekday() == 6:
            continue
        date_str = slot_date.isoformat()

        for doc_idx, doc in enumerate(DOCTORS):
            eligible = doc["eligible_treatments"]
            for w_idx, start_hm in enumerate(time_windows):
                if (day_offset + doc_idx + w_idx) % 2 != 0:
                    continue
                if slot_date.weekday() == 5 and start_hm >= "15:00":
                    continue
                if "Northside" in doc["campus"] and start_hm >= "17:00":
                    continue

                t_id = eligible[(day_offset + w_idx) % len(eligible)]
                t_info = treatment_map[t_id]
                duration = t_info["duration_min"]
                start_dt = datetime.strptime(f"{date_str} {start_hm}", "%Y-%m-%d %H:%M")
                end_dt = start_dt + timedelta(minutes=duration)

                needs_approval = bool(t_info["requires_approval"])
                if t_id == "new_patient_intake" and start_hm >= "09:00":
                    needs_approval = False

                slot_counter += 1
                slots.append(
                    {
                        "slot_id": f"SLT-{slot_counter}",
                        "doctor_id": doc["doctor_id"],
                        "treatment_id": t_id,
                        "slot_date": date_str,
                        "start_time": start_hm,
                        "end_time": end_dt.strftime("%H:%M"),
                        "campus": doc["campus"],
                        "room": doc["room"],
                        "status": "available",
                        "requires_staff_approval": needs_approval,
                    }
                )
    return slots
