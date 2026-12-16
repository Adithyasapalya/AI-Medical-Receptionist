"""Core hospital scheduling, triage matching, queue tokens, and staff handoff operations."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from .database import CAMPUSES, generate_slots_for_date
from .google_calendar import build_google_calendar_url
from .models import (
    AppointmentCard,
    HandoffCard,
    QueueTicketCard,
    SlotOption,
)
from .store import get_store


EMERGENCY_PATTERNS = [
    r"\bchest pain\b",
    r"\bpressure in (my )?chest\b",
    r"\bshort(ness)? of breath\b",
    r"\bcan'?t breathe\b",
    r"\bdifficulty breathing\b",
    r"\bsevere bleeding\b",
    r"\buncontrolled bleeding\b",
    r"\bunconscious\b",
    r"\bpassed out\b",
    r"\bfainting\b",
    r"\bstroke\b",
    r"\bslurred speech\b",
    r"\bface drooping\b",
    r"\bseizure\b",
    r"\banaphylaxis\b",
    r"\bsuicid(e|al)\b",
    r"\boverdose\b",
    r"\bsevere trauma\b",
    r"\bheart attack\b",
]

CLINICAL_ADVICE_PATTERNS = [
    r"\bdiagnose\b",
    r"\bwhat disease\b",
    r"\bdo i have\b",
    r"\bshould i take\b",
    r"\bchange my (dose|dosage|medication)\b",
    r"\binterpret (my )?(lab|blood|mri|xray|x-ray|ecg)\b",
    r"\bwhat do my (results|labs) mean\b",
    r"\bprescribe\b",
]


def detect_emergency(text: str) -> bool:
    lower = text.lower()
    return any(re.search(pat, lower) for pat in EMERGENCY_PATTERNS)


def detect_clinical_request(text: str) -> bool:
    lower = text.lower()
    return any(re.search(pat, lower) for pat in CLINICAL_ADVICE_PATTERNS)


def list_campuses() -> list[dict[str, Any]]:
    return CAMPUSES


def list_treatments(department: Optional[str] = None) -> list[dict[str, Any]]:
    treatments = get_store().list_treatments()
    if department:
        dep_low = department.lower()
        return [t for t in treatments if dep_low in str(t.get("department", "")).lower()]
    return treatments


def list_doctors(department: Optional[str] = None, treatment_id: Optional[str] = None) -> list[dict[str, Any]]:
    store = get_store()
    doctors = store.list_doctors()
    slots = store.list_slots()
    appts = store.list_appointments()

    now = datetime.now()
    today_str = now.date().isoformat()
    now_hm = now.strftime("%H:%M")

    # Index today's slots & active appointments per doctor
    today_slots_by_doc: dict[str, list[dict[str, Any]]] = {}
    for s in slots:
        if s.get("slot_date") == today_str:
            today_slots_by_doc.setdefault(s["doctor_id"], []).append(s)

    active_appts_by_doc_today: dict[str, list[dict[str, Any]]] = {}
    for a in appts:
        if a.get("slot_date") == today_str and a.get("status") not in ("cancelled", "completed", "not_done"):
            active_appts_by_doc_today.setdefault(a["doctor_id"], []).append(a)

    results = []
    for doc in doctors:
        if department and department.lower() not in doc["department"].lower() and department.lower() not in doc["specialty"].lower():
            continue
        if treatment_id and treatment_id not in doc.get("eligible_treatments", []):
            continue

        doc_id = doc["doctor_id"]
        doc_today_slots = sorted(today_slots_by_doc.get(doc_id, []), key=lambda x: x.get("start_time", ""))
        doc_today_appts = sorted(active_appts_by_doc_today.get(doc_id, []), key=lambda x: x.get("start_time", ""))
        free_today = [s for s in doc_today_slots if s.get("status") == "available"]
        next_free_any = next(
            (s for s in slots if s.get("doctor_id") == doc_id and s.get("status") == "available" and s.get("slot_date", "") >= today_str),
            None,
        )

        # Compute realistic live activity status instead of generic "On Schedule"
        current_appt = next(
            (a for a in doc_today_appts if a.get("start_time", "") <= now_hm < a.get("end_time", "")),
            None,
        )
        delay_min = int(doc.get("delay_minutes", 0))
        if current_appt:
            live_status = f"In Consultation ({current_appt['appointment_ref']})"
            status_tone = "busy"
        elif delay_min > 0:
            live_status = f"Running +{delay_min}m Behind · In Clinic"
            status_tone = "delayed"
        elif not doc_today_slots:
            live_status = "Off Duty Today (Rounds / Rest)"
            status_tone = "off"
        elif any(s.get("start_time", "") <= now_hm < s.get("end_time", "") for s in free_today):
            live_status = f"Available Now ({doc['room']})"
            status_tone = "available"
        elif free_today:
            upcoming_free = [s for s in free_today if s.get("start_time", "") >= now_hm]
            if upcoming_free:
                live_status = f"In Clinic · Next Open {upcoming_free[0]['start_time']}"
                status_tone = "available"
            else:
                live_status = "Clinic Hours Ended for Today"
                status_tone = "off"
        else:
            live_status = "Fully Booked Today"
            status_tone = "busy"

        results.append(
            {
                **doc,
                "live_status": live_status,
                "status_tone": status_tone,
                "booked_today": len(doc_today_appts),
                "free_today": len(free_today),
                "next_available": (
                    f"{next_free_any['slot_date']} {next_free_any['start_time']}"
                    if next_free_any
                    else "No open slots"
                ),
            }
        )
    return results


def _merged_slots_for_range(start_date: Any, end_date: Any) -> list[dict[str, Any]]:
    """Combine persisted DB/Datalake slots with deterministic schedule slots for future dates."""
    store = get_store()
    persisted = store.list_slots()
    by_date: dict[str, list[dict[str, Any]]] = {}
    persisted_by_id: dict[str, dict[str, Any]] = {}
    for s in persisted:
        by_date.setdefault(s["slot_date"], []).append(s)
        persisted_by_id[s["slot_id"]] = s

    today = datetime.now().date()
    result: list[dict[str, Any]] = []
    cur = start_date
    while cur <= end_date:
        d_str = cur.isoformat()
        existing_for_day = by_date.get(d_str, [])
        # Initial 10-day seed has 20-45 rows per clinic day; future dates materialize per-booking
        if len(existing_for_day) >= 15:
            result.extend(existing_for_day)
        elif cur >= today:
            virtual_day = generate_slots_for_date(cur, id_prefix="date")
            merged_day = [persisted_by_id.get(vs["slot_id"], vs) for vs in virtual_day]
            result.extend(merged_day)
        else:
            result.extend(existing_for_day)
        cur += timedelta(days=1)

    result.sort(key=lambda s: (s.get("slot_date", ""), s.get("start_time", "")))
    return result


def _resolve_or_materialize_slot(slot_id: str) -> Optional[dict[str, Any]]:
    """Fetch a persisted slot, or materialize a deterministic future slot (SLT-YYYYMMDD-NNN) into storage."""
    store = get_store()
    slot = store.get_slot(slot_id)
    if slot:
        return slot
    m = re.fullmatch(r"SLT-(\d{8})-(\d+)", slot_id.strip(), re.IGNORECASE)
    if not m:
        return None
    try:
        target_date = datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return None
    if target_date < datetime.now().date():
        return None
    for vs in generate_slots_for_date(target_date, id_prefix="date"):
        if vs["slot_id"].upper() == slot_id.strip().upper():
            store.insert_slot(vs)
            return store.get_slot(vs["slot_id"]) or vs
    return None


def get_calendar_view(
    selected_date: Optional[str] = None,
    selected_month: Optional[str] = None,
    department: Optional[str] = None,
    campus: Optional[str] = None,
) -> dict[str, Any]:
    """Build a Google Calendar-style month grid + selected day doctor x hour schedule matrix."""
    store = get_store()
    today = datetime.now().date()
    today_str = today.isoformat()
    all_appts = store.list_appointments()
    doctors = list_doctors(department=department)
    treatments_map = {t["treatment_id"]: t for t in store.list_treatments()}

    if campus:
        doctors = [d for d in doctors if campus.lower() in d.get("campus", "").lower()]
    doctor_ids_filter = {d["doctor_id"] for d in doctors}

    # Resolve target month (YYYY-MM) and target date (YYYY-MM-DD)
    target_date_obj = today
    if selected_date:
        try:
            target_date_obj = datetime.strptime(selected_date, "%Y-%m-%d").date()
        except ValueError:
            target_date_obj = today

    month_prefix = selected_month or target_date_obj.strftime("%Y-%m")
    try:
        month_start = datetime.strptime(f"{month_prefix}-01", "%Y-%m-%d").date()
    except ValueError:
        month_start = today.replace(day=1)
        month_prefix = month_start.strftime("%Y-%m")

    if month_start.month == 12:
        month_end = month_start.replace(year=month_start.year + 1, month=1, day=1) - timedelta(days=1)
    else:
        month_end = month_start.replace(month=month_start.month + 1, day=1) - timedelta(days=1)

    if selected_date and target_date_obj.strftime("%Y-%m") == month_prefix:
        target_date = target_date_obj.isoformat()
    elif today.strftime("%Y-%m") == month_prefix:
        target_date = today_str
    else:
        # First non-Sunday of that month
        first_open = month_start if month_start.weekday() != 6 else (month_start + timedelta(days=1))
        target_date = first_open.isoformat()

    month_slots = [
        s for s in _merged_slots_for_range(month_start, month_end)
        if s.get("doctor_id") in doctor_ids_filter
    ]

    appt_by_slot: dict[str, dict[str, Any]] = {
        a["slot_id"]: a for a in all_appts if a.get("status") not in ("cancelled", "not_done")
    }

    # Build monthly calendar grid cells (Mon..Sun)
    slots_by_date: dict[str, list[dict[str, Any]]] = {}
    for s in month_slots:
        slots_by_date.setdefault(s["slot_date"], []).append(s)

    appts_by_date: dict[str, list[dict[str, Any]]] = {}
    for a in all_appts:
        if (
            month_start.isoformat() <= a.get("slot_date", "") <= month_end.isoformat()
            and a.get("doctor_id") in doctor_ids_filter
            and a.get("status") not in ("cancelled", "not_done")
        ):
            appts_by_date.setdefault(a["slot_date"], []).append(a)

    calendar_days: list[dict[str, Any]] = []
    cur = month_start
    while cur <= month_end:
        d_str = cur.isoformat()
        d_slots = slots_by_date.get(d_str, [])
        d_appts = sorted(appts_by_date.get(d_str, []), key=lambda x: x.get("start_time", ""))
        free_cnt = sum(1 for s in d_slots if s.get("status") == "available")
        booked_cnt = sum(1 for a in d_appts if a.get("status") in ("confirmed", "completed"))
        pending_cnt = sum(1 for a in d_appts if a.get("status") == "pending_approval")

        calendar_days.append(
            {
                "date": d_str,
                "day_num": cur.day,
                "weekday": cur.weekday(),  # 0=Mon .. 6=Sun
                "is_today": d_str == today_str,
                "is_past": cur < today,
                "is_sunday": cur.weekday() == 6,
                "free_count": free_cnt,
                "booked_count": booked_cnt,
                "pending_count": pending_cnt,
                "appointments": [
                    {
                        "appointment_ref": a["appointment_ref"],
                        "patient_name": a["patient_name"],
                        "start_time": a["start_time"],
                        "status": a["status"],
                        "treatment_label": treatments_map.get(a["treatment_id"], {}).get("label", a["treatment_id"]),
                    }
                    for a in d_appts[:3]
                ],
                "more_appointments_count": max(0, len(d_appts) - 3),
            }
        )
        cur += timedelta(days=1)

    available_dates = [
        {
            "date": d["date"],
            "free_count": d["free_count"],
            "booked_count": d["booked_count"],
            "pending_count": d["pending_count"],
        }
        for d in calendar_days
        if not d["is_sunday"]
    ]

    day_slots = slots_by_date.get(target_date, [])
    time_hours = sorted({s["start_time"] for s in day_slots}) or [
        "08:30", "09:30", "10:30", "11:30", "13:30", "14:30", "15:30", "16:30", "17:30"
    ]

    doctor_rows = []
    day_free = 0
    day_booked = 0
    day_pending = 0

    for doc in doctors:
        doc_id = doc["doctor_id"]
        doc_day_slots = {s["start_time"]: s for s in day_slots if s["doctor_id"] == doc_id}
        doc_day_appts = sorted(
            [a for a in all_appts if a.get("doctor_id") == doc_id and a.get("slot_date") == target_date and a.get("status") not in ("cancelled", "completed", "not_done")],
            key=lambda x: x.get("start_time", ""),
        )

        cells: dict[str, Any] = {}
        doc_free_count = 0
        doc_booked_count = len(doc_day_appts)

        for hm in time_hours:
            s = doc_day_slots.get(hm)
            if not s:
                cells[hm] = None
                continue
            trt = treatments_map.get(s["treatment_id"], {})
            appt = appt_by_slot.get(s["slot_id"])
            appts_before = sum(1 for a in doc_day_appts if a.get("start_time", "") < hm)

            if s["status"] == "available":
                day_free += 1
                doc_free_count += 1
            elif s["status"] == "booked":
                day_booked += 1
            elif s["status"] == "pending_approval":
                day_pending += 1

            cells[hm] = {
                "slot_id": s["slot_id"],
                "start_time": s["start_time"],
                "end_time": s["end_time"],
                "treatment_id": s["treatment_id"],
                "treatment_label": trt.get("label", s["treatment_id"]),
                "status": s["status"],
                "requires_staff_approval": bool(s.get("requires_staff_approval", False)),
                "existing_before_count": appts_before,
                "appointment": (
                    {
                        "appointment_ref": appt["appointment_ref"],
                        "patient_name": appt["patient_name"],
                        "patient_phone": appt["patient_phone"],
                        "status": appt["status"],
                        "google_calendar_url": build_google_calendar_url(
                            {
                                **appt,
                                "doctor_name": doc["name"],
                                "department": doc["department"],
                                "treatment_label": trt.get("label", s["treatment_id"]),
                            }
                        ),
                    }
                    if appt
                    else None
                ),
            }

        doctor_rows.append(
            {
                "doctor_id": doc_id,
                "name": doc["name"],
                "department": doc["department"],
                "specialty": doc["specialty"],
                "campus": doc["campus"],
                "room": doc["room"],
                "live_status": doc["live_status"],
                "status_tone": doc["status_tone"],
                "free_count": doc_free_count,
                "booked_count": doc_booked_count,
                "cells": cells,
            }
        )

    return {
        "selected_date": target_date,
        "selected_month": month_prefix,
        "month_label": month_start.strftime("%B %Y"),
        "leading_blanks": month_start.weekday(),
        "calendar_days": calendar_days,
        "available_dates": available_dates,
        "time_hours": time_hours,
        "summary": {
            "empty_slots": day_free,
            "booked_appointments": day_booked,
            "pending_approval": day_pending,
            "doctors_count": len(doctor_rows),
        },
        "doctors": doctor_rows,
    }


def match_treatment_from_text(text: str) -> Optional[dict[str, Any]]:
    """Match a patient's symptoms, procedure name, or department request to a hospital treatment."""
    lower = text.lower()
    treatments = list_treatments()
    best_match: Optional[dict[str, Any]] = None
    best_score = 0

    for t in treatments:
        score = 0
        if t["treatment_id"].replace("_", " ") in lower or t["label"].lower() in lower:
            score += 12
        if t["department"].lower().split("&")[0].strip() in lower:
            score += 3
        for kw in str(t.get("keywords", "")).split(","):
            kw_clean = kw.strip().lower()
            if kw_clean and re.search(rf"\b{re.escape(kw_clean)}\b", lower):
                is_generic_dept = kw_clean in {
                    "cardiologist", "cardiology", "dermatologist", "orthopedic", "ortho",
                    "pediatric", "pediatrician", "dentist", "dental",
                }
                score += 2 if is_generic_dept else (7 if " " in kw_clean else 5)
        if score > best_score:
            best_score = score
            best_match = t

    return best_match if best_score > 0 else None


def match_doctor_from_text(text: str) -> Optional[dict[str, Any]]:
    lower = text.lower()
    for d in list_doctors():
        last_name = d["name"].split()[-1].lower()
        full_no_dr = d["name"].replace("Dr. ", "").lower()
        if full_no_dr in lower or re.search(rf"\b(dr\.?\s*)?{re.escape(last_name)}\b", lower):
            return d
    return None


def parse_date_preference(text: str) -> Optional[str]:
    lower = text.lower()
    today = datetime.now().date()

    iso_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", lower)
    if iso_match:
        return iso_match.group(1)

    if "today" in lower:
        return today.isoformat()
    if "tomorrow" in lower:
        return (today + timedelta(days=1)).isoformat()

    weekdays = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5}
    for name, target_wd in weekdays.items():
        if re.search(rf"\b{name}\b", lower):
            days_ahead = (target_wd - today.weekday()) % 7
            if days_ahead == 0 and "next" in lower:
                days_ahead = 7
            return (today + timedelta(days=days_ahead)).isoformat()
    return None


def parse_time_of_day(text: str) -> Optional[str]:
    lower = text.lower()
    if any(w in lower for w in ["morning", "am", "early", "before noon"]):
        return "morning"
    if any(w in lower for w in ["afternoon", "lunch", "midday"]):
        return "afternoon"
    if any(w in lower for w in ["evening", "late", "after work", "pm"]):
        return "evening"
    return None


def parse_campus_preference(text: str) -> Optional[str]:
    lower = text.lower()
    if "northside" in lower or "cedar" in lower or "annex" in lower:
        return "Northside"
    if "main" in lower or "waterfront" in lower:
        return "Main Campus"
    return None


def lookup_availability(
    treatment_id: Optional[str] = None,
    department: Optional[str] = None,
    doctor_id: Optional[str] = None,
    preferred_date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    campus: Optional[str] = None,
    limit: int = 6,
) -> list[SlotOption]:
    store = get_store()
    today = datetime.now().date()
    today_str = today.isoformat()
    doctors_map = {d["doctor_id"]: d for d in store.list_doctors()}
    treatments_map = {t["treatment_id"]: t for t in store.list_treatments()}

    if preferred_date:
        try:
            pref_dt = datetime.strptime(preferred_date, "%Y-%m-%d").date()
            candidate_slots = _merged_slots_for_range(pref_dt, pref_dt)
        except ValueError:
            candidate_slots = _merged_slots_for_range(today, today + timedelta(days=21))
    else:
        candidate_slots = _merged_slots_for_range(today, today + timedelta(days=21))

    matches: list[SlotOption] = []
    for s in candidate_slots:
        if s.get("status") != "available" or s.get("slot_date", "") < today_str:
            continue
        if treatment_id and s.get("treatment_id") != treatment_id:
            continue
        if doctor_id and s.get("doctor_id") != doctor_id:
            continue
        if preferred_date and s.get("slot_date") != preferred_date:
            continue
        start_hm = s.get("start_time", "")
        if time_of_day == "morning" and start_hm >= "12:00":
            continue
        if time_of_day == "afternoon" and not ("12:00" <= start_hm < "17:00"):
            continue
        if time_of_day == "evening" and start_hm < "17:00":
            continue
        if campus and campus.lower() not in str(s.get("campus", "")).lower():
            continue

        doc = doctors_map.get(s["doctor_id"])
        trt = treatments_map.get(s["treatment_id"])
        if not doc or not trt:
            continue
        if department and department.lower() not in doc["department"].lower():
            continue

        matches.append(
            SlotOption(
                slot_id=s["slot_id"],
                doctor_id=s["doctor_id"],
                doctor_name=doc["name"],
                specialty=doc["specialty"],
                department=doc["department"],
                treatment_id=s["treatment_id"],
                treatment_label=trt["label"],
                duration_min=int(trt["duration_min"]),
                slot_date=s["slot_date"],
                start_time=start_hm,
                end_time=s["end_time"],
                campus=s["campus"],
                room=s["room"],
                status=s["status"],
                requires_staff_approval=bool(s.get("requires_staff_approval", False)),
                prep_note=trt.get("prep_note", ""),
                delay_minutes=int(doc.get("delay_minutes", 0)),
            )
        )
        if len(matches) >= limit:
            break
    return matches


def _build_appointment_card(raw: dict[str, Any]) -> AppointmentCard:
    store = get_store()
    doctors_map = {d["doctor_id"]: d for d in store.list_doctors()}
    treatments_map = {t["treatment_id"]: t for t in store.list_treatments()}
    doc = doctors_map.get(raw["doctor_id"], {})
    trt = treatments_map.get(raw["treatment_id"], {})
    return AppointmentCard(
        appointment_ref=raw["appointment_ref"],
        patient_ref=raw["patient_ref"],
        patient_name=raw["patient_name"],
        patient_phone=raw["patient_phone"],
        doctor_id=raw["doctor_id"],
        doctor_name=doc.get("name", raw["doctor_id"]),
        department=doc.get("department", ""),
        treatment_id=raw["treatment_id"],
        treatment_label=trt.get("label", raw["treatment_id"]),
        slot_id=raw["slot_id"],
        slot_date=raw["slot_date"],
        start_time=raw["start_time"],
        end_time=raw["end_time"],
        campus=raw["campus"],
        room=raw["room"],
        status=raw["status"],
        prep_note=raw.get("prep_note", ""),
        previsit_completed=bool(raw.get("previsit_completed", False)),
        notes=raw.get("notes", ""),
        created_at=raw.get("created_at", ""),
    )


def _get_or_create_patient_ref(patient_name: str, patient_phone: str) -> str:
    """Resolve existing patient_ref strictly by phone+name match (never by name alone) or allocate unique PT-XXXX."""
    appts = get_store().list_appointments()
    name_low = patient_name.strip().lower()
    phone_digits = re.sub(r"\D", "", patient_phone)

    max_num = 1000
    for a in appts:
        ref = str(a.get("patient_ref", ""))
        m = re.fullmatch(r"PT-(\d+)", ref, re.IGNORECASE)
        if m:
            max_num = max(max_num, int(m.group(1)))

        existing_digits = re.sub(r"\D", "", str(a.get("patient_phone", "")))
        existing_name = str(a.get("patient_name", "")).strip().lower()
        if phone_digits and existing_digits == phone_digits and existing_name == name_low:
            return ref

    return f"PT-{max_num + 1}"


def _log_outcome(session_id: str, intent: str, outcome: str, policy_decision: str) -> None:
    get_store().insert_outcome(
        {
            "trace_id": f"TRC-{uuid.uuid4().hex[:8].upper()}",
            "session_id": session_id,
            "intent": intent,
            "outcome": outcome,
            "policy_decision": policy_decision,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
    )


def _insert_handoff(
    session_id: str,
    patient_ref: str,
    patient_name: str,
    reason: str,
    urgency: str,
    summary: str,
) -> HandoffCard:
    now = datetime.now().isoformat(timespec="seconds")
    handoff = {
        "handoff_id": f"HND-{uuid.uuid4().hex[:6].upper()}",
        "session_id": session_id,
        "patient_ref": patient_ref,
        "patient_name": patient_name,
        "reason": reason,
        "urgency": urgency,
        "summary": summary,
        "status": "open",
        "assigned_staff": "Front Desk Pool",
        "created_at": now,
    }
    get_store().insert_handoff(handoff)
    return HandoffCard(**handoff)


def book_slot(
    slot_id: str,
    patient_name: str,
    patient_phone: str,
    patient_email: str = "",
    notes: str = "",
    session_id: Optional[str] = None,
) -> tuple[AppointmentCard, Optional[HandoffCard]]:
    store = get_store()
    slot = _resolve_or_materialize_slot(slot_id)
    if not slot:
        raise ValueError(f"Slot {slot_id} does not exist.")
    if slot.get("status") != "available":
        raise ValueError(f"Slot {slot_id} is no longer available (current status: {slot.get('status')}).")

    doctors_map = {d["doctor_id"]: d for d in store.list_doctors()}
    treatments_map = {t["treatment_id"]: t for t in store.list_treatments()}
    doc = doctors_map.get(slot["doctor_id"], {})
    trt = treatments_map.get(slot["treatment_id"], {})

    needs_approval = bool(slot.get("requires_staff_approval", False))
    new_slot_status = "pending_approval" if needs_approval else "booked"
    appt_status = "pending_approval" if needs_approval else "confirmed"

    store.update_slot_status(slot_id, new_slot_status, expected_status="available")

    now = datetime.now().isoformat(timespec="seconds")
    patient_ref = _get_or_create_patient_ref(patient_name, patient_phone)
    appt_ref = f"APT-{uuid.uuid4().hex[:6].upper()}"

    raw_appt = {
        "appointment_ref": appt_ref,
        "patient_ref": patient_ref,
        "patient_name": patient_name.strip(),
        "patient_phone": patient_phone.strip(),
        "patient_email": patient_email.strip(),
        "doctor_id": slot["doctor_id"],
        "treatment_id": slot["treatment_id"],
        "slot_id": slot_id,
        "slot_date": slot["slot_date"],
        "start_time": slot["start_time"],
        "end_time": slot["end_time"],
        "campus": slot["campus"],
        "room": slot["room"],
        "status": appt_status,
        "prep_note": trt.get("prep_note", ""),
        "previsit_completed": False,
        "notes": notes.strip(),
        "created_at": now,
        "updated_at": now,
    }
    store.insert_appointment(raw_appt)

    handoff_card: Optional[HandoffCard] = None
    if needs_approval:
        handoff_card = _insert_handoff(
            session_id=session_id or "direct",
            patient_ref=patient_ref,
            patient_name=patient_name.strip(),
            reason="booking_requires_staff_approval",
            urgency="normal",
            summary=(
                f"Appointment {appt_ref} ({trt.get('label', slot['treatment_id'])} with {doc.get('name', slot['doctor_id'])} on "
                f"{slot['slot_date']} at {slot['start_time']}) requires front-desk referral/safety approval."
            ),
        )

    _log_outcome(
        session_id=session_id or "direct",
        intent="book_appointment",
        outcome=appt_status,
        policy_decision="escalate_for_staff_approval" if needs_approval else "auto_approved",
    )
    return _build_appointment_card(raw_appt), handoff_card


def find_appointments(query: str) -> list[AppointmentCard]:
    q = query.strip().lower()
    appts = get_store().list_appointments()
    matched = [
        a for a in appts
        if q == str(a.get("appointment_ref", "")).lower()
        or q == str(a.get("patient_ref", "")).lower()
        or q in str(a.get("patient_name", "")).lower()
        or q in str(a.get("patient_phone", "")).lower()
    ]
    matched.sort(key=lambda a: a.get("created_at", ""), reverse=True)
    return [_build_appointment_card(a) for a in matched[:5]]


def reschedule_appointment(
    appointment_ref: str,
    new_slot_id: str,
    session_id: Optional[str] = None,
) -> tuple[AppointmentCard, Optional[HandoffCard]]:
    store = get_store()
    appt = store.get_appointment(appointment_ref)
    if not appt:
        raise ValueError(f"Appointment {appointment_ref} was not found.")
    if appt.get("status") == "cancelled":
        raise ValueError(f"Appointment {appointment_ref} is already cancelled.")

    new_slot = _resolve_or_materialize_slot(new_slot_id)
    if not new_slot or new_slot.get("status") != "available":
        raise ValueError(f"Target slot {new_slot_id} is not available.")

    trt = {t["treatment_id"]: t for t in store.list_treatments()}.get(new_slot["treatment_id"], {})
    needs_approval = bool(new_slot.get("requires_staff_approval", False))
    new_slot_status = "pending_approval" if needs_approval else "booked"
    new_appt_status = "pending_approval" if needs_approval else "confirmed"

    store.update_slot_status(new_slot_id, new_slot_status, expected_status="available")
    store.update_slot_status(appt["slot_id"], "available")

    now = datetime.now().isoformat(timespec="seconds")
    updates = {
        "doctor_id": new_slot["doctor_id"],
        "treatment_id": new_slot["treatment_id"],
        "slot_id": new_slot_id,
        "slot_date": new_slot["slot_date"],
        "start_time": new_slot["start_time"],
        "end_time": new_slot["end_time"],
        "campus": new_slot["campus"],
        "room": new_slot["room"],
        "status": new_appt_status,
        "prep_note": trt.get("prep_note", ""),
        "updated_at": now,
    }
    store.update_appointment(appt["appointment_ref"], updates)

    handoff_card = None
    if needs_approval:
        handoff_card = _insert_handoff(
            session_id=session_id or "direct",
            patient_ref=appt["patient_ref"],
            patient_name=appt["patient_name"],
            reason="reschedule_requires_staff_approval",
            urgency="normal",
            summary=f"Rescheduled {appt['appointment_ref']} to {new_slot['slot_date']} {new_slot['start_time']} requires approval.",
        )

    _log_outcome(
        session_id=session_id or "direct",
        intent="reschedule_appointment",
        outcome=new_appt_status,
        policy_decision="escalate_for_staff_approval" if needs_approval else "auto_approved",
    )
    updated = store.get_appointment(appt["appointment_ref"])
    assert updated is not None
    return _build_appointment_card(updated), handoff_card


def cancel_appointment(
    appointment_ref: str,
    reason: str = "Patient requested cancellation",
    session_id: Optional[str] = None,
) -> AppointmentCard:
    store = get_store()
    appt = store.get_appointment(appointment_ref)
    if not appt:
        raise ValueError(f"Appointment {appointment_ref} was not found.")
    if appt.get("status") == "cancelled":
        raise ValueError(f"Appointment {appointment_ref} is already cancelled.")

    store.update_slot_status(appt["slot_id"], "available")
    now = datetime.now().isoformat(timespec="seconds")
    new_notes = f"{appt.get('notes', '')} | Cancelled: {reason}".strip(" |")
    store.update_appointment(
        appt["appointment_ref"],
        {"status": "cancelled", "notes": new_notes, "updated_at": now},
    )
    _log_outcome(
        session_id=session_id or "direct",
        intent="cancel_appointment",
        outcome="cancelled",
        policy_decision="auto_approved",
    )
    updated = store.get_appointment(appt["appointment_ref"])
    assert updated is not None
    return _build_appointment_card(updated)


def issue_queue_token(
    patient_name: str,
    doctor_id: Optional[str] = None,
    appointment_ref: Optional[str] = None,
    session_id: Optional[str] = None,
) -> QueueTicketCard:
    store = get_store()
    if appointment_ref:
        appt = store.get_appointment(appointment_ref)
        if appt:
            doctor_id = appt["doctor_id"]
            patient_name = appt["patient_name"]
            appointment_ref = appt["appointment_ref"]

    doctors = store.list_doctors()
    doctors_map = {d["doctor_id"]: d for d in doctors}
    doc = doctors_map.get(doctor_id or "") or doctors_map.get("doc-lin") or doctors[0]

    existing_q = store.list_queue_events()
    waiting_count = sum(1 for q in existing_q if q.get("doctor_id") == doc["doctor_id"] and q.get("status") == "waiting")
    token = f"Q-{101 + len(existing_q)}"
    delay_min = int(doc.get("delay_minutes", 0))
    wait_min = 8 + (waiting_count * 10) + delay_min
    delay_notice = (
        f"Note: {doc['name']} is currently running ~{delay_min} minutes behind schedule."
        if delay_min > 0
        else "Doctor is currently on schedule."
    )

    now = datetime.now().isoformat(timespec="seconds")
    event = {
        "event_id": f"QE-{uuid.uuid4().hex[:8].upper()}",
        "token": token,
        "appointment_ref": appointment_ref or "",
        "patient_name": patient_name.strip() or "Walk-In Patient",
        "doctor_id": doc["doctor_id"],
        "campus": doc["campus"],
        "room": doc["room"],
        "status": "waiting",
        "estimated_wait_min": wait_min,
        "created_at": now,
    }
    store.insert_queue_event(event)
    _log_outcome(
        session_id=session_id or "direct",
        intent="check_in_queue",
        outcome="token_issued",
        policy_decision="auto_approved",
    )
    return QueueTicketCard(
        token=token,
        appointment_ref=appointment_ref,
        patient_name=event["patient_name"],
        doctor_name=doc["name"],
        room=doc["room"],
        campus=doc["campus"],
        status="waiting",
        estimated_wait_min=wait_min,
        delay_notice=delay_notice,
    )


def create_staff_handoff(
    session_id: str,
    patient_name: str,
    reason: str,
    urgency: str,
    summary: str,
    patient_ref: str = "PT-GUEST",
) -> HandoffCard:
    card = _insert_handoff(session_id, patient_ref, patient_name, reason, urgency, summary)
    _log_outcome(
        session_id=session_id,
        intent="staff_handoff",
        outcome=f"escalated_{urgency}",
        policy_decision=reason,
    )
    return card


def list_all_appointments() -> list[AppointmentCard]:
    return [_build_appointment_card(a) for a in get_store().list_appointments()]


def get_appointment_card(appointment_ref: str) -> Optional[AppointmentCard]:
    raw = get_store().get_appointment(appointment_ref)
    return _build_appointment_card(raw) if raw else None


def get_appointment_details(appointment_ref: str) -> dict[str, Any]:
    store = get_store()
    raw = store.get_appointment(appointment_ref)
    if not raw:
        raise ValueError(f"Appointment {appointment_ref} not found.")
    card = _build_appointment_card(raw)
    intake = store.get_previsit_intake(card.appointment_ref)
    reschedule_slots = lookup_availability(treatment_id=card.treatment_id, limit=12)
    return {
        "appointment": card.model_dump(),
        "intake": intake,
        "available_reschedule_slots": [s.model_dump() for s in reschedule_slots],
        "google_calendar_url": build_google_calendar_url(card.model_dump()),
    }


def get_patient_history(patient_ref: str, appointment_ref: Optional[str] = None) -> dict[str, Any]:
    """Return a single patient's record and full visit history keyed strictly by patient_ref (PT-XXXX)."""
    store = get_store()
    key = patient_ref.strip().upper()
    all_appts = list_all_appointments()
    patient_visits = [a for a in all_appts if a.patient_ref.strip().upper() == key]

    if not patient_visits and appointment_ref:
        card = get_appointment_card(appointment_ref)
        if card:
            key = card.patient_ref.strip().upper()
            patient_visits = [a for a in all_appts if a.patient_ref.strip().upper() == key]

    if not patient_visits:
        raise ValueError(f"No patient records found for Patient ID {patient_ref}.")

    patient_visits.sort(key=lambda a: (a.slot_date, a.start_time, a.created_at), reverse=True)
    selected = (
        next((v for v in patient_visits if v.appointment_ref.upper() == appointment_ref.strip().upper()), None)
        if appointment_ref
        else None
    ) or patient_visits[0]

    visits_with_intake = []
    for v in patient_visits:
        visits_with_intake.append(
            {
                **v.model_dump(),
                "intake": store.get_previsit_intake(v.appointment_ref) if v.previsit_completed else None,
            }
        )

    return {
        "patient_ref": selected.patient_ref,
        "patient_name": selected.patient_name,
        "patient_phone": selected.patient_phone,
        "summary": _summarize_records(patient_visits),
        "selected_appointment_ref": selected.appointment_ref,
        "visits": visits_with_intake,
    }


def _summarize_records(records: list[AppointmentCard]) -> dict[str, int]:
    counts = {
        "total": len(records),
        "completed": 0,
        "confirmed": 0,
        "pending_approval": 0,
        "not_done": 0,
        "cancelled": 0,
    }
    for r in records:
        if r.status in counts:
            counts[r.status] += 1
    return counts


def get_patient_records(
    period: str = "week",
    selected_date: Optional[str] = None,
    selected_month: Optional[str] = None,
    status_filter: Optional[str] = None,
    department: Optional[str] = None,
    search: Optional[str] = None,
) -> dict[str, Any]:
    """Return day-wise, week-wise, or month-wise appointment records with breakdowns."""
    today = datetime.now().date()
    all_cards = list_all_appointments()

    # Global quick overview windows (always calculated from all appointments)
    this_week_start = today - timedelta(days=today.weekday())
    this_week_end = this_week_start + timedelta(days=6)
    last_week_start = this_week_start - timedelta(days=7)
    last_week_end = this_week_start - timedelta(days=1)
    this_month_prefix = today.strftime("%Y-%m")
    today_str = today.isoformat()

    overview = {
        "today": sum(1 for a in all_cards if a.slot_date == today_str),
        "this_week": sum(1 for a in all_cards if this_week_start.isoformat() <= a.slot_date <= this_week_end.isoformat()),
        "last_week": sum(1 for a in all_cards if last_week_start.isoformat() <= a.slot_date <= last_week_end.isoformat()),
        "this_month": sum(1 for a in all_cards if a.slot_date.startswith(this_month_prefix)),
        "all_time": len(all_cards),
    }

    # Resolve target window based on period (week | day | month)
    anchor_date = today
    if selected_date:
        try:
            anchor_date = datetime.strptime(selected_date, "%Y-%m-%d").date()
        except ValueError:
            anchor_date = today

    if period == "day":
        range_start = anchor_date
        range_end = anchor_date
        period_label = anchor_date.strftime("%A, %b %d, %Y")
    elif period == "month":
        month_prefix = selected_month or anchor_date.strftime("%Y-%m")
        try:
            first_of_month = datetime.strptime(f"{month_prefix}-01", "%Y-%m-%d").date()
        except ValueError:
            first_of_month = today.replace(day=1)
        if first_of_month.month == 12:
            next_month = first_of_month.replace(year=first_of_month.year + 1, month=1, day=1)
        else:
            next_month = first_of_month.replace(month=first_of_month.month + 1, day=1)
        range_start = first_of_month
        range_end = next_month - timedelta(days=1)
        period_label = first_of_month.strftime("%B %Y")
    else:
        period = "week"
        range_start = anchor_date - timedelta(days=anchor_date.weekday())
        range_end = range_start + timedelta(days=6)
        period_label = f"{range_start.strftime('%b %d')} – {range_end.strftime('%b %d, %Y')}"

    start_iso = range_start.isoformat()
    end_iso = range_end.isoformat()

    # Apply date window + optional filters
    period_all = [a for a in all_cards if start_iso <= a.slot_date <= end_iso]
    filtered = list(period_all)

    if status_filter and status_filter != "all":
        filtered = [a for a in filtered if a.status == status_filter]
    if department:
        dep_low = department.lower()
        filtered = [a for a in filtered if dep_low in a.department.lower()]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            a
            for a in filtered
            if q in a.appointment_ref.lower()
            or q in a.patient_ref.lower()
            or q in a.patient_name.lower()
            or q in a.patient_phone.lower()
            or q in a.doctor_name.lower()
            or q in a.treatment_label.lower()
        ]

    filtered.sort(key=lambda a: (a.slot_date, a.start_time), reverse=True)

    # Build day-by-day breakdown across the active range
    daily_breakdown: list[dict[str, Any]] = []
    cur = range_start
    while cur <= range_end:
        d_iso = cur.isoformat()
        day_recs = [a for a in filtered if a.slot_date == d_iso]
        day_summary = _summarize_records(day_recs)
        daily_breakdown.append(
            {
                "date": d_iso,
                "label": cur.strftime("%a %d") if period != "month" else cur.strftime("%d"),
                "full_label": cur.strftime("%a, %b %d"),
                **day_summary,
            }
        )
        cur += timedelta(days=1)

    # Department breakdown
    dept_counts: dict[str, int] = {}
    for a in filtered:
        dept_counts[a.department] = dept_counts.get(a.department, 0) + 1
    department_breakdown = [
        {"department": k, "count": v}
        for k, v in sorted(dept_counts.items(), key=lambda item: (-item[1], item[0]))
    ]

    return {
        "period": period,
        "period_label": period_label,
        "range_start": start_iso,
        "range_end": end_iso,
        "selected_date": anchor_date.isoformat(),
        "selected_month": range_start.strftime("%Y-%m"),
        "overview": overview,
        "summary": _summarize_records(filtered),
        "daily_breakdown": daily_breakdown,
        "department_breakdown": department_breakdown,
        "records": [r.model_dump() for r in filtered],
    }


def list_handoffs() -> list[HandoffCard]:
    return [HandoffCard(**h) for h in get_store().list_handoffs()]


def list_queue_events() -> list[dict[str, Any]]:
    store = get_store()
    doctors_map = {d["doctor_id"]: d["name"] for d in store.list_doctors()}
    return [
        {**q, "doctor_name": doctors_map.get(q.get("doctor_id", ""), q.get("doctor_id", ""))}
        for q in store.list_queue_events()
        if q.get("status") != "completed"
    ]


def complete_appointment(appointment_ref: str, staff_name: str = "Front Desk Receptionist", note: str = "") -> AppointmentCard:
    store = get_store()
    appt = store.get_appointment(appointment_ref)
    if not appt:
        raise ValueError(f"Appointment {appointment_ref} not found.")
    if appt.get("status") == "cancelled":
        raise ValueError(f"Appointment {appointment_ref} is cancelled.")

    store.update_slot_status(appt["slot_id"], "completed")
    store.complete_queue_for_appointment(appt["appointment_ref"])
    store.resolve_handoffs_for_appointment(appt["appointment_ref"], staff_name)

    now = datetime.now().isoformat(timespec="seconds")
    done_note = f"{appt.get('notes', '')} | Checkup Done ({staff_name}) {note}".strip(" |:")
    store.update_appointment(
        appt["appointment_ref"],
        {"status": "completed", "notes": done_note, "updated_at": now},
    )
    _log_outcome(
        session_id="staff_desk",
        intent="complete_appointment",
        outcome="completed",
        policy_decision="staff_marked_done",
    )
    updated = store.get_appointment(appt["appointment_ref"])
    assert updated is not None
    return _build_appointment_card(updated)


def mark_appointment_not_done(
    appointment_ref: str,
    staff_name: str = "Front Desk Receptionist",
    reason: str = "Visit not completed / issue reported",
) -> AppointmentCard:
    store = get_store()
    appt = store.get_appointment(appointment_ref)
    if not appt:
        raise ValueError(f"Appointment {appointment_ref} not found.")
    if appt.get("status") == "cancelled":
        raise ValueError(f"Appointment {appointment_ref} is cancelled.")

    store.update_slot_status(appt["slot_id"], "available")
    store.complete_queue_for_appointment(appt["appointment_ref"])
    store.resolve_handoffs_for_appointment(appt["appointment_ref"], staff_name)

    now = datetime.now().isoformat(timespec="seconds")
    issue_note = f"{appt.get('notes', '')} | Not Done ({staff_name}): {reason}".strip(" |:")
    store.update_appointment(
        appt["appointment_ref"],
        {"status": "not_done", "notes": issue_note, "updated_at": now},
    )
    _log_outcome(
        session_id="staff_desk",
        intent="mark_not_done",
        outcome="not_done",
        policy_decision="staff_marked_not_done",
    )
    updated = store.get_appointment(appt["appointment_ref"])
    assert updated is not None
    return _build_appointment_card(updated)


def process_staff_approval(appointment_ref: str, decision: str, staff_name: str, note: str = "") -> AppointmentCard:
    store = get_store()
    appt = store.get_appointment(appointment_ref)
    if not appt:
        raise ValueError(f"Appointment {appointment_ref} not found.")

    new_appt_status = "confirmed" if decision == "approved" else "cancelled"
    new_slot_status = "booked" if decision == "approved" else "available"
    store.update_slot_status(appt["slot_id"], new_slot_status)

    now = datetime.now().isoformat(timespec="seconds")
    updated_note = f"{appt.get('notes', '')} | {decision.upper()} by {staff_name}: {note}".strip(" |:")
    store.update_appointment(
        appt["appointment_ref"],
        {"status": new_appt_status, "notes": updated_note, "updated_at": now},
    )
    store.resolve_handoffs_for_appointment(appt["appointment_ref"], staff_name)
    updated = store.get_appointment(appt["appointment_ref"])
    assert updated is not None
    return _build_appointment_card(updated)


def save_previsit_intake(
    appointment_ref: str,
    allergies: str,
    current_medications: str,
    has_metal_implants: bool,
    fasting_confirmed: bool,
    consent_signed: bool,
    insurance_provider: str,
    emergency_contact: str,
) -> AppointmentCard:
    store = get_store()
    appt = store.get_appointment(appointment_ref)
    if not appt:
        raise ValueError(f"Appointment {appointment_ref} not found.")

    now = datetime.now().isoformat(timespec="seconds")
    store.save_previsit_intake(
        {
            "appointment_ref": appt["appointment_ref"],
            "allergies": allergies,
            "current_medications": current_medications,
            "has_metal_implants": has_metal_implants,
            "fasting_confirmed": fasting_confirmed,
            "consent_signed": consent_signed,
            "insurance_provider": insurance_provider,
            "emergency_contact": emergency_contact,
            "submitted_at": now,
        }
    )
    store.update_appointment(appt["appointment_ref"], {"previsit_completed": True, "updated_at": now})
    updated = store.get_appointment(appt["appointment_ref"])
    assert updated is not None
    return _build_appointment_card(updated)
