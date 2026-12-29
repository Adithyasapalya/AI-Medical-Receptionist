"""ART Platform client (Datalake v1 REST API & Agent Lab / Live Connect bridge).

Strictly creates and operates ONLY on `hospital_*` tables in ART Datalake.
Never modifies or deletes any existing `clinic_*` tables or existing agents.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import uuid
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from .config import settings


HOSPITAL_TABLE_SCHEMAS: dict[str, dict[str, Any]] = {
    "hospital_doctors": {
        "description": "Multi-department hospital doctors catalog",
        "columns": [
            {"name": "doctor_id", "display_name": "Doctor ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "name", "display_name": "Doctor Name", "data_type": "text", "nullable": False},
            {"name": "department", "display_name": "Department", "data_type": "text", "nullable": False},
            {"name": "specialty", "display_name": "Specialty", "data_type": "text", "nullable": False},
            {"name": "campus", "display_name": "Campus", "data_type": "text", "nullable": False},
            {"name": "room", "display_name": "Room", "data_type": "text", "nullable": False},
            {"name": "languages", "display_name": "Languages", "data_type": "text", "nullable": True},
            {"name": "bio", "display_name": "Bio", "data_type": "text", "nullable": True},
            {"name": "delay_minutes", "display_name": "Delay Minutes", "data_type": "integer", "nullable": False},
            {"name": "eligible_treatments", "display_name": "Eligible Treatments", "data_type": "json", "nullable": False},
        ],
    },
    "hospital_treatments": {
        "description": "Hospital treatments, durations, prep instructions, and approval flags",
        "columns": [
            {"name": "treatment_id", "display_name": "Treatment ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "department", "display_name": "Department", "data_type": "text", "nullable": False},
            {"name": "label", "display_name": "Treatment Label", "data_type": "text", "nullable": False},
            {"name": "duration_min", "display_name": "Duration (Min)", "data_type": "integer", "nullable": False},
            {"name": "fee_estimate", "display_name": "Fee Estimate", "data_type": "text", "nullable": True},
            {"name": "prep_note", "display_name": "Preparation Note", "data_type": "text", "nullable": True},
            {"name": "requires_approval", "display_name": "Requires Staff Approval", "data_type": "boolean", "nullable": False},
            {"name": "keywords", "display_name": "Triage Keywords", "data_type": "text", "nullable": True},
        ],
    },
    "hospital_availability_slots": {
        "description": "Bookable multi-department hospital slots",
        "columns": [
            {"name": "slot_id", "display_name": "Slot ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "doctor_id", "display_name": "Doctor ID", "data_type": "text", "nullable": False},
            {"name": "treatment_id", "display_name": "Treatment ID", "data_type": "text", "nullable": False},
            {"name": "slot_date", "display_name": "Slot Date", "data_type": "text", "nullable": False},
            {"name": "start_time", "display_name": "Start Time", "data_type": "text", "nullable": False},
            {"name": "end_time", "display_name": "End Time", "data_type": "text", "nullable": False},
            {"name": "campus", "display_name": "Campus", "data_type": "text", "nullable": False},
            {"name": "room", "display_name": "Room", "data_type": "text", "nullable": False},
            {"name": "status", "display_name": "Status", "data_type": "text", "nullable": False},
            {"name": "requires_staff_approval", "display_name": "Requires Approval", "data_type": "boolean", "nullable": False},
        ],
    },
    "hospital_appointments": {
        "description": "Hospital appointment bookings & lifecycle state",
        "columns": [
            {"name": "appointment_ref", "display_name": "Appointment Ref", "data_type": "text", "nullable": False, "unique": True},
            {"name": "patient_ref", "display_name": "Patient Ref", "data_type": "text", "nullable": False},
            {"name": "patient_name", "display_name": "Patient Name", "data_type": "text", "nullable": False},
            {"name": "patient_phone", "display_name": "Patient Phone", "data_type": "text", "nullable": False},
            {"name": "patient_email", "display_name": "Patient Email", "data_type": "text", "nullable": True},
            {"name": "doctor_id", "display_name": "Doctor ID", "data_type": "text", "nullable": False},
            {"name": "treatment_id", "display_name": "Treatment ID", "data_type": "text", "nullable": False},
            {"name": "slot_id", "display_name": "Slot ID", "data_type": "text", "nullable": False},
            {"name": "slot_date", "display_name": "Date", "data_type": "text", "nullable": False},
            {"name": "start_time", "display_name": "Start Time", "data_type": "text", "nullable": False},
            {"name": "end_time", "display_name": "End Time", "data_type": "text", "nullable": False},
            {"name": "campus", "display_name": "Campus", "data_type": "text", "nullable": False},
            {"name": "room", "display_name": "Room", "data_type": "text", "nullable": False},
            {"name": "status", "display_name": "Status", "data_type": "text", "nullable": False},
            {"name": "prep_note", "display_name": "Prep Note", "data_type": "text", "nullable": True},
            {"name": "previsit_completed", "display_name": "Pre-Visit Completed", "data_type": "boolean", "nullable": False},
            {"name": "notes", "display_name": "Notes", "data_type": "text", "nullable": True},
            {"name": "recorded_at", "display_name": "Recorded At", "data_type": "text", "nullable": False},
            {"name": "modified_at", "display_name": "Modified At", "data_type": "text", "nullable": False},
        ],
    },
    "hospital_handoffs": {
        "description": "Structured reception handoff tickets & escalations",
        "columns": [
            {"name": "handoff_id", "display_name": "Handoff ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "session_id", "display_name": "Session ID", "data_type": "text", "nullable": False},
            {"name": "patient_ref", "display_name": "Patient Ref", "data_type": "text", "nullable": False},
            {"name": "patient_name", "display_name": "Patient Name", "data_type": "text", "nullable": False},
            {"name": "reason", "display_name": "Reason", "data_type": "text", "nullable": False},
            {"name": "urgency", "display_name": "Urgency", "data_type": "text", "nullable": False},
            {"name": "summary", "display_name": "Summary", "data_type": "text", "nullable": False},
            {"name": "status", "display_name": "Status", "data_type": "text", "nullable": False},
            {"name": "assigned_staff", "display_name": "Assigned Staff", "data_type": "text", "nullable": True},
            {"name": "recorded_at", "display_name": "Recorded At", "data_type": "text", "nullable": False},
        ],
    },
    "hospital_queue_events": {
        "description": "Live waiting-room check-in queue tokens",
        "columns": [
            {"name": "event_id", "display_name": "Event ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "token", "display_name": "Queue Token", "data_type": "text", "nullable": False},
            {"name": "appointment_ref", "display_name": "Appointment Ref", "data_type": "text", "nullable": True},
            {"name": "patient_name", "display_name": "Patient Name", "data_type": "text", "nullable": False},
            {"name": "doctor_id", "display_name": "Doctor ID", "data_type": "text", "nullable": False},
            {"name": "campus", "display_name": "Campus", "data_type": "text", "nullable": False},
            {"name": "room", "display_name": "Room", "data_type": "text", "nullable": False},
            {"name": "status", "display_name": "Status", "data_type": "text", "nullable": False},
            {"name": "estimated_wait_min", "display_name": "Est Wait (Min)", "data_type": "integer", "nullable": False},
            {"name": "recorded_at", "display_name": "Recorded At", "data_type": "text", "nullable": False},
        ],
    },
    "hospital_interaction_outcomes": {
        "description": "Agent governance & policy decision trace log",
        "columns": [
            {"name": "trace_id", "display_name": "Trace ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "session_id", "display_name": "Session ID", "data_type": "text", "nullable": False},
            {"name": "intent", "display_name": "Intent", "data_type": "text", "nullable": False},
            {"name": "outcome", "display_name": "Outcome", "data_type": "text", "nullable": False},
            {"name": "policy_decision", "display_name": "Policy Decision", "data_type": "text", "nullable": False},
            {"name": "recorded_at", "display_name": "Recorded At", "data_type": "text", "nullable": False},
        ],
    },
    "hospital_previsit_intakes": {
        "description": "Patient pre-visit digital consent and intake forms",
        "columns": [
            {"name": "appointment_ref", "display_name": "Appointment Ref", "data_type": "text", "nullable": False, "unique": True},
            {"name": "allergies", "display_name": "Allergies", "data_type": "text", "nullable": False},
            {"name": "current_medications", "display_name": "Current Medications", "data_type": "text", "nullable": False},
            {"name": "has_metal_implants", "display_name": "Has Metal Implants", "data_type": "boolean", "nullable": False},
            {"name": "fasting_confirmed", "display_name": "Fasting Confirmed", "data_type": "boolean", "nullable": False},
            {"name": "consent_signed", "display_name": "Consent Signed", "data_type": "boolean", "nullable": False},
            {"name": "insurance_provider", "display_name": "Insurance Provider", "data_type": "text", "nullable": False},
            {"name": "emergency_contact", "display_name": "Emergency Contact", "data_type": "text", "nullable": True},
            {"name": "submitted_at", "display_name": "Submitted At", "data_type": "text", "nullable": False},
        ],
    },
    "hospital_chat_sessions": {
        "description": "Reception chat sessions & conversation context",
        "columns": [
            {"name": "session_id", "display_name": "Session ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "patient_ref", "display_name": "Patient Ref", "data_type": "text", "nullable": False},
            {"name": "patient_name", "display_name": "Patient Name", "data_type": "text", "nullable": True},
            {"name": "patient_phone", "display_name": "Patient Phone", "data_type": "text", "nullable": True},
            {"name": "channel", "display_name": "Channel", "data_type": "text", "nullable": False},
            {"name": "human_takeover", "display_name": "Human Takeover", "data_type": "boolean", "nullable": False},
            {"name": "context_json", "display_name": "Context JSON", "data_type": "json", "nullable": False},
            {"name": "recorded_at", "display_name": "Recorded At", "data_type": "text", "nullable": False},
            {"name": "modified_at", "display_name": "Modified At", "data_type": "text", "nullable": False},
        ],
    },
    "hospital_chat_messages": {
        "description": "Reception chat turn messages & structured cards",
        "columns": [
            {"name": "message_id", "display_name": "Message ID", "data_type": "text", "nullable": False, "unique": True},
            {"name": "session_id", "display_name": "Session ID", "data_type": "text", "nullable": False},
            {"name": "role", "display_name": "Role", "data_type": "text", "nullable": False},
            {"name": "content", "display_name": "Content", "data_type": "text", "nullable": False},
            {"name": "metadata_json", "display_name": "Metadata JSON", "data_type": "json", "nullable": False},
            {"name": "recorded_at", "display_name": "Recorded At", "data_type": "text", "nullable": False},
        ],
    },
}


class ArtClient:
    """Client for ART Datalake v1 and ART Agent Lab / Live Connect."""

    def __init__(self) -> None:
        self._collection_cache: dict[str, str] = {}

    def _auth_headers(self) -> dict[str, str]:
        key = settings.art_api_key.strip()
        if key.startswith("art_"):
            return {"x-api-key": key}
        return {"Authorization": f"Bearer {key}"}

    def _datalake_headers(self) -> dict[str, str]:
        return {
            **self._auth_headers(),
            "projectkey": settings.art_project_key,
            "environmentname": settings.art_environment,
            "x-application-code": "DATALAKE",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _agent_headers(self) -> dict[str, str]:
        return {
            **self._auth_headers(),
            "projectkey": settings.art_project_key,
            "environmentname": settings.art_environment,
            "x-application-code": "AGENT_LAB",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def is_configured(self) -> bool:
        return bool(settings.art_api_key.strip())

    def _datalake_base(self) -> str:
        return f"{settings.art_base_url.rstrip('/')}/api/{settings.art_tenant}/datalake/v1"

    def _agent_base(self) -> str:
        return f"{settings.art_base_url.rstrip('/')}/api/{settings.art_tenant}/agent-configuration"

    def invalidate_cache(self) -> None:
        self._collection_cache.clear()

    def get_status_sync(self) -> dict[str, Any]:
        total_tables = len(HOSPITAL_TABLE_SCHEMAS)
        status: dict[str, Any] = {
            "art_base_url": settings.art_base_url,
            "tenant": settings.art_tenant,
            "project": settings.art_project,
            "environment": settings.art_environment,
            "project_key": settings.art_project_key,
            "api_key_configured": self.is_configured(),
            "storage_backend": "sqlite_fallback",
            "agent_slug": settings.art_agent_slug,
            "agent_ref_configured": bool(settings.art_agent_ref.strip()),
            "datalake_reachable": False,
            "hospital_tables_present": [],
            "hospital_tables_missing": list(HOSPITAL_TABLE_SCHEMAS.keys()),
            "hospital_tables_total": total_tables,
            "playground_available": False,
            "error": None,
        }
        if not self.is_configured():
            status["error"] = "ART_API_KEY not set (create an API Key in ART -> Platform Settings -> API Keys)."
            return status

        try:
            names = self.list_collection_ids_sync(force_refresh=True)
            present = [t for t in HOSPITAL_TABLE_SCHEMAS if t in names]
            missing = [t for t in HOSPITAL_TABLE_SCHEMAS if t not in names]
            status["datalake_reachable"] = True
            status["storage_backend"] = "art_datalake"
            status["hospital_tables_present"] = present
            status["hospital_tables_missing"] = missing
            status["table_ids"] = {k: names[k] for k in present}

            pg = requests.get(
                f"{self._agent_base()}/playground",
                headers=self._agent_headers(),
                timeout=10,
            )
            if pg.status_code == 200:
                status["playground_available"] = bool(pg.json().get("data", {}).get("available"))
        except Exception as exc:
            status["error"] = str(exc)
        return status

    async def get_status(self) -> dict[str, Any]:
        return await asyncio.to_thread(self.get_status_sync)

    def list_collection_ids_sync(self, force_refresh: bool = False) -> dict[str, str]:
        if not self.is_configured():
            return {}
        if self._collection_cache and not force_refresh:
            return dict(self._collection_cache)
        resp = requests.get(
            f"{self._datalake_base()}/collections",
            params={"page": 1, "page_size": 100, "status": "active", "include_system": "false"},
            headers=self._datalake_headers(),
            timeout=12,
        )
        resp.raise_for_status()
        mapping = {c["name"]: c["id"] for c in resp.json().get("data", []) if "name" in c and "id" in c}
        self._collection_cache = mapping
        return dict(mapping)

    def _create_collection_with_columns(self, table_name: str, spec: dict[str, Any]) -> str:
        if not table_name.startswith("hospital_"):
            raise ValueError(f"Refusing to create non-hospital table: {table_name}")

        r = requests.post(
            f"{self._datalake_base()}/collections",
            headers=self._datalake_headers(),
            json={
                "name": table_name,
                "description": spec["description"],
                "schema": {"columns": []},
            },
            timeout=15,
        )
        if r.status_code not in (200, 201):
            raise RuntimeError(f"Failed creating {table_name}: HTTP {r.status_code} {r.text[:250]}")

        col_data = r.json()["data"]
        col_id = col_data["id"]
        revision = int(col_data.get("revision", 1))

        for col in spec["columns"]:
            col_payload = {
                "name": col["name"],
                "display_name": col["display_name"],
                "description": col.get("description", ""),
                "data_type": col["data_type"],
                "nullable": bool(col.get("nullable", True)),
                "unique": bool(col.get("unique", False)),
                "primary_key": bool(col.get("primary_key", False)),
                "validation": None,
                "expected_revision": revision,
            }
            cr = requests.post(
                f"{self._datalake_base()}/collections/{col_id}/columns",
                headers=self._datalake_headers(),
                json=col_payload,
                timeout=12,
            )
            if cr.status_code not in (200, 201):
                raise RuntimeError(
                    f"Failed adding column {table_name}.{col['name']} (rev {revision}): HTTP {cr.status_code} {cr.text[:200]}"
                )
            revision = int(cr.json().get("data", {}).get("revision", revision + 1))

        self._collection_cache[table_name] = col_id
        return col_id

    def _ensure_missing_columns(self, table_name: str, col_id: str, spec: dict[str, Any]) -> None:
        meta_resp = requests.get(
            f"{self._datalake_base()}/collections/{col_id}",
            headers=self._datalake_headers(),
            timeout=12,
        )
        if meta_resp.status_code != 200:
            return
        col_data = meta_resp.json().get("data", {})
        existing_cols = {c["name"] for c in col_data.get("schema", {}).get("columns", [])}
        revision = int(col_data.get("revision", 1))
        for col in spec["columns"]:
            if col["name"] in existing_cols:
                continue
            col_payload = {
                "name": col["name"],
                "display_name": col["display_name"],
                "description": col.get("description", ""),
                "data_type": col["data_type"],
                "nullable": bool(col.get("nullable", True)),
                "unique": bool(col.get("unique", False)),
                "primary_key": bool(col.get("primary_key", False)),
                "validation": None,
                "expected_revision": revision,
            }
            cr = requests.post(
                f"{self._datalake_base()}/collections/{col_id}/columns",
                headers=self._datalake_headers(),
                json=col_payload,
                timeout=12,
            )
            if cr.status_code not in (200, 201):
                raise RuntimeError(
                    f"Failed adding column {table_name}.{col['name']} (rev {revision}): HTTP {cr.status_code} {cr.text[:200]}"
                )
            revision = int(cr.json().get("data", {}).get("revision", revision + 1))

    def ensure_hospital_tables_sync(self) -> dict[str, Any]:
        """Ensure all 10 `hospital_*` tables and columns exist in ART Datalake (never touches `clinic_*`)."""
        if not self.is_configured():
            return {"ok": False, "message": "ART_API_KEY is required."}
        existing = self.list_collection_ids_sync(force_refresh=True)
        created: list[str] = []
        for table_name, spec in HOSPITAL_TABLE_SCHEMAS.items():
            if table_name not in existing:
                col_id = self._create_collection_with_columns(table_name, spec)
                existing[table_name] = col_id
                created.append(table_name)
            else:
                self._ensure_missing_columns(table_name, existing[table_name], spec)
        return {
            "ok": True,
            "tables_created": created,
            "table_ids": {k: existing[k] for k in HOSPITAL_TABLE_SCHEMAS if k in existing},
        }

    def list_records_sync(self, table_name: str, q: str = "") -> list[dict[str, Any]]:
        """Fetch all records from a `hospital_*` table, returning {id, revision, data}."""
        if not table_name.startswith("hospital_"):
            raise ValueError("Restricted to hospital_* tables only.")
        col_id = self.list_collection_ids_sync().get(table_name)
        if not col_id:
            return []
        all_rows: list[dict[str, Any]] = []
        page = 1
        while True:
            resp = requests.get(
                f"{self._datalake_base()}/collections/{col_id}/records",
                params={"page": page, "page_size": 100, "q": q},
                headers=self._datalake_headers(),
                timeout=15,
            )
            resp.raise_for_status()
            body = resp.json()
            rows = body.get("data", [])
            all_rows.extend(rows)
            total_pages = int(body.get("meta", {}).get("total_pages", 1) or 1)
            if page >= total_pages or not rows:
                break
            page += 1
        return all_rows

    def insert_record_sync(self, table_name: str, row_data: dict[str, Any]) -> dict[str, Any]:
        if not table_name.startswith("hospital_"):
            raise ValueError("Restricted to hospital_* tables only.")
        col_id = self.list_collection_ids_sync().get(table_name)
        if not col_id:
            ensured = self.ensure_hospital_tables_sync()
            col_id = ensured.get("table_ids", {}).get(table_name)
        if not col_id:
            raise RuntimeError(f"ART Datalake collection {table_name} not found.")
        r = requests.post(
            f"{self._datalake_base()}/collections/{col_id}/records",
            headers=self._datalake_headers(),
            json={"data": row_data},
            timeout=12,
        )
        if r.status_code not in (200, 201):
            raise RuntimeError(f"Insert into {table_name} failed: HTTP {r.status_code} {r.text[:250]}")
        return r.json()["data"]

    def update_record_sync(
        self,
        table_name: str,
        record_id: str,
        merged_data: dict[str, Any],
        expected_revision: int,
    ) -> dict[str, Any]:
        """Update an existing record using PUT + expected_revision optimistic locking."""
        if not table_name.startswith("hospital_"):
            raise ValueError("Restricted to hospital_* tables only.")
        col_id = self.list_collection_ids_sync().get(table_name)
        if not col_id:
            raise RuntimeError(f"ART Datalake collection {table_name} not found.")
        r = requests.put(
            f"{self._datalake_base()}/collections/{col_id}/records/{record_id}",
            headers=self._datalake_headers(),
            json={"data": merged_data, "expected_revision": expected_revision},
            timeout=12,
        )
        if r.status_code == 409:
            raise ValueError("Record was modified concurrently; please retry.")
        if r.status_code not in (200, 201):
            raise RuntimeError(f"Update on {table_name}/{record_id} failed: HTTP {r.status_code} {r.text[:250]}")
        return r.json()["data"]

    def provision_hospital_tables_sync(
        self,
        doctors: list[dict[str, Any]],
        treatments: list[dict[str, Any]],
        slots: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Create ONLY new `hospital_*` tables in ART Datalake and seed initial rows if empty."""
        if not self.is_configured():
            return {"ok": False, "message": "ART_API_KEY is required before provisioning ART Datalake tables."}

        ensured = self.ensure_hospital_tables_sync()
        if not ensured.get("ok"):
            return ensured

        rows_synced: dict[str, int] = {}
        seed_map: dict[str, list[dict[str, Any]]] = {
            "hospital_doctors": [
                {
                    "doctor_id": d["doctor_id"],
                    "name": d["name"],
                    "department": d["department"],
                    "specialty": d["specialty"],
                    "campus": d["campus"],
                    "room": d["room"],
                    "languages": d["languages"],
                    "bio": d["bio"],
                    "delay_minutes": int(d["delay_minutes"]),
                    "eligible_treatments": d["eligible_treatments"],
                }
                for d in doctors
            ],
            "hospital_treatments": [
                {
                    "treatment_id": t["treatment_id"],
                    "department": t["department"],
                    "label": t["label"],
                    "duration_min": int(t["duration_min"]),
                    "fee_estimate": t["fee_estimate"],
                    "prep_note": t["prep_note"],
                    "requires_approval": bool(t["requires_approval"]),
                    "keywords": t["keywords"],
                }
                for t in treatments
            ],
            "hospital_availability_slots": [
                {
                    "slot_id": s["slot_id"],
                    "doctor_id": s["doctor_id"],
                    "treatment_id": s["treatment_id"],
                    "slot_date": s["slot_date"],
                    "start_time": s["start_time"],
                    "end_time": s["end_time"],
                    "campus": s["campus"],
                    "room": s["room"],
                    "status": s["status"],
                    "requires_staff_approval": bool(s["requires_staff_approval"]),
                }
                for s in slots
            ],
        }

        for t_name, items in seed_map.items():
            existing_rows = self.list_records_sync(t_name)
            if len(existing_rows) == 0:
                inserted = 0
                for row in items:
                    self.insert_record_sync(t_name, row)
                    inserted += 1
                rows_synced[t_name] = inserted

        return {
            "ok": True,
            "message": "ART Datalake hospital_* tables provisioned and seeded.",
            "tables_created": ensured.get("tables_created", []),
            "rows_synced": rows_synced,
            "details": {"table_ids": ensured.get("table_ids", {})},
        }

    async def provision_hospital_tables(
        self,
        doctors: list[dict[str, Any]],
        treatments: list[dict[str, Any]],
        slots: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self.provision_hospital_tables_sync, doctors, treatments, slots)

    def push_record_sync(self, table_name: str, row_data: dict[str, Any]) -> bool:
        if not self.is_configured() or not table_name.startswith("hospital_"):
            return False
        try:
            self.insert_record_sync(table_name, row_data)
            return True
        except Exception:
            return False

    async def push_record(self, table_name: str, row_data: dict[str, Any]) -> bool:
        return await asyncio.to_thread(self.push_record_sync, table_name, row_data)

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("WebSocket closed")
            buf.extend(chunk)
        return bytes(buf)

    def _send_ws_json(self, sock: socket.socket, payload: dict[str, Any]) -> None:
        payload_bytes = json.dumps(payload).encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload_bytes)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload_bytes))
        sock.sendall(bytes(header) + masked)

    def _recv_ws_json(self, sock: socket.socket) -> Optional[dict[str, Any]]:
        while True:
            hdr = self._recv_exact(sock, 2)
            opcode = hdr[0] & 0x0F
            plen = hdr[1] & 0x7F
            if plen == 126:
                plen = struct.unpack("!H", self._recv_exact(sock, 2))[0]
            elif plen == 127:
                plen = struct.unpack("!Q", self._recv_exact(sock, 8))[0]
            if hdr[1] & 0x80:
                mask = self._recv_exact(sock, 4)
                raw = self._recv_exact(sock, plen)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(raw))
            else:
                data = self._recv_exact(sock, plen)
            if opcode == 0x8:
                return None
            if opcode == 0x9:
                # Pong
                sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                continue
            if opcode in (0x1, 0x2):
                return json.loads(data.decode("utf-8"))

    def _get_session_access_token_sync(self) -> Optional[str]:
        if not (settings.art_login_email.strip() and settings.art_login_password.strip()):
            return None

        import time
        cached_tok = getattr(self, "_cached_session_token", None)
        cached_exp = getattr(self, "_cached_session_token_exp", 0.0)
        if cached_tok and time.time() < cached_exp:
            return cached_tok

        import base64
        import hashlib
        import os
        import secrets
        import urllib.parse

        base = settings.art_base_url.rstrip("/")
        redirect_uri = f"{base}/"
        verifier = base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)

        session = requests.Session()
        r1 = session.get(
            f"{base}/idp/auth/tenant/login",
            params={
                "redirect-uri": redirect_uri,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": state,
            },
            timeout=10,
        )
        if r1.status_code != 200:
            return None

        r2 = session.post(
            f"{base}/idp/auth/tenant/login",
            data={
                "redirect_uri": redirect_uri,
                "scope": "auth",
                "signupPath": "/idp/auth/tenant/register",
                "client_id": "web-client",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": state,
                "email": settings.art_login_email.strip(),
                "password": settings.art_login_password.strip(),
            },
            allow_redirects=False,
            timeout=10,
        )
        loc = r2.headers.get("Location", "")
        if loc.startswith("/"):
            r2b = session.get(f"{base}{loc}", allow_redirects=False, timeout=10)
            loc = r2b.headers.get("Location", "")

        code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query).get("code", [None])[0]
        if not code:
            return None

        r3 = session.post(
            f"{base}/idp/auth/{settings.art_tenant}/token-exchange",
            json={
                "code": code,
                "redirect_uri": redirect_uri,
                "tenant_name": settings.art_tenant,
                "code_verifier": verifier,
                "device_id": "web-client-device",
                "device_name": "Browser",
                "platform": "web",
                "app_version": "1.0.0",
            },
            timeout=10,
        )
        if r3.status_code != 200:
            return None
        body = r3.json()
        tok = body.get("data", {}).get("access_token") or body.get("access_token")
        if tok:
            self._cached_session_token = tok
            self._cached_session_token_exp = time.time() + 900
        return tok

    def invoke_agent_lab_sync(self, session_id: str, user_message: str) -> Optional[str]:
        """Invoke an ART Agent Lab agent over ART's /ws/auth/token + /ws/v1/connect protocol."""
        ref = settings.art_agent_ref.strip()
        if not ref:
            return None
        try:
            session_token = self._get_session_access_token_sync()
            if not session_token:
                return None

            ws_auth_url = f"{settings.art_base_url.rstrip('/')}/ws/auth/token"
            auth_resp = requests.post(
                ws_auth_url,
                headers={
                    "x-org": settings.art_tenant,
                    "projectkey": settings.art_project_key,
                    "environment": settings.art_environment,
                    "t-pass": session_token,
                    "content-type": "application/json",
                },
                json={},
                timeout=10,
            )
            if auth_resp.status_code != 200:
                return None
            ws_token = auth_resp.json().get("data", {}).get("access_token")
            if not ws_token:
                return None

            parsed_url = urlparse(settings.art_base_url)
            host = parsed_url.hostname or "demo.arealtimetech.com"
            port = parsed_url.port or (443 if parsed_url.scheme == "https" else 80)
            raw_sock = socket.create_connection((host, port), timeout=25)
            sock = ssl.create_default_context().wrap_socket(raw_sock, server_hostname=host) if parsed_url.scheme == "https" else raw_sock

            key = base64.b64encode(os.urandom(16)).decode("ascii")
            ws_path = (
                f"/ws/v1/connect?connection_id=&Org-Title={settings.art_tenant}"
                f"&token={ws_token}&environment={settings.art_environment}&project-key={settings.art_project_key}"
            )
            handshake = (
                f"GET {ws_path} HTTP/1.1\r\n"
                f"Host: {host}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(handshake.encode("ascii"))
            resp_head = sock.recv(4096)
            if b"101" not in resp_head.splitlines()[0]:
                sock.close()
                return None

            ready_msg = self._recv_ws_json(sock)
            if not ready_msg:
                sock.close()
                return None
            ready_content = json.loads(ready_msg.get("content", "{}")) if isinstance(ready_msg.get("content"), str) else ready_msg.get("content", {})
            conn_id = ready_content.get("connection_id", "")

            channel = ref if ref.startswith("agent_com_") else f"agent_com_{ref}"
            try:
                thread_uuid = str(uuid.UUID(session_id))
            except ValueError:
                thread_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, session_id or "default"))

            self._send_ws_json(
                sock,
                {
                    "from": conn_id,
                    "channel": "art_secure",
                    "event": "channel-subscribe",
                    "content": json.dumps({"channel": channel}),
                    "ref_id": f"{conn_id}_secure_{uuid.uuid4().hex[:8]}",
                },
            )
            self._send_ws_json(
                sock,
                {
                    "from": conn_id,
                    "to": [],
                    "channel": channel,
                    "event": "user_input",
                    "content": json.dumps({"user_input": user_message, "thread_id": thread_uuid}),
                    "ref_id": f"{conn_id}_{channel}_1",
                    "thread_id": thread_uuid,
                    "execution_origin": "playground",
                },
            )

            for _ in range(30):
                frame = self._recv_ws_json(sock)
                if not frame:
                    break
                if frame.get("channel") != channel:
                    continue
                parsed = frame.get("content")
                while isinstance(parsed, str):
                    try:
                        parsed = json.loads(parsed)
                    except json.JSONDecodeError:
                        break
                if isinstance(parsed, dict) and parsed.get("status") == "final_response" and parsed.get("message"):
                    sock.close()
                    return str(parsed["message"])
                if isinstance(parsed, dict) and parsed.get("message") and parsed.get("type") == "agent_general_response":
                    sock.close()
                    return str(parsed["message"])
            sock.close()
            return None
        except Exception:
            return None

    async def invoke_agent_lab(self, session_id: str, user_message: str) -> Optional[str]:
        return await asyncio.to_thread(self.invoke_agent_lab_sync, session_id, user_message)


art_client = ArtClient()
