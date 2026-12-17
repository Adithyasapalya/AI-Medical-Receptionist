import type {
  AppointmentCard,
  AppointmentDetails,
  ArtStatus,
  CalendarResponse,
  Campus,
  ChatMessage,
  Doctor,
  HandoffCard,
  PatientHistoryResponse,
  PatientRecordsResponse,
  QueueTicketCard,
  SlotOption,
  Treatment,
} from "./types";

const PROJECT_KEY_STORAGE = "harborview_project_api_key";

export function getProjectApiKey(): string {
  return localStorage.getItem(PROJECT_KEY_STORAGE) || "";
}

export function setProjectApiKey(key: string): void {
  const cleaned = key.trim();
  if (cleaned) {
    localStorage.setItem(PROJECT_KEY_STORAGE, cleaned);
  } else {
    localStorage.removeItem(PROJECT_KEY_STORAGE);
  }
}

export function buildWsUrl(channel: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const key = getProjectApiKey();
  const qs = key ? `?api_key=${encodeURIComponent(key)}` : "";
  return `${proto}//${window.location.host}/ws/live/${channel}${qs}`;
}

export function buildIcsUrl(appointmentRef: string): string {
  const key = getProjectApiKey();
  const qs = key ? `?api_key=${encodeURIComponent(key)}` : "";
  return `/api/appointments/${encodeURIComponent(appointmentRef)}/ics${qs}`;
}

async function req<T>(url: string, options?: RequestInit): Promise<T> {
  const apiKey = getProjectApiKey();
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(apiKey ? { "x-api-key": apiKey } : {}),
      ...(options?.headers || {}),
    },
    ...options,
  });
  if (res.status === 401) {
    window.dispatchEvent(new CustomEvent("harborview:unauthorized"));
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Request failed");
  }
  return res.json();
}

export const api = {
  getCatalog: () =>
    req<{
      campuses: Campus[];
      departments: string[];
      treatments: Treatment[];
      doctors: Doctor[];
    }>("/api/catalog"),

  getSlots: (params: Record<string, string | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v) qs.set(k, v);
    });
    return req<SlotOption[]>(`/api/slots?${qs.toString()}`);
  },

  getChatHistory: (sessionId: string) =>
    req<{ session_id: string; human_takeover: boolean; messages: ChatMessage[] }>(
      `/api/chat/${encodeURIComponent(sessionId)}`
    ),

  sendChat: (payload: {
    session_id: string;
    message: string;
    patient_name?: string;
    patient_phone?: string;
  }) => req<ChatMessage>("/api/chat", { method: "POST", body: JSON.stringify(payload) }),

  bookSlot: (payload: {
    session_id: string;
    slot_id: string;
    patient_name: string;
    patient_phone: string;
    patient_email?: string;
    notes?: string;
  }) =>
    req<{ appointment: AppointmentCard; handoff?: HandoffCard; message: ChatMessage }>(
      "/api/appointments/book",
      { method: "POST", body: JSON.stringify(payload) }
    ),

  getAppointments: () => req<AppointmentCard[]>("/api/appointments"),

  getAppointmentDetails: (appointmentRef: string) =>
    req<AppointmentDetails>(`/api/appointments/${encodeURIComponent(appointmentRef)}/details`),

  getCalendar: (params: { date?: string; month?: string; department?: string; campus?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.date) qs.set("date", params.date);
    if (params.month) qs.set("month", params.month);
    if (params.department) qs.set("department", params.department);
    if (params.campus) qs.set("campus", params.campus);
    return req<CalendarResponse>(`/api/calendar?${qs.toString()}`);
  },

  getRecords: (
    params: {
      period?: "week" | "day" | "month";
      date?: string;
      month?: string;
      status?: string;
      department?: string;
      q?: string;
    } = {}
  ) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v) qs.set(k, v);
    });
    return req<PatientRecordsResponse>(`/api/records?${qs.toString()}`);
  },

  getPatientHistory: (patientRef: string, appointmentRef?: string) => {
    const qs = new URLSearchParams();
    if (appointmentRef) qs.set("appointment_ref", appointmentRef);
    return req<PatientHistoryResponse>(
      `/api/patients/${encodeURIComponent(patientRef)}/history?${qs.toString()}`
    );
  },

  reschedule: (payload: { appointment_ref: string; new_slot_id: string; session_id?: string }) =>
    req<{ appointment: AppointmentCard }>("/api/appointments/reschedule", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  cancel: (payload: { appointment_ref: string; reason?: string; session_id?: string }) =>
    req<{ appointment: AppointmentCard }>("/api/appointments/cancel", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  submitPrevisit: (payload: {
    appointment_ref: string;
    allergies: string;
    current_medications: string;
    has_metal_implants: boolean;
    fasting_confirmed: boolean;
    consent_signed: boolean;
    insurance_provider: string;
    emergency_contact: string;
  }) =>
    req<{ appointment: AppointmentCard }>("/api/appointments/previsit", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  staffApproval: (appointmentRef: string, decision: "approved" | "rejected", note = "") =>
    req<{ appointment: AppointmentCard }>(`/api/appointments/${appointmentRef}/approval`, {
      method: "POST",
      body: JSON.stringify({ decision, staff_name: "Senior Receptionist", note }),
    }),

  completeAppointment: (appointmentRef: string, note = "") =>
    req<{ appointment: AppointmentCard }>(`/api/appointments/${encodeURIComponent(appointmentRef)}/complete`, {
      method: "POST",
      body: JSON.stringify({ staff_name: "Front Desk Receptionist", note }),
    }),

  markAppointmentNotDone: (appointmentRef: string, reason = "Visit not completed / issue reported") =>
    req<{ appointment: AppointmentCard }>(`/api/appointments/${encodeURIComponent(appointmentRef)}/not-done`, {
      method: "POST",
      body: JSON.stringify({ staff_name: "Front Desk Receptionist", reason }),
    }),

  getHandoffs: () => req<HandoffCard[]>("/api/handoffs"),

  getQueue: () =>
    req<
      Array<{
        event_id: string;
        token: string;
        appointment_ref?: string;
        patient_name: string;
        doctor_name: string;
        campus: string;
        room: string;
        status: string;
        estimated_wait_min: number;
      }>
    >("/api/queue"),

  checkinQueue: (patientName: string, appointmentRef?: string, doctorId?: string) => {
    const qs = new URLSearchParams({ patient_name: patientName });
    if (appointmentRef) qs.set("appointment_ref", appointmentRef);
    if (doctorId) qs.set("doctor_id", doctorId);
    return req<QueueTicketCard>(`/api/queue/checkin?${qs.toString()}`, { method: "POST" });
  },

  staffReply: (payload: {
    session_id: string;
    message: string;
    resolve_handoff: boolean;
  }) =>
    req<ChatMessage>("/api/staff/reply", {
      method: "POST",
      body: JSON.stringify({ ...payload, staff_name: "Front Desk Receptionist" }),
    }),

  getArtStatus: () => req<ArtStatus>("/api/art/status"),

  updateArtConfig: (payload: {
    art_api_key?: string;
    art_agent_ref?: string;
    openai_api_key?: string;
  }) => req<ArtStatus>("/api/art/config", { method: "POST", body: JSON.stringify(payload) }),

  provisionArtTables: () =>
    req<{
      ok: boolean;
      message: string;
      tables_created: string[];
      rows_synced: Record<string, number>;
    }>("/api/art/provision", { method: "POST" }),

  whatsappLeadOutreach: (payload: {
    name: string;
    phone: string;
    email: string;
    note?: string;
  }) =>
    req<{
      ok: boolean;
      session_id: string;
      whatsapp_configured: boolean;
      welcome_message: string;
    }>("/api/whatsapp/lead-outreach", { method: "POST", body: JSON.stringify(payload) }),
};
