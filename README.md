# Harborview Medical Center — AI Hospital Receptionist Chatbot

Full-stack Hospital Receptionist Chatbot built for **ART (`Shadow / MedicalArts / Production`)** and inspired by **Coblit's AI Medical Receptionist** workflow.

## Capabilities
- **Experienced Multi-Turn Hospital Receptionist (`Lily`):** Understands symptoms, treatments, doctor preferences, time-of-day windows (*"tomorrow morning"*, *"Friday afternoon"*), and campus preferences across **8 departments**, **20 treatments**, and **10 doctors**.
- **Complete Appointment Lifecycle:** Book slots with atomic double-booking prevention, reschedule (atomic slot swap), cancel (releases slot), and issue waiting-room check-in queue tokens (`Q-XXX`) with live doctor delay alerts.
- **Pre-Visit Preparation & Digital Intake:** Delivers treatment-specific prep instructions (fasting, ECG attire, MRI implant screening) and a Coblit-style **Pre-Visit Consent & Intake** form to skip the reception queue.
- **Strict Clinical Guardrails & Human-in-the-Loop:**
  - Immediate **Emergency Stop Rule** on red-flag symptoms (chest pain, shortness of breath, stroke signs, severe bleeding).
  - Never diagnoses or alters dosages.
  - **Staff Approval** gating for high-review procedures (`MRI/CT Imaging`, `Cardiac Stress Test`, early-morning `New Patient Intake`).
  - **Live Staff Reception Desk** with real-time WebSocket updates (`/ws/live/reception` & `/ws/live/session:{id}`) and human chat takeover.
- **ART Platform Integration (Non-Destructive):**
  - Strictly leaves all existing `clinic_*` Datalake tables and `Clinic Reception Agent` untouched.
  - Creates and syncs only **new** `hospital_*` tables in ART Datalake (`https://demo.arealtimetech.com/api/Shadow/datalake/v1/...`), with optional ART Agent Lab WebSocket invocation.

## Quick Start

### 1. Backend
```bash
cd backend
python3 -m app.main
```
(Requires Python 3.10+ and `requests`; `pip install -r requirements.txt` if `requests` is not already present.)

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` (or build `npm run build` in `frontend/` and serve everything from `http://localhost:8000`).

### 3. Connect ART Datalake & Agent Lab (Optional)
1. Copy `.env.example` to `.env` (or configure directly via the **ART Setup** modal in the UI).
2. Create an API key in ART (`Platform Settings -> API Keys`) and paste it into `ART_API_KEY`.
3. Click **Provision & Sync new hospital_* Tables** in the UI (or run `python backend/scripts/provision_art_tables.py`).
