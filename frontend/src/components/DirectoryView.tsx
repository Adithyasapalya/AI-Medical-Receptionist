import React, { useEffect, useState } from "react";
import { Calendar, Clock, Languages, MapPin, ShieldAlert, UserRound } from "lucide-react";
import { api } from "../api";
import type { Doctor, SlotOption, Treatment } from "../types";

interface Props {
  onBookInChat: (prompt: string) => void;
}

export const DirectoryView: React.FC<Props> = ({ onBookInChat }) => {
  const [departments, setDepartments] = useState<string[]>([]);
  const [treatments, setTreatments] = useState<Treatment[]>([]);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [slots, setSlots] = useState<SlotOption[]>([]);
  const [selectedDept, setSelectedDept] = useState<string>("");
  const [timeOfDay, setTimeOfDay] = useState<string>("");

  useEffect(() => {
    api.getCatalog().then((cat) => {
      setDepartments(cat.departments);
      setTreatments(cat.treatments);
      setDoctors(cat.doctors);
    });
  }, []);

  useEffect(() => {
    api
      .getSlots({
        department: selectedDept || undefined,
        time_of_day: timeOfDay || undefined,
        limit: "24",
      })
      .then(setSlots);
  }, [selectedDept, timeOfDay]);

  const filteredDoctors = selectedDept
    ? doctors.filter((d) => d.department === selectedDept)
    : doctors;
  const filteredTreatments = selectedDept
    ? treatments.filter((t) => t.department === selectedDept)
    : treatments;

  return (
    <div className="space-y-6">
      {/* Department & Time Filters */}
      <div className="rounded-2xl bg-white border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3 shadow-2xs">
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setSelectedDept("")}
            className={`rounded-full px-3 py-1.5 text-xs font-medium cursor-pointer ${
              !selectedDept
                ? "bg-teal-700 text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            All Departments ({departments.length})
          </button>
          {departments.map((dept) => (
            <button
              key={dept}
              onClick={() => setSelectedDept(dept)}
              className={`rounded-full px-3 py-1.5 text-xs font-medium cursor-pointer ${
                selectedDept === dept
                  ? "bg-teal-700 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {dept}
            </button>
          ))}
        </div>

        <select
          value={timeOfDay}
          onChange={(e) => setTimeOfDay(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
        >
          <option value="">Any Time of Day</option>
          <option value="morning">Morning (Before 12:00 PM)</option>
          <option value="afternoon">Afternoon (12:00 – 5:00 PM)</option>
          <option value="evening">Evening (5:00 PM+)</option>
        </select>
      </div>

      {/* Live Bookable Slots */}
      <div className="rounded-2xl bg-white border border-slate-200 p-5 shadow-2xs">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold text-slate-900 flex items-center gap-2">
            <Calendar className="h-4 w-4 text-teal-700" />
            Live Available Slots ({slots.length})
          </h3>
          <span className="text-xs text-slate-500">Click any slot to hand off directly to Lily in Chat</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {slots.map((s) => (
            <div
              key={s.slot_id}
              className="rounded-xl border border-slate-200 p-3.5 text-xs hover:border-teal-500 transition flex flex-col justify-between bg-slate-50/50"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900">{s.treatment_label}</span>
                  <span className="font-mono text-[11px] text-slate-500">{s.slot_id}</span>
                </div>
                <div className="text-teal-800 font-medium mt-0.5">{s.doctor_name}</div>
                <div className="mt-2 flex items-center gap-1.5 text-slate-600">
                  <Clock className="h-3.5 w-3.5 text-slate-400" />
                  {s.slot_date} · {s.start_time}–{s.end_time}
                </div>
                <div className="mt-1 flex items-center gap-1.5 text-slate-600">
                  <MapPin className="h-3.5 w-3.5 text-slate-400" />
                  {s.campus.replace("Harborview Medical Center — ", "")} · {s.room}
                </div>
              </div>
              <button
                onClick={() =>
                  onBookInChat(`I'd like to book ${s.slot_id} (${s.treatment_label} with ${s.doctor_name} on ${s.slot_date} at ${s.start_time})`)
                }
                className="mt-3 w-full rounded-lg bg-teal-700 py-1.5 font-medium text-white hover:bg-teal-800 cursor-pointer"
              >
                Book in Chat
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Doctors & Treatments Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl bg-white border border-slate-200 p-5 shadow-2xs">
          <h3 className="font-semibold text-slate-900 mb-3 flex items-center gap-2">
            <UserRound className="h-4 w-4 text-teal-700" />
            Hospital Specialists ({filteredDoctors.length})
          </h3>
          <div className="space-y-3">
            {filteredDoctors.map((d) => (
              <div key={d.doctor_id} className="rounded-xl border border-slate-200 p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900 text-sm">{d.name}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 font-medium text-[11px] ${
                      d.status_tone === "delayed" || d.status_tone === "busy"
                        ? "bg-amber-100 text-amber-800"
                        : d.status_tone === "off"
                        ? "bg-slate-200 text-slate-700"
                        : "bg-emerald-100 text-emerald-800"
                    }`}
                  >
                    {d.live_status || "Available"}
                  </span>
                </div>
                <div className="text-teal-700 font-medium mt-0.5">
                  {d.department} · {d.specialty}
                </div>
                <p className="text-slate-600 mt-1">{d.bio}</p>
                <div className="mt-2 flex flex-wrap gap-3 text-slate-500">
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="h-3.5 w-3.5" /> {d.room}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Languages className="h-3.5 w-3.5" /> {d.languages}
                  </span>
                </div>
                <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
                  <span>
                    Today: <strong>{d.booked_today ?? 0}</strong> booked · <strong>{d.free_today ?? 0}</strong> empty slots
                  </span>
                  <span>
                    Next open: <strong className="text-teal-800">{d.next_available || "Check Calendar"}</strong>
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl bg-white border border-slate-200 p-5 shadow-2xs">
          <h3 className="font-semibold text-slate-900 mb-3">
            Treatments & Preparation Guide ({filteredTreatments.length})
          </h3>
          <div className="space-y-3">
            {filteredTreatments.map((t) => (
              <div key={t.treatment_id} className="rounded-xl border border-slate-200 p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900 text-sm">{t.label}</span>
                  <span className="font-medium text-teal-800">
                    {t.duration_min} min · {t.fee_estimate}
                  </span>
                </div>
                <div className="text-slate-500 mt-0.5">{t.department}</div>
                <div className="mt-1.5 text-slate-700 bg-slate-50 rounded-lg p-2 border border-slate-100">
                  <strong>Prep:</strong> {t.prep_note}
                </div>
                {t.requires_approval && (
                  <div className="mt-1.5 inline-flex items-center gap-1 text-amber-700 font-medium">
                    <ShieldAlert className="h-3.5 w-3.5" />
                    Requires front-desk staff approval before final confirmation
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
