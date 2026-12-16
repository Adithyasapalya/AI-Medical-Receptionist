import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  CalendarCheck,
  CalendarClock,
  Check,
  CheckCircle2,
  ClipboardList,
  Headset,
  RefreshCw,
  Send,
  ShieldAlert,
  Ticket,
  UserRound,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type { AppointmentCard, AppointmentDetails, HandoffCard } from "../types";

interface QueueEvent {
  event_id: string;
  token: string;
  appointment_ref?: string;
  patient_name: string;
  doctor_name: string;
  campus: string;
  room: string;
  status: string;
  estimated_wait_min: number;
}

interface Props {
  initialAppointmentRef?: string;
}

export const StaffDesk: React.FC<Props> = ({ initialAppointmentRef }) => {
  const [appointments, setAppointments] = useState<AppointmentCard[]>([]);
  const [handoffs, setHandoffs] = useState<HandoffCard[]>([]);
  const [queue, setQueue] = useState<QueueEvent[]>([]);
  const [replyText, setReplyText] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string>("");

  const [selectedDetails, setSelectedDetails] = useState<AppointmentDetails | null>(null);
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [postponeSlotId, setPostponeSlotId] = useState("");
  const [actionBanner, setActionBanner] = useState("");
  const [apptFilter, setApptFilter] = useState<"active" | "completed" | "not_done" | "all">("active");
  const [notDoneReason, setNotDoneReason] = useState("");

  const loadAll = async () => {
    const [a, h, q] = await Promise.all([
      api.getAppointments(),
      api.getHandoffs(),
      api.getQueue(),
    ]);
    setAppointments(a);
    setHandoffs(h);
    setQueue(q);
  };

  const selectCustomer = async (appointmentRef: string) => {
    setLoadingDetails(true);
    setActionBanner("");
    try {
      const details = await api.getAppointmentDetails(appointmentRef);
      setSelectedDetails(details);
      setPostponeSlotId(details.available_reschedule_slots[0]?.slot_id || "");
    } finally {
      setLoadingDetails(false);
    }
  };

  useEffect(() => {
    loadAll();
    if (initialAppointmentRef) {
      selectCustomer(initialAppointmentRef);
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/live/reception`);
    ws.onmessage = () => {
      loadAll();
    };
    return () => ws.close();
  }, [initialAppointmentRef]);

  const handleApproval = async (ref: string, decision: "approved" | "rejected") => {
    setBusyId(ref);
    try {
      await api.staffApproval(ref, decision);
      await loadAll();
      if (selectedDetails?.appointment.appointment_ref === ref) {
        await selectCustomer(ref);
      }
      setActionBanner(
        decision === "approved"
          ? `Appointment ${ref} confirmed.`
          : `Appointment ${ref} cancelled and slot released.`
      );
    } finally {
      setBusyId("");
    }
  };

  const handlePostpone = async () => {
    if (!selectedDetails || !postponeSlotId) return;
    const ref = selectedDetails.appointment.appointment_ref;
    setBusyId(ref);
    try {
      await api.reschedule({ appointment_ref: ref, new_slot_id: postponeSlotId });
      await loadAll();
      await selectCustomer(ref);
      setActionBanner(`Appointment ${ref} postponed to new slot ${postponeSlotId}.`);
    } finally {
      setBusyId("");
    }
  };

  const handleCancel = async (ref: string) => {
    setBusyId(ref);
    try {
      await api.cancel({ appointment_ref: ref, reason: "Cancelled by Front Desk" });
      await loadAll();
      if (selectedDetails?.appointment.appointment_ref === ref) {
        await selectCustomer(ref);
      }
      setActionBanner(`Appointment ${ref} cancelled and slot released.`);
    } finally {
      setBusyId("");
    }
  };

  const handleMarkDone = async (ref: string) => {
    setBusyId(ref);
    try {
      await api.completeAppointment(ref);
      await loadAll();
      if (selectedDetails?.appointment.appointment_ref === ref) {
        setSelectedDetails(null);
      }
      setActionBanner(`Checkup ${ref} marked Done and cleared from active schedule.`);
    } finally {
      setBusyId("");
    }
  };

  const handleMarkNotDone = async (ref: string, reasonOverride?: string) => {
    setBusyId(ref);
    try {
      const reason = (reasonOverride ?? notDoneReason).trim() || "Visit not completed / issue reported";
      await api.markAppointmentNotDone(ref, reason);
      setNotDoneReason("");
      await loadAll();
      if (selectedDetails?.appointment.appointment_ref === ref) {
        await selectCustomer(ref);
      }
      setActionBanner(`Visit ${ref} marked Not Done (${reason}) and slot released.`);
    } finally {
      setBusyId("");
    }
  };

  const handleStaffReply = async (h: HandoffCard, resolve: boolean) => {
    const msg = (replyText[h.handoff_id] || "").trim();
    if (!msg) return;
    setBusyId(h.handoff_id);
    try {
      await api.staffReply({
        session_id: h.session_id,
        message: msg,
        resolve_handoff: resolve,
      });
      setReplyText((prev) => ({ ...prev, [h.handoff_id]: "" }));
      await loadAll();
    } finally {
      setBusyId("");
    }
  };

  const pendingApprovals = appointments.filter((a) => a.status === "pending_approval");
  const openHandoffs = handoffs.filter((h) => h.status === "open");
  const activeAppointments = appointments.filter(
    (a) => a.status === "confirmed" || a.status === "pending_approval"
  );
  const completedAppointments = appointments.filter((a) => a.status === "completed");
  const notDoneAppointments = appointments.filter((a) => a.status === "not_done");
  const visibleAppointments =
    apptFilter === "active"
      ? activeAppointments
      : apptFilter === "completed"
      ? completedAppointments
      : apptFilter === "not_done"
      ? notDoneAppointments
      : appointments;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Hospital Front-Desk & Governance Console</h2>
          <p className="text-xs text-slate-500">
            Click any patient booking to inspect submitted intake details and confirm, postpone, or cancel
          </p>
        </div>
        <button
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Desk
        </button>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl bg-white border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Active Appointments</div>
          <div className="text-2xl font-bold text-slate-900 mt-1">{activeAppointments.length}</div>
        </div>
        <div className="rounded-2xl bg-amber-50 border border-amber-200 p-4">
          <div className="text-xs text-amber-800 font-medium">Pending Staff Approvals</div>
          <div className="text-2xl font-bold text-amber-900 mt-1">{pendingApprovals.length}</div>
        </div>
        <div className="rounded-2xl bg-rose-50 border border-rose-200 p-4">
          <div className="text-xs text-rose-800 font-medium">Open Handoffs / Escalations</div>
          <div className="text-2xl font-bold text-rose-900 mt-1">{openHandoffs.length}</div>
        </div>
        <div className="rounded-2xl bg-indigo-50 border border-indigo-200 p-4">
          <div className="text-xs text-indigo-800 font-medium">Waiting-Room Queue</div>
          <div className="text-2xl font-bold text-indigo-900 mt-1">{queue.length}</div>
        </div>
      </div>

      {/* Appointments Table + Selected Customer Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 min-w-0 rounded-2xl bg-white border border-slate-200 p-5 overflow-x-auto">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 className="font-semibold text-slate-900 flex items-center gap-2 text-sm">
              <CalendarCheck className="h-4 w-4 text-teal-700" />
              Scheduled Appointments ({visibleAppointments.length})
            </h3>
            <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-1 text-[11px]">
              <button
                type="button"
                onClick={() => setApptFilter("active")}
                className={`rounded-md px-2.5 py-1 font-medium cursor-pointer ${
                  apptFilter === "active" ? "bg-white text-teal-800 shadow-2xs" : "text-slate-600"
                }`}
              >
                Active ({activeAppointments.length})
              </button>
              <button
                type="button"
                onClick={() => setApptFilter("completed")}
                className={`rounded-md px-2.5 py-1 font-medium cursor-pointer ${
                  apptFilter === "completed" ? "bg-white text-teal-800 shadow-2xs" : "text-slate-600"
                }`}
              >
                Done ({completedAppointments.length})
              </button>
              <button
                type="button"
                onClick={() => setApptFilter("not_done")}
                className={`rounded-md px-2.5 py-1 font-medium cursor-pointer ${
                  apptFilter === "not_done" ? "bg-white text-amber-800 shadow-2xs" : "text-slate-600"
                }`}
              >
                Not Done ({notDoneAppointments.length})
              </button>
              <button
                type="button"
                onClick={() => setApptFilter("all")}
                className={`rounded-md px-2.5 py-1 font-medium cursor-pointer ${
                  apptFilter === "all" ? "bg-white text-teal-800 shadow-2xs" : "text-slate-600"
                }`}
              >
                All ({appointments.length})
              </button>
            </div>
          </div>

          {actionBanner && !selectedDetails && (
            <div className="mb-3 rounded-lg bg-teal-50 border border-teal-200 px-3 py-2 text-xs text-teal-900 font-medium">
              {actionBanner}
            </div>
          )}

          {visibleAppointments.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">
              {apptFilter === "active"
                ? "All active appointments are cleared out!"
                : "No appointments in this view."}
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="pb-2 pr-3">Ref</th>
                  <th className="pb-2 pr-3">Patient</th>
                  <th className="pb-2 pr-3">Treatment & Doctor</th>
                  <th className="pb-2 pr-3">Date & Time</th>
                  <th className="pb-2 pr-3">Intake</th>
                  <th className="pb-2 pr-3">Status</th>
                  <th className="pb-2">Quick</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {visibleAppointments.map((a) => {
                  const isSelected = selectedDetails?.appointment.appointment_ref === a.appointment_ref;
                  const isActive = a.status === "confirmed" || a.status === "pending_approval";
                  return (
                    <tr
                      key={a.appointment_ref}
                      onClick={() => selectCustomer(a.appointment_ref)}
                      className={`cursor-pointer transition ${
                        isSelected ? "bg-teal-50/90" : "hover:bg-slate-50"
                      }`}
                    >
                      <td className="py-2.5 pr-3 font-mono font-semibold text-teal-900">{a.appointment_ref}</td>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium text-slate-900">{a.patient_name}</div>
                        <div className="text-slate-500">{a.patient_phone}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="font-medium">{a.treatment_label}</div>
                        <div className="text-slate-500">{a.doctor_name}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        {a.slot_date} · {a.start_time}
                      </td>
                      <td className="py-2.5 pr-3">
                        {a.previsit_completed ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Filled
                          </span>
                        ) : (
                          <span className="text-slate-400">Pending</span>
                        )}
                      </td>
                      <td className="py-2.5 pr-3">
                        <span
                          className={`rounded-full px-2 py-0.5 font-semibold text-[10px] uppercase ${
                            a.status === "confirmed"
                              ? "bg-emerald-100 text-emerald-800"
                              : a.status === "pending_approval"
                              ? "bg-amber-100 text-amber-800"
                              : a.status === "completed"
                              ? "bg-teal-100 text-teal-800"
                              : a.status === "not_done"
                              ? "bg-orange-100 text-orange-800"
                              : "bg-slate-200 text-slate-600"
                          }`}
                        >
                          {a.status === "completed"
                            ? "Done"
                            : a.status === "not_done"
                            ? "Not Done"
                            : a.status.replace("_", " ")}
                        </span>
                      </td>
                      <td className="py-2.5">
                        {isActive && (
                          <div className="flex items-center gap-1.5 whitespace-nowrap">
                            <button
                              type="button"
                              disabled={busyId === a.appointment_ref}
                              onClick={(e) => {
                                e.stopPropagation();
                                handleMarkDone(a.appointment_ref);
                              }}
                              className="inline-flex items-center gap-1 rounded-md bg-teal-700 px-2 py-1 text-[11px] font-medium text-white hover:bg-teal-800 cursor-pointer"
                            >
                              <Check className="h-3 w-3" /> Done
                            </button>
                            <button
                              type="button"
                              disabled={busyId === a.appointment_ref}
                              onClick={(e) => {
                                e.stopPropagation();
                                handleMarkNotDone(a.appointment_ref);
                              }}
                              className="inline-flex items-center gap-1 rounded-md bg-amber-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-amber-700 cursor-pointer"
                            >
                              <AlertCircle className="h-3 w-3" /> Not Done
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        {/* Customer Details & Staff Actions Panel */}
        <div className="min-w-0 rounded-2xl bg-white border border-slate-200 p-5 space-y-4 overflow-hidden">
          <h3 className="font-semibold text-slate-900 flex items-center gap-2 text-sm">
            <UserRound className="h-4 w-4 text-teal-700" />
            Customer Details & Actions
          </h3>

          {loadingDetails ? (
            <p className="text-xs text-slate-500 py-4">Loading customer details...</p>
          ) : !selectedDetails ? (
            <div className="rounded-xl border border-dashed border-slate-300 p-5 text-center text-xs text-slate-500">
              Select any customer row in <strong>Scheduled Appointments</strong> to inspect what they filled in and confirm, postpone, or cancel their visit.
            </div>
          ) : (
            <div className="space-y-4 text-xs">
              {actionBanner && (
                <div className="rounded-lg bg-teal-50 border border-teal-200 px-3 py-2 text-teal-900 font-medium">
                  {actionBanner}
                </div>
              )}

              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-900 text-sm">
                    {selectedDetails.appointment.patient_name}
                  </span>
                  <span className="font-mono text-[11px] text-slate-600">
                    {selectedDetails.appointment.appointment_ref} · {selectedDetails.appointment.patient_ref}
                  </span>
                </div>
                <div className="text-slate-600">Phone: {selectedDetails.appointment.patient_phone}</div>
                <div className="text-slate-800 font-medium">
                  {selectedDetails.appointment.treatment_label} with {selectedDetails.appointment.doctor_name}
                </div>
                <div className="text-slate-600">
                  {selectedDetails.appointment.slot_date} at {selectedDetails.appointment.start_time}–
                  {selectedDetails.appointment.end_time} ({selectedDetails.appointment.room})
                </div>
                {selectedDetails.appointment.notes && (
                  <div className="text-slate-600 pt-1 border-t border-slate-200">
                    <strong>Notes:</strong> {selectedDetails.appointment.notes}
                  </div>
                )}
              </div>

              {/* Submitted Pre-Visit Intake Details */}
              <div className="rounded-xl border border-slate-200 p-3.5 space-y-1.5">
                <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                  <ClipboardList className="h-3.5 w-3.5 text-teal-700" />
                  Submitted Pre-Visit Form
                </div>
                {selectedDetails.intake ? (
                  <div className="space-y-1 text-slate-700 pt-1">
                    <div><strong>Allergies:</strong> {selectedDetails.intake.allergies}</div>
                    <div><strong>Medications:</strong> {selectedDetails.intake.current_medications}</div>
                    <div><strong>Insurance:</strong> {selectedDetails.intake.insurance_provider}</div>
                    <div><strong>Emergency Contact:</strong> {selectedDetails.intake.emergency_contact || "Not provided"}</div>
                    <div>
                      <strong>Metal Implants:</strong> {selectedDetails.intake.has_metal_implants ? "Yes" : "No"} ·{" "}
                      <strong>Fasting Confirmed:</strong> {selectedDetails.intake.fasting_confirmed ? "Yes" : "No"} ·{" "}
                      <strong>Consent:</strong> {selectedDetails.intake.consent_signed ? "Signed" : "Pending"}
                    </div>
                  </div>
                ) : (
                  <p className="text-slate-500">Customer has not submitted the pre-visit intake form yet.</p>
                )}
              </div>

              {/* Staff Actions: Done / Not Done / Confirm / Postpone / Cancel */}
              {selectedDetails.appointment.status !== "cancelled" &&
                selectedDetails.appointment.status !== "completed" && (
                <div className="space-y-2.5 pt-1 border-t border-slate-200">
                  <div className="flex flex-wrap gap-2">
                    <button
                      disabled={busyId === selectedDetails.appointment.appointment_ref}
                      onClick={() => handleMarkDone(selectedDetails.appointment.appointment_ref)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3 py-1.5 font-medium text-white hover:bg-teal-800 cursor-pointer"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Checkup Done
                    </button>
                    {selectedDetails.appointment.status !== "not_done" && (
                      <button
                        disabled={busyId === selectedDetails.appointment.appointment_ref}
                        onClick={() => handleMarkNotDone(selectedDetails.appointment.appointment_ref)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 font-medium text-white hover:bg-amber-700 cursor-pointer"
                      >
                        <AlertCircle className="h-3.5 w-3.5" /> Not Done (Issue)
                      </button>
                    )}
                    {selectedDetails.appointment.status === "pending_approval" && (
                      <button
                        disabled={busyId === selectedDetails.appointment.appointment_ref}
                        onClick={() => handleApproval(selectedDetails.appointment.appointment_ref, "approved")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 font-medium text-white hover:bg-emerald-800 cursor-pointer"
                      >
                        <Check className="h-3.5 w-3.5" /> Confirm Visit
                      </button>
                    )}
                    <button
                      disabled={busyId === selectedDetails.appointment.appointment_ref}
                      onClick={() => handleCancel(selectedDetails.appointment.appointment_ref)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 font-medium text-white hover:bg-rose-700 cursor-pointer"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Cancel Appointment
                    </button>
                    {selectedDetails.google_calendar_url && (
                      <a
                        href={selectedDetails.google_calendar_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 font-medium text-indigo-800 hover:bg-indigo-100"
                      >
                        Google Calendar
                      </a>
                    )}
                  </div>

                  {selectedDetails.appointment.status !== "not_done" && (
                    <input
                      id="not-done-reason"
                      name="notDoneReason"
                      aria-label="Issue or no-show note for Not Done"
                      value={notDoneReason}
                      onChange={(e) => setNotDoneReason(e.target.value)}
                      placeholder="Optional issue / no-show note if marking Not Done..."
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  )}

                  {selectedDetails.available_reschedule_slots.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <label htmlFor="postpone-slot-select" className="block font-medium text-slate-700 flex items-center gap-1.5">
                        <CalendarClock className="h-3.5 w-3.5 text-teal-700" />
                        Postpone / Move Visit To:
                      </label>
                      <div className="flex items-center gap-2 min-w-0">
                        <select
                          id="postpone-slot-select"
                          name="postponeSlot"
                          value={postponeSlotId}
                          onChange={(e) => setPostponeSlotId(e.target.value)}
                          className="min-w-0 flex-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white text-xs truncate"
                        >
                          {selectedDetails.available_reschedule_slots.map((s) => (
                            <option key={s.slot_id} value={s.slot_id}>
                              {s.slot_date} {s.start_time} · {s.doctor_name} ({s.slot_id})
                            </option>
                          ))}
                        </select>
                        <button
                          disabled={busyId === selectedDetails.appointment.appointment_ref || !postponeSlotId}
                          onClick={handlePostpone}
                          className="shrink-0 rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 cursor-pointer"
                        >
                          Postpone
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Pending Approvals + Open Handoffs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl bg-white border border-slate-200 p-5 space-y-3">
          <h3 className="font-semibold text-slate-900 flex items-center gap-2 text-sm">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            Pending Referral / Safety Approvals ({pendingApprovals.length})
          </h3>
          {pendingApprovals.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No bookings waiting for staff approval.</p>
          ) : (
            pendingApprovals.map((a) => (
              <div key={a.appointment_ref} className="rounded-xl border border-amber-200 bg-amber-50/50 p-3.5 text-xs space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-900">
                    {a.appointment_ref} · {a.patient_name} ({a.patient_phone})
                  </span>
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
                    Needs Review
                  </span>
                </div>
                <div className="text-slate-700">
                  {a.treatment_label} with {a.doctor_name} · {a.slot_date} at {a.start_time}
                </div>
                <div className="flex gap-2">
                  <button
                    disabled={busyId === a.appointment_ref}
                    onClick={() => handleApproval(a.appointment_ref, "approved")}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 font-medium text-white hover:bg-emerald-800 cursor-pointer"
                  >
                    <Check className="h-3.5 w-3.5" /> Approve
                  </button>
                  <button
                    disabled={busyId === a.appointment_ref}
                    onClick={() => handleApproval(a.appointment_ref, "rejected")}
                    className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 font-medium text-white hover:bg-rose-700 cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" /> Reject & Free Slot
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="rounded-2xl bg-white border border-slate-200 p-5 space-y-3">
          <h3 className="font-semibold text-slate-900 flex items-center gap-2 text-sm">
            <Headset className="h-4 w-4 text-teal-700" />
            Human Reception Handoffs ({handoffs.length})
          </h3>
          {handoffs.length === 0 ? (
            <p className="text-xs text-slate-500 py-4">No handoffs recorded yet.</p>
          ) : (
            <div className="space-y-3 max-h-80 overflow-y-auto pr-1">
              {handoffs.map((h) => (
                <div
                  key={h.handoff_id}
                  className={`rounded-xl border p-3.5 text-xs space-y-2 ${
                    h.urgency === "emergency"
                      ? "border-red-300 bg-red-50"
                      : h.status === "open"
                      ? "border-slate-300 bg-slate-50"
                      : "border-slate-200 bg-white opacity-70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">
                      {h.handoff_id} · {h.patient_name}
                    </span>
                    <span className="rounded-full bg-white border border-slate-300 px-2 py-0.5 text-[10px] font-semibold uppercase">
                      {h.urgency} · {h.status}
                    </span>
                  </div>
                  <p className="text-slate-700">{h.summary}</p>
                  {h.session_id !== "direct" && (
                    <div className="flex flex-wrap sm:flex-nowrap items-center gap-2 min-w-0">
                      <input
                        id={`handoff-reply-${h.handoff_id}`}
                        name={`handoffReply_${h.handoff_id}`}
                        aria-label={`Reply to ${h.patient_name}`}
                        value={replyText[h.handoff_id] || ""}
                        onChange={(e) =>
                          setReplyText((prev) => ({ ...prev, [h.handoff_id]: e.target.value }))
                        }
                        placeholder="Reply directly into patient's live chat..."
                        className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                      <button
                        disabled={busyId === h.handoff_id}
                        onClick={() => handleStaffReply(h, false)}
                        className="shrink-0 inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-white hover:bg-slate-800 cursor-pointer"
                      >
                        <Send className="h-3 w-3" /> Reply
                      </button>
                      <button
                        disabled={busyId === h.handoff_id}
                        onClick={() => handleStaffReply(h, true)}
                        className="shrink-0 rounded-lg bg-teal-700 px-2.5 py-1.5 text-white hover:bg-teal-800 cursor-pointer"
                      >
                        Reply & Resolve
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Waiting Queue */}
      <div className="rounded-2xl bg-white border border-slate-200 p-5 space-y-3">
        <h3 className="font-semibold text-slate-900 flex items-center gap-2 text-sm">
          <Ticket className="h-4 w-4 text-indigo-600" />
          Waiting-Room Queue ({queue.length})
        </h3>
        {queue.length === 0 ? (
          <p className="text-xs text-slate-500 py-4">No patients checked in yet.</p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {queue.map((q) => (
              <div key={q.event_id} className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-3 text-xs">
                <div className="flex items-center justify-between font-bold text-indigo-950">
                  <span>{q.token}</span>
                  <span>~{q.estimated_wait_min} min</span>
                </div>
                <div className="text-slate-800 font-medium mt-0.5">{q.patient_name}</div>
                <div className="text-slate-500">
                  {q.doctor_name} · {q.room}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
