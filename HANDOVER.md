# Harborview Medical Center — Hospital Reception, Scheduling & Operations Platform
## Complete Technical Handover Document

> **ART Workspace:** `Shadow` / `MedicalArts` / `Production` (`https://demo.arealtimetech.com`)  
> **Conversational AI Actor:** **Lily** (one actor inside the platform's Patient Chat & WhatsApp intake channels, alongside Front-Desk Staff, Calendar, Records, and Directory consoles)  
> **Non-Destructive ART Guarantee:** Creates and operates **only** on `10` new `hospital_*` tables in ART Datalake. Legacy `clinic_*` tables and `Clinic Reception Agent` are strictly untouched.

---

## 1. Platform Overview & Core Modules

This project is an end-to-end **Hospital Outpatient Scheduling, Operations & AI Reception Platform** inspired by Coblit's medical receptionist workflows and built directly on **ART (`ART Datalake`, `ART Agent Lab`, `Live Connect`)**.

The application is organized into **five core operational consoles** accessible from a collapsible desktop/mobile sidebar (`App.tsx`), backed by a shared real-time Python backend (`ThreadingHTTPServer` + RFC-6455 WebSockets) and **ART Datalake** primary persistence:

| # | Workspace Tab | Component | Primary Users | Purpose |
|---|---|---|---|---|
| 1 | **Patient Chat** | `ChatPanel.tsx` | Patients / Walk-ins | Multi-turn appointment booking, rescheduling, cancellation, check-in queue tokens, pre-visit digital consent, WhatsApp switch popup, and live staff takeover replies. Powered by conversational AI agent **Lily**. |
| 2 | **Schedule Calendar** | `CalendarView.tsx` | Reception Staff / Coordinators | Google Calendar-style multi-month browser (`Month` & `Year` dropdowns, 7-column `Mon`–`Sun` grid) paired with a live clickable **Doctor × Hour** schedule matrix showing empty slots, `N appts before` queue counts, doctor activity statuses, and GCal links. |
| 3 | **Departments & Slots** | `DirectoryView.tsx` | Staff & Patients | Multi-department catalog across **8 departments**, **20 treatments**, **10 specialists**, and **2 campuses**, with Morning/Afternoon/Evening slot search, live per-doctor load metrics, preparation instructions, fees, and one-click chat handoff. |
| 4 | **Patient Records** | `RecordsView.tsx` | Administration & Staff | Historical and upcoming appointment ledger (`Weekly`, `Daily`, `Monthly`) with `<` / `>` date navigation, interactive day activity charts, department breakdowns, CSV export, and collision-free per-patient history keyed strictly by `patient_ref` (`PT-XXXX`). |
| 5 | **Staff Desk** | `StaffDesk.tsx` | Front-Desk Receptionists | Real-time governance console (`Active`, `Done`, `Not Done`, `All`) to inspect customer intake submissions, **Approve/Reject** safety-gated bookings, **Confirm**, **Postpone/Reschedule**, mark **Checkup Done** or **Not Done (Issue)**, **Cancel**, manage Waiting-Room Queue tokens, and take over escalated chats. |

---

## 2. System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend SPA (React 18 + TypeScript + Vite 6 + Tailwind v4)"]
        Shell["App.tsx — Collapsible Sidebar, Session Manager, ART Status"]
        Chat["Patient Chat (ChatPanel.tsx + PreVisitModal.tsx)"]
        Cal["Schedule Calendar (CalendarView.tsx)"]
        Dir["Departments & Slots (DirectoryView.tsx)"]
        Rec["Patient Records (RecordsView.tsx)"]
        Desk["Staff Desk (StaffDesk.tsx)"]
        ArtUI["ART Setup Modal (ArtIntegrationModal.tsx)"]
    end

    subgraph Server["Backend (backend/app/ — Python Stdlib HTTP + RFC-6455 WebSockets)"]
        Main["main.py — REST Router + Static SPA Server (port 8000)"]
        Hub["live_hub.py — Pub/Sub Hub (/ws/live/reception & /ws/live/session:{id})"]
        Sched["scheduler.py — Core Domain Logic: Availability, Materialization, Lifecycle, Calendar, Records"]
        Engine["receptionist_engine.py — Chat Turn Pipeline: Safety Guards, LLM Tools, NLU"]
        GCal["google_calendar.py — GCal Template Links, .ics Export, ART Connector Probe"]
        WA["whatsapp.py — Meta Cloud API Outreach, Text Replies, Webhook Parser"]
    end

    subgraph Persistence["Storage Abstraction (store.py — HospitalStore)"]
        ARTStore["ArtDatalakeStore (Primary when ART_API_KEY is set)"]
        SQLStore["SqliteStore (Local Fallback: backend/hospital_reception.db)"]
    end

    subgraph External["External Tools & Services"]
        ARTDL["ART Datalake v1 REST API (10 hospital_* tables)"]
        ARTLab["ART Agent Lab & Live Connect (/v1/connect WS)"]
        OpenAI["OpenAI Chat Completions API (gpt-4o-mini tool calling)"]
        MetaWA["Meta WhatsApp Business Cloud API (v21.0)"]
        GCalSvc["Google Calendar Web / ART OAuth Connector"]
    end

    Shell --> Chat & Cal & Dir & Rec & Desk & ArtUI
    Client <-->|JSON REST| Main
    Client <-->|Live Frames| Hub
    Main --> Sched & Engine & GCal & WA
    Engine --> Sched
    Engine -->|Optional WS Agent| ARTLab
    Engine -->|Tool Calling| OpenAI
    Sched --> Persistence
    Engine --> Persistence
    ARTStore <-->|REST + expected_revision| ARTDL
    WA <-->|Graph API & Webhooks| MetaWA
    GCal -->|Provider Check| ARTLab
    GCal -->|Quick-Add URL| GCalSvc
```

---

## 3. Repository & File Inventory

```text
AI Receptionist Chatbot/
├── .env                                    # Active runtime credentials & config (git-ignored)
├── .env.example                            # Template for all environment variables
├── README.md                               # Quick start overview
├── HANDOVER.md                             # Complete platform handover documentation (this file)
├── art/
│   └── hospital_receptionist_agent_spec.md # ART Agent Lab schema & governance blueprint
├── backend/
│   ├── requirements.txt                    # requests>=2.31.0 (rest is Python stdlib)
│   ├── hospital_reception.db               # SQLite fallback database
│   ├── scripts/
│   │   └── provision_art_tables.py         # CLI table provisioner & catalog seeder
│   ├── tests/
│   │   └── test_receptionist.py            # 7 end-to-end unittest suites (SQLite, HTTP, Mock ART)
│   └── app/
│       ├── __init__.py
│       ├── config.py                       # .env reader + Settings dataclass
│       ├── models.py                       # Typed DTOs (SlotOption, AppointmentCard, QueueTicketCard, HandoffCard, ChatMessageOut)
│       ├── database.py                     # Hospital seed catalog, SQLite DDL, deterministic slot generators
│       ├── store.py                        # HospitalStore interface + SqliteStore + ArtDatalakeStore
│       ├── art_client.py                   # ART Datalake v1 REST client & Agent Lab WebSocket bridge
│       ├── scheduler.py                    # Core domain engine for slots, calendar, bookings, records, history, queue, handoffs
│       ├── receptionist_engine.py          # Chat turn orchestrator & clinical safety guardrails (Lily agent actor)
│       ├── google_calendar.py              # ART google_calendar connector check, GCal render links, RFC 5545 .ics export
│       ├── whatsapp.py                     # Meta WhatsApp Cloud API outbound sender + incoming webhook parser
│       ├── live_hub.py                     # Stdlib RFC-6455 WebSocket broadcaster
│       └── main.py                         # ThreadingHTTPServer entrypoint serving APIs, WSs, and built React SPA
└── frontend/
    ├── index.html
    ├── package.json                        # React 18.3, Vite 6, TypeScript 5.7, Tailwind CSS v4, lucide-react
    ├── tsconfig.json
    ├── vite.config.ts                      # Dev proxy (/api -> :8000, /ws -> ws://localhost:8000)
    └── src/
        ├── main.tsx                        # React mount
        ├── index.css                       # Tailwind entry
        ├── types.ts                        # Shared TypeScript interfaces matching backend payloads
        ├── api.ts                          # Typed fetch wrapper for all REST endpoints
        ├── App.tsx                         # App layout, collapsible sidebar, session tracking, ART status pill
        └── components/
            ├── ChatPanel.tsx               # Patient Chat UI, quick prompts, booking cards, WhatsApp popup, live WS messages
            ├── CalendarView.tsx            # Google Calendar-style month grid + selected day Doctor x Hour matrix
            ├── DirectoryView.tsx           # Department filters, Time-of-Day slot search, Doctors & Treatments directory
            ├── RecordsView.tsx             # Weekly/Daily/Monthly analytics, < > navigation, CSV export, PT-XXXX history modal
            ├── StaffDesk.tsx               # Governance console: table filters, customer inspector, Approve/Done/Not Done/Postpone/Cancel, Handoffs, Queue
            ├── PreVisitModal.tsx           # Digital patient consent & safety screening modal
            └── ArtIntegrationModal.tsx     # Runtime key configuration & ART Datalake table provisioning modal
```

---

## 4. Complete Feature-by-Feature Functional Breakdown

### 4.1 App Shell & Navigation (`frontend/src/App.tsx`)
- **Collapsible Sidebar:** Desktop expand/collapse (`PanelLeftClose` / `PanelLeftOpen`, collapsing between `256px` and `72px` icon rail with hover tooltips) plus responsive mobile drawer.
- **Session Continuity:** Persists active chat `sessionId` (`sess-xxxxxxxx`) in `localStorage` (`harborview_session_id`).
- **`New Visit Chat` Button:** Generates a fresh `sessionId` and returns to `Patient Chat`.
- **`ART Setup` / `ART Datalake Active` Button + Header Status Badge:** Displays live backend storage connection (`ART Datalake` vs `Local Mode`) via `/api/art/status` and opens `ArtIntegrationModal`.
- **Cross-Tab Deep Linking:**
  - Selecting an empty slot in **Schedule Calendar** or **Departments & Slots** prefills a booking prompt (`draftPrompt`) and switches directly to **Patient Chat**.
  - Clicking **Manage** on a booked appointment in **Schedule Calendar** sets `deskAppointmentRef` and opens **Staff Desk** pre-loaded on that customer's inspector panel.

---

### 4.2 Hospital Staff Desk & Front-Desk Governance (`frontend/src/components/StaffDesk.tsx`)
Real-time control center subscribed to **`/ws/live/reception`** (reloads automatically on `session_activity`, `appointment_updated`, `queue_updated`, or `handoff_updated`):
- **KPI Strip:** Displays counts for **Active Appointments**, **Pending Staff Approvals**, **Open Handoffs / Escalations**, and **Waiting-Room Queue**.
- **Scheduled Appointments Table & Filter Tabs:**
  - Filter tabs: **`Active`** (`confirmed` + `pending_approval`), **`Done`** (`completed`), **`Not Done`** (`not_done`), and **`All`**.
  - Quick row actions on active visits: **`Done`** (`POST /api/appointments/{ref}/complete`) and **`Not Done`** (`POST /api/appointments/{ref}/not-done`), clearing the row cleanly out of the active queue and releasing slots on `Not Done`.
  - Clicking any row opens the right-hand **Customer Details & Actions** panel (`GET /api/appointments/{ref}/details`).
- **Customer Details & Actions Inspector:**
  - Shows patient identity (`patient_name`, `appointment_ref`, `patient_ref`, phone), assigned doctor/treatment/room/time, and audit notes.
  - **Submitted Pre-Visit Form Inspector:** Displays allergies, medications, insurance provider, emergency contact, metallic implant flag, fasting confirmation, and signed consent status submitted via `PreVisitModal`.
  - **Governance Action Buttons:**
    - **`Checkup Done`**: Marks visit `completed`, sets slot `completed`, closes waiting queue ticket, and resolves linked handoffs.
    - **`Not Done (Issue)`** + **Reason Note Input**: Marks `not_done`, appends reason (`"No-show"`, `"Doctor unavailable"`, etc.), clears queue ticket, and releases slot back to `available`.
    - **`Confirm Visit`** (shown when `pending_approval`): Calls `POST /api/appointments/{ref}/approval` with `decision: "approved"`, confirming both appointment (`confirmed`) and slot (`booked`) and resolving open handoff tickets.
    - **`Cancel Appointment`**: Calls `/api/appointments/cancel`, releasing the slot to `available`.
    - **`Google Calendar` Link**: Opens pre-filled Google Calendar event template in a new tab.
    - **`Postpone / Move Visit To` Dropdown + `Postpone` Button**: Lists up to 12 live open slots for the treatment (from `available_reschedule_slots`) and performs an atomic swap (`POST /api/appointments/reschedule`), locking the new slot and freeing the old one.
- **Pending Approvals Banner Queue:** Highlights `pending_approval` visits (`MRI/CT`, `Cardiac Stress Test`, early-morning `New Patient Intake`) with one-click **Approve** / **Reject** controls.
- **Open Handoffs & Escalations Panel:** Lists emergency stops, safety-approval tickets, and human-agent requests with live reply input (`POST /api/staff/reply`). Staff can reply while keeping human takeover active or check **"Mark Handoff Resolved"** to return control. If `session_id` starts with `whatsapp:`, staff replies also transmit to the patient's WhatsApp number via `whatsapp.send_whatsapp_text()`.
- **Waiting-Room Check-In Queue Panel:** Displays active `Q-101+` tokens with doctor room, campus, and calculated `estimated_wait_min`.

---

### 4.3 Schedule Calendar (`frontend/src/components/CalendarView.tsx`)
A real **Google Calendar-style** monthly + hourly planning console backed by `GET /api/calendar`:
- **Toolbar Controls:**
  - **Month Dropdown** (`January`–`December`) & **Year Dropdown** (`activeYear - 1` to `activeYear + 3`).
  - **Department Filter** (`All Departments` or any of the 8 departments).
  - **Campus Filter** (`All Campuses`, `Main Campus (Waterfront)`, `Northside Specialty Annex`).
  - **Google Calendar Status Pill** (`ART Connector Active` / `Quick-Add & .ics Active`) and **`Refresh`** button.
- **7-Column Monthly Grid (`Mon`–`Sun`):**
  - Renders all days in the chosen month (`Dec 2026`, `Jan 2027`, `Feb 2027`, etc.) aligned via `leading_blanks` + trailing pad cells.
  - Highlights **Today** (`bg-blue-600` circle) and **Selected Day** (teal ring & tint).
  - Weekday cells show open slot counts (`N free` pill); **Sundays** are marked **`Closed`**.
  - Renders up to 3 color-coded appointment chips per day (`indigo` confirmed, `amber` pending approval, muted strikethrough `completed`) + `+N more` overflow indicator. Clicking a chip jumps directly to that booking in **Staff Desk** (`onInspectAppointment`).
  - Clicking any day cell dynamically loads that day's schedule matrix below.
- **Selected Day KPI Strip & Hourly Doctor × Time Matrix:**
  - KPIs: **Empty Slots**, **Existing Appointments**, **Pending Staff Approval**, **Doctors Displayed**.
  - Matrix rows = filtered Doctors showing room, specialty, live activity badge (`Available` vs `Running ~15m behind`), and per-doctor `free_count` / `booked_count`.
  - Matrix columns = clinic hours (`08:30`–`17:30`):
    - **Green `Empty` Cell:** Shows `slot_id`, treatment label, and **`N appts before`** (count of booked visits already scheduled earlier that day with that doctor). Clicking sends the user directly into **Patient Chat** pre-filled to book that slot.
    - **Indigo `Booked` / Amber `Pending` Cell:** Shows `appointment_ref`, `patient_name`, treatment, **`Manage`** (opens **Staff Desk** inspector), and **`GCal`** external link.
    - **Muted `Done` Cell:** Shows completed visit record.
  - Clicking a **Sunday** gracefully renders a hospital clinic closure message.

---

### 4.4 Departments & Slots Directory (`frontend/src/components/DirectoryView.tsx`)
Provides direct browsing without needing chat prompts:
- **Department Filter Pills:** `All Departments (8)` + individual department toggles.
- **Time-of-Day Filter:** `Any Time of Day`, `Morning (<12:00)`, `Afternoon (12:00–17:00)`, `Evening (17:00+)`.
- **Live Available Slots Grid:** Shows up to 24 matching open slots with `slot_id`, treatment, doctor, date/time, campus/room, and **`Book in Chat`** handoff button.
- **Hospital Specialists Roster (`10` Doctors):** Live operational status (`Available` vs `Delay`), department/specialty, bio, room, spoken languages, today's `booked_today` / `free_today` metrics, and `next_available` timestamp.
- **Treatments & Preparation Guide (`20` Treatments):** Duration (`15–45 min`), transparent fee estimates (`$45–$420`), detailed preparation instructions (`prep_note`), and front-desk approval indicators (`requires_approval`).

---

### 4.5 Patient Records & Longitudinal Visit History (`frontend/src/components/RecordsView.tsx`)
Historical audit ledger & patient timeline backed by `GET /api/records` and `GET /api/patients/{patient_ref}/history`:
- **Quick Overview Cards:** Clickable shortcuts for **Today's Appointments**, **This Week**, **Last Week**, and **This Month**.
- **Period Controls:** Clean toggle tabs for **`Weekly`**, **`Daily`**, and **`Monthly`**, paired with **`<` / `>`** navigation and date/month pickers (`period_label` displayed cleanly in center).
- **Analytics Visuals & Filters:**
  - Status KPI cards (**Total**, **Confirmed**, **Completed / Done**, **Pending Approval**, **Not Done**, **Cancelled**).
  - Interactive **Daily Activity Bar Chart** across the active range (week = 7 bars, day = 1, month = 28–31) + **Department Breakdown** pills.
  - Multi-facet filters: **Status**, **Department**, and free-text **Search** (`APT-XXXXXX`, `PT-XXXX`, patient name, phone, doctor, treatment).
- **CSV Export:** Downloads `harborview-records-{period}-{range_start}.csv` with 15 structured columns.
- **Collision-Free Patient History Modal (`PT-XXXX` Keyed):**
  - Clicking **`View History`** (or any row) opens an **in-place modal** (stays inside `Patient Records` without redirecting to `Staff Desk`) calling `GET /api/patients/{patient_ref}/history?appointment_ref=...`.
  - Records are grouped strictly by **`patient_ref` (`PT-XXXX`)** — never by name alone — ensuring two distinct patients sharing the same name (e.g., two `"Ashwin Kumar"` records with different phone numbers) keep completely isolated histories.
  - Displays lifetime visit counters + chronological visit cards including submitted Pre-Visit Intake fields (allergies, medications, insurance, metal implants, fasting, consent).

---

### 4.6 Patient Chat & Conversational AI Agent (`frontend/src/components/ChatPanel.tsx`)
Patient-facing conversational frontend where AI agent **Lily** operates alongside interactive UI widgets:
- **Omnichannel Greeting & Quick Prompts:** 5 clickable hospital intent starters (Cardiology ECG, Orthopedics knee pain, Fasting blood test prep, Check-in queue wait time, Hospital locations/fees).
- **`Continue on WhatsApp` Button & Modal:**
  - Dedicated header button **and** conversational detection (`_wants_whatsapp_switch`) automatically trigger the WhatsApp handoff popup collecting **Full Name**, **WhatsApp Number**, and **Email ID**, posting to `POST /api/whatsapp/lead-outreach`.
- **Interactive Rich Cards Rendered Inline in Chat:**
  - **Available Slot Cards:** Each proposed slot includes `slot_id`, treatment, doctor, date/time, campus/room, approval badge, and **`Book Slot`** toggle opening an inline registration mini-form (`Name`, `Phone`, optional `Email`).
  - **Appointment Confirmation Card (`AppointmentCard`):** Displays `APT-XXXXXX`, status badge, doctor/room/time, preparation note, **`Complete Pre-Visit Intake & Consent`** button (`PreVisitModal.tsx`), **`Add to Google Calendar`** link, and **`.ics Download`**.
  - **Queue Ticket Card (`QueueTicketCard`):** Displays waiting-room token (`Q-101+`), campus/room, wait time, and doctor delay notice.
  - **Emergency / Handoff Banner Cards (`HandoffCard`):** Visual red safety banner on emergencies or amber staff escalation ticket card.
- **Live WebSocket Sync:** Subscribes to `/ws/live/session:{sessionId}` so front-desk staff replies or WhatsApp events appear in real time without page refresh (locks AI replies during `human_takeover`).

---

## 5. Backend Architecture, Data Flow & Modules (`backend/app/`)

> **Runtime Design Choice:** The backend runs strictly on **Python stdlib (`http.server.ThreadingHTTPServer`, `sqlite3`, `dataclasses`, `asyncio`, `socket`, `ssl`)** + `requests`. There are zero external web-framework (`FastAPI`/`uvicorn`) or compiled-wheel dependencies, making execution portable even without PyPI network access.

### 5.1 Storage Abstraction & Dual Backend (`store.py`)
`get_store()` checks `art_client.is_configured()` (`bool(settings.art_api_key.strip())`) on every call:
- **`ArtDatalakeStore` (Primary):**
  - `_ensure_ready()` automatically ensures all 10 `hospital_*` tables exist in ART Datalake and seeds `hospital_doctors`, `hospital_treatments`, and initial `hospital_availability_slots` if empty.
  - **Reserved Column Translation:** ART Datalake reserves `created_at` and `updated_at`. `_to_art()` converts them to `recorded_at` / `modified_at` before inserts/updates, and `_from_art()` restores `created_at` / `updated_at` on reads.
  - **Optimistic Concurrency Control:** `update_slot_status()` and all row updates use `PUT .../collections/{col_id}/records/{record_id}` with `expected_revision` (failing with `HTTP 409` → `ValueError` if two actors claim the same slot simultaneously).
  - **Catalog Caching:** `hospital_doctors` and `hospital_treatments` cache for `60s`; `hospital_availability_slots` caches for `5s` and invalidates on `insert_slot` / `update_slot_status`.
- **`SqliteStore` (Local Fallback):**
  - Used automatically when `ART_API_KEY` is blank. Persists to `./backend/hospital_reception.db` (`WAL` journal mode) with identical schema and `UPDATE ... WHERE slot_id = ? AND status = ?` optimistic checks.

### 5.2 Dynamic Future Slot Generation & Materialization (`database.py` + `scheduler.py`)
To support booking across arbitrary future months without pre-populating thousands of rows:
1. Initial seed (`generate_seed_slots()`) creates slots for the first 10 clinic days.
2. `generate_slots_for_date(slot_date, id_prefix="date")` computes Mon–Sat schedules deterministically (`08:30`–`17:30`, Saturdays `< 15:00`, Northside Annex `< 17:00`, Sundays empty) using reproducible IDs: **`SLT-YYYYMMDD-NNN`**.
3. `_merged_slots_for_range(start_date, end_date)` serves persisted DB/Datalake rows when a day has `>= 15` seeded rows, otherwise merges deterministic virtual slots with any materialized persisted slots for that date.
4. `_resolve_or_materialize_slot(slot_id)` parses `SLT-(\d{8})-(\d+)` on demand when booking/rescheduling a future date, inserts that slot row via `store.insert_slot(vs)` into Datalake/SQLite, and locks it atomically.

### 5.3 Patient Identity Resolution (`scheduler._get_or_create_patient_ref`)
- Matches existing appointments on **`(normalized_name_lower, digits_only_phone)`**.
- Reuses existing `PT-XXXX` if name + phone match; generates a new `PT-{uuid4_hex[:4].upper()}` when phone differs, eliminating same-name collisions.

### 5.4 Conversational Orchestration Pipeline (`receptionist_engine.py`)
`handle_chat_turn(session_id, user_message, patient_name, patient_phone, channel)` executes strictly in order:
1. **Session & Persistence:** Loads/creates `hospital_chat_sessions` row and saves incoming user message to `hospital_chat_messages`.
2. **Human Takeover Short-Circuit:** If `human_takeover == True`, acknowledges delivery to front-desk staff without invoking AI.
3. **Emergency Red-Flag Gate (`detect_emergency`):** Immediately halts booking on symptoms like chest pain, shortness of breath, severe bleeding, stroke signs, fainting, or trauma; creates an `urgency="emergency"` handoff ticket; instructs `911`/`112` + 24/7 Emergency Department.
4. **Clinical Boundary Gate (`detect_clinical_request`):** Refuses diagnosis, lab interpretation, or dosage changes; offers specialist consultation or nurse triage handoff.
5. **WhatsApp Switch Detector (`_wants_whatsapp_switch`):** Detects phrases like `"yes continue in whatsapp"` and returns `open_whatsapp_modal=True`.
6. **ART Agent Lab Bridge (`art_client.invoke_agent_lab`):** If `ART_API_KEY` + `ART_AGENT_REF` are set, authenticates via `/ws/auth/token` and publishes over `/v1/connect` WebSocket to `agent_com_{art_agent_ref}`.
7. **OpenAI Tool-Calling Loop (`_try_openai_or_gemini_reply`):** If `OPENAI_API_KEY` is set (`gpt-4o-mini`, `temperature=0.3`, up to 4 tool turns), executes structured tools: `lookup_availability`, `book_slot`, `find_appointments`, `reschedule_appointment`, `cancel_appointment`, `issue_queue_token`, `create_staff_handoff`.
8. **Built-In Deterministic Receptionist Engine (`_run_experienced_receptionist`):** Guaranteed zero-failure fallback handling explicit handoffs, check-in queue tokens, multi-turn cancellation/rescheduling, slot disambiguation (`Option 1`, `09:30`, `SLT-...`), hospital FAQs, and keyword-scored treatment/doctor/date/time/campus matching with automatic constraint relaxation.

### 5.5 Appointment Lifecycle State Machine

```text
   [Available Slot]
          │
          ├──(Normal treatment)──────────► [confirmed] / slot: booked
          │                                     │
          └──(Approval-gated treatment)──► [pending_approval] / slot: pending_approval + Handoff Open
                                                │
                 ┌──────────────────────────────┼──────────────────────────────┐
                 ▼                              ▼                              ▼
        Staff Approval / Confirm       Checkup Done (/complete)     Not Done (/not-done) or Cancel
        ──► [confirmed] / booked       ──► [completed] / completed   ──► [not_done | cancelled] / slot: available
                                           (+ clears Queue & Handoffs)   (+ clears Queue & Handoffs / frees slot)
```

---

## 6. Complete Backend Catalog & Database Schema

### Hospital Catalog (`backend/app/database.py`)
- **2 Campuses:** `Harborview Medical Center — Main Campus` (`420 Harborview Ave`) & `Harborview Northside Specialty Annex` (`118 Cedar Ridge Rd`).
- **8 Departments & 20 Treatments:**
  - *General & Family Medicine* (4): `routine_checkup`, `new_patient_intake` *(approval gated)*, `follow_up`, `rx_renewal_admin`
  - *Cardiology* (3): `cardiac_consult`, `ecg_echo`, `cardiac_stress_test` *(approval gated)*
  - *Dermatology* (2): `skin_screening`, `derm_consult`
  - *Orthopedics & Sports Medicine* (2): `ortho_consult`, `ortho_followup`
  - *Pediatrics* (2): `pediatric_checkup`, `immunization_visit`
  - *Dental Care* (2): `dental_exam_cleaning`, `dental_urgent`
  - *Diagnostics & Lab* (3): `fasting_blood_panel`, `ultrasound_scan`, `mri_ct_imaging` *(approval gated)*
  - *Physiotherapy & Rehab* (2): `physio_assessment`, `physio_session`
- **10 Doctors:** `Dr. Maya Lin`, `Dr. Arjun Mehta`, `Dr. Samuel Okafor` (`delay_minutes: 15`), `Dr. Kavya Patel`, `Dr. Sophia Chen`, `Dr. Liam Carter`, `Dr. Elena Rostova`, `Dr. Marco Fernandez`, `Dr. Vikram Nair`, `Dr. Hannah Kim`.

### ART Datalake Schema (`10` `hospital_*` Collections in `art_client.py`)
| # | Collection | Unique Key | Stored Fields |
|---|---|---|---|
| 1 | `hospital_doctors` | `doctor_id` | `doctor_id`, `name`, `department`, `specialty`, `campus`, `room`, `languages`, `bio`, `delay_minutes`, `eligible_treatments` |
| 2 | `hospital_treatments` | `treatment_id` | `treatment_id`, `department`, `label`, `duration_min`, `fee_estimate`, `prep_note`, `requires_approval`, `keywords` |
| 3 | `hospital_availability_slots` | `slot_id` | `slot_id`, `doctor_id`, `treatment_id`, `slot_date`, `start_time`, `end_time`, `campus`, `room`, `status`, `requires_staff_approval` |
| 4 | `hospital_appointments` | `appointment_ref` | `appointment_ref`, `patient_ref`, `patient_name`, `patient_phone`, `patient_email`, `doctor_id`, `treatment_id`, `slot_id`, `slot_date`, `start_time`, `end_time`, `campus`, `room`, `status`, `prep_note`, `previsit_completed`, `notes`, `recorded_at`, `modified_at` |
| 5 | `hospital_handoffs` | `handoff_id` | `handoff_id`, `session_id`, `patient_ref`, `patient_name`, `reason`, `urgency`, `summary`, `status`, `assigned_staff`, `recorded_at` |
| 6 | `hospital_queue_events` | `event_id` | `event_id`, `token`, `appointment_ref`, `patient_name`, `doctor_id`, `campus`, `room`, `status`, `estimated_wait_min`, `recorded_at` |
| 7 | `hospital_interaction_outcomes` | `trace_id` | `trace_id`, `session_id`, `intent`, `outcome`, `policy_decision`, `recorded_at` |
| 8 | `hospital_previsit_intakes` | `appointment_ref` | `appointment_ref`, `allergies`, `current_medications`, `has_metal_implants`, `fasting_confirmed`, `consent_signed`, `insurance_provider`, `emergency_contact`, `submitted_at` |
| 9 | `hospital_chat_sessions` | `session_id` | `session_id`, `patient_ref`, `patient_name`, `patient_phone`, `channel`, `human_takeover`, `context_json`, `recorded_at`, `modified_at` |
| 10 | `hospital_chat_messages` | `message_id` | `message_id`, `session_id`, `role`, `content`, `metadata_json`, `recorded_at` |

---

## 7. Complete REST API & WebSocket Endpoints (`backend/app/main.py`)

### HTTP `GET` Endpoints
| Endpoint | Description | Params |
|---|---|---|
| `/api/health` | Service status, `art_configured`, `storage_backend` | — |
| `/api/catalog` | Returns `campuses`, `departments`, `treatments`, `doctors` (with `live_status`, `booked_today`, `free_today`, `next_available`) | — |
| `/api/slots` | Live open slots across seeded & future dates | `treatment_id`, `department`, `doctor_id`, `preferred_date`, `time_of_day`, `campus`, `limit` (max 150) |
| `/api/chat/{session_id}` | Message history + `human_takeover` flag | — |
| `/api/appointments` | All appointments list | — |
| `/api/appointments/{ref}/details` | Customer details inspector payload (appointment, intake, 12 reschedule slots, GCal URL) | — |
| `/api/appointments/{ref}/ics` | Downloads RFC 5545 `.ics` calendar file | — |
| `/api/calendar` | Full month `calendar_days` grid + selected-day Doctor × Hour matrix + `google_calendar` status | `month`, `date`, `department`, `campus` |
| `/api/records` | `week`/`day`/`month` records, quick overviews, daily breakdown bars, department breakdown | `period`, `date`, `month`, `status`, `department`, `q` |
| `/api/patients/{patient_ref}/history` | Collision-free patient profile & all visits strictly keyed by `PT-XXXX` | `appointment_ref` |
| `/api/queue` | Active waiting-room queue tickets | — |
| `/api/handoffs` | All handoff/escalation tickets | — |
| `/api/art/status` | ART Datalake connectivity, table presence (`x/10`), playground readiness | — |
| `/api/whatsapp/webhook` | Meta WhatsApp webhook challenge verification (`hub.mode=subscribe`) | Meta hub query params |

### HTTP `POST` Endpoints
| Endpoint | Description | Request Body |
|---|---|---|
| `/api/chat` | Processes 1 patient chat turn & broadcasts over WS | `session_id`, `message`, optional `patient_name`, `patient_phone`, `channel` |
| `/api/appointments/book` | Materializes & locks slot atomically + inserts appointment + emits chat & reception WS events | `session_id`, `slot_id`, `patient_name`, `patient_phone`, `patient_email`, `notes` |
| `/api/appointments/reschedule` | Atomic slot swap (`new_slot_id` locked, old slot freed) | `appointment_ref`, `new_slot_id`, `session_id` |
| `/api/appointments/cancel` | Cancels appointment & frees slot | `appointment_ref`, `reason`, `session_id` |
| `/api/appointments/previsit` | Persists pre-visit consent & medical screening form | `appointment_ref`, `allergies`, `current_medications`, `has_metal_implants`, `fasting_confirmed`, `consent_signed`, `insurance_provider`, `emergency_contact` |
| `/api/appointments/{ref}/approval` | Staff approves (`confirmed`) or rejects (`cancelled`) gated booking | `decision` (`approved`/`rejected`), `staff_name`, `note` |
| `/api/appointments/{ref}/complete` | Marks checkup **Done** (`completed`), finishes queue/handoff | `staff_name`, `note` |
| `/api/appointments/{ref}/not-done` | Marks **Not Done** (`not_done`) with reason, frees slot & closes queue/handoff | `staff_name`, `reason` |
| `/api/queue/checkin` | Issues waiting-room token (`Q-101+`) | `patient_name`, `doctor_id`, `appointment_ref` |
| `/api/staff/reply` | Posts staff reply into chat session (+ WhatsApp push if `whatsapp:` session) | `session_id`, `message`, `staff_name`, `resolve_handoff` |
| `/api/whatsapp/lead-outreach` | Creates `whatsapp:{phone}` session & sends Meta welcome template | `name`, `phone`, optional `email`, `note`, `template_name` |
| `/api/whatsapp/webhook` | Receives Meta inbound WhatsApp messages, runs AI turn, replies to WhatsApp | Meta Cloud webhook payload |
| `/api/art/config` | Updates runtime API keys / agent ref in process memory | `art_api_key`, `art_agent_ref`, `openai_api_key`, `gemini_api_key`, `llm_provider` |
| `/api/art/provision` | Creates missing `hospital_*` Datalake collections & seeds catalog | `{}` |

### Live WebSocket Channels (`live_hub.py`)
- **`/ws/live/reception`**: Used by `StaffDesk` to auto-refresh appointments, queue, and handoffs.
- **`/ws/live/session:{session_id}`**: Used by `ChatPanel` to stream bookings, staff replies, and WhatsApp popup events in real time.

---

## 8. Tools & Integrations Required to Connect Further

### 8.1 Environment Configuration (`.env` / `.env.example`)
| Variable | Purpose | Status / Where to Obtain |
|---|---|---|
| `ART_BASE_URL`, `ART_TENANT`, `ART_PROJECT`, `ART_PROJECT_KEY`, `ART_ENVIRONMENT` | ART platform workspace routing (`Shadow / MedicalArts / Production`) | ART Platform Workspace |
| `ART_API_KEY` | Enables primary `ArtDatalakeStore` + Agent Lab + GCal Connector probe | ART → Platform Settings → API Keys |
| `ART_AGENT_SLUG`, `ART_AGENT_REF` | Routes chat turns into hosted ART Agent Lab agent over WebSocket | ART → Agent Lab → Agents (`artref_...`) |
| `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL` | OpenAI function-calling receptionist (`gpt-4o-mini`) | OpenAI Platform API Keys |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Config placeholder for Gemini fallback (needs adapter completion, §8.5) | Google AI Studio |
| `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_TEMPLATE_NAME` | Meta WhatsApp Cloud API live delivery & webhooks | Meta Business / Developers Portal |
| `HOST`, `PORT`, `DATABASE_PATH` | Local server binding & SQLite fallback path | Local server config |

### 8.2 Meta WhatsApp Business Cloud API Setup (Live Phone Delivery)
Backend handlers (`POST /api/whatsapp/lead-outreach`, `GET/POST /api/whatsapp/webhook`) and frontend modal triggers are already built. To connect live phones:
1. Create a Meta App at `developers.facebook.com` and attach the **WhatsApp** product.
2. Generate a permanent **System User Access Token** (`WHATSAPP_ACCESS_TOKEN`) and copy your **Phone Number ID** (`WHATSAPP_PHONE_NUMBER_ID`).
3. Create and approve a WhatsApp Utility Template named `hospital_reception_welcome` (`WHATSAPP_TEMPLATE_NAME`) with 1 `{{1}}` body parameter (`patient_name`) so outbound website lead outreach can start new conversations outside the 24-hour customer care window.
4. Expose port `8000` over HTTPS (Cloudflare Tunnel, ngrok, or reverse proxy) and configure Meta's Webhook Callback URL as `https://<your-domain>/api/whatsapp/webhook` using `WHATSAPP_VERIFY_TOKEN` (`harborview-whatsapp-verify`) subscribed to **`messages`**.
5. *(Optional ART Workflow)* Configure an ART Agent Lab WhatsApp agent with ART's WhatsApp Business tool + `hospital_*` Datalake tools to handle outreach/conversations natively inside ART.

### 8.3 Google Calendar Two-Way Sync (ART Connector + Server Push)
Currently, **Quick-Add Google Calendar URLs** and **RFC 5545 `.ics` downloads** are live, and `google_calendar.py` detects ART's `google_calendar` provider (`6ae9ad76b0cdfa7f4fa13fab`) via `/agent-configuration/connector/configs`. To enable automatic server-side calendar writes:
1. Connect Google OAuth in **ART → Agent Lab → Connectors** (`google_calendar`) under `Shadow / MedicalArts / Production` (`connector_active` becomes `True`).
2. Add an outbound event sync call in `backend/app/google_calendar.py` triggered during `book_slot`, `reschedule_appointment`, `cancel_appointment`, and `mark_appointment_not_done`, storing `google_event_id` on `hospital_appointments`.

### 8.4 ART Agent Lab Native Orchestration (`ART_AGENT_REF`)
To move conversational reasoning into ART Agent Lab:
1. Add LLM credentials in **ART → AI Lab → Model Credentials**.
2. Create agent `hospital-receptionist-agent` using [hospital_receptionist_agent_spec.md](file:///home/adithya/Downloads/AI%20Receptionist%20Chatbot/art/hospital_receptionist_agent_spec.md), bound strictly to `hospital_*` Datalake Database tools (`List`, `Get`, `Insert`, `Update`).
3. Set `ART_AGENT_REF=artref_...` in `.env` or **ART Setup** modal (`ArtIntegrationModal.tsx`).
4. Verify `invoke_agent_lab_sync()` in `art_client.py` emits structured JSON cards (`slots`, `appointment`, `handoff`) if rich UI cards should also render when ART Agent Lab handles turns directly.

### 8.5 Remaining Engineering Gaps / Next Actions Before Production
1. **Gemini Fallback Implementation:** `_try_openai_or_gemini_reply()` in `receptionist_engine.py` reads `GEMINI_API_KEY` config, but returns `None` when `not use_openai`. Add the Gemini `generateContent` REST adapter if Gemini should act as an active LLM backup.
2. **Staff Desk Authentication & Role RBAC:** Staff operations (`/api/appointments/*/approval`, `/complete`, `/not-done`, `/api/staff/reply`, `/api/records`, `/api/patients/*/history`) are currently unauthenticated on localhost; protect them behind login/JWT before external hosting.
3. **Runtime Config Persistence:** `POST /api/art/config` stores keys in process memory only; persist updates to `.env` or a secret store if UI edits must survive restarts.
4. **Datalake Query Optimization:** `ArtDatalakeStore._find_one` scans pages via `_rows(table)`. As appointment/message volume grows, pass targeted ART Datalake search/query filters to reduce pagination round-trips.
5. **Housekeeping / Accessibility:**
   - Remove the unused duplicate nested SQLite file `backend/backend/hospital_reception.db` if not needed.
   - Add `id`/`name` attributes to the 4 select/input controls in `CalendarView.tsx` to clear DevTools form-field notices.

---

## 9. Build, Run & Verification Commands

### Build Frontend Bundle (Served Automatically by Backend at `:8000`)
```bash
cd frontend
npm install
npm run build
```

### Start Backend HTTP + WebSocket Server
```bash
cd backend
python3 -m app.main
```
*(Restart `python3 -m app.main` after Python code edits; frontend rebuilds into `frontend/dist` take effect immediately on browser refresh.)*

### Start Frontend Vite Dev Server (Optional Hot Reload)
```bash
cd frontend
npm run dev
```

### Provision ART Datalake `hospital_*` Tables via CLI
```bash
ART_API_KEY=<your_art_api_key> python3 backend/scripts/provision_art_tables.py
```

### Run Backend Unit Test Suite (`7` End-to-End Tests)
```bash
cd backend
python3 -m unittest discover -s tests -v
```
