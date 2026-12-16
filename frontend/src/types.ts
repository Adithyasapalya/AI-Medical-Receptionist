export interface Campus {
  campus_id: string;
  name: string;
  address: string;
  hours: string;
  parking: string;
}

export interface Treatment {
  treatment_id: string;
  department: string;
  label: string;
  duration_min: number;
  fee_estimate: string;
  prep_note: string;
  requires_approval: boolean;
  keywords: string;
}

export interface Doctor {
  doctor_id: string;
  name: string;
  department: string;
  specialty: string;
  campus: string;
  room: string;
  languages: string;
  bio: string;
  delay_minutes: number;
  eligible_treatments: string[];
  live_status?: string;
  status_tone?: "available" | "busy" | "delayed" | "off";
  booked_today?: number;
  free_today?: number;
  next_available?: string;
}

export interface SlotOption {
  slot_id: string;
  doctor_id: string;
  doctor_name: string;
  specialty: string;
  department: string;
  treatment_id: string;
  treatment_label: string;
  duration_min: number;
  slot_date: string;
  start_time: string;
  end_time: string;
  campus: string;
  room: string;
  status: string;
  requires_staff_approval: boolean;
  prep_note: string;
  delay_minutes: number;
}

export interface AppointmentCard {
  appointment_ref: string;
  patient_ref: string;
  patient_name: string;
  patient_phone: string;
  doctor_id: string;
  doctor_name: string;
  department: string;
  treatment_id: string;
  treatment_label: string;
  slot_id: string;
  slot_date: string;
  start_time: string;
  end_time: string;
  campus: string;
  room: string;
  status: "confirmed" | "pending_approval" | "cancelled" | "completed" | "not_done";
  prep_note: string;
  previsit_completed: boolean;
  notes: string;
  created_at: string;
}

export interface QueueTicketCard {
  token: string;
  appointment_ref?: string;
  patient_name: string;
  doctor_name: string;
  room: string;
  campus: string;
  status: string;
  estimated_wait_min: number;
  delay_notice: string;
}

export interface HandoffCard {
  handoff_id: string;
  session_id: string;
  patient_ref: string;
  patient_name: string;
  reason: string;
  urgency: string;
  summary: string;
  status: string;
  assigned_staff: string;
  created_at: string;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "staff" | "system";
  content: string;
  created_at: string;
  intent?: string;
  slots: SlotOption[];
  appointment?: AppointmentCard;
  queue_ticket?: QueueTicketCard;
  handoff?: HandoffCard;
  emergency: boolean;
  open_whatsapp_modal?: boolean;
  actions_taken: string[];
}

export interface PreVisitIntake {
  appointment_ref: string;
  allergies: string;
  current_medications: string;
  has_metal_implants: boolean;
  fasting_confirmed: boolean;
  consent_signed: boolean;
  insurance_provider: string;
  emergency_contact: string;
  submitted_at: string;
}

export interface AppointmentDetails {
  appointment: AppointmentCard;
  intake: PreVisitIntake | null;
  available_reschedule_slots: SlotOption[];
  google_calendar_url?: string;
}

export interface CalendarCell {
  slot_id: string;
  start_time: string;
  end_time: string;
  treatment_id: string;
  treatment_label: string;
  status: "available" | "booked" | "pending_approval" | "completed";
  requires_staff_approval: boolean;
  existing_before_count: number;
  appointment: {
    appointment_ref: string;
    patient_name: string;
    patient_phone: string;
    status: string;
    google_calendar_url: string;
  } | null;
}

export interface CalendarDayEvent {
  appointment_ref: string;
  patient_name: string;
  start_time: string;
  status: string;
  treatment_label: string;
}

export interface CalendarDaySummary {
  date: string;
  day_num: number;
  weekday: number;
  is_today: boolean;
  is_past: boolean;
  is_sunday: boolean;
  free_count: number;
  booked_count: number;
  pending_count: number;
  appointments: CalendarDayEvent[];
  more_appointments_count: number;
}

export interface CalendarResponse {
  selected_date: string;
  selected_month: string;
  month_label: string;
  leading_blanks: number;
  calendar_days: CalendarDaySummary[];
  available_dates: Array<{
    date: string;
    free_count: number;
    booked_count: number;
    pending_count: number;
  }>;
  time_hours: string[];
  summary: {
    empty_slots: number;
    booked_appointments: number;
    pending_approval: number;
    doctors_count: number;
  };
  doctors: Array<{
    doctor_id: string;
    name: string;
    department: string;
    specialty: string;
    campus: string;
    room: string;
    live_status: string;
    status_tone: "available" | "busy" | "delayed" | "off";
    free_count: number;
    booked_count: number;
    cells: Record<string, CalendarCell | null>;
  }>;
  google_calendar: {
    provider_available: boolean;
    connector_active: boolean;
    provider_id: string;
    connector_count: number;
    note: string;
  };
}

export interface PatientRecordsResponse {
  period: "week" | "day" | "month";
  period_label: string;
  range_start: string;
  range_end: string;
  selected_date: string;
  selected_month: string;
  overview: {
    today: number;
    this_week: number;
    last_week: number;
    this_month: number;
    all_time: number;
  };
  summary: {
    total: number;
    completed: number;
    confirmed: number;
    pending_approval: number;
    not_done: number;
    cancelled: number;
  };
  daily_breakdown: Array<{
    date: string;
    label: string;
    full_label: string;
    total: number;
    completed: number;
    confirmed: number;
    pending_approval: number;
    not_done: number;
    cancelled: number;
  }>;
  department_breakdown: Array<{
    department: string;
    count: number;
  }>;
  records: AppointmentCard[];
}

export interface PatientHistoryResponse {
  patient_ref: string;
  patient_name: string;
  patient_phone: string;
  summary: {
    total: number;
    completed: number;
    confirmed: number;
    pending_approval: number;
    not_done: number;
    cancelled: number;
  };
  selected_appointment_ref: string;
  visits: Array<
    AppointmentCard & {
      intake?: PreVisitIntake | null;
    }
  >;
}

export interface ArtStatus {
  art_base_url: string;
  tenant: string;
  project: string;
  environment: string;
  project_key: string;
  api_key_configured: boolean;
  storage_backend?: "art_datalake" | "sqlite_fallback";
  agent_slug: string;
  agent_ref_configured: boolean;
  datalake_reachable: boolean;
  hospital_tables_present: string[];
  hospital_tables_missing: string[];
  hospital_tables_total?: number;
  playground_available: boolean;
  error?: string;
  table_ids?: Record<string, string>;
}
