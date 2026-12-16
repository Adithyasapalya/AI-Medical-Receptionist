"""Unified storage repository supporting ART Datalake (primary) and SQLite (offline fallback)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime
from typing import Any, Optional, Protocol

from .art_client import art_client
from .database import DOCTORS, TREATMENTS, db_session, generate_seed_slots, init_db


class HospitalStore(Protocol):
    backend_name: str

    def list_treatments(self) -> list[dict[str, Any]]: ...
    def list_doctors(self) -> list[dict[str, Any]]: ...
    def list_slots(self) -> list[dict[str, Any]]: ...
    def get_slot(self, slot_id: str) -> Optional[dict[str, Any]]: ...
    def insert_slot(self, slot: dict[str, Any]) -> None: ...
    def update_slot_status(self, slot_id: str, new_status: str, expected_status: Optional[str] = None) -> None: ...
    def list_appointments(self) -> list[dict[str, Any]]: ...
    def get_appointment(self, appointment_ref: str) -> Optional[dict[str, Any]]: ...
    def insert_appointment(self, appt: dict[str, Any]) -> None: ...
    def update_appointment(self, appointment_ref: str, updates: dict[str, Any]) -> None: ...
    def list_handoffs(self) -> list[dict[str, Any]]: ...
    def insert_handoff(self, handoff: dict[str, Any]) -> None: ...
    def resolve_handoffs_for_appointment(self, appointment_ref: str, staff_name: str) -> None: ...
    def update_handoffs_for_session(self, session_id: str, staff_name: str, resolve: bool) -> None: ...
    def list_queue_events(self) -> list[dict[str, Any]]: ...
    def insert_queue_event(self, event: dict[str, Any]) -> None: ...
    def complete_queue_for_appointment(self, appointment_ref: str) -> None: ...
    def insert_outcome(self, outcome: dict[str, Any]) -> None: ...
    def save_previsit_intake(self, intake: dict[str, Any]) -> None: ...
    def get_previsit_intake(self, appointment_ref: str) -> Optional[dict[str, Any]]: ...
    def get_session(self, session_id: str) -> Optional[dict[str, Any]]: ...
    def get_or_create_session(
        self, session_id: str, patient_name: Optional[str], patient_phone: Optional[str], channel: str
    ) -> dict[str, Any]: ...
    def update_session(self, session_id: str, updates: dict[str, Any]) -> None: ...
    def list_messages(self, session_id: str) -> list[dict[str, Any]]: ...
    def insert_message(self, msg: dict[str, Any]) -> None: ...


class SqliteStore:
    """Local SQLite store used when ART_API_KEY is not configured."""

    backend_name = "sqlite_fallback"

    def list_treatments(self) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM hospital_treatments ORDER BY department, label").fetchall()
            return [{**dict(r), "requires_approval": bool(r["requires_approval"])} for r in rows]

    def list_doctors(self) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM hospital_doctors ORDER BY department, name").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["eligible_treatments"] = json.loads(d.pop("eligible_treatments_json"))
                out.append(d)
            return out

    def list_slots(self) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM hospital_availability_slots ORDER BY slot_date ASC, start_time ASC"
            ).fetchall()
            return [{**dict(r), "requires_staff_approval": bool(r["requires_staff_approval"])} for r in rows]

    def get_slot(self, slot_id: str) -> Optional[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            r = conn.execute("SELECT * FROM hospital_availability_slots WHERE slot_id = ?", (slot_id,)).fetchone()
            return {**dict(r), "requires_staff_approval": bool(r["requires_staff_approval"])} if r else None

    def insert_slot(self, slot: dict[str, Any]) -> None:
        init_db()
        with db_session() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO hospital_availability_slots
                (slot_id, doctor_id, treatment_id, slot_date, start_time, end_time, campus, room, status, requires_staff_approval)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    slot["slot_id"],
                    slot["doctor_id"],
                    slot["treatment_id"],
                    slot["slot_date"],
                    slot["start_time"],
                    slot["end_time"],
                    slot["campus"],
                    slot["room"],
                    slot.get("status", "available"),
                    1 if slot.get("requires_staff_approval") else 0,
                ),
            )

    def update_slot_status(self, slot_id: str, new_status: str, expected_status: Optional[str] = None) -> None:
        with db_session() as conn:
            if expected_status is not None:
                res = conn.execute(
                    "UPDATE hospital_availability_slots SET status = ? WHERE slot_id = ? AND status = ?",
                    (new_status, slot_id, expected_status),
                )
                if res.rowcount == 0:
                    raise ValueError(f"Slot {slot_id} is no longer {expected_status}.")
            else:
                conn.execute(
                    "UPDATE hospital_availability_slots SET status = ? WHERE slot_id = ?",
                    (new_status, slot_id),
                )

    def list_appointments(self) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM hospital_appointments ORDER BY slot_date ASC, start_time ASC"
            ).fetchall()
            return [{**dict(r), "previsit_completed": bool(r["previsit_completed"])} for r in rows]

    def get_appointment(self, appointment_ref: str) -> Optional[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            r = conn.execute(
                "SELECT * FROM hospital_appointments WHERE UPPER(appointment_ref) = UPPER(?)",
                (appointment_ref.strip(),),
            ).fetchone()
            return {**dict(r), "previsit_completed": bool(r["previsit_completed"])} if r else None

    def insert_appointment(self, appt: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO hospital_appointments
                (appointment_ref, patient_ref, patient_name, patient_phone, patient_email,
                 doctor_id, treatment_id, slot_id, slot_date, start_time, end_time,
                 campus, room, status, prep_note, previsit_completed, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    appt["appointment_ref"],
                    appt["patient_ref"],
                    appt["patient_name"],
                    appt["patient_phone"],
                    appt.get("patient_email", ""),
                    appt["doctor_id"],
                    appt["treatment_id"],
                    appt["slot_id"],
                    appt["slot_date"],
                    appt["start_time"],
                    appt["end_time"],
                    appt["campus"],
                    appt["room"],
                    appt["status"],
                    appt.get("prep_note", ""),
                    1 if appt.get("previsit_completed") else 0,
                    appt.get("notes", ""),
                    appt["created_at"],
                    appt["updated_at"],
                ),
            )

    def update_appointment(self, appointment_ref: str, updates: dict[str, Any]) -> None:
        if not updates:
            return
        fields = []
        values = []
        for k, v in updates.items():
            fields.append(f"{k} = ?")
            values.append(1 if k == "previsit_completed" and v else (0 if k == "previsit_completed" else v))
        values.append(appointment_ref.strip())
        with db_session() as conn:
            conn.execute(
                f"UPDATE hospital_appointments SET {', '.join(fields)} WHERE UPPER(appointment_ref) = UPPER(?)",
                values,
            )

    def list_handoffs(self) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM hospital_handoffs ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def insert_handoff(self, handoff: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO hospital_handoffs
                (handoff_id, session_id, patient_ref, patient_name, reason, urgency, summary, status, assigned_staff, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    handoff["handoff_id"],
                    handoff["session_id"],
                    handoff["patient_ref"],
                    handoff["patient_name"],
                    handoff["reason"],
                    handoff["urgency"],
                    handoff["summary"],
                    handoff["status"],
                    handoff["assigned_staff"],
                    handoff["created_at"],
                ),
            )

    def resolve_handoffs_for_appointment(self, appointment_ref: str, staff_name: str) -> None:
        with db_session() as conn:
            conn.execute(
                "UPDATE hospital_handoffs SET status = 'resolved', assigned_staff = ? WHERE summary LIKE ? AND status = 'open'",
                (staff_name, f"%{appointment_ref}%"),
            )

    def update_handoffs_for_session(self, session_id: str, staff_name: str, resolve: bool) -> None:
        with db_session() as conn:
            if resolve:
                conn.execute(
                    "UPDATE hospital_handoffs SET status = 'resolved', assigned_staff = ? WHERE session_id = ? AND status = 'open'",
                    (staff_name, session_id),
                )
            else:
                conn.execute(
                    "UPDATE hospital_handoffs SET assigned_staff = ? WHERE session_id = ? AND status = 'open'",
                    (staff_name, session_id),
                )

    def list_queue_events(self) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute("SELECT * FROM hospital_queue_events ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def insert_queue_event(self, event: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO hospital_queue_events
                (event_id, token, appointment_ref, patient_name, doctor_id, campus, room, status, estimated_wait_min, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["event_id"],
                    event["token"],
                    event.get("appointment_ref"),
                    event["patient_name"],
                    event["doctor_id"],
                    event["campus"],
                    event["room"],
                    event["status"],
                    event["estimated_wait_min"],
                    event["created_at"],
                ),
            )

    def complete_queue_for_appointment(self, appointment_ref: str) -> None:
        with db_session() as conn:
            conn.execute(
                "UPDATE hospital_queue_events SET status = 'completed' WHERE UPPER(appointment_ref) = UPPER(?) AND status = 'waiting'",
                (appointment_ref.strip(),),
            )

    def insert_outcome(self, outcome: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO hospital_interaction_outcomes
                (trace_id, session_id, intent, outcome, policy_decision, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    outcome["trace_id"],
                    outcome["session_id"],
                    outcome["intent"],
                    outcome["outcome"],
                    outcome["policy_decision"],
                    outcome["created_at"],
                ),
            )

    def save_previsit_intake(self, intake: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO previsit_intakes
                (appointment_ref, allergies, current_medications, has_metal_implants, fasting_confirmed,
                 consent_signed, insurance_provider, emergency_contact, submitted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    intake["appointment_ref"],
                    intake["allergies"],
                    intake["current_medications"],
                    1 if intake["has_metal_implants"] else 0,
                    1 if intake["fasting_confirmed"] else 0,
                    1 if intake["consent_signed"] else 0,
                    intake["insurance_provider"],
                    intake.get("emergency_contact", ""),
                    intake["submitted_at"],
                ),
            )

    def get_previsit_intake(self, appointment_ref: str) -> Optional[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            r = conn.execute(
                "SELECT * FROM previsit_intakes WHERE UPPER(appointment_ref) = UPPER(?)",
                (appointment_ref.strip(),),
            ).fetchone()
            if not r:
                return None
            d = dict(r)
            d["has_metal_implants"] = bool(d["has_metal_implants"])
            d["fasting_confirmed"] = bool(d["fasting_confirmed"])
            d["consent_signed"] = bool(d["consent_signed"])
            return d

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            r = conn.execute("SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not r:
                return None
            data = dict(r)
            data["human_takeover"] = bool(data["human_takeover"])
            data["context"] = json.loads(data.pop("context_json") or "{}")
            return data

    def get_or_create_session(
        self, session_id: str, patient_name: Optional[str], patient_phone: Optional[str], channel: str
    ) -> dict[str, Any]:
        init_db()
        now = datetime.now().isoformat(timespec="seconds")
        with db_session() as conn:
            row = conn.execute("SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                p_ref = f"PT-{uuid.uuid4().hex[:4].upper()}"
                conn.execute(
                    """
                    INSERT INTO chat_sessions (session_id, patient_ref, patient_name, patient_phone, channel, human_takeover, context_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 0, '{}', ?, ?)
                    """,
                    (session_id, p_ref, patient_name or "", patient_phone or "", channel, now, now),
                )
                row = conn.execute("SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            elif patient_name or patient_phone:
                conn.execute(
                    """
                    UPDATE chat_sessions
                    SET patient_name = COALESCE(NULLIF(?, ''), patient_name),
                        patient_phone = COALESCE(NULLIF(?, ''), patient_phone),
                        updated_at = ?
                    WHERE session_id = ?
                    """,
                    (patient_name or "", patient_phone or "", now, session_id),
                )
                row = conn.execute("SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)).fetchone()

            data = dict(row)
            data["human_takeover"] = bool(data["human_takeover"])
            data["context"] = json.loads(data.pop("context_json") or "{}")
            return data

    def update_session(self, session_id: str, updates: dict[str, Any]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with db_session() as conn:
            row = conn.execute("SELECT * FROM chat_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                return
            fields = ["updated_at = ?"]
            vals: list[Any] = [now]
            if "context" in updates:
                fields.append("context_json = ?")
                vals.append(json.dumps(updates["context"]))
            if updates.get("patient_name"):
                fields.append("patient_name = ?")
                vals.append(updates["patient_name"])
            if updates.get("patient_phone"):
                fields.append("patient_phone = ?")
                vals.append(updates["patient_phone"])
            if "human_takeover" in updates:
                fields.append("human_takeover = ?")
                vals.append(1 if updates["human_takeover"] else 0)
            vals.append(session_id)
            conn.execute(f"UPDATE chat_sessions SET {', '.join(fields)} WHERE session_id = ?", vals)

    def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        init_db()
        with db_session() as conn:
            rows = conn.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC, rowid ASC",
                (session_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metadata"] = json.loads(d.pop("metadata_json") or "{}")
                out.append(d)
            return out

    def insert_message(self, msg: dict[str, Any]) -> None:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO chat_messages (id, session_id, role, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    msg["message_id"],
                    msg["session_id"],
                    msg["role"],
                    msg["content"],
                    json.dumps(msg["metadata_json"]),
                    msg["created_at"],
                ),
            )


class ArtDatalakeStore:
    """Primary ART Datalake store operating directly on `hospital_*` tables."""

    backend_name = "art_datalake"

    def __init__(self) -> None:
        self._seed_lock = threading.Lock()
        self._bootstrapped = False
        self._catalog_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def _ensure_ready(self) -> None:
        if self._bootstrapped:
            return
        with self._seed_lock:
            if self._bootstrapped:
                return
            art_client.provision_hospital_tables_sync(DOCTORS, TREATMENTS, generate_seed_slots())
            self._bootstrapped = True

    def reset_bootstrap_flag(self) -> None:
        self._bootstrapped = False
        self._catalog_cache.clear()

    @staticmethod
    def _to_art(data: dict[str, Any]) -> dict[str, Any]:
        out = dict(data)
        if "created_at" in out:
            out["recorded_at"] = out.pop("created_at")
        if "updated_at" in out:
            out["modified_at"] = out.pop("updated_at")
        return out

    @staticmethod
    def _from_art(data: dict[str, Any]) -> dict[str, Any]:
        out = dict(data)
        if "recorded_at" in out and "created_at" not in out:
            out["created_at"] = out["recorded_at"]
        if "modified_at" in out and "updated_at" not in out:
            out["updated_at"] = out["modified_at"]
        return out

    def _rows(self, table: str) -> list[dict[str, Any]]:
        self._ensure_ready()
        return [{**r, "data": self._from_art(r["data"])} for r in art_client.list_records_sync(table)]

    def _find_one(self, table: str, key: str, value: str) -> Optional[dict[str, Any]]:
        for rec in self._rows(table):
            if str(rec["data"].get(key, "")).upper() == value.strip().upper():
                return rec
        return None

    def _cached_rows(self, table: str, ttl_seconds: float = 60.0) -> list[dict[str, Any]]:
        now = time.monotonic()
        cached = self._catalog_cache.get(table)
        if cached and (now - cached[0]) < ttl_seconds:
            return cached[1]
        rows = self._rows(table)
        self._catalog_cache[table] = (now, rows)
        return rows

    def list_treatments(self) -> list[dict[str, Any]]:
        items = [r["data"] for r in self._cached_rows("hospital_treatments")]
        items.sort(key=lambda t: (t.get("department", ""), t.get("label", "")))
        return items

    def list_doctors(self) -> list[dict[str, Any]]:
        items = []
        for r in self._cached_rows("hospital_doctors"):
            d = dict(r["data"])
            elig = d.get("eligible_treatments", [])
            if isinstance(elig, str):
                elig = [x.strip() for x in elig.split(",") if x.strip()]
            d["eligible_treatments"] = elig
            items.append(d)
        items.sort(key=lambda d: (d.get("department", ""), d.get("name", "")))
        return items

    def list_slots(self) -> list[dict[str, Any]]:
        items = [r["data"] for r in self._cached_rows("hospital_availability_slots", ttl_seconds=5.0)]
        items.sort(key=lambda s: (s.get("slot_date", ""), s.get("start_time", "")))
        return items

    def get_slot(self, slot_id: str) -> Optional[dict[str, Any]]:
        rec = self._find_one("hospital_availability_slots", "slot_id", slot_id)
        return rec["data"] if rec else None

    def insert_slot(self, slot: dict[str, Any]) -> None:
        self._ensure_ready()
        if not self._find_one("hospital_availability_slots", "slot_id", slot["slot_id"]):
            art_client.insert_record_sync("hospital_availability_slots", slot)
            self._catalog_cache.pop("hospital_availability_slots", None)

    def update_slot_status(self, slot_id: str, new_status: str, expected_status: Optional[str] = None) -> None:
        rec = self._find_one("hospital_availability_slots", "slot_id", slot_id)
        if not rec:
            raise ValueError(f"Slot {slot_id} does not exist.")
        if expected_status is not None and rec["data"].get("status") != expected_status:
            raise ValueError(f"Slot {slot_id} is no longer {expected_status} (current: {rec['data'].get('status')}).")
        merged = {**rec["data"], "status": new_status}
        art_client.update_record_sync(
            "hospital_availability_slots",
            rec["id"],
            merged,
            int(rec["revision"]),
        )
        self._catalog_cache.pop("hospital_availability_slots", None)

    def list_appointments(self) -> list[dict[str, Any]]:
        items = [r["data"] for r in self._rows("hospital_appointments")]
        items.sort(key=lambda a: (a.get("slot_date", ""), a.get("start_time", "")))
        return items

    def get_appointment(self, appointment_ref: str) -> Optional[dict[str, Any]]:
        rec = self._find_one("hospital_appointments", "appointment_ref", appointment_ref)
        return rec["data"] if rec else None

    def insert_appointment(self, appt: dict[str, Any]) -> None:
        self._ensure_ready()
        art_client.insert_record_sync("hospital_appointments", self._to_art(appt))

    def update_appointment(self, appointment_ref: str, updates: dict[str, Any]) -> None:
        rec = self._find_one("hospital_appointments", "appointment_ref", appointment_ref)
        if not rec:
            raise ValueError(f"Appointment {appointment_ref} not found.")
        merged = self._to_art({**rec["data"], **updates})
        art_client.update_record_sync("hospital_appointments", rec["id"], merged, int(rec["revision"]))

    def list_handoffs(self) -> list[dict[str, Any]]:
        items = [r["data"] for r in self._rows("hospital_handoffs")]
        items.sort(key=lambda h: h.get("created_at", ""), reverse=True)
        return items

    def insert_handoff(self, handoff: dict[str, Any]) -> None:
        self._ensure_ready()
        art_client.insert_record_sync("hospital_handoffs", self._to_art(handoff))

    def resolve_handoffs_for_appointment(self, appointment_ref: str, staff_name: str) -> None:
        for rec in self._rows("hospital_handoffs"):
            d = rec["data"]
            if d.get("status") == "open" and appointment_ref in str(d.get("summary", "")):
                art_client.update_record_sync(
                    "hospital_handoffs",
                    rec["id"],
                    self._to_art({**d, "status": "resolved", "assigned_staff": staff_name}),
                    int(rec["revision"]),
                )

    def update_handoffs_for_session(self, session_id: str, staff_name: str, resolve: bool) -> None:
        for rec in self._rows("hospital_handoffs"):
            d = rec["data"]
            if d.get("status") == "open" and d.get("session_id") == session_id:
                new_d = {**d, "assigned_staff": staff_name}
                if resolve:
                    new_d["status"] = "resolved"
                art_client.update_record_sync("hospital_handoffs", rec["id"], self._to_art(new_d), int(rec["revision"]))

    def list_queue_events(self) -> list[dict[str, Any]]:
        items = [r["data"] for r in self._rows("hospital_queue_events")]
        items.sort(key=lambda q: q.get("created_at", ""), reverse=True)
        return items

    def insert_queue_event(self, event: dict[str, Any]) -> None:
        self._ensure_ready()
        art_client.insert_record_sync("hospital_queue_events", self._to_art(event))

    def complete_queue_for_appointment(self, appointment_ref: str) -> None:
        for rec in self._rows("hospital_queue_events"):
            d = rec["data"]
            if (
                str(d.get("appointment_ref", "")).upper() == appointment_ref.strip().upper()
                and d.get("status") == "waiting"
            ):
                art_client.update_record_sync(
                    "hospital_queue_events",
                    rec["id"],
                    self._to_art({**d, "status": "completed"}),
                    int(rec["revision"]),
                )

    def insert_outcome(self, outcome: dict[str, Any]) -> None:
        self._ensure_ready()
        art_client.insert_record_sync("hospital_interaction_outcomes", self._to_art(outcome))

    def save_previsit_intake(self, intake: dict[str, Any]) -> None:
        self._ensure_ready()
        existing = self._find_one("hospital_previsit_intakes", "appointment_ref", intake["appointment_ref"])
        if existing:
            art_client.update_record_sync(
                "hospital_previsit_intakes",
                existing["id"],
                self._to_art({**existing["data"], **intake}),
                int(existing["revision"]),
            )
        else:
            art_client.insert_record_sync("hospital_previsit_intakes", self._to_art(intake))

    def get_previsit_intake(self, appointment_ref: str) -> Optional[dict[str, Any]]:
        rec = self._find_one("hospital_previsit_intakes", "appointment_ref", appointment_ref)
        return rec["data"] if rec else None

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]:
        rec = self._find_one("hospital_chat_sessions", "session_id", session_id)
        if not rec:
            return None
        d = dict(rec["data"])
        ctx = d.pop("context_json", {})
        if isinstance(ctx, str):
            ctx = json.loads(ctx or "{}")
        d["context"] = ctx
        d["human_takeover"] = bool(d.get("human_takeover", False))
        return d

    def get_or_create_session(
        self, session_id: str, patient_name: Optional[str], patient_phone: Optional[str], channel: str
    ) -> dict[str, Any]:
        self._ensure_ready()
        now = datetime.now().isoformat(timespec="seconds")
        rec = self._find_one("hospital_chat_sessions", "session_id", session_id)
        if not rec:
            payload = {
                "session_id": session_id,
                "patient_ref": f"PT-{uuid.uuid4().hex[:4].upper()}",
                "patient_name": patient_name or "",
                "patient_phone": patient_phone or "",
                "channel": channel,
                "human_takeover": False,
                "context_json": {},
                "recorded_at": now,
                "modified_at": now,
            }
            created = art_client.insert_record_sync("hospital_chat_sessions", payload)
            d = self._from_art(created["data"])
            d["context"] = d.pop("context_json", {})
            return d

        d = dict(rec["data"])
        if (patient_name and patient_name != d.get("patient_name")) or (
            patient_phone and patient_phone != d.get("patient_phone")
        ):
            merged = self._to_art(
                {
                    **d,
                    "patient_name": patient_name or d.get("patient_name", ""),
                    "patient_phone": patient_phone or d.get("patient_phone", ""),
                    "updated_at": now,
                }
            )
            updated = art_client.update_record_sync("hospital_chat_sessions", rec["id"], merged, int(rec["revision"]))
            d = self._from_art(updated["data"])

        ctx = d.pop("context_json", {})
        if isinstance(ctx, str):
            ctx = json.loads(ctx or "{}")
        d["context"] = ctx
        d["human_takeover"] = bool(d.get("human_takeover", False))
        return d

    def update_session(self, session_id: str, updates: dict[str, Any]) -> None:
        rec = self._find_one("hospital_chat_sessions", "session_id", session_id)
        if not rec:
            return
        d = dict(rec["data"])
        merged = self._to_art({**d, "updated_at": datetime.now().isoformat(timespec="seconds")})
        if "context" in updates:
            merged["context_json"] = updates["context"]
        if updates.get("patient_name"):
            merged["patient_name"] = updates["patient_name"]
        if updates.get("patient_phone"):
            merged["patient_phone"] = updates["patient_phone"]
        if "human_takeover" in updates:
            merged["human_takeover"] = bool(updates["human_takeover"])
        art_client.update_record_sync("hospital_chat_sessions", rec["id"], merged, int(rec["revision"]))

    def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        rows = [
            r["data"]
            for r in self._rows("hospital_chat_messages")
            if r["data"].get("session_id") == session_id
        ]
        rows.sort(key=lambda m: m.get("created_at", ""))
        out = []
        for r in rows:
            d = dict(r)
            d["id"] = d.get("message_id", d.get("id", ""))
            meta = d.pop("metadata_json", {})
            if isinstance(meta, str):
                meta = json.loads(meta or "{}")
            d["metadata"] = meta
            out.append(d)
        return out

    def insert_message(self, msg: dict[str, Any]) -> None:
        self._ensure_ready()
        art_client.insert_record_sync("hospital_chat_messages", self._to_art(msg))


sqlite_store = SqliteStore()
datalake_store = ArtDatalakeStore()


def get_store() -> HospitalStore:
    """Use ART Datalake as primary DB whenever ART_API_KEY is configured."""
    return datalake_store if art_client.is_configured() else sqlite_store
