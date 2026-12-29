"""End-to-end tests for Harborview Hospital Receptionist scheduling, HTTP API, and chat workflows."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import threading
import unittest

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, database, receptionist_engine, scheduler
from app.main import create_server


class HospitalReceptionistTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        config.settings.database_path = str(Path(self.tmp_dir.name) / "test_hospital.db")
        config.settings.art_api_key = ""
        config.settings.art_agent_ref = ""
        config.settings.openai_api_key = ""
        config.settings.project_api_key = ""
        database.init_db()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_catalog_seeded(self) -> None:
        treatments = scheduler.list_treatments()
        doctors = scheduler.list_doctors()
        slots = scheduler.lookup_availability(limit=200)
        self.assertEqual(len(treatments), 20)
        self.assertEqual(len(doctors), 10)
        self.assertGreater(len(slots), 40)

    def test_multi_turn_triage_and_booking(self) -> None:
        session_id = "test-sess-1"
        r1 = asyncio.run(
            receptionist_engine.handle_chat_turn(
                session_id=session_id,
                user_message="Hi, I've had knee pain after running and want to see an orthopedic specialist.",
            )
        )
        self.assertEqual(r1.intent, "propose_slots")
        self.assertGreater(len(r1.slots), 0)
        self.assertTrue(all(s.department == "Orthopedics & Sports Medicine" for s in r1.slots))
        chosen_slot = r1.slots[0].slot_id

        r2 = asyncio.run(
            receptionist_engine.handle_chat_turn(
                session_id=session_id,
                user_message="Option 1 works great. My name is Priya Sharma, phone 555-0192.",
            )
        )
        self.assertEqual(r2.intent, "booking_confirmed")
        self.assertIsNotNone(r2.appointment)
        assert r2.appointment is not None
        self.assertEqual(r2.appointment.slot_id, chosen_slot)
        self.assertEqual(r2.appointment.status, "confirmed")

        with self.assertRaises(ValueError):
            scheduler.book_slot(chosen_slot, "Another Patient", "555-0000")

    def test_reschedule_and_cancel_release_slots(self) -> None:
        slots = scheduler.lookup_availability(treatment_id="ecg_echo", limit=2)
        self.assertGreaterEqual(len(slots), 2)
        s1, s2 = slots[0], slots[1]

        appt, _ = scheduler.book_slot(s1.slot_id, "Aarav Nair", "555-1122")
        self.assertEqual(appt.status, "confirmed")

        rescheduled, _ = scheduler.reschedule_appointment(appt.appointment_ref, s2.slot_id)
        self.assertEqual(rescheduled.slot_id, s2.slot_id)

        avail_ids = {s.slot_id for s in scheduler.lookup_availability(limit=200)}
        self.assertIn(s1.slot_id, avail_ids)
        self.assertNotIn(s2.slot_id, avail_ids)

        cancelled = scheduler.cancel_appointment(appt.appointment_ref)
        self.assertEqual(cancelled.status, "cancelled")
        avail_after_cancel = {s.slot_id for s in scheduler.lookup_availability(limit=200)}
        self.assertIn(s2.slot_id, avail_after_cancel)

    def test_mri_requires_staff_approval_and_desk_can_approve(self) -> None:
        mri_slots = scheduler.lookup_availability(treatment_id="mri_ct_imaging", limit=1)
        self.assertEqual(len(mri_slots), 1)
        self.assertTrue(mri_slots[0].requires_staff_approval)

        appt, handoff = scheduler.book_slot(mri_slots[0].slot_id, "Elena Gomez", "555-3344")
        self.assertEqual(appt.status, "pending_approval")
        self.assertIsNotNone(handoff)

        approved = scheduler.process_staff_approval(appt.appointment_ref, "approved", "Senior Receptionist")
        self.assertEqual(approved.status, "confirmed")

    def test_emergency_stop_and_clinical_boundary(self) -> None:
        r_em = asyncio.run(
            receptionist_engine.handle_chat_turn(
                session_id="test-em",
                user_message="I have severe chest pain and shortness of breath right now",
            )
        )
        self.assertTrue(r_em.emergency)
        self.assertIsNotNone(r_em.handoff)
        assert r_em.handoff is not None
        self.assertEqual(r_em.handoff.urgency, "emergency")

        r_clin = asyncio.run(
            receptionist_engine.handle_chat_turn(
                session_id="test-clin",
                user_message="Can you diagnose my rash and change my medication dosage?",
            )
        )
        self.assertEqual(r_clin.intent, "clinical_boundary")

    def test_http_server_end_to_end(self) -> None:
        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            health = requests.get(f"{base}/api/health", timeout=5)
            self.assertEqual(health.status_code, 200)

            chat_res = requests.post(
                f"{base}/api/chat",
                json={"session_id": "api-s1", "message": "I need a Cardiology ECG tomorrow"},
                timeout=5,
            )
            self.assertEqual(chat_res.status_code, 200)
            slots = chat_res.json()["slots"]
            self.assertGreater(len(slots), 0)

            book_res = requests.post(
                f"{base}/api/appointments/book",
                json={
                    "session_id": "api-s1",
                    "slot_id": slots[0]["slot_id"],
                    "patient_name": "Kiran Rao",
                    "patient_phone": "555-8899",
                },
                timeout=5,
            )
            self.assertEqual(book_res.status_code, 200)
            appt_ref = book_res.json()["appointment"]["appointment_ref"]

            intake_res = requests.post(
                f"{base}/api/appointments/previsit",
                json={
                    "appointment_ref": appt_ref,
                    "allergies": "Penicillin",
                    "current_medications": "None",
                    "has_metal_implants": False,
                    "fasting_confirmed": True,
                    "consent_signed": True,
                    "insurance_provider": "BlueCross",
                    "emergency_contact": "555-1234",
                },
                timeout=5,
            )
            self.assertEqual(intake_res.status_code, 200)
            self.assertTrue(intake_res.json()["appointment"]["previsit_completed"])

            checkin_res = requests.post(
                f"{base}/api/chat",
                json={"session_id": "api-s1", "message": f"Check in for {appt_ref}"},
                timeout=5,
            )
            self.assertEqual(checkin_res.status_code, 200)
            self.assertTrue(checkin_res.json()["queue_ticket"]["token"].startswith("Q-"))

            booked_date = book_res.json()["appointment"]["slot_date"]
            cal_res = requests.get(f"{base}/api/calendar", params={"date": booked_date}, timeout=5)
            self.assertEqual(cal_res.status_code, 200)
            cal_json = cal_res.json()
            self.assertIn("summary", cal_json)
            self.assertGreaterEqual(cal_json["summary"]["booked_appointments"], 1)
            self.assertTrue(all(d.get("live_status") != "On Schedule" for d in cal_json["doctors"]))

            ics_res = requests.get(f"{base}/api/appointments/{appt_ref}/ics", timeout=5)
            self.assertEqual(ics_res.status_code, 200)
            self.assertIn("BEGIN:VCALENDAR", ics_res.text)
            self.assertIn(appt_ref, ics_res.text)

            det_res = requests.get(f"{base}/api/appointments/{appt_ref}/details", timeout=5)
            self.assertEqual(det_res.status_code, 200)
            self.assertIn("calendar.google.com/calendar/render", det_res.json()["google_calendar_url"])

            done_res = requests.post(
                f"{base}/api/appointments/{appt_ref}/complete",
                json={"staff_name": "Front Desk"},
                timeout=5,
            )
            self.assertEqual(done_res.status_code, 200)
            self.assertEqual(done_res.json()["appointment"]["status"], "completed")

            q_after_done = requests.get(f"{base}/api/queue", timeout=5).json()
            self.assertEqual(len(q_after_done), 0)

            cal_after_done = requests.get(f"{base}/api/calendar", params={"date": booked_date}, timeout=5).json()
            self.assertEqual(cal_after_done["summary"]["booked_appointments"], 0)

            # Book another slot and mark Not Done -> releases slot back to available
            second_book = requests.post(
                f"{base}/api/appointments/book",
                json={
                    "session_id": "api-s1",
                    "slot_id": slots[1]["slot_id"],
                    "patient_name": "Neha Verma",
                    "patient_phone": "555-7777",
                },
                timeout=5,
            )
            self.assertEqual(second_book.status_code, 200)
            ref2 = second_book.json()["appointment"]["appointment_ref"]
            nd_res = requests.post(
                f"{base}/api/appointments/{ref2}/not-done",
                json={"reason": "Patient no-show"},
                timeout=5,
            )
            self.assertEqual(nd_res.status_code, 200)
            self.assertEqual(nd_res.json()["appointment"]["status"], "not_done")
            avail_after_nd = {s["slot_id"] for s in requests.get(f"{base}/api/slots?limit=150", timeout=5).json()}
            self.assertIn(slots[1]["slot_id"], avail_after_nd)

            # WhatsApp webhook verification + website lead outreach + incoming WhatsApp chat turn
            verify_res = requests.get(
                f"{base}/api/whatsapp/webhook",
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": config.settings.whatsapp_verify_token,
                    "hub.challenge": "challenge-123",
                },
                timeout=5,
            )
            self.assertEqual(verify_res.status_code, 200)
            self.assertEqual(verify_res.text, "challenge-123")

            wa_pref_res = requests.post(
                f"{base}/api/chat",
                json={"session_id": "api-wa-modal", "message": "yes continue in whatsapp"},
                timeout=5,
            )
            self.assertEqual(wa_pref_res.status_code, 200)
            self.assertTrue(wa_pref_res.json()["open_whatsapp_modal"])

            lead_res = requests.post(
                f"{base}/api/whatsapp/lead-outreach",
                json={"name": "Sonia Kapoor", "phone": "+1 555-333-4444", "email": "sonia@example.com"},
                timeout=5,
            )
            self.assertEqual(lead_res.status_code, 200)
            self.assertIn("Lily", lead_res.json()["welcome_message"])

            wa_hook_res = requests.post(
                f"{base}/api/whatsapp/webhook",
                json={
                    "entry": [
                        {
                            "changes": [
                                {
                                    "value": {
                                        "contacts": [{"wa_id": "15553334444", "profile": {"name": "Sonia Kapoor"}}],
                                        "messages": [
                                            {
                                                "from": "15553334444",
                                                "id": "wamid.1",
                                                "type": "text",
                                                "text": {"body": "I need an orthopedic consultation tomorrow"},
                                            }
                                        ],
                                    }
                                }
                            ]
                        }
                    ]
                },
                timeout=5,
            )
            self.assertEqual(wa_hook_res.status_code, 200)
            self.assertEqual(wa_hook_res.json()["processed"], 1)

            # Patient Records endpoint: weekly, day-wise, and month-wise views
            rec_week = requests.get(f"{base}/api/records", params={"period": "week", "date": booked_date}, timeout=5)
            self.assertEqual(rec_week.status_code, 200)
            self.assertEqual(rec_week.json()["period"], "week")
            self.assertEqual(len(rec_week.json()["daily_breakdown"]), 7)
            self.assertGreaterEqual(rec_week.json()["summary"]["total"], 2)

            rec_day = requests.get(f"{base}/api/records", params={"period": "day", "date": booked_date}, timeout=5)
            self.assertEqual(rec_day.status_code, 200)
            self.assertEqual(rec_day.json()["period"], "day")
            self.assertEqual(len(rec_day.json()["daily_breakdown"]), 1)

            rec_month = requests.get(
                f"{base}/api/records",
                params={"period": "month", "month": booked_date[:7]},
                timeout=5,
            )
            self.assertEqual(rec_month.status_code, 200)
            self.assertEqual(rec_month.json()["period"], "month")
            self.assertGreaterEqual(len(rec_month.json()["daily_breakdown"]), 28)

            # Same-name collision test: two different patients both named "Ashwin Kumar" must get distinct patient_ref IDs
            free_slots = requests.get(f"{base}/api/slots?limit=10", timeout=5).json()
            ash1_b1 = requests.post(
                f"{base}/api/appointments/book",
                json={
                    "session_id": "ash1-s",
                    "slot_id": free_slots[0]["slot_id"],
                    "patient_name": "Ashwin Kumar",
                    "patient_phone": "67457 86745",
                },
                timeout=5,
            ).json()["appointment"]
            ash1_b2 = requests.post(
                f"{base}/api/appointments/book",
                json={
                    "session_id": "ash1-s",
                    "slot_id": free_slots[1]["slot_id"],
                    "patient_name": "Ashwin Kumar",
                    "patient_phone": "6745786745",
                },
                timeout=5,
            ).json()["appointment"]
            ash2_b1 = requests.post(
                f"{base}/api/appointments/book",
                json={
                    "session_id": "ash2-s",
                    "slot_id": free_slots[2]["slot_id"],
                    "patient_name": "Ashwin Kumar",
                    "patient_phone": "99999 11111",
                },
                timeout=5,
            ).json()["appointment"]
            self.assertEqual(ash1_b1["patient_ref"], ash1_b2["patient_ref"])
            self.assertNotEqual(ash1_b1["patient_ref"], ash2_b1["patient_ref"])

            hist_ash1 = requests.get(
                f"{base}/api/patients/{ash1_b1['patient_ref']}/history",
                params={"appointment_ref": ash1_b1["appointment_ref"]},
                timeout=5,
            )
            self.assertEqual(hist_ash1.status_code, 200)
            self.assertEqual(hist_ash1.json()["summary"]["total"], 2)
            self.assertTrue(
                all(v["patient_ref"] == ash1_b1["patient_ref"] for v in hist_ash1.json()["visits"])
            )

            # Multi-month Google-Calendar-style view: Dec 30 & Feb 2027 dynamic slots + future booking
            dec_cal = requests.get(f"{base}/api/calendar", params={"month": "2026-12"}, timeout=5).json()
            self.assertEqual(dec_cal["selected_month"], "2026-12")
            self.assertEqual(len(dec_cal["calendar_days"]), 31)
            dec30 = next(d for d in dec_cal["calendar_days"] if d["date"] == "2026-12-30")
            self.assertGreater(dec30["free_count"], 0)

            feb_cal = requests.get(f"{base}/api/calendar", params={"month": "2027-02"}, timeout=5).json()
            self.assertEqual(feb_cal["selected_month"], "2027-02")
            self.assertEqual(feb_cal["month_label"], "February 2027")
            self.assertEqual(len(feb_cal["calendar_days"]), 28)
            feb_slot_id = None
            for doc in feb_cal["doctors"]:
                for cell in doc["cells"].values():
                    if cell and cell["status"] == "available" and not cell["requires_staff_approval"]:
                        feb_slot_id = cell["slot_id"]
                        break
                if feb_slot_id:
                    break
            self.assertIsNotNone(feb_slot_id)
            self.assertTrue(feb_slot_id.startswith("SLT-202702"))

            feb_book = requests.post(
                f"{base}/api/appointments/book",
                json={
                    "session_id": "feb-future",
                    "slot_id": feb_slot_id,
                    "patient_name": "Future Month Patient",
                    "patient_phone": "555-777-8888",
                },
                timeout=5,
            )
            self.assertEqual(feb_book.status_code, 200)
            feb_booked_date = feb_book.json()["appointment"]["slot_date"]
            self.assertTrue(feb_booked_date.startswith("2027-02"))

            feb_cal_after = requests.get(
                f"{base}/api/calendar", params={"month": "2027-02", "date": feb_booked_date}, timeout=5
            ).json()
            self.assertGreaterEqual(feb_cal_after["summary"]["booked_appointments"], 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_art_datalake_primary_store_end_to_end(self) -> None:
        """Verify 100% ART Datalake primary storage (no SQLite file created) using a mock ART Datalake API."""
        import json
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import uuid
        from app import art_client, store

        collections_db: dict[str, dict] = {}
        records_db: dict[str, list[dict]] = {}

        class MockArtHandler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def _json(self, code: int, body: dict):
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self) -> dict:
                n = int(self.headers.get("Content-Length", "0") or 0)
                return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/api/Shadow/datalake/v1/collections":
                    self._json(200, {"status": 200, "data": list(collections_db.values())})
                    return
                if path.endswith("/records"):
                    col_id = path.split("/")[-2]
                    rows = records_db.get(col_id, [])
                    self._json(200, {"status": 200, "data": rows, "meta": {"page": 1, "total": len(rows), "total_pages": 1}})
                    return
                if path.endswith("/playground"):
                    self._json(200, {"data": {"available": True}})
                    return
                self._json(404, {"detail": path})

            def do_POST(self):
                path = self.path.split("?")[0]
                body = self._body()
                if path == "/api/Shadow/datalake/v1/collections":
                    cid = str(uuid.uuid4())
                    col = {"id": cid, "name": body["name"], "description": body.get("description", ""), "revision": 1, "columns": []}
                    collections_db[cid] = col
                    records_db[cid] = []
                    self._json(201, {"status": 201, "data": col})
                    return
                if path.endswith("/columns"):
                    cid = path.split("/")[-2]
                    col = collections_db[cid]
                    assert body["expected_revision"] == col["revision"]
                    col["columns"].append(body)
                    col["revision"] += 1
                    self._json(201, {"status": 201, "data": col})
                    return
                if path.endswith("/records"):
                    cid = path.split("/")[-2]
                    rec = {"id": str(uuid.uuid4()), "collection_id": cid, "revision": 1, "data": body["data"]}
                    records_db[cid].append(rec)
                    self._json(201, {"status": 201, "data": rec})
                    return
                self._json(404, {"detail": path})

            def do_PUT(self):
                path = self.path.split("?")[0]
                body = self._body()
                parts = path.split("/")
                cid, rid = parts[-3], parts[-1]
                for rec in records_db[cid]:
                    if rec["id"] == rid:
                        if body["expected_revision"] != rec["revision"]:
                            self._json(409, {"detail": "revision mismatch"})
                            return
                        rec["data"] = body["data"]
                        rec["revision"] += 1
                        self._json(200, {"status": 200, "data": rec})
                        return
                self._json(404, {"detail": rid})

        mock_art = ThreadingHTTPServer(("127.0.0.1", 0), MockArtHandler)
        art_port = mock_art.server_address[1]
        t = threading.Thread(target=mock_art.serve_forever, daemon=True)
        t.start()

        orig_url = config.settings.art_base_url
        orig_key = config.settings.art_api_key
        sqlite_unused_path = Path(self.tmp_dir.name) / "must_not_exist.db"
        config.settings.database_path = str(sqlite_unused_path)
        config.settings.art_base_url = f"http://127.0.0.1:{art_port}"
        config.settings.art_api_key = "test-art-api-key"
        art_client.art_client.invalidate_cache()
        store.datalake_store.reset_bootstrap_flag()

        try:
            self.assertEqual(store.get_store().backend_name, "art_datalake")
            r1 = asyncio.run(
                receptionist_engine.handle_chat_turn(
                    session_id="dl-sess-1",
                    user_message="I need an ECG tomorrow morning",
                )
            )
            self.assertEqual(r1.intent, "propose_slots")
            self.assertGreater(len(r1.slots), 0)

            r2 = asyncio.run(
                receptionist_engine.handle_chat_turn(
                    session_id="dl-sess-1",
                    user_message="Option 1 please, my name is Maya Verma, phone 555-7788",
                )
            )
            self.assertEqual(r2.intent, "booking_confirmed")
            self.assertIsNotNone(r2.appointment)
            col_names = {c["name"] for c in collections_db.values()}
            self.assertEqual(len(col_names), 10)
            self.assertIn("hospital_appointments", col_names)
            self.assertIn("hospital_chat_messages", col_names)
            self.assertFalse(sqlite_unused_path.exists())
        finally:
            config.settings.art_base_url = orig_url
            config.settings.art_api_key = orig_key
            art_client.art_client.invalidate_cache()
            store.datalake_store.reset_bootstrap_flag()
            mock_art.shutdown()
            mock_art.server_close()

    def test_project_api_key_enforcement(self) -> None:
        config.settings.project_api_key = "hv_live_test_secret_123"
        server = create_server(host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            # Public health & WhatsApp verification stay reachable without PROJECT_API_KEY
            self.assertEqual(requests.get(f"{base}/api/health", timeout=5).status_code, 200)
            self.assertEqual(
                requests.get(
                    f"{base}/api/whatsapp/webhook",
                    params={
                        "hub.mode": "subscribe",
                        "hub.verify_token": config.settings.whatsapp_verify_token,
                        "hub.challenge": "ok-wa",
                    },
                    timeout=5,
                ).status_code,
                200,
            )

            # Protected APIs reject missing or wrong keys
            self.assertEqual(requests.get(f"{base}/api/slots", timeout=5).status_code, 401)
            self.assertEqual(
                requests.get(f"{base}/api/slots", headers={"x-api-key": "wrong"}, timeout=5).status_code,
                401,
            )
            self.assertEqual(
                requests.post(
                    f"{base}/api/chat",
                    json={"session_id": "s1", "message": "hi"},
                    timeout=5,
                ).status_code,
                401,
            )

            # Valid x-api-key and Bearer tokens succeed
            r_xkey = requests.get(
                f"{base}/api/slots?limit=5",
                headers={"x-api-key": "hv_live_test_secret_123"},
                timeout=5,
            )
            self.assertEqual(r_xkey.status_code, 200)
            self.assertGreater(len(r_xkey.json()), 0)

            r_bearer = requests.post(
                f"{base}/api/chat",
                headers={"Authorization": "Bearer hv_live_test_secret_123"},
                json={"session_id": "auth-sess", "message": "hello"},
                timeout=5,
            )
            self.assertEqual(r_bearer.status_code, 200)
        finally:
            config.settings.project_api_key = ""
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
