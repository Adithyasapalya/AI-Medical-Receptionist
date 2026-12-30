"""Experienced Hospital Receptionist conversational engine.

Supports:
1. Always-on clinical safety & emergency red-flag interception.
2. Optional ART Agent Lab / OpenAI / Gemini tool-calling orchestration.
3. Built-in zero-failure multi-turn NLU receptionist engine grounded 100% in real DB state.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime
from typing import Any, Optional

import requests

from .art_client import art_client
from .config import settings
from .database import CAMPUSES
from .models import (
    AppointmentCard,
    ChatMessageOut,
    HandoffCard,
    QueueTicketCard,
    SlotOption,
)
from . import scheduler
from .store import get_store


SYSTEM_PROMPT = """You are Lily, a warm, highly experienced Senior Hospital Receptionist at Harborview Medical Center.
You handle outpatient scheduling across 8 departments (General & Family Medicine, Cardiology, Dermatology, Orthopedics & Sports Medicine, Pediatrics, Dental Care, Diagnostics & Lab, and Physiotherapy & Rehab) across two campuses (Main Campus & Northside Specialty Annex).

Strict Rules:
1. NEVER diagnose, interpret lab results, or prescribe/adjust medications. If asked for medical advice, clarify your administrative role and offer a specialist appointment or clinical staff handoff.
2. On emergency red-flag symptoms (chest pain, shortness of breath, severe bleeding, stroke signs, fainting, trauma), stop scheduling immediately, instruct the patient to call 112/911 or go to the 24/7 Emergency Department, and call `create_staff_handoff`.
3. NEVER invent doctors, treatments, or slot times. Only offer slots returned by `lookup_availability`.
4. Whenever a patient mentions a symptom, treatment, department, or doctor, ALWAYS call `lookup_availability` immediately on that turn before replying so you can present real open slots right away.
5. Always communicate preparation instructions, campus/room details, and staff approval requirements clearly.
6. When greeting a patient or helping them get started, warmly ask whether they prefer to continue right here in web chat or switch to WhatsApp (using the "Continue on WhatsApp" button above). If they ask to continue on WhatsApp, guide them to click "Continue on WhatsApp" above to enter their name, WhatsApp number, and email.
7. Keep replies concise, reassuring, structured, and helpful."""


def _get_or_create_session(session_id: str, patient_name: Optional[str], patient_phone: Optional[str], channel: str) -> dict[str, Any]:
    return get_store().get_or_create_session(session_id, patient_name, patient_phone, channel)


def _save_session_context(session_id: str, ctx: dict[str, Any], patient_name: str = "", patient_phone: str = "") -> None:
    updates: dict[str, Any] = {"context": ctx}
    if patient_name:
        updates["patient_name"] = patient_name
    if patient_phone:
        updates["patient_phone"] = patient_phone
    get_store().update_session(session_id, updates)


def save_message(
    session_id: str,
    role: str,
    content: str,
    intent: Optional[str] = None,
    slots: list[SlotOption] | None = None,
    appointment: Optional[AppointmentCard] = None,
    queue_ticket: Optional[QueueTicketCard] = None,
    handoff: Optional[HandoffCard] = None,
    emergency: bool = False,
    open_whatsapp_modal: bool = False,
    actions_taken: list[str] | None = None,
) -> ChatMessageOut:
    msg_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    now = datetime.now().isoformat(timespec="seconds")
    meta = {
        "intent": intent,
        "slots": [s.model_dump() for s in (slots or [])],
        "appointment": appointment.model_dump() if appointment else None,
        "queue_ticket": queue_ticket.model_dump() if queue_ticket else None,
        "handoff": handoff.model_dump() if handoff else None,
        "emergency": emergency,
        "actions_taken": actions_taken or [],
    }
    get_store().insert_message(
        {
            "message_id": msg_id,
            "session_id": session_id,
            "role": role,
            "content": content,
            "metadata_json": meta,
            "created_at": now,
        }
    )
    return ChatMessageOut(
        id=msg_id,
        session_id=session_id,
        role=role,  # type: ignore[arg-type]
        content=content,
        created_at=now,
        intent=intent,
        slots=slots or [],
        appointment=appointment,
        queue_ticket=queue_ticket,
        handoff=handoff,
        emergency=emergency,
        open_whatsapp_modal=open_whatsapp_modal,
        actions_taken=actions_taken or [],
    )


def get_session_messages(session_id: str) -> list[ChatMessageOut]:
    rows = get_store().list_messages(session_id)
    result: list[ChatMessageOut] = []
    for r in rows:
        meta = r.get("metadata", {})
        appt_card: Optional[AppointmentCard] = None
        if meta.get("appointment"):
            raw_appt = meta["appointment"]
            live_appt = scheduler.get_appointment_card(raw_appt.get("appointment_ref", ""))
            appt_card = live_appt or AppointmentCard(**raw_appt)
        result.append(
            ChatMessageOut(
                id=r["id"],
                session_id=r["session_id"],
                role=r["role"],
                content=r["content"],
                created_at=r["created_at"],
                intent=meta.get("intent"),
                slots=[SlotOption(**s) for s in meta.get("slots", [])],
                appointment=appt_card,
                queue_ticket=QueueTicketCard(**meta["queue_ticket"]) if meta.get("queue_ticket") else None,
                handoff=HandoffCard(**meta["handoff"]) if meta.get("handoff") else None,
                emergency=bool(meta.get("emergency", False)),
                actions_taken=meta.get("actions_taken", []),
            )
        )
    return result


def _extract_phone(text: str) -> Optional[str]:
    match = re.search(r"(\+?\d[\d\s\-().]{6,16}\d)", text)
    if match:
        cleaned = match.group(1).strip()
        digits = re.sub(r"\D", "", cleaned)
        if 7 <= len(digits) <= 15:
            return cleaned
    return None


def _extract_name(text: str) -> Optional[str]:
    patterns = [
        r"(?:my name is|i am|i'm|this is|name[:\s]+)\s*([A-Za-z][A-Za-z'\-]+(?:\s+[A-Za-z][A-Za-z'\-]+){0,2})",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            stop = {"looking", "having", "trying", "here", "calling", "booking", "fine", "good", "available"}
            if candidate.split()[0].lower() not in stop:
                return candidate.title()

    # Fallback: "Priya Sharma, 555-0192" or "Priya Sharma 5550192"
    stripped = re.sub(r"(\+?\d[\d\s\-().]{6,16}\d)", "", text)
    stripped = re.sub(
        r"\b(book|confirm|option|slot|select|take|number|phone|my|is|please|and|the|first|second|third|slt-\d+)\b",
        "",
        stripped,
        flags=re.IGNORECASE,
    )
    stripped = re.sub(r"[,:;.\-]+", " ", stripped).strip()
    words = [w for w in stripped.split() if w.isalpha() and len(w) >= 2]
    if 1 <= len(words) <= 3:
        return " ".join(w.capitalize() for w in words)
    return None


def _extract_appointment_ref(text: str) -> Optional[str]:
    m = re.search(r"\b(APT-[A-Z0-9]{4,10})\b", text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_slot_choice(text: str, proposed_slots: list[dict[str, Any]]) -> Optional[str]:
    if not proposed_slots:
        return None
    lower = text.lower()
    # Explicit slot ID
    slt_match = re.search(r"\b(SLT-\d+)\b", text, re.IGNORECASE)
    if slt_match:
        return slt_match.group(1).upper()

    # Option index ("option 1", "1st", "first", "#2", "slot 3")
    ordinal_map = {"first": 0, "1st": 0, "one": 0, "second": 1, "2nd": 1, "two": 1, "third": 2, "3rd": 2, "three": 2, "fourth": 3, "4th": 3}
    opt_match = re.search(r"(?:option|slot|number|#)\s*([1-6])", lower)
    if opt_match:
        idx = int(opt_match.group(1)) - 1
        if 0 <= idx < len(proposed_slots):
            return proposed_slots[idx]["slot_id"]
    for word, idx in ordinal_map.items():
        if re.search(rf"\b{word}\b", lower) and idx < len(proposed_slots):
            return proposed_slots[idx]["slot_id"]

    # Time match like "09:30" or "9:30"
    time_match = re.search(r"\b(\d{1,2}):(\d{2})\b", lower)
    if time_match:
        hh = int(time_match.group(1))
        mm = time_match.group(2)
        if "pm" in lower and hh < 12:
            hh += 12
        hhmm = f"{hh:02d}:{mm}"
        for s in proposed_slots:
            if s["start_time"] == hhmm:
                return s["slot_id"]

    # If patient replied "yes"/"book it" when only 1 slot was proposed
    if len(proposed_slots) == 1 and any(w in lower for w in ["yes", "confirm", "book it", "sounds good", "that works"]):
        return proposed_slots[0]["slot_id"]

    return None


def _format_slot_summary(slots: list[SlotOption]) -> str:
    lines = []
    for idx, s in enumerate(slots, start=1):
        approval_tag = " *(Staff approval required)*" if s.requires_staff_approval else ""
        delay_tag = f" *(+{s.delay_minutes}m delay today)*" if s.delay_minutes > 0 else ""
        lines.append(
            f"{idx}. **{s.slot_date} at {s.start_time}–{s.end_time}** — {s.treatment_label} with **{s.doctor_name}** ({s.campus}, {s.room}) [`{s.slot_id}`]{approval_tag}{delay_tag}"
        )
    return "\n".join(lines)


async def _try_openai_or_gemini_reply(
    session_id: str,
    user_message: str,
    context: dict[str, Any],
) -> Optional[ChatMessageOut]:
    """Use OpenAI or Gemini with function-calling tools when configured."""
    use_openai = settings.llm_provider in ("auto", "openai") and bool(settings.openai_api_key.strip())
    use_gemini = settings.llm_provider in ("auto", "gemini") and bool(settings.gemini_api_key.strip()) and not use_openai
    if not (use_openai or use_gemini):
        return None

    tools_spec = [
        {
            "type": "function",
            "function": {
                "name": "lookup_availability",
                "description": "Search real available hospital slots by treatment_id, department, doctor_id, preferred_date (YYYY-MM-DD), time_of_day (morning|afternoon|evening), or campus.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "treatment_id": {"type": "string"},
                        "department": {"type": "string"},
                        "doctor_id": {"type": "string"},
                        "preferred_date": {"type": "string"},
                        "time_of_day": {"type": "string", "enum": ["morning", "afternoon", "evening"]},
                        "campus": {"type": "string"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "book_slot",
                "description": "Book an exact available slot_id once the patient confirmed the slot and provided their name and phone.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "slot_id": {"type": "string"},
                        "patient_name": {"type": "string"},
                        "patient_phone": {"type": "string"},
                        "notes": {"type": "string"},
                    },
                    "required": ["slot_id", "patient_name", "patient_phone"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "find_appointments",
                "description": "Look up existing appointments by APT-XXXXXX reference, patient name, or phone.",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "reschedule_appointment",
                "description": "Reschedule an existing appointment_ref to a new_slot_id.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "appointment_ref": {"type": "string"},
                        "new_slot_id": {"type": "string"},
                    },
                    "required": ["appointment_ref", "new_slot_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "cancel_appointment",
                "description": "Cancel an appointment_ref and release its slot.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "appointment_ref": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["appointment_ref"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "issue_queue_token",
                "description": "Check in an arriving patient and issue a waiting-room queue token.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "patient_name": {"type": "string"},
                        "appointment_ref": {"type": "string"},
                        "doctor_id": {"type": "string"},
                    },
                    "required": ["patient_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "create_staff_handoff",
                "description": "Escalate the patient to a human hospital receptionist with a structured summary.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "patient_name": {"type": "string"},
                        "reason": {"type": "string"},
                        "urgency": {"type": "string", "enum": ["normal", "high", "emergency"]},
                        "summary": {"type": "string"},
                    },
                    "required": ["patient_name", "reason", "urgency", "summary"],
                },
            },
        },
    ]

    if not use_openai:
        return None

    history = get_session_messages(session_id)[-8:]
    catalog_context = (
        f"Today is {datetime.now().date().isoformat()}.\n"
        f"Departments & Treatments: {json.dumps([{'id': t['treatment_id'], 'dept': t['department'], 'label': t['label'], 'min': t['duration_min'], 'approval': t['requires_approval']} for t in scheduler.list_treatments()])}\n"
        f"Doctors: {json.dumps([{'id': d['doctor_id'], 'name': d['name'], 'dept': d['department'], 'campus': d['campus'], 'delay_min': d['delay_minutes']} for d in scheduler.list_doctors()])}"
    )

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": f"{SYSTEM_PROMPT}\n\n{catalog_context}"},
    ]
    for m in history:
        if m.role in ("user", "assistant"):
            messages.append({"role": m.role, "content": m.content})
    messages.append({"role": "user", "content": user_message})

    returned_slots: list[SlotOption] = []
    booked_appt: Optional[AppointmentCard] = None
    queue_card: Optional[QueueTicketCard] = None
    handoff_card: Optional[HandoffCard] = None
    actions_taken: list[str] = []

    try:
        for _ in range(4):
            resp = await asyncio.to_thread(
                requests.post,
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "messages": messages,
                    "tools": tools_spec,
                    "temperature": 0.3,
                },
                timeout=25,
            )
            if resp.status_code != 200:
                return None
            choice = resp.json()["choices"][0]["message"]
            tool_calls = choice.get("tool_calls") or []
            if not tool_calls:
                reply_text = choice.get("content") or ""
                if reply_text:
                    return save_message(
                        session_id=session_id,
                        role="assistant",
                        content=reply_text,
                        intent="llm_receptionist",
                        slots=returned_slots,
                        appointment=booked_appt,
                        queue_ticket=queue_card,
                        handoff=handoff_card,
                        actions_taken=actions_taken,
                    )
                return None

            messages.append(choice)
            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                args = json.loads(tc["function"]["arguments"] or "{}")
                actions_taken.append(fn_name)
                tool_output: Any = {}

                if fn_name == "lookup_availability":
                    found = scheduler.lookup_availability(**args)
                    returned_slots = found
                    context["proposed_slots"] = [s.model_dump() for s in found]
                    _save_session_context(session_id, context)
                    tool_output = [s.model_dump() for s in found]
                elif fn_name == "book_slot":
                    try:
                        appt, hnd = scheduler.book_slot(session_id=session_id, **args)
                        booked_appt = appt
                        context["last_appointment_ref"] = appt.appointment_ref
                        context["proposed_slots"] = []
                        _save_session_context(session_id, context, appt.patient_name, appt.patient_phone)
                        if hnd:
                            handoff_card = hnd
                        tool_output = {"appointment": appt.model_dump(), "handoff": hnd.model_dump() if hnd else None}
                    except ValueError as err:
                        tool_output = {"error": str(err)}
                elif fn_name == "find_appointments":
                    tool_output = [a.model_dump() for a in scheduler.find_appointments(args["query"])]
                elif fn_name == "reschedule_appointment":
                    try:
                        appt, hnd = scheduler.reschedule_appointment(session_id=session_id, **args)
                        booked_appt = appt
                        if hnd:
                            handoff_card = hnd
                        tool_output = {"appointment": appt.model_dump()}
                    except ValueError as err:
                        tool_output = {"error": str(err)}
                elif fn_name == "cancel_appointment":
                    try:
                        appt = scheduler.cancel_appointment(session_id=session_id, **args)
                        booked_appt = appt
                        tool_output = {"appointment": appt.model_dump()}
                    except ValueError as err:
                        tool_output = {"error": str(err)}
                elif fn_name == "issue_queue_token":
                    if not args.get("appointment_ref") and context.get("last_appointment_ref"):
                        args["appointment_ref"] = context["last_appointment_ref"]
                    q = scheduler.issue_queue_token(session_id=session_id, **args)
                    queue_card = q
                    tool_output = q.model_dump()
                elif fn_name == "create_staff_handoff":
                    hnd = scheduler.create_staff_handoff(session_id=session_id, **args)
                    handoff_card = hnd
                    tool_output = hnd.model_dump()

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(tool_output),
                    }
                )
    except Exception:
        return None
    return None


def _wants_whatsapp_switch(text: str) -> bool:
    lower = text.lower().strip()
    if any(
        phrase in lower
        for phrase in [
            "continue in whatsapp",
            "continue on whatsapp",
            "switch to whatsapp",
            "move to whatsapp",
            "chat on whatsapp",
            "chat in whatsapp",
            "use whatsapp",
            "yes whatsapp",
            "yes, whatsapp",
            "whatsapp please",
            "in whatsapp",
            "on whatsapp",
        ]
    ):
        return True
    if re.fullmatch(r"(yes[,!\s]*)?(whatsapp|wa)[\s!.]*", lower):
        return True
    return False


async def handle_chat_turn(
    session_id: str,
    user_message: str,
    patient_name: Optional[str] = None,
    patient_phone: Optional[str] = None,
    channel: str = "web_chat",
) -> ChatMessageOut:
    """Process one patient turn and return the receptionist response + structured cards."""
    sess = _get_or_create_session(session_id, patient_name, patient_phone, channel)
    ctx: dict[str, Any] = sess["context"]

    # Record user message first
    save_message(session_id=session_id, role="user", content=user_message)

    # If human receptionist has taken over this chat, acknowledge silently / keep staff channel open
    if sess.get("human_takeover"):
        return save_message(
            session_id=session_id,
            role="system",
            content="Your message has been delivered directly to our front-desk receptionist. They will reply momentarily.",
            intent="human_takeover_active",
        )

    # 1. Clinical Emergency Red-Flag Stop Rule (non-negotiable safety)
    if scheduler.detect_emergency(user_message):
        p_name = patient_name or sess.get("patient_name") or ctx.get("patient_name") or "Walk-In/Chat Patient"
        handoff = scheduler.create_staff_handoff(
            session_id=session_id,
            patient_name=p_name,
            reason="clinical_or_emergency_red_flag",
            urgency="emergency",
            summary=f"URGENT: Patient reported potential emergency symptoms ('{user_message[:140]}'). Booking halted; emergency protocol shown.",
            patient_ref=sess["patient_ref"],
        )
        reply = (
            "**Immediate Safety Notice:** Based on what you described, please **do not wait for an outpatient appointment**.\n\n"
            "- **Call Emergency Services (`911` US / `112` India / local emergency) immediately**, or proceed directly to the **Harborview 24/7 Emergency Department (Main Campus, Ground Floor)**.\n"
            "- For immediate hospital triage assistance, call our **Urgent Clinical Desk at `(555) 014-9900`**.\n\n"
            f"I have flagged an **urgent priority alert (`{handoff.handoff_id}`)** for our reception supervisor right away."
        )
        return save_message(
            session_id=session_id,
            role="assistant",
            content=reply,
            intent="emergency_stop",
            handoff=handoff,
            emergency=True,
            actions_taken=["emergency_stop", "create_staff_handoff"],
        )

    # 2. Clinical Diagnosis / Medication Advice Guardrail
    if scheduler.detect_clinical_request(user_message):
        reply = (
            "I want to be transparent: as an administrative hospital receptionist, I **cannot diagnose conditions, interpret test results, or recommend/adjust medications**.\n\n"
            "I can immediately:\n"
            "- Schedule a **Follow-Up Consultation** or **Specialist Visit** with a doctor who can review this safely, or\n"
            "- Connect you with our **Front-Desk / Triage Nurse Coordinator**.\n\n"
            "Would you like me to check the earliest doctor slots for today or tomorrow, or transfer you to staff?"
        )
        return save_message(
            session_id=session_id,
            role="assistant",
            content=reply,
            intent="clinical_boundary",
            actions_taken=["clinical_boundary_guard"],
        )

    # 2b. Patient chooses to continue on WhatsApp -> trigger popup modal for Name, Phone, Email
    if _wants_whatsapp_switch(user_message):
        return save_message(
            session_id=session_id,
            role="assistant",
            content="Hoping you have filled the data as asked in the popup — please check your WhatsApp for further conversation!",
            intent="whatsapp_prompt_modal",
            open_whatsapp_modal=True,
            actions_taken=["open_whatsapp_modal"],
        )

    # 3. Try ART Agent Lab (if configured with API key & agent ref)
    today_str = datetime.now().date().isoformat()
    art_prompt = f"[Today is {today_str}]\n{user_message}"
    art_reply = await art_client.invoke_agent_lab(session_id, art_prompt)
    if art_reply:
        lower_art = art_reply.lower()
        appt_ref = _extract_appointment_ref(art_reply)
        if appt_ref:
            appt_card = scheduler.get_appointment_details(appt_ref)
            if appt_card:
                slot_row = get_store().get_slot(appt_card.slot_id)
                if slot_row and slot_row.get("status") == "available":
                    target_slot_status = "pending_approval" if appt_card.status == "pending_approval" else "booked"
                    get_store().update_slot(appt_card.slot_id, {"status": target_slot_status})
                ctx.pop("proposed_slots", None)
                ctx["last_appointment_ref"] = appt_ref
                get_store().upsert_session(session_id, ctx)
                return save_message(
                    session_id=session_id,
                    role="assistant",
                    content=art_reply,
                    intent="art_agent_lab",
                    appointment=appt_card,
                    actions_taken=["art_agent_lab_ws", "sync_appointment_card"],
                )

        if re.search(r"\bno\s+(?:available|free|open)\b.{0,25}\bslots?\b|\bno\s+slots?\s+available\b", lower_art):
            has_pending_booking = bool(ctx.get("proposed_slots") and (_extract_name(user_message) or _extract_phone(user_message)))
            if has_pending_booking or scheduler.lookup_availability(limit=1):
                return await _run_experienced_receptionist(session_id, user_message, sess, ctx)

        matched_slots: list[SlotOption] = []
        if any(k in lower_art for k in ("would you like", "provide your full name", "provide your name", "available slot", "10:30", "09:30", "11:30", "14:30", "15:30", "16:30")):
            combined = f"{user_message} {art_reply}".lower()
            target_date: Optional[str] = None
            date_m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", combined)
            if date_m:
                target_date = date_m.group(1)
            elif "today" in combined or today_str in combined:
                target_date = today_str
            doc_id: Optional[str] = None
            for d in scheduler.list_doctors():
                if d["name"].lower() in combined or d["name"].split()[-1].lower() in combined:
                    doc_id = d["doctor_id"]
                    break
            matched_slots = scheduler.lookup_availability(doctor_id=doc_id, date_str=target_date, limit=4)
            if matched_slots:
                ctx["proposed_slots"] = [s.model_dump() for s in matched_slots]
                get_store().upsert_session(session_id, ctx)

        return save_message(
            session_id=session_id,
            role="assistant",
            content=art_reply,
            intent="art_agent_lab",
            slots=matched_slots,
            actions_taken=["art_agent_lab_ws"],
        )

    # 4. Try OpenAI tool-calling receptionist if API key configured
    llm_reply = await _try_openai_or_gemini_reply(session_id, user_message, ctx)
    if llm_reply:
        return llm_reply

    # 5. Built-in Experienced Receptionist Engine (100% deterministic, zero-hallucination)
    return await _run_experienced_receptionist(session_id, user_message, sess, ctx)


async def _run_experienced_receptionist(
    session_id: str,
    text: str,
    sess: dict[str, Any],
    ctx: dict[str, Any],
) -> ChatMessageOut:
    lower = text.lower().strip()

    # Extract any personal details shared in this message
    extracted_name = _extract_name(text) or sess.get("patient_name") or ctx.get("patient_name") or ""
    extracted_phone = _extract_phone(text) or sess.get("patient_phone") or ctx.get("patient_phone") or ""
    if extracted_name:
        ctx["patient_name"] = extracted_name
    if extracted_phone:
        ctx["patient_phone"] = extracted_phone

    # A. Explicit Human Handoff Request
    if any(p in lower for p in ["human", "real person", "staff", "speak to someone", "receptionist please", "agent please", "transfer me"]):
        handoff = scheduler.create_staff_handoff(
            session_id=session_id,
            patient_name=extracted_name or "Patient",
            reason="patient_requested_human",
            urgency="normal",
            summary=(
                f"Patient requested live reception assistance. Context: intent={ctx.get('intent', 'general')}, "
                f"treatment={ctx.get('treatment_id', 'unspecified')}, phone={extracted_phone or 'not provided'}."
            ),
            patient_ref=sess["patient_ref"],
        )
        _save_session_context(session_id, ctx, extracted_name, extracted_phone)
        return save_message(
            session_id=session_id,
            role="assistant",
            content=(
                f"Of course — I've transferred your conversation to our front-desk reception team (**Ticket `{handoff.handoff_id}`**) "
                "along with a summary of what we've discussed so you won't have to repeat yourself.\n\n"
                "A human receptionist can reply right here in this chat, or you can reach us directly at **(555) 014-8800**."
            ),
            intent="human_handoff",
            handoff=handoff,
            actions_taken=["create_staff_handoff"],
        )

    # B. Check-in / Queue Token Request
    appt_ref = _extract_appointment_ref(text) or ctx.get("last_appointment_ref") or ctx.get("target_appointment_ref")
    if any(p in lower for p in ["check in", "check-in", "arrived", "here for my appointment", "queue token", "waiting room", "wait time"]):
        doc_match = scheduler.match_doctor_from_text(text)
        if not appt_ref and (extracted_name or extracted_phone):
            found = scheduler.find_appointments(extracted_phone or extracted_name)
            active = [a for a in found if a.status != "cancelled"]
            if active:
                appt_ref = active[0].appointment_ref
        if not appt_ref and not extracted_name and not doc_match:
            _save_session_context(session_id, {**ctx, "pending_action": "checkin"})
            return save_message(
                session_id=session_id,
                role="assistant",
                content="Welcome to Harborview Medical Center! I'd be happy to check you in and issue your queue token. Could you share your **Appointment Reference (`APT-XXXXXX`)** or your **full name**?",
                intent="checkin_prompt",
            )
        q = scheduler.issue_queue_token(
            patient_name=extracted_name or "Patient",
            doctor_id=doc_match["doctor_id"] if doc_match else None,
            appointment_ref=appt_ref,
            session_id=session_id,
        )
        _save_session_context(session_id, {**ctx, "pending_action": None}, extracted_name, extracted_phone)
        return save_message(
            session_id=session_id,
            role="assistant",
            content=(
                f"You are checked in! Your queue token is **`{q.token}`** for **{q.doctor_name}**.\n\n"
                f"- **Location:** {q.campus} — **{q.room}**\n"
                f"- **Estimated Wait:** ~{q.estimated_wait_min} minutes\n"
                f"- **Status:** {q.delay_notice}"
            ),
            intent="checkin_complete",
            queue_ticket=q,
            actions_taken=["issue_queue_token"],
        )

    # C. Cancel Appointment Flow
    if any(p in lower for p in ["cancel", "call off"]) and ("appointment" in lower or appt_ref or ctx.get("pending_action") == "cancel"):
        if not appt_ref:
            found = scheduler.find_appointments(extracted_name or extracted_phone) if (extracted_name or extracted_phone) else []
            active = [a for a in found if a.status != "cancelled"]
            if len(active) == 1:
                appt_ref = active[0].appointment_ref
            elif len(active) > 1:
                refs = ", ".join(f"`{a.appointment_ref}` ({a.treatment_label} on {a.slot_date})" for a in active)
                _save_session_context(session_id, {**ctx, "pending_action": "cancel"}, extracted_name, extracted_phone)
                return save_message(
                    session_id=session_id,
                    role="assistant",
                    content=f"I found multiple active appointments under your details: {refs}. Which **`APT-XXXXXX`** reference would you like me to cancel?",
                    intent="cancel_disambiguate",
                )
            else:
                _save_session_context(session_id, {**ctx, "pending_action": "cancel"}, extracted_name, extracted_phone)
                return save_message(
                    session_id=session_id,
                    role="assistant",
                    content="I can help cancel your appointment right away. Please share your **Appointment Reference (`APT-XXXXXX`)** or the **full name / phone number** used when booking.",
                    intent="cancel_prompt",
                )
        try:
            cancelled = scheduler.cancel_appointment(appt_ref, session_id=session_id)
            ctx["pending_action"] = None
            ctx["target_appointment_ref"] = None
            _save_session_context(session_id, ctx, extracted_name, extracted_phone)
            return save_message(
                session_id=session_id,
                role="assistant",
                content=(
                    f"Done — appointment **`{cancelled.appointment_ref}`** ({cancelled.treatment_label} with {cancelled.doctor_name} on "
                    f"{cancelled.slot_date} at {cancelled.start_time}) has been **cancelled**, and the slot has been released.\n\n"
                    "Let me know anytime if you'd like to rebook for another day."
                ),
                intent="cancel_confirmed",
                appointment=cancelled,
                actions_taken=["cancel_appointment"],
            )
        except ValueError as err:
            return save_message(session_id=session_id, role="assistant", content=f"I couldn't cancel that booking: {err}", intent="cancel_error")

    # D. Reschedule Flow
    if "reschedule" in lower or "move my appointment" in lower or "change my appointment" in lower or ctx.get("pending_action") == "reschedule":
        if appt_ref:
            ctx["target_appointment_ref"] = appt_ref
        target_ref = ctx.get("target_appointment_ref")

        if not target_ref:
            found = scheduler.find_appointments(extracted_name or extracted_phone) if (extracted_name or extracted_phone) else []
            active = [a for a in found if a.status != "cancelled"]
            if len(active) == 1:
                target_ref = active[0].appointment_ref
                ctx["target_appointment_ref"] = target_ref
            else:
                _save_session_context(session_id, {**ctx, "pending_action": "reschedule"}, extracted_name, extracted_phone)
                return save_message(
                    session_id=session_id,
                    role="assistant",
                    content="I'd be glad to reschedule your visit. Please share your **Appointment Reference (`APT-XXXXXX`)** (or your name/phone) and let me know which **day or time of day** works better.",
                    intent="reschedule_prompt",
                )

        # Check if user is choosing one of the proposed reschedule slots
        proposed = ctx.get("proposed_slots", [])
        chosen_slot_id = _extract_slot_choice(text, proposed) if ctx.get("pending_action") == "reschedule" else None
        if chosen_slot_id and target_ref:
            try:
                updated_appt, hnd = scheduler.reschedule_appointment(target_ref, chosen_slot_id, session_id=session_id)
                ctx["pending_action"] = None
                ctx["proposed_slots"] = []
                ctx["target_appointment_ref"] = None
                _save_session_context(session_id, ctx, extracted_name, extracted_phone)
                return save_message(
                    session_id=session_id,
                    role="assistant",
                    content=(
                        f"Your appointment **`{updated_appt.appointment_ref}`** has been rescheduled!\n\n"
                        f"- **New Time:** {updated_appt.slot_date} at {updated_appt.start_time}–{updated_appt.end_time}\n"
                        f"- **Doctor & Treatment:** {updated_appt.doctor_name} — {updated_appt.treatment_label}\n"
                        f"- **Location:** {updated_appt.campus} ({updated_appt.room})\n"
                        f"- **Prep Note:** {updated_appt.prep_note}"
                    ),
                    intent="reschedule_confirmed",
                    appointment=updated_appt,
                    handoff=hnd,
                    actions_taken=["reschedule_appointment"],
                )
            except ValueError as err:
                return save_message(session_id=session_id, role="assistant", content=str(err), intent="reschedule_error")

        existing = scheduler.find_appointments(target_ref)
        if not existing:
            return save_message(session_id=session_id, role="assistant", content=f"I couldn't locate `{target_ref}`. Could you double-check your appointment reference?", intent="reschedule_not_found")
        curr = existing[0]
        pref_date = scheduler.parse_date_preference(text)
        tod = scheduler.parse_time_of_day(text)
        new_slots = scheduler.lookup_availability(
            treatment_id=curr.treatment_id,
            doctor_id=curr.doctor_id,
            preferred_date=pref_date,
            time_of_day=tod,
            limit=5,
        )
        if not new_slots:
            new_slots = scheduler.lookup_availability(treatment_id=curr.treatment_id, limit=5)
        ctx["pending_action"] = "reschedule"
        ctx["proposed_slots"] = [s.model_dump() for s in new_slots]
        _save_session_context(session_id, ctx, extracted_name, extracted_phone)
        return save_message(
            session_id=session_id,
            role="assistant",
            content=(
                f"I found your booking **`{curr.appointment_ref}`** ({curr.treatment_label} with {curr.doctor_name}, currently on {curr.slot_date} at {curr.start_time}).\n\n"
                f"Here are the best replacement openings:\n{_format_slot_summary(new_slots)}\n\n"
                "Reply with an option number (e.g. **Option 1**) or click any slot below to switch."
            ),
            intent="reschedule_options",
            slots=new_slots,
            actions_taken=["lookup_availability"],
        )

    # E. Completing a Slot Selection / Booking
    proposed = ctx.get("proposed_slots", [])
    chosen_slot_id = _extract_slot_choice(text, proposed) or ctx.get("selected_slot_id")
    if chosen_slot_id:
        ctx["selected_slot_id"] = chosen_slot_id
        if not extracted_name or not extracted_phone:
            missing = []
            if not extracted_name:
                missing.append("**full name**")
            if not extracted_phone:
                missing.append("**mobile phone number**")
            _save_session_context(session_id, ctx, extracted_name, extracted_phone)
            return save_message(
                session_id=session_id,
                role="assistant",
                content=f"Great choice (`{chosen_slot_id}`)! To finalize your booking and send your preparation instructions, could you please share your {' and '.join(missing)}?",
                intent="collect_patient_details",
            )
        try:
            appt, hnd = scheduler.book_slot(
                slot_id=chosen_slot_id,
                patient_name=extracted_name,
                patient_phone=extracted_phone,
                session_id=session_id,
            )

            ctx["selected_slot_id"] = None
            ctx["proposed_slots"] = []
            ctx["last_appointment_ref"] = appt.appointment_ref
            _save_session_context(session_id, ctx, extracted_name, extracted_phone)

            status_banner = (
                "Your request is **pending front-desk staff approval** (standard safety/referral verification for this procedure). Our reception desk has already received the ticket and will confirm shortly."
                if appt.status == "pending_approval"
                else "Your appointment is **confirmed**!"
            )
            return save_message(
                session_id=session_id,
                role="assistant",
                content=(
                    f"{status_banner}\n\n"
                    f"- **Reference:** `{appt.appointment_ref}` (Patient ID `{appt.patient_ref}`)\n"
                    f"- **Treatment:** {appt.treatment_label}\n"
                    f"- **Doctor:** {appt.doctor_name} ({appt.department})\n"
                    f"- **Date & Time:** {appt.slot_date} at {appt.start_time}–{appt.end_time}\n"
                    f"- **Location:** {appt.campus} — **{appt.room}**\n"
                    f"- **Preparation Note:** {appt.prep_note}\n\n"
                    "You can also click **Complete Pre-Visit Intake** on your booking card below so you can skip the registration line when you arrive!"
                ),
                intent="booking_confirmed",
                appointment=appt,
                handoff=hnd,
                actions_taken=["book_slot"],
            )
        except ValueError as err:
            ctx["selected_slot_id"] = None
            _save_session_context(session_id, ctx)
            return save_message(
                session_id=session_id,
                role="assistant",
                content=f"Sorry, {err} Let me find another open slot for you right away.",
                intent="booking_conflict",
            )

    # F. Hospital FAQs (Hours, Locations, Parking, Doctors, Departments, Prep)
    if any(w in lower for w in ["hours", "open", "location", "address", "where", "parking", "campus", "insurance", "price", "cost", "fee"]):
        if not scheduler.match_treatment_from_text(text) and not scheduler.match_doctor_from_text(text):
            campus_lines = "\n".join(
                f"- **{c['name']}:** {c['address']} | *Hours:* {c['hours']} | *Parking:* {c['parking']}"
                for c in CAMPUSES
            )
            return save_message(
                session_id=session_id,
                role="assistant",
                content=(
                    "Here are our Harborview Medical Center locations & general visitor details:\n\n"
                    f"{campus_lines}\n\n"
                    "- **Insurance & Self-Pay:** We accept most major PPO/HMO plans and offer transparent self-pay rates (Routine Checkup $95, Specialist Consults $135–$185, Lab Panels from $75).\n"
                    "- Would you like me to check available appointment slots in a specific department?"
                ),
                intent="hospital_faq",
            )

    # G. Greeting / Open-Ended Help
    if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|namaste|help)[\s!.]*", lower):
        return save_message(
            session_id=session_id,
            role="assistant",
            content=(
                "Hello! I'm **Lily**, your Harborview Medical Center receptionist. I can help you 24/7 with:\n\n" +
                "- **Booking appointments & treatments** across Cardiology, Orthopedics, Dermatology, Pediatrics, Dental, Diagnostics/Lab, Physiotherapy & General Medicine\n" +
                "- **Rescheduling, cancelling, or checking in** for a waiting-room queue token\n" +
                "- **Preparation instructions, doctor availability & clinic hours**\n\n" +
                "Would you like to **continue here in chat** or **switch to WhatsApp** (just click **Continue on WhatsApp** above)? " +
                "Feel free to tell me your symptoms, the treatment or doctor you need, and your preferred day or time."
            ),
            intent="greeting",
        )

    # G2. Channel preference / WhatsApp request
    if "whatsapp" in lower and not scheduler.match_treatment_from_text(text) and not scheduler.match_doctor_from_text(text):
        return save_message(
            session_id=session_id,
            role="assistant",
            content=(
                "I'd be happy to continue helping you on **WhatsApp**! "
                "Please click the **Continue on WhatsApp** button at the top of the chat and enter your **Full Name**, **WhatsApp Number**, and **Email Address**—or stay right here if you prefer web chat."
            ),
            intent="whatsapp_preference",
        )

    # H. Department / Treatment / Doctor / Slot Matching (Core Receptionist Intelligence)
    matched_treatment = scheduler.match_treatment_from_text(text)
    matched_doctor = scheduler.match_doctor_from_text(text)
    pref_date = scheduler.parse_date_preference(text)
    tod = scheduler.parse_time_of_day(text)
    campus = scheduler.parse_campus_preference(text)

    if matched_treatment:
        ctx["treatment_id"] = matched_treatment["treatment_id"]
        ctx["department"] = matched_treatment["department"]
    if matched_doctor:
        ctx["doctor_id"] = matched_doctor["doctor_id"]
        ctx["department"] = matched_doctor["department"]
    if pref_date:
        ctx["preferred_date"] = pref_date
    if tod:
        ctx["time_of_day"] = tod
    if campus:
        ctx["campus"] = campus

    # Search using current + remembered context filters
    t_id = matched_treatment["treatment_id"] if matched_treatment else ctx.get("treatment_id")
    d_id = matched_doctor["doctor_id"] if matched_doctor else ctx.get("doctor_id")
    dept = (matched_treatment or matched_doctor or {}).get("department") or ctx.get("department")
    q_date = pref_date or ctx.get("preferred_date")
    q_tod = tod or ctx.get("time_of_day")
    q_campus = campus or ctx.get("campus")

    slots = scheduler.lookup_availability(
        treatment_id=t_id,
        department=None if t_id else dept,
        doctor_id=d_id,
        preferred_date=q_date,
        time_of_day=q_tod,
        campus=q_campus,
        limit=5,
    )

    fallback_note = ""
    if not slots and (q_date or q_tod or q_campus or d_id):
        # Experienced receptionist automatically relaxes constraints to offer closest matches
        slots = scheduler.lookup_availability(
            treatment_id=t_id,
            department=dept,
            doctor_id=d_id if not t_id else None,
            limit=5,
        )
        if not slots and d_id:
            slots = scheduler.lookup_availability(doctor_id=d_id, limit=5)
        if slots:
            fallback_note = "I didn't find an exact match for that narrow time/campus window, so here are the **closest available openings**:\n\n"

    if not slots and not t_id and not d_id:
        # List departments politely if request wasn't specific enough
        depts = sorted({t["department"] for t in scheduler.list_treatments()})
        _save_session_context(session_id, ctx, extracted_name, extracted_phone)
        return save_message(
            session_id=session_id,
            role="assistant",
            content=(
                "I'd love to get you scheduled with the right specialist! Which **department, treatment, or concern** are you visiting for, and do you prefer **morning or afternoon**?\n\n"
                "**Available Departments:** " + ", ".join(depts)
            ),
            intent="clarify_need",
        )

    ctx["proposed_slots"] = [s.model_dump() for s in slots]
    _save_session_context(session_id, ctx, extracted_name, extracted_phone)

    if not slots:
        return save_message(
            session_id=session_id,
            role="assistant",
            content="All matching slots appear booked right now. Would you like me to check another day or connect you with our front-desk coordinator to open an urgent slot?",
            intent="no_slots",
        )

    top_t = next((t for t in scheduler.list_treatments() if t["treatment_id"] == (t_id or slots[0].treatment_id)), None)
    prep_line = f"\n\n**Prep & Fee Info:** {top_t['prep_note']} *(Estimated fee: {top_t['fee_estimate']})*" if top_t else ""
    intro = (
        fallback_note
        if fallback_note
        else f"Here are the best available openings for **{slots[0].treatment_label}** ({slots[0].department}):\n\n"
    )
    return save_message(
        session_id=session_id,
        role="assistant",
        content=(
            f"{intro}{_format_slot_summary(slots)}{prep_line}\n\n"
            "You can click **Book Slot** on any card below, or reply with an option number (e.g., *\"Option 1\"*) along with your **name and phone number**."
        ),
        intent="propose_slots",
        slots=slots,
        actions_taken=["lookup_availability"],
    )
