"""Google Calendar integration (ART connector probe, live Google Calendar links, and .ics export)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import requests

from .config import settings


def get_google_calendar_status() -> dict[str, Any]:
    """Check ART's google_calendar provider and whether an OAuth connector is active in MedicalArts."""
    info: dict[str, Any] = {
        "provider_available": False,
        "connector_active": False,
        "provider_id": "6ae9ad76b0cdfa7f4fa13fab",
        "connector_count": 0,
        "note": "Connect Google Calendar OAuth in ART -> Agent Lab -> Connectors to enable automatic server-side push. Instant Add-to-Google-Calendar links & .ics exports are active now.",
    }
    if not settings.art_api_key.strip():
        return info

    headers = {
        "x-api-key": settings.art_api_key.strip(),
        "projectkey": settings.art_project_key,
        "environmentname": settings.art_environment,
        "x-application-code": "AGENT_LAB",
    }
    try:
        pr = requests.get(
            f"{settings.art_base_url.rstrip('/')}/api/{settings.art_tenant}/agent-configuration/tools/provider/google_calendar",
            headers=headers,
            timeout=8,
        )
        if pr.status_code == 200:
            pdata = pr.json().get("data", {})
            info["provider_available"] = True
            info["provider_id"] = pdata.get("id", info["provider_id"])

        cr = requests.get(
            f"{settings.art_base_url.rstrip('/')}/api/{settings.art_tenant}/agent-configuration/connector/configs",
            headers=headers,
            timeout=8,
        )
        if cr.status_code == 200:
            configs = cr.json().get("data", {}).get("configurations", [])
            gcal_configs = [c for c in configs if "calendar" in str(c.get("provider", "")).lower()]
            info["connector_count"] = len(gcal_configs)
            info["connector_active"] = len(gcal_configs) > 0
            if info["connector_active"]:
                info["note"] = "ART Google Calendar OAuth connector is active."
    except Exception:
        pass
    return info


def build_google_calendar_url(appt: dict[str, Any]) -> str:
    """Build a direct Add-to-Google-Calendar URL pre-filled with hospital appointment details."""
    start_compact = f"{appt['slot_date'].replace('-', '')}T{appt['start_time'].replace(':', '')}00"
    end_compact = f"{appt['slot_date'].replace('-', '')}T{appt['end_time'].replace(':', '')}00"
    details = (
        f"Appointment Reference: {appt['appointment_ref']}\n"
        f"Patient: {appt['patient_name']} ({appt['patient_ref']})\n"
        f"Doctor: {appt['doctor_name']} ({appt.get('department', '')})\n"
        f"Treatment: {appt['treatment_label']}\n"
        f"Preparation: {appt.get('prep_note', 'Arrive 10 minutes early.')}"
    )
    params = urlencode(
        {
            "action": "TEMPLATE",
            "text": f"Harborview: {appt['treatment_label']} — {appt['doctor_name']}",
            "dates": f"{start_compact}/{end_compact}",
            "location": f"{appt['campus']}, {appt['room']}",
            "details": details,
        }
    )
    return f"https://calendar.google.com/calendar/render?{params}"


def build_ics_payload(appt: dict[str, Any]) -> str:
    """Generate RFC 5545 iCalendar (.ics) file content for an appointment."""
    start_compact = f"{appt['slot_date'].replace('-', '')}T{appt['start_time'].replace(':', '')}00"
    end_compact = f"{appt['slot_date'].replace('-', '')}T{appt['end_time'].replace(':', '')}00"
    now_compact = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    desc = (
        f"Ref: {appt['appointment_ref']} | Patient: {appt['patient_name']} | "
        f"Prep: {appt.get('prep_note', 'Arrive 10 min early.')}"
    ).replace("\n", " ")
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Harborview Medical Center//AI Receptionist//EN",
            "BEGIN:VEVENT",
            f"UID:{appt['appointment_ref']}@harborview.local",
            f"DTSTAMP:{now_compact}",
            f"DTSTART:{start_compact}",
            f"DTEND:{end_compact}",
            f"SUMMARY:{appt['treatment_label']} with {appt['doctor_name']}",
            f"LOCATION:{appt['campus']} - {appt['room']}",
            f"DESCRIPTION:{desc}",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )
