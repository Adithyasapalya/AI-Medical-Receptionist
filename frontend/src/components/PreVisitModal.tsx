import React, { useState } from "react";
import { CheckCircle2, ClipboardList, X } from "lucide-react";
import { api } from "../api";
import type { AppointmentCard } from "../types";

interface Props {
  appointment: AppointmentCard;
  onClose: () => void;
  onCompleted: (updated: AppointmentCard) => void;
}

export const PreVisitModal: React.FC<Props> = ({ appointment, onClose, onCompleted }) => {
  const [allergies, setAllergies] = useState("None reported");
  const [medications, setMedications] = useState("None reported");
  const [hasMetalImplants, setHasMetalImplants] = useState(false);
  const [fastingConfirmed, setFastingConfirmed] = useState(false);
  const [insurance, setInsurance] = useState("Standard PPO / Self-Pay");
  const [emergencyContact, setEmergencyContact] = useState("");
  const [consentSigned, setConsentSigned] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      const res = await api.submitPrevisit({
        appointment_ref: appointment.appointment_ref,
        allergies,
        current_medications: medications,
        has_metal_implants: hasMetalImplants,
        fasting_confirmed: fastingConfirmed,
        consent_signed: consentSigned,
        insurance_provider: insurance,
        emergency_contact: emergencyContact,
      });
      onCompleted(res.appointment);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit intake");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        <div className="flex items-center justify-between bg-teal-700 px-6 py-4 text-white">
          <div className="flex items-center gap-2.5">
            <ClipboardList className="h-5 w-5" />
            <div>
              <h3 className="font-semibold text-base">Pre-Visit Intake & Consent</h3>
              <p className="text-xs text-teal-100">
                {appointment.appointment_ref} · {appointment.treatment_label} ({appointment.slot_date} {appointment.start_time})
              </p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 hover:bg-teal-600 cursor-pointer">
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4 text-sm">
          <div className="rounded-xl bg-teal-50 border border-teal-200 p-3 text-teal-900 text-xs">
            <strong>Preparation Reminder:</strong> {appointment.prep_note}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700 mb-1">Known Allergies</label>
              <input
                value={allergies}
                onChange={(e) => setAllergies(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-teal-600 focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700 mb-1">Insurance / Payment</label>
              <input
                value={insurance}
                onChange={(e) => setInsurance(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-teal-600 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block font-medium text-slate-700 mb-1">Current Medications</label>
            <input
              value={medications}
              onChange={(e) => setMedications(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-teal-600 focus:outline-none"
            />
          </div>

          <div>
            <label className="block font-medium text-slate-700 mb-1">Emergency Contact (Name & Phone)</label>
            <input
              value={emergencyContact}
              onChange={(e) => setEmergencyContact(e.target.value)}
              placeholder="e.g., Rohan Sharma · 555-0144"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 focus:border-teal-600 focus:outline-none"
            />
          </div>

          <div className="space-y-2 pt-1">
            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={hasMetalImplants}
                onChange={(e) => setHasMetalImplants(e.target.checked)}
                className="rounded border-slate-300 text-teal-600"
              />
              <span>I have a pacemaker, metallic implant, or surgical clip (important for MRI/ECG)</span>
            </label>
            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={fastingConfirmed}
                onChange={(e) => setFastingConfirmed(e.target.checked)}
                className="rounded border-slate-300 text-teal-600"
              />
              <span>I have reviewed the fasting / pre-visit preparation instructions</span>
            </label>
            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={consentSigned}
                onChange={(e) => setConsentSigned(e.target.checked)}
                required
                className="rounded border-slate-300 text-teal-600"
              />
              <span className="font-medium">I consent to outpatient registration & skip-the-line check-in</span>
            </label>
          </div>

          {error && <p className="text-red-600 text-xs font-medium">{error}</p>}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 px-4 py-2 text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 font-medium text-white hover:bg-teal-800 disabled:opacity-50 cursor-pointer"
            >
              <CheckCircle2 className="h-4 w-4" />
              {submitting ? "Submitting..." : "Complete Intake"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
