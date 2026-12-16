"""WhatsApp Business Cloud API client & webhook parser for Lily (Hospital Receptionist)."""

from __future__ import annotations

import re
from typing import Any

import requests

from .config import settings


def normalize_whatsapp_phone(phone: str) -> str:
    """Normalize phone numbers to digits-only E.164 (without +) for Meta Cloud API."""
    return re.sub(r"\D", "", phone.strip())


def is_whatsapp_configured() -> bool:
    return bool(settings.whatsapp_access_token.strip() and settings.whatsapp_phone_number_id.strip())


def _messages_url() -> str:
    return (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{settings.whatsapp_phone_number_id.strip()}/messages"
    )


def send_whatsapp_text(to_phone: str, text: str) -> dict[str, Any]:
    """Send a free-form WhatsApp reply within an active 24h customer conversation window."""
    if not is_whatsapp_configured():
        return {"sent": False, "reason": "WhatsApp credentials not configured"}

    recipient = normalize_whatsapp_phone(to_phone)
    # Strip markdown double-asterisks gently or convert **bold** -> *bold* for WhatsApp formatting
    wa_text = re.sub(r"\*\*([^*]+)\*\*", r"*\1*", text)
    r = requests.post(
        _messages_url(),
        headers={
            "Authorization": f"Bearer {settings.whatsapp_access_token.strip()}",
            "Content-Type": "application/json",
        },
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "text",
            "text": {"preview_url": False, "body": wa_text[:4096]},
        },
        timeout=12,
    )
    return {"sent": r.status_code in (200, 201), "status_code": r.status_code, "response": r.text[:300]}


def send_whatsapp_template(
    to_phone: str,
    patient_name: str,
    template_name: str | None = None,
    language_code: str = "en",
) -> dict[str, Any]:
    """Send an approved Meta WhatsApp Utility template to initiate chat after a website form submission."""
    if not is_whatsapp_configured():
        return {"sent": False, "reason": "WhatsApp credentials not configured"}

    recipient = normalize_whatsapp_phone(to_phone)
    tpl = (template_name or settings.whatsapp_template_name).strip()
    r = requests.post(
        _messages_url(),
        headers={
            "Authorization": f"Bearer {settings.whatsapp_access_token.strip()}",
            "Content-Type": "application/json",
        },
        json={
            "messaging_product": "whatsapp",
            "to": recipient,
            "type": "template",
            "template": {
                "name": tpl,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": patient_name.strip() or "there"}],
                    }
                ],
            },
        },
        timeout=12,
    )
    return {"sent": r.status_code in (200, 201), "status_code": r.status_code, "response": r.text[:300]}


def extract_incoming_messages(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Extract incoming text / interactive replies from a Meta WhatsApp webhook event."""
    events: list[dict[str, str]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            contacts = {
                c.get("wa_id", ""): c.get("profile", {}).get("name", "")
                for c in value.get("contacts", [])
            }
            for msg in value.get("messages", []):
                sender = msg.get("from", "")
                mtype = msg.get("type", "")
                text = ""
                if mtype == "text":
                    text = msg.get("text", {}).get("body", "")
                elif mtype == "button":
                    text = msg.get("button", {}).get("text", "")
                elif mtype == "interactive":
                    inter = msg.get("interactive", {})
                    text = (
                        inter.get("button_reply", {}).get("title")
                        or inter.get("list_reply", {}).get("title")
                        or ""
                    )
                if sender and text.strip():
                    events.append(
                        {
                            "from_phone": sender,
                            "profile_name": contacts.get(sender, ""),
                            "text": text.strip(),
                            "message_id": msg.get("id", ""),
                        }
                    )
    return events
