import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CalendarCheck2,
  CheckCircle2,
  Clock,
  Headset,
  MapPin,
  MessageCircle,
  Send,
  Sparkles,
  Stethoscope,
  Ticket,
  UserCheck,
  X,
} from "lucide-react";
import { api } from "../api";
import type { AppointmentCard, ChatMessage, SlotOption } from "../types";
import { PreVisitModal } from "./PreVisitModal";

interface Props {
  sessionId: string;
  draftPrompt?: string;
  onDraftConsumed?: () => void;
  onDataChanged?: () => void;
}

const QUICK_PROMPTS = [
  "I need a Cardiology ECG tomorrow morning",
  "I've had knee pain after running — looking for Orthopedics",
  "Fasting blood test prep instructions & earliest slot",
  "Check in for my appointment / queue wait time",
  "Hospital locations, visiting hours & self-pay fees",
];

function buildGoogleCalLink(appt: AppointmentCard): string {
  const s = `${appt.slot_date.replace(/-/g, "")}T${appt.start_time.replace(/:/g, "")}00`;
  const e = `${appt.slot_date.replace(/-/g, "")}T${appt.end_time.replace(/:/g, "")}00`;
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: `Harborview: ${appt.treatment_label} — ${appt.doctor_name}`,
    dates: `${s}/${e}`,
    location: `${appt.campus}, ${appt.room}`,
    details: `Ref: ${appt.appointment_ref} | Prep: ${appt.prep_note}`,
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function renderInlineText(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      const inner = part.slice(2, -2);
      if (inner.startsWith("`") && inner.endsWith("`")) {
        return (
          <code key={i} className="rounded bg-slate-200/70 px-1.5 py-0.5 text-xs font-mono font-semibold text-teal-900">
            {inner.slice(1, -1)}
          </code>
        );
      }
      return (
        <strong key={i} className="font-semibold text-slate-900">
          {inner}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return (
        <em key={i} className="italic text-slate-600">
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={i} className="rounded bg-slate-200/70 px-1.5 py-0.5 text-xs font-mono text-teal-900">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

function FormattedContent({ content }: { content: string }) {
  const lines = content.split("\n");
  return (
    <div className="space-y-1.5 text-sm leading-relaxed">
      {lines.map((line, idx) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={idx} className="h-1" />;
        if (trimmed.startsWith("- ")) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="text-teal-600 font-bold">•</span>
              <span>{renderInlineText(trimmed.slice(2))}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineText(trimmed)}</p>;
      })}
    </div>
  );
}

export const ChatPanel: React.FC<Props> = ({
  sessionId,
  draftPrompt,
  onDraftConsumed,
  onDataChanged,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [humanTakeover, setHumanTakeover] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState<SlotOption | null>(null);
  const [patientName, setPatientName] = useState("");
  const [patientPhone, setPatientPhone] = useState("");
  const [bookingNotes, setBookingNotes] = useState("");
  const [bookingBusy, setBookingBusy] = useState(false);
  const [bookingError, setBookingError] = useState("");
  const [intakeAppt, setIntakeAppt] = useState<AppointmentCard | null>(null);

  const [whatsappEnabled, setWhatsappEnabled] = useState(false);
  const [waName, setWaName] = useState("");
  const [waPhone, setWaPhone] = useState("");
  const [waEmail, setWaEmail] = useState("");
  const [waBusy, setWaBusy] = useState(false);
  const [waError, setWaError] = useState("");
  const [waSavedInfo, setWaSavedInfo] = useState<{
    name: string;
    phone: string;
    email: string;
    sessionId: string;
    liveConnected: boolean;
  } | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadHistory = async () => {
    const data = await api.getChatHistory(sessionId);
    setHumanTakeover(data.human_takeover);
    if (data.messages.length === 0) {
      setMessages([
        {
          id: "welcome",
          session_id: sessionId,
          role: "assistant",
          content:
            "Hello! I'm **Lily**, your Harborview Medical Center receptionist.\n\n" +
            "Would you like to **continue right here in chat** or **switch to WhatsApp** (click **Continue on WhatsApp** above anytime)?\n\n" +
            "Tell me what symptoms, treatment, or doctor you need—or ask to **book, reschedule, cancel, or check in**—and I'll handle the rest right away.",
          created_at: new Date().toISOString(),
          slots: [],
          emergency: false,
          actions_taken: [],
        },
      ]);
    } else {
      setMessages(data.messages);
    }
  };

  useEffect(() => {
    loadHistory();
  }, [sessionId]);

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/live/session:${sessionId}`);
    ws.onmessage = (ev) => {
      try {
        const parsed = JSON.parse(ev.data);
        if (parsed.event === "chat_message" && parsed.data) {
          const incoming: ChatMessage = parsed.data;
          setMessages((prev) => (prev.some((m) => m.id === incoming.id) ? prev : [...prev, incoming]));
          if (incoming.role === "staff") {
            setHumanTakeover(true);
          }
          if (incoming.open_whatsapp_modal) {
            openWhatsappPopup();
          }
          onDataChanged?.();
        }
      } catch {
        // ignore malformed frames
      }
    };
    return () => ws.close();
  }, [sessionId]);

  useEffect(() => {
    if (draftPrompt) {
      setInput(draftPrompt);
      onDraftConsumed?.();
    }
  }, [draftPrompt]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, selectedSlot]);

  const sendMessage = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;
    if (!textOverride) setInput("");
    setSending(true);

    const optimistic: ChatMessage = {
      id: `local-${Date.now()}`,
      session_id: sessionId,
      role: "user",
      content: text,
      created_at: new Date().toISOString(),
      slots: [],
      emergency: false,
      actions_taken: [],
    };
    setMessages((prev) => [...prev, optimistic]);

    try {
      const reply = await api.sendChat({
        session_id: sessionId,
        message: text,
        patient_name: patientName || undefined,
        patient_phone: patientPhone || undefined,
      });
      setMessages((prev) => {
        const updated = prev.map((m) =>
          m.id === optimistic.id ? { ...m, id: `user-${reply.id}` } : m
        );
        return updated.some((m) => m.id === reply.id) ? updated : [...updated, reply];
      });
      if (reply.open_whatsapp_modal) {
        openWhatsappPopup();
      }
      onDataChanged?.();
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          session_id: sessionId,
          role: "system",
          content: `Connection error: ${err instanceof Error ? err.message : "Unable to reach receptionist."}`,
          created_at: new Date().toISOString(),
          slots: [],
          emergency: false,
          actions_taken: [],
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const confirmSlotBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedSlot) return;
    setBookingBusy(true);
    setBookingError("");
    try {
      const res = await api.bookSlot({
        session_id: sessionId,
        slot_id: selectedSlot.slot_id,
        patient_name: patientName,
        patient_phone: patientPhone,
        notes: bookingNotes,
      });
      setMessages((prev) => (prev.some((m) => m.id === res.message.id) ? prev : [...prev, res.message]));
      setSelectedSlot(null);
      setBookingNotes("");
      onDataChanged?.();
    } catch (err) {
      setBookingError(err instanceof Error ? err.message : "Booking failed");
    } finally {
      setBookingBusy(false);
    }
  };

  const openWhatsappPopup = () => {
    setWaError("");
    if (!waName && patientName) setWaName(patientName);
    if (!waPhone && patientPhone) setWaPhone(patientPhone);
    setWhatsappEnabled(true);
  };

  const submitWhatsappHandoff = async (e: React.FormEvent) => {
    e.preventDefault();
    setWaBusy(true);
    setWaError("");
    try {
      const res = await api.whatsappLeadOutreach({
        name: waName.trim(),
        phone: waPhone.trim(),
        email: waEmail.trim(),
        note: `Switched from web chat session ${sessionId}`,
      });
      setPatientName(waName.trim());
      setPatientPhone(waPhone.trim());
      setWaSavedInfo({
        name: waName.trim(),
        phone: waPhone.trim(),
        email: waEmail.trim(),
        sessionId: res.session_id,
        liveConnected: res.whatsapp_configured,
      });
      setWhatsappEnabled(false);
    } catch (err) {
      setWaError(err instanceof Error ? err.message : "Failed to save WhatsApp contact details");
    } finally {
      setWaBusy(false);
    }
  };

  return (
    <div className="flex flex-col h-[calc(100vh-140px)] min-h-[540px] rounded-2xl bg-white border border-slate-200 shadow-xs overflow-hidden">
      {/* Chat Subheader */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/80 px-5 py-3">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-teal-700 text-white flex items-center justify-center shadow-xs">
            <Stethoscope className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="font-semibold text-slate-900 text-sm">Lily · Senior Hospital Receptionist</h2>
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-600 animate-pulse" />
                24/7 Live
              </span>
            </div>
            <p className="text-xs text-slate-500">
              8 Departments · Multi-Campus Scheduling · Pre-Visit Prep · Queue Check-In
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {humanTakeover && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 border border-amber-300 px-3 py-1 text-xs font-medium text-amber-900">
              <Headset className="h-3.5 w-3.5" />
              Live Human Receptionist Active
            </span>
          )}

          <button
            type="button"
            onClick={openWhatsappPopup}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
              waSavedInfo
                ? "border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100"
                : "border-emerald-300 bg-white text-emerald-800 hover:bg-emerald-50"
            }`}
          >
            <MessageCircle className="h-3.5 w-3.5" />
            <span>{waSavedInfo ? "WhatsApp Connected" : "Continue on WhatsApp"}</span>
          </button>
        </div>
      </div>

      {/* Saved WhatsApp Confirmation Strip */}
      {waSavedInfo && (
        <div className="border-b border-emerald-200 bg-emerald-50/70 px-5 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2 text-emerald-950">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
            <span>
              <strong>WhatsApp Handoff Saved:</strong> Lily will continue with{" "}
              <strong>{waSavedInfo.name}</strong> ({waSavedInfo.phone} · {waSavedInfo.email}).{" "}
              <span className="text-emerald-800">
                {waSavedInfo.liveConnected
                  ? "Welcome message sent to WhatsApp!"
                  : "Queued for WhatsApp delivery once Meta Cloud API is connected."}
              </span>
            </span>
          </div>
          <button
            type="button"
            onClick={openWhatsappPopup}
            className="font-semibold text-emerald-800 hover:underline cursor-pointer shrink-0"
          >
            Edit Details
          </button>
        </div>
      )}

      {/* Quick Prompts */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-white px-5 py-2.5">
        <Sparkles className="h-3.5 w-3.5 text-teal-600 shrink-0" />
        {QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => sendMessage(q)}
            className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700 hover:border-teal-400 hover:bg-teal-50 hover:text-teal-900 transition cursor-pointer"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Message Stream */}
      <div className="flex-1 overflow-y-auto p-5 space-y-4 bg-slate-50/40">
        {messages.map((m) => {
          const isUser = m.role === "user";
          const isStaff = m.role === "staff";
          return (
            <div key={m.id} className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
              <div
                className={`max-w-[88%] sm:max-w-[78%] rounded-2xl px-4 py-3 shadow-2xs ${
                  m.emergency
                    ? "bg-red-50 border-2 border-red-400 text-red-950"
                    : isUser
                    ? "bg-teal-700 text-white"
                    : isStaff
                    ? "bg-amber-50 border border-amber-300 text-slate-900"
                    : "bg-white border border-slate-200 text-slate-800"
                }`}
              >
                {m.emergency && (
                  <div className="flex items-center gap-2 text-red-700 font-bold text-xs uppercase tracking-wide mb-2">
                    <AlertTriangle className="h-4 w-4" />
                    Emergency Safety Protocol Triggered
                  </div>
                )}

                {isUser ? (
                  <p className="text-sm whitespace-pre-wrap">{m.content}</p>
                ) : (
                  <FormattedContent content={m.content} />
                )}

                {/* Proposed Slot Cards */}
                {m.slots && m.slots.length > 0 && (
                  <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {m.slots.map((s) => (
                      <div
                        key={s.slot_id}
                        className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs hover:border-teal-500 transition"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">{s.doctor_name}</span>
                          <span className="font-mono text-[11px] bg-white border border-slate-200 rounded px-1.5 py-0.5 text-slate-600">
                            {s.slot_id}
                          </span>
                        </div>
                        <div className="text-teal-800 font-medium mt-0.5">{s.treatment_label}</div>
                        <div className="mt-1.5 flex items-center gap-1.5 text-slate-600">
                          <Clock className="h-3.5 w-3.5 text-slate-400" />
                          <span>
                            {s.slot_date} · {s.start_time}–{s.end_time} ({s.duration_min}m)
                          </span>
                        </div>
                        <div className="mt-1 flex items-center gap-1.5 text-slate-600">
                          <MapPin className="h-3.5 w-3.5 text-slate-400" />
                          <span className="truncate">
                            {s.campus.replace("Harborview Medical Center — ", "")} · {s.room}
                          </span>
                        </div>
                        {s.requires_staff_approval && (
                          <div className="mt-1.5 text-[11px] font-medium text-amber-700">
                            Requires reception safety/referral approval
                          </div>
                        )}
                        {s.delay_minutes > 0 && (
                          <div className="mt-1 text-[11px] font-medium text-amber-700">
                            Doctor currently +{s.delay_minutes} min behind today
                          </div>
                        )}
                        <button
                          onClick={() => setSelectedSlot(s)}
                          className="mt-2.5 w-full rounded-lg bg-teal-700 py-1.5 font-medium text-white hover:bg-teal-800 cursor-pointer"
                        >
                          Book This Slot
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {/* Appointment Confirmation Card */}
                {m.appointment && (
                  <div className="mt-3 rounded-xl border border-teal-200 bg-teal-50/70 p-3.5 text-xs space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 font-semibold text-teal-950">
                        <CalendarCheck2 className="h-4 w-4 text-teal-700" />
                        <span>Booking {m.appointment.appointment_ref}</span>
                      </div>
                      <span
                        className={`rounded-full px-2 py-0.5 font-semibold uppercase text-[10px] ${
                          m.appointment.status === "confirmed"
                            ? "bg-emerald-100 text-emerald-800"
                            : m.appointment.status === "pending_approval"
                            ? "bg-amber-100 text-amber-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {m.appointment.status.replace("_", " ")}
                      </span>
                    </div>
                    <div className="text-slate-700">
                      <strong>{m.appointment.treatment_label}</strong> with{" "}
                      <strong>{m.appointment.doctor_name}</strong> · {m.appointment.slot_date} at{" "}
                      {m.appointment.start_time} ({m.appointment.room})
                    </div>
                    {m.appointment.status !== "cancelled" && (
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        {m.appointment.previsit_completed ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Pre-Visit Intake Completed (Skip-the-Line Active)
                          </span>
                        ) : (
                          <button
                            onClick={() => setIntakeAppt(m.appointment!)}
                            className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 cursor-pointer"
                          >
                            Complete Pre-Visit Intake & Consent
                          </button>
                        )}
                        <a
                          href={buildGoogleCalLink(m.appointment)}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-lg border border-teal-300 bg-white px-2.5 py-1.5 font-medium text-teal-800 hover:bg-teal-50"
                        >
                          Add to Google Calendar
                        </a>
                        <a
                          href={`/api/appointments/${encodeURIComponent(m.appointment.appointment_ref)}/ics`}
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Download .ics
                        </a>
                      </div>
                    )}
                  </div>
                )}

                {/* Queue Ticket Card */}
                {m.queue_ticket && (
                  <div className="mt-3 rounded-xl border border-indigo-200 bg-indigo-50/70 p-3.5 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-1.5 font-bold text-indigo-950 text-sm">
                        <Ticket className="h-4 w-4 text-indigo-700" />
                        Token {m.queue_ticket.token}
                      </span>
                      <span className="rounded-full bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-800">
                        ~{m.queue_ticket.estimated_wait_min} min wait
                      </span>
                    </div>
                    <div className="text-slate-700">
                      {m.queue_ticket.doctor_name} · {m.queue_ticket.room} ({m.queue_ticket.campus})
                    </div>
                    <div className="text-indigo-900 font-medium">{m.queue_ticket.delay_notice}</div>
                  </div>
                )}

                {/* Handoff Ticket Card */}
                {m.handoff && (
                  <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs flex items-start gap-2">
                    <UserCheck className="h-4 w-4 text-amber-700 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-semibold text-amber-950">
                        Staff Desk Ticket {m.handoff.handoff_id} ({m.handoff.urgency.toUpperCase()})
                      </div>
                      <div className="text-amber-900 mt-0.5">{m.handoff.summary}</div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {sending && (
          <div className="flex items-start">
            <div className="rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-500">
              Lily is checking live doctor schedules...
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Inline Quick Slot Booking Confirmation Drawer */}
      {selectedSlot && (
        <form
          onSubmit={confirmSlotBooking}
          className="border-t border-teal-200 bg-teal-50 px-5 py-3.5 space-y-2.5 text-xs"
        >
          <div className="flex items-center justify-between">
            <div className="font-semibold text-teal-950">
              Confirming {selectedSlot.slot_id}: {selectedSlot.treatment_label} with {selectedSlot.doctor_name} (
              {selectedSlot.slot_date} at {selectedSlot.start_time})
            </div>
            <button
              type="button"
              onClick={() => setSelectedSlot(null)}
              className="text-slate-500 hover:text-slate-800 cursor-pointer"
            >
              Cancel
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              id="booking-patient-name"
              name="patientName"
              aria-label="Patient Full Name"
              required
              value={patientName}
              onChange={(e) => setPatientName(e.target.value)}
              placeholder="Patient Full Name *"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 focus:border-teal-600 focus:outline-none"
            />
            <input
              id="booking-patient-phone"
              name="patientPhone"
              aria-label="Mobile Phone"
              required
              value={patientPhone}
              onChange={(e) => setPatientPhone(e.target.value)}
              placeholder="Mobile Phone *"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 focus:border-teal-600 focus:outline-none"
            />
            <input
              id="booking-notes"
              name="bookingNotes"
              aria-label="Optional visit note"
              value={bookingNotes}
              onChange={(e) => setBookingNotes(e.target.value)}
              placeholder="Optional visit note / referral #"
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 focus:border-teal-600 focus:outline-none"
            />
          </div>
          {bookingError && <div className="text-red-600 font-medium">{bookingError}</div>}
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={bookingBusy}
              className="rounded-lg bg-teal-700 px-4 py-2 font-semibold text-white hover:bg-teal-800 disabled:opacity-50 cursor-pointer"
            >
              {bookingBusy ? "Confirming..." : "Confirm Appointment"}
            </button>
          </div>
        </form>
      )}

      {/* Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage();
        }}
        className="flex items-center gap-2.5 border-t border-slate-200 bg-white px-4 py-3"
      >
        <input
          id="chat-composer"
          name="chatMessage"
          aria-label="Message Lily hospital receptionist"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask Lily to book a treatment, check a doctor's slots, reschedule, or check in..."
          className="min-w-0 flex-1 rounded-xl border border-slate-300 px-4 py-2.5 text-sm focus:border-teal-600 focus:outline-none"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="shrink-0 inline-flex items-center gap-1.5 rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-40 cursor-pointer"
        >
          <Send className="h-4 w-4" />
          Send
        </button>
      </form>

      {intakeAppt && (
        <PreVisitModal
          appointment={intakeAppt}
          onClose={() => setIntakeAppt(null)}
          onCompleted={(updated) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.appointment?.appointment_ref === updated.appointment_ref
                  ? { ...m, appointment: updated }
                  : m
              )
            );
            setIntakeAppt(null);
            onDataChanged?.();
          }}
        />
      )}

      {/* Continue on WhatsApp Pop-Up Notification Modal */}
      {whatsappEnabled && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="wa-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
            <div className="flex items-center justify-between bg-emerald-700 px-6 py-4 text-white">
              <div className="flex items-center gap-2.5">
                <MessageCircle className="h-5 w-5" />
                <div>
                  <h3 id="wa-modal-title" className="font-semibold text-base">
                    Continue on WhatsApp
                  </h3>
                  <p className="text-xs text-emerald-100">
                    Share your details so Lily can text you directly on WhatsApp
                  </p>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close WhatsApp popup"
                onClick={() => setWhatsappEnabled(false)}
                className="rounded-lg p-1 hover:bg-emerald-600 cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={submitWhatsappHandoff} className="p-6 space-y-4 text-sm">
              <div>
                <label htmlFor="wa-patient-name" className="block font-medium text-slate-700 mb-1">
                  Full Name *
                </label>
                <input
                  id="wa-patient-name"
                  name="waName"
                  required
                  value={waName}
                  onChange={(e) => setWaName(e.target.value)}
                  placeholder="e.g., Meera Nair"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-emerald-600 focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="wa-patient-phone" className="block font-medium text-slate-700 mb-1">
                  WhatsApp Number *
                </label>
                <input
                  id="wa-patient-phone"
                  name="waPhone"
                  required
                  value={waPhone}
                  onChange={(e) => setWaPhone(e.target.value)}
                  placeholder="e.g., +91 98765 43210"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-emerald-600 focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="wa-patient-email" className="block font-medium text-slate-700 mb-1">
                  Email ID *
                </label>
                <input
                  id="wa-patient-email"
                  name="waEmail"
                  type="email"
                  required
                  value={waEmail}
                  onChange={(e) => setWaEmail(e.target.value)}
                  placeholder="e.g., meera@example.com"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-emerald-600 focus:outline-none"
                />
              </div>

              {waError && <p className="text-red-600 text-xs font-medium">{waError}</p>}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setWhatsappEnabled(false)}
                  className="rounded-lg border border-slate-300 px-4 py-2 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={waBusy}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-50 cursor-pointer"
                >
                  <MessageCircle className="h-4 w-4" />
                  {waBusy ? "Saving..." : "Continue on WhatsApp"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
