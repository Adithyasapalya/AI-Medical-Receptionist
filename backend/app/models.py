"""Typed dataclass schemas for the Hospital Receptionist Chatbot."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Optional


class SerializableModel:
    def model_dump(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[arg-type]


@dataclass
class SlotOption(SerializableModel):
    slot_id: str
    doctor_id: str
    doctor_name: str
    specialty: str
    department: str
    treatment_id: str
    treatment_label: str
    duration_min: int
    slot_date: str
    start_time: str
    end_time: str
    campus: str
    room: str
    status: str
    requires_staff_approval: bool = False
    prep_note: str = ""
    delay_minutes: int = 0


@dataclass
class AppointmentCard(SerializableModel):
    appointment_ref: str
    patient_ref: str
    patient_name: str
    patient_phone: str
    doctor_id: str
    doctor_name: str
    department: str
    treatment_id: str
    treatment_label: str
    slot_id: str
    slot_date: str
    start_time: str
    end_time: str
    campus: str
    room: str
    status: str
    prep_note: str = ""
    previsit_completed: bool = False
    notes: str = ""
    created_at: str = ""


@dataclass
class QueueTicketCard(SerializableModel):
    token: str
    patient_name: str
    doctor_name: str
    room: str
    campus: str
    status: str
    estimated_wait_min: int
    appointment_ref: Optional[str] = None
    delay_notice: str = ""


@dataclass
class HandoffCard(SerializableModel):
    handoff_id: str
    session_id: str
    patient_ref: str
    patient_name: str
    reason: str
    urgency: str
    summary: str
    status: str
    assigned_staff: str = "Front Desk Pool"
    created_at: str = ""


@dataclass
class ChatMessageOut(SerializableModel):
    id: str
    session_id: str
    role: Literal["user", "assistant", "staff", "system"]
    content: str
    created_at: str
    intent: Optional[str] = None
    slots: list[SlotOption] = field(default_factory=list)
    appointment: Optional[AppointmentCard] = None
    queue_ticket: Optional[QueueTicketCard] = None
    handoff: Optional[HandoffCard] = None
    emergency: bool = False
    open_whatsapp_modal: bool = False
    actions_taken: list[str] = field(default_factory=list)
