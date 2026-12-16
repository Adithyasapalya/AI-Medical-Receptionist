# ART Agent Lab Specification — Hospital Receptionist Agent

> **Workspace:** `Shadow` / `MedicalArts` / `Production` (`projectkey: enBeHNSrjiE1YIYmB3a10Mgexd3taaQ9`)  
> **Safety Note:** Uses **new** `hospital_*` Datalake tables only. Existing `clinic_*` tables and `Clinic Reception Agent` remain completely untouched.

---

## 1. New ART Datalake Tables (`hospital_*`)

Create automatically using `backend/scripts/provision_art_tables.py` or the **ART Setup** modal in the web app:

1. `hospital_doctors` — Multi-department doctors (`doctor_id`, `name`, `department`, `specialty`, `campus`, `room`, `languages`, `delay_minutes`, `eligible_treatments`)
2. `hospital_treatments` — 20 outpatient treatments across 8 departments (`treatment_id`, `department`, `label`, `duration_min`, `fee_estimate`, `prep_note`, `requires_approval`)
3. `hospital_availability_slots` — Bookable schedule blocks (`slot_id`, `doctor_id`, `treatment_id`, `slot_date`, `start_time`, `end_time`, `campus`, `room`, `status`, `requires_staff_approval`)
4. `hospital_appointments` — Confirmed, pending-approval, and cancelled bookings (`appointment_ref`, `patient_ref`, `patient_name`, `patient_phone`, `doctor_id`, `treatment_id`, `slot_id`, `slot_date`, `start_time`, `status`)
5. `hospital_handoffs` — Structured reception escalations (`handoff_id`, `patient_ref`, `reason`, `urgency`, `summary`, `status`, `assigned_staff`)
6. `hospital_queue_events` — Waiting-room queue tokens (`event_id`, `token`, `doctor_id`, `campus`, `status`, `estimated_wait_min`)
7. `hospital_interaction_outcomes` — Governance & policy decision traces (`trace_id`, `session_id`, `intent`, `outcome`, `policy_decision`)

---

## 2. Recommended ART Agent Lab Setup

To run the conversational brain directly inside **ART Agent Lab**:
1. Add an active LLM credential in **AI Lab → Model Credentials** (`/ai_lab/model-registry/credentials`).
2. Create an API key in **Platform Settings → API Keys** (`/platform-settings/api-keys`).
3. Create a new agent (e.g. `hospital-receptionist-agent`) in **Agent Lab → Agents** using:
   - **Tools (`Datalake Database`):** `List table record`, `Get table record`, `Insert table record`, `Update table record` bound to the `hospital_*` tables above.
   - **Governance Policy Rules:**
     - Emergency red flags (`chest pain`, `shortness of breath`, `stroke`, `severe bleeding`) → immediate stop + `escalate_to_reception(urgency="emergency")`.
     - `mri_ct_imaging`, `cardiac_stress_test`, and early-morning `new_patient_intake` → require Human Review (`pending_approval`).
     - Zero clinical diagnosis or medication dosage advice.
   - **Live Connect Orchestrator:** Connect `agent_com_<agentRef>` to a Targeted/Broadcast channel for real-time patient chat and staff takeover.
