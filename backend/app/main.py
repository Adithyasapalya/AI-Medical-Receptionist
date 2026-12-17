"""HTTP + RFC-6455 WebSocket server for Harborview Hospital Receptionist Chatbot."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .art_client import art_client
from .config import ROOT_DIR, settings
from .database import DOCTORS, TREATMENTS, generate_seed_slots, init_db
from .google_calendar import build_google_calendar_url, build_ics_payload, get_google_calendar_status
from .live_hub import live_hub
from . import receptionist_engine, scheduler, whatsapp
from .store import datalake_store, get_store


WS_MAGIC = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
DIST_DIR = ROOT_DIR / "frontend" / "dist"


class ReceptionHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, x-api-key")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, file_path: Path) -> None:
        raw = file_path.read_bytes()
        ctype, _ = mimetypes.guess_type(str(file_path))
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, x-api-key")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _is_authorized(self, path: str, qs: dict[str, str]) -> bool:
        expected = settings.project_api_key.strip()
        if not expected:
            return True
        if path in ("/api/health", "/api/whatsapp/webhook"):
            return True
        if not path.startswith("/api/") and not path.startswith("/ws/live/"):
            return True

        header_key = (self.headers.get("x-api-key") or "").strip()
        auth_hdr = (self.headers.get("Authorization") or "").strip()
        bearer_key = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
        query_key = qs.get("api_key", "").strip() if (path.startswith("/ws/live/") or path.endswith("/ics")) else ""

        for candidate in (header_key, bearer_key, query_key):
            if candidate and hmac.compare_digest(candidate, expected):
                return True
        return False

    def _handle_ws_upgrade(self, channel: str) -> None:
        ws_key = self.headers.get("Sec-WebSocket-Key")
        if not ws_key:
            self._send_json(400, {"detail": "Missing Sec-WebSocket-Key"})
            return
        accept = base64.b64encode(hashlib.sha1((ws_key + WS_MAGIC).encode("ascii")).digest()).decode("ascii")
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()

        sock = self.connection
        live_hub.register(channel, sock)
        try:
            while True:
                hdr = sock.recv(2)
                if not hdr or (hdr[0] & 0x0F) == 0x8:
                    break
                masked = bool(hdr[1] & 0x80)
                length = hdr[1] & 0x7F
                if length == 126:
                    length = int.from_bytes(sock.recv(2), "big")
                elif length == 127:
                    length = int.from_bytes(sock.recv(8), "big")
                if masked:
                    sock.recv(4)
                if length:
                    sock.recv(length)
        except Exception:
            pass
        finally:
            live_hub.unregister(channel, sock)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if not self._is_authorized(path, qs):
            self._send_json(401, {"detail": "Unauthorized: valid x-api-key or Authorization Bearer token required"})
            return

        if path.startswith("/ws/live/"):
            channel = unquote(path[len("/ws/live/"):])
            self._handle_ws_upgrade(channel)
            return

        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "hospital-receptionist",
                    "art_configured": art_client.is_configured(),
                    "storage_backend": get_store().backend_name,
                },
            )
            return

        if path == "/api/catalog":
            treatments = scheduler.list_treatments()
            departments = sorted({t["department"] for t in treatments})
            self._send_json(
                200,
                {
                    "campuses": scheduler.list_campuses(),
                    "departments": departments,
                    "treatments": treatments,
                    "doctors": scheduler.list_doctors(),
                },
            )
            return

        if path == "/api/slots":
            limit = min(int(qs.get("limit", "30")), 150)
            slots = scheduler.lookup_availability(
                treatment_id=qs.get("treatment_id"),
                department=qs.get("department"),
                doctor_id=qs.get("doctor_id"),
                preferred_date=qs.get("preferred_date"),
                time_of_day=qs.get("time_of_day"),
                campus=qs.get("campus"),
                limit=limit,
            )
            self._send_json(200, [s.model_dump() for s in slots])
            return

        if path.startswith("/api/chat/"):
            session_id = unquote(path[len("/api/chat/"):])
            messages = receptionist_engine.get_session_messages(session_id)
            sess = get_store().get_session(session_id)
            self._send_json(
                200,
                {
                    "session_id": session_id,
                    "human_takeover": bool(sess["human_takeover"]) if sess else False,
                    "messages": [m.model_dump() for m in messages],
                },
            )
            return

        if path == "/api/appointments":
            self._send_json(200, [a.model_dump() for a in scheduler.list_all_appointments()])
            return

        if path == "/api/records":
            self._send_json(
                200,
                scheduler.get_patient_records(
                    period=qs.get("period", "week"),
                    selected_date=qs.get("date"),
                    selected_month=qs.get("month"),
                    status_filter=qs.get("status"),
                    department=qs.get("department"),
                    search=qs.get("q"),
                ),
            )
            return

        if path == "/api/calendar":
            cal = scheduler.get_calendar_view(
                selected_date=qs.get("date"),
                selected_month=qs.get("month"),
                department=qs.get("department"),
                campus=qs.get("campus"),
            )
            cal["google_calendar"] = get_google_calendar_status()
            self._send_json(200, cal)
            return

        ics_match = re.fullmatch(r"/api/appointments/([^/]+)/ics", path)
        if ics_match:
            appt_ref = unquote(ics_match.group(1))
            card = scheduler.get_appointment_card(appt_ref)
            if not card:
                self._send_json(404, {"detail": f"Appointment {appt_ref} not found"})
                return
            ics_bytes = build_ics_payload(card.model_dump()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{card.appointment_ref}.ics"')
            self.send_header("Content-Length", str(len(ics_bytes)))
            self.end_headers()
            self.wfile.write(ics_bytes)
            return

        details_match = re.fullmatch(r"/api/appointments/([^/]+)/details", path)
        if details_match:
            appt_ref = unquote(details_match.group(1))
            try:
                self._send_json(200, scheduler.get_appointment_details(appt_ref))
            except ValueError as err:
                self._send_json(404, {"detail": str(err)})
            return

        patient_hist_match = re.fullmatch(r"/api/patients/([^/]+)/history", path)
        if patient_hist_match:
            patient_ref = unquote(patient_hist_match.group(1))
            try:
                self._send_json(
                    200,
                    scheduler.get_patient_history(
                        patient_ref=patient_ref,
                        appointment_ref=qs.get("appointment_ref"),
                    ),
                )
            except ValueError as err:
                self._send_json(404, {"detail": str(err)})
            return

        if path == "/api/queue":
            self._send_json(200, scheduler.list_queue_events())
            return

        if path == "/api/handoffs":
            self._send_json(200, [h.model_dump() for h in scheduler.list_handoffs()])
            return

        if path == "/api/art/status":
            self._send_json(200, art_client.get_status_sync())
            return

        if path == "/api/whatsapp/webhook":
            mode = qs.get("hub.mode", "")
            token = qs.get("hub.verify_token", "")
            challenge = qs.get("hub.challenge", "")
            if mode == "subscribe" and token == settings.whatsapp_verify_token:
                raw = challenge.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self._send_json(403, {"detail": "WhatsApp webhook verify token mismatch"})
            return

        # Serve static React SPA if built
        if DIST_DIR.exists() and not path.startswith("/api/"):
            rel = path.lstrip("/")
            target = (DIST_DIR / rel) if rel else (DIST_DIR / "index.html")
            if target.exists() and target.is_file():
                self._send_file(target)
                return
            index = DIST_DIR / "index.html"
            if index.exists():
                self._send_file(index)
                return

        self._send_json(404, {"detail": f"Not found: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if not self._is_authorized(path, qs):
            self._send_json(401, {"detail": "Unauthorized: valid x-api-key or Authorization Bearer token required"})
            return

        try:
            body = self._read_json()
        except Exception as err:
            self._send_json(400, {"detail": f"Invalid JSON body: {err}"})
            return

        if path == "/api/chat":
            session_id = str(body.get("session_id", "")).strip()
            message = str(body.get("message", "")).strip()
            if not session_id or not message:
                self._send_json(422, {"detail": "session_id and message are required"})
                return
            reply = asyncio.run(
                receptionist_engine.handle_chat_turn(
                    session_id=session_id,
                    user_message=message,
                    patient_name=body.get("patient_name"),
                    patient_phone=body.get("patient_phone"),
                    channel=body.get("channel", "web_chat"),
                )
            )
            payload = reply.model_dump()
            live_hub.publish(f"session:{session_id}", "chat_message", payload)
            live_hub.broadcast_reception(
                "session_activity",
                {
                    "session_id": session_id,
                    "intent": reply.intent,
                    "emergency": reply.emergency,
                    "has_handoff": reply.handoff is not None,
                    "has_appointment": reply.appointment is not None,
                },
            )
            self._send_json(200, payload)
            return

        if path == "/api/appointments/book":
            try:
                session_id = str(body.get("session_id", "direct"))
                appt, handoff = scheduler.book_slot(
                    slot_id=body["slot_id"],
                    patient_name=body["patient_name"],
                    patient_phone=body["patient_phone"],
                    patient_email=body.get("patient_email", ""),
                    notes=body.get("notes", ""),
                    session_id=session_id,
                )
            except KeyError as err:
                self._send_json(422, {"detail": f"Missing field: {err}"})
                return
            except ValueError as err:
                self._send_json(409, {"detail": str(err)})
                return

            store = get_store()
            sess = store.get_session(session_id)
            if sess:
                s_ctx = dict(sess.get("context", {}))
                s_ctx["last_appointment_ref"] = appt.appointment_ref
                s_ctx["patient_name"] = appt.patient_name
                s_ctx["patient_phone"] = appt.patient_phone
                store.update_session(
                    session_id,
                    {
                        "context": s_ctx,
                        "patient_name": appt.patient_name,
                        "patient_phone": appt.patient_phone,
                    },
                )

            msg = receptionist_engine.save_message(
                session_id=session_id,
                role="assistant",
                content=(
                    (
                        f"Your booking **`{appt.appointment_ref}`** is **pending front-desk approval** (required safety/referral verification)."
                        if appt.status == "pending_approval"
                        else f"Confirmed! Your appointment **`{appt.appointment_ref}`** is booked."
                    )
                    + f"\n\n- **Treatment:** {appt.treatment_label} with **{appt.doctor_name}**\n"
                    f"- **When:** {appt.slot_date} at {appt.start_time}–{appt.end_time}\n"
                    f"- **Where:** {appt.campus} ({appt.room})\n"
                    f"- **Prep Note:** {appt.prep_note}"
                ),
                intent="booking_confirmed",
                appointment=appt,
                handoff=handoff,
                actions_taken=["book_slot"],
            )
            live_hub.publish(f"session:{session_id}", "chat_message", msg.model_dump())
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(
                200,
                {
                    "appointment": appt.model_dump(),
                    "handoff": handoff.model_dump() if handoff else None,
                    "message": msg.model_dump(),
                },
            )
            return

        if path == "/api/appointments/reschedule":
            try:
                appt, handoff = scheduler.reschedule_appointment(
                    appointment_ref=body["appointment_ref"],
                    new_slot_id=body["new_slot_id"],
                    session_id=body.get("session_id"),
                )
            except (KeyError, ValueError) as err:
                self._send_json(400, {"detail": str(err)})
                return
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(200, {"appointment": appt.model_dump(), "handoff": handoff.model_dump() if handoff else None})
            return

        if path == "/api/appointments/cancel":
            try:
                appt = scheduler.cancel_appointment(
                    appointment_ref=body["appointment_ref"],
                    reason=body.get("reason") or "Patient requested cancellation",
                    session_id=body.get("session_id"),
                )
            except (KeyError, ValueError) as err:
                self._send_json(400, {"detail": str(err)})
                return
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(200, {"appointment": appt.model_dump()})
            return

        if path == "/api/appointments/previsit":
            try:
                appt = scheduler.save_previsit_intake(
                    appointment_ref=body["appointment_ref"],
                    allergies=body.get("allergies", "None reported"),
                    current_medications=body.get("current_medications", "None reported"),
                    has_metal_implants=bool(body.get("has_metal_implants", False)),
                    fasting_confirmed=bool(body.get("fasting_confirmed", False)),
                    consent_signed=bool(body.get("consent_signed", True)),
                    insurance_provider=body.get("insurance_provider", "Self-Pay"),
                    emergency_contact=body.get("emergency_contact", ""),
                )
            except (KeyError, ValueError) as err:
                self._send_json(404, {"detail": str(err)})
                return
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(200, {"appointment": appt.model_dump()})
            return

        approval_match = re.fullmatch(r"/api/appointments/([^/]+)/approval", path)
        if approval_match:
            appt_ref = unquote(approval_match.group(1))
            try:
                appt = scheduler.process_staff_approval(
                    appointment_ref=appt_ref,
                    decision=body["decision"],
                    staff_name=body.get("staff_name", "Senior Receptionist"),
                    note=body.get("note", ""),
                )
            except (KeyError, ValueError) as err:
                self._send_json(404, {"detail": str(err)})
                return
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(200, {"appointment": appt.model_dump()})
            return

        complete_match = re.fullmatch(r"/api/appointments/([^/]+)/complete", path)
        if complete_match:
            appt_ref = unquote(complete_match.group(1))
            try:
                appt = scheduler.complete_appointment(
                    appointment_ref=appt_ref,
                    staff_name=body.get("staff_name", "Front Desk Receptionist"),
                    note=body.get("note", ""),
                )
            except ValueError as err:
                self._send_json(400, {"detail": str(err)})
                return
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(200, {"appointment": appt.model_dump()})
            return

        not_done_match = re.fullmatch(r"/api/appointments/([^/]+)/not-done", path)
        if not_done_match:
            appt_ref = unquote(not_done_match.group(1))
            try:
                appt = scheduler.mark_appointment_not_done(
                    appointment_ref=appt_ref,
                    staff_name=body.get("staff_name", "Front Desk Receptionist"),
                    reason=body.get("reason", "Visit not completed / issue reported"),
                )
            except ValueError as err:
                self._send_json(400, {"detail": str(err)})
                return
            live_hub.broadcast_reception("appointment_updated", appt.model_dump())
            self._send_json(200, {"appointment": appt.model_dump()})
            return

        if path == "/api/queue/checkin":
            ticket = scheduler.issue_queue_token(
                patient_name=qs.get("patient_name") or body.get("patient_name", "Walk-In Patient"),
                doctor_id=qs.get("doctor_id") or body.get("doctor_id"),
                appointment_ref=qs.get("appointment_ref") or body.get("appointment_ref"),
            )
            live_hub.broadcast_reception("queue_updated", ticket.model_dump())
            self._send_json(200, ticket.model_dump())
            return

        if path == "/api/staff/reply":
            session_id = str(body["session_id"])
            staff_name = str(body.get("staff_name", "Front Desk Receptionist"))
            message = str(body["message"])
            resolve_handoff = bool(body.get("resolve_handoff", False))
            store = get_store()
            store.update_session(session_id, {"human_takeover": not resolve_handoff})
            store.update_handoffs_for_session(session_id, staff_name, resolve_handoff)

            msg = receptionist_engine.save_message(
                session_id=session_id,
                role="staff",
                content=f"**{staff_name} (Front Desk):** {message}",
                intent="staff_reply",
            )
            if session_id.startswith("whatsapp:"):
                whatsapp.send_whatsapp_text(session_id.split(":", 1)[1], f"{staff_name} (Front Desk): {message}")
            live_hub.publish(f"session:{session_id}", "chat_message", msg.model_dump())
            live_hub.broadcast_reception("handoff_updated", {"session_id": session_id, "resolved": resolve_handoff})
            self._send_json(200, msg.model_dump())
            return

        if path == "/api/whatsapp/lead-outreach":
            name = str(body.get("name", "")).strip()
            phone = str(body.get("phone", "")).strip()
            email = str(body.get("email", "")).strip()
            note = str(body.get("note", "")).strip()
            if not name or not phone:
                self._send_json(422, {"detail": "name and phone are required"})
                return

            wa_phone = whatsapp.normalize_whatsapp_phone(phone)
            session_id = f"whatsapp:{wa_phone}"
            store = get_store()
            sess = store.get_or_create_session(session_id, name, phone, "whatsapp")
            ctx = dict(sess.get("context", {}))
            ctx["patient_name"] = name
            ctx["patient_phone"] = phone
            if email:
                ctx["patient_email"] = email
            if note:
                ctx["lead_note"] = note
            store.update_session(session_id, {"context": ctx, "patient_name": name, "patient_phone": phone})

            welcome_text = (
                f"Hello {name}! I'm Lily, Senior Receptionist at Harborview Medical Center. "
                "Thanks for submitting your details on our website! "
                "Reply right here with what treatment, symptom, or doctor you need and your preferred day/time, "
                "and I'll check live availability and book your slot right away."
            )
            receptionist_engine.save_message(
                session_id=session_id,
                role="assistant",
                content=welcome_text,
                intent="whatsapp_lead_outreach",
                actions_taken=["whatsapp_lead_outreach"],
            )
            wa_result = whatsapp.send_whatsapp_template(
                wa_phone,
                name,
                template_name=body.get("template_name"),
            )
            self._send_json(
                200,
                {
                    "ok": True,
                    "session_id": session_id,
                    "whatsapp_configured": whatsapp.is_whatsapp_configured(),
                    "whatsapp_delivery": wa_result,
                    "welcome_message": welcome_text,
                },
            )
            return

        if path == "/api/whatsapp/webhook":
            incoming = whatsapp.extract_incoming_messages(body)
            replies: list[dict[str, Any]] = []
            for item in incoming:
                wa_phone = whatsapp.normalize_whatsapp_phone(item["from_phone"])
                session_id = f"whatsapp:{wa_phone}"
                reply = asyncio.run(
                    receptionist_engine.handle_chat_turn(
                        session_id=session_id,
                        user_message=item["text"],
                        patient_name=item.get("profile_name") or None,
                        patient_phone=wa_phone,
                        channel="whatsapp",
                    )
                )
                delivery = whatsapp.send_whatsapp_text(wa_phone, reply.content)
                live_hub.publish(f"session:{session_id}", "chat_message", reply.model_dump())
                live_hub.broadcast_reception(
                    "session_activity",
                    {
                        "session_id": session_id,
                        "channel": "whatsapp",
                        "intent": reply.intent,
                        "emergency": reply.emergency,
                        "has_handoff": reply.handoff is not None,
                        "has_appointment": reply.appointment is not None,
                    },
                )
                replies.append({"session_id": session_id, "reply_id": reply.id, "delivery": delivery})
            self._send_json(200, {"status": "ok", "processed": len(replies), "replies": replies})
            return

        if path == "/api/art/config":
            if body.get("art_api_key") is not None:
                settings.art_api_key = str(body["art_api_key"]).strip()
                art_client.invalidate_cache()
                datalake_store.reset_bootstrap_flag()
            if body.get("art_agent_slug") is not None:
                settings.art_agent_slug = str(body["art_agent_slug"]).strip()
            if body.get("art_agent_ref") is not None:
                settings.art_agent_ref = str(body["art_agent_ref"]).strip()
            if body.get("openai_api_key") is not None:
                settings.openai_api_key = str(body["openai_api_key"]).strip()
            if body.get("gemini_api_key") is not None:
                settings.gemini_api_key = str(body["gemini_api_key"]).strip()
            if body.get("llm_provider") is not None:
                settings.llm_provider = str(body["llm_provider"]).strip()
            self._send_json(200, art_client.get_status_sync())
            return

        if path == "/api/art/provision":
            res = art_client.provision_hospital_tables_sync(DOCTORS, TREATMENTS, generate_seed_slots())
            datalake_store.reset_bootstrap_flag()
            self._send_json(200, res)
            return

        self._send_json(404, {"detail": f"Not found: {path}"})


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def create_server(host: str | None = None, port: int | None = None) -> ThreadingHTTPServer:
    if not art_client.is_configured():
        init_db()
    return ReusableHTTPServer((host or settings.host, port if port is not None else settings.port), ReceptionHandler)


def main() -> None:
    server = create_server()
    print(f"Harborview Hospital Receptionist server listening on http://{settings.host}:{settings.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
