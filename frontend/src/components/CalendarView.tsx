import React, { useEffect, useState } from "react";
import { CalendarDays, ExternalLink, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { CalendarResponse } from "../types";

interface Props {
  onBookSlotInChat: (prompt: string) => void;
  onInspectAppointment: (appointmentRef: string) => void;
}

const WEEKDAY_HEADERS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

function formatLongDayLabel(dateStr: string): string {
  const dt = new Date(`${dateStr}T00:00:00`);
  return dt.toLocaleDateString(undefined, {
    weekday: "long",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export const CalendarView: React.FC<Props> = ({ onBookSlotInChat, onInspectAppointment }) => {
  const [data, setData] = useState<CalendarResponse | null>(null);
  const [query, setQuery] = useState<{
    month?: string;
    date?: string;
    department: string;
    campus: string;
  }>({
    department: "",
    campus: "",
  });
  const [departments, setDepartments] = useState<string[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshTick, setRefreshTick] = useState<number>(0);

  useEffect(() => {
    api.getCatalog().then((cat) => setDepartments(cat.departments));
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getCalendar({
        date: query.date,
        month: query.month,
        department: query.department || undefined,
        campus: query.campus || undefined,
      })
      .then((res) => {
        if (active) setData(res);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [query, refreshTick]);

  const currentMonth = query.month || data?.selected_month || "2026-12";
  const [yearNumStr, monthNumStr] = currentMonth.split("-");
  const activeYear = Number(yearNumStr) || 2026;
  const activeMonthNum = Number(monthNumStr) || 12;
  const selectableYears = Array.from({ length: 5 }, (_, i) => activeYear - 1 + i);

  const leadingBlanks = data?.leading_blanks ?? 0;
  const totalGridCells = leadingBlanks + (data?.calendar_days?.length ?? 0);
  const trailingBlanks = totalGridCells % 7 === 0 ? 0 : 7 - (totalGridCells % 7);

  return (
    <div className="space-y-5">
      {/* Header & Google Calendar Connector Status */}
      <div className="rounded-2xl bg-white border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3 shadow-2xs">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-xl bg-teal-700 text-white flex items-center justify-center">
            <CalendarDays className="h-5 w-5" />
          </div>
          <div>
            <h2 className="font-semibold text-slate-900 text-base">Doctor Schedule & Slot Calendar</h2>
            <p className="text-xs text-slate-500">
              Browse any month and click any day to inspect doctor availability, empty slots, and bookings
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {data?.google_calendar && (
            <span
              title={data.google_calendar.note}
              className={`rounded-full px-3 py-1 text-xs font-medium border ${
                data.google_calendar.connector_active
                  ? "bg-emerald-50 border-emerald-300 text-emerald-800"
                  : data.google_calendar.provider_available
                  ? "bg-blue-50 border-blue-200 text-blue-800"
                  : "bg-slate-100 border-slate-200 text-slate-700"
              }`}
            >
              {data.google_calendar.connector_active
                ? "Google Calendar ART Connector Active"
                : data.google_calendar.provider_available
                ? "Google Calendar Ready (.ics & Quick-Add Active)"
                : "Calendar Export Active"}
            </span>
          )}
          <button
            onClick={() => setRefreshTick((n) => n + 1)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Google Calendar-Style Monthly Grid Card */}
      <div className="rounded-2xl bg-white border border-slate-200 shadow-2xs overflow-hidden">
        {/* Google Calendar Top Toolbar */}
        <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 bg-white">
          <div className="flex items-center gap-2">
            {/* Direct Month & Year Picker */}
            <select
              aria-label="Select month"
              value={activeMonthNum}
              onChange={(e) => {
                const nextMonth = `${activeYear}-${String(Number(e.target.value)).padStart(2, "0")}`;
                setQuery((q) => ({ ...q, month: nextMonth, date: undefined }));
              }}
              className="rounded-lg border border-slate-200 hover:border-slate-300 focus:border-teal-600 px-3 py-1.5 text-sm font-semibold text-slate-900 bg-white cursor-pointer focus:outline-none"
            >
              {MONTH_NAMES.map((label, idx) => (
                <option key={label} value={idx + 1}>
                  {label}
                </option>
              ))}
            </select>

            <select
              aria-label="Select year"
              value={activeYear}
              onChange={(e) => {
                const nextMonth = `${e.target.value}-${String(activeMonthNum).padStart(2, "0")}`;
                setQuery((q) => ({ ...q, month: nextMonth, date: undefined }));
              }}
              className="rounded-lg border border-slate-200 hover:border-slate-300 focus:border-teal-600 px-3 py-1.5 text-sm font-semibold text-slate-900 bg-white cursor-pointer focus:outline-none"
            >
              {selectableYears.map((yr) => (
                <option key={yr} value={yr}>
                  {yr}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Filter by department"
              value={query.department}
              onChange={(e) => setQuery((q) => ({ ...q, department: e.target.value }))}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
            >
              <option value="">All Departments</option>
              {departments.map((dept) => (
                <option key={dept} value={dept}>
                  {dept}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by campus"
              value={query.campus}
              onChange={(e) => setQuery((q) => ({ ...q, campus: e.target.value }))}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
            >
              <option value="">All Campuses</option>
              <option value="Main Campus">Main Campus (Waterfront)</option>
              <option value="Northside">Northside Specialty Annex</option>
            </select>
          </div>
        </div>

        {/* 7-Column Weekday Header */}
        <div className="grid grid-cols-7 border-b border-slate-200 bg-slate-50/70">
          {WEEKDAY_HEADERS.map((day) => (
            <div
              key={day}
              className={`py-2 text-center text-[11px] font-semibold uppercase tracking-wide border-r last:border-r-0 border-slate-200 ${
                day === "Sun" ? "text-slate-400" : "text-slate-500"
              }`}
            >
              {day}
            </div>
          ))}
        </div>

        {/* Full Month Grid */}
        <div className="grid grid-cols-7">
          {Array.from({ length: leadingBlanks }).map((_, idx) => (
            <div
              key={`lead-${idx}`}
              className="min-h-[104px] bg-slate-50/50 border-r border-b border-slate-200"
            />
          ))}

          {(data?.calendar_days || []).map((day) => {
            const isSelected = day.date === data?.selected_date;
            return (
              <div
                key={day.date}
                role="button"
                tabIndex={0}
                onClick={() =>
                  setQuery((q) => ({
                    ...q,
                    month: currentMonth,
                    date: day.date,
                  }))
                }
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setQuery((q) => ({ ...q, month: currentMonth, date: day.date }));
                  }
                }}
                className={`min-h-[104px] p-1.5 border-r border-b border-slate-200 text-left transition flex flex-col justify-between cursor-pointer select-none ${
                  isSelected
                    ? "bg-teal-50/70 ring-2 ring-inset ring-teal-600"
                    : day.is_sunday
                    ? "bg-slate-50/80 hover:bg-slate-100/70"
                    : "bg-white hover:bg-slate-50"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-1 mb-1">
                    <span
                      className={`h-6 w-6 rounded-full flex items-center justify-center text-xs font-semibold ${
                        day.is_today
                          ? "bg-blue-600 text-white"
                          : isSelected
                          ? "bg-teal-700 text-white"
                          : day.is_sunday || day.is_past
                          ? "text-slate-400"
                          : "text-slate-800"
                      }`}
                    >
                      {day.day_num}
                    </span>

                    {day.is_sunday ? (
                      <span className="text-[10px] font-medium text-slate-400 px-1">Closed</span>
                    ) : (
                      <span className="text-[10px] font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-full px-1.5 py-0.5">
                        {day.free_count} free
                      </span>
                    )}
                  </div>

                  {/* Booked Event Chips (Google Calendar pill style) */}
                  <div className="space-y-1">
                    {day.appointments.map((ev) => {
                      const isPending = ev.status === "pending_approval";
                      const isDone = ev.status === "completed";
                      return (
                        <button
                          key={ev.appointment_ref}
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onInspectAppointment(ev.appointment_ref);
                          }}
                          title={`${ev.start_time} · ${ev.patient_name} (${ev.treatment_label})`}
                          className={`w-full text-left truncate rounded-sm px-1.5 py-0.5 text-[10px] font-medium border-l-2 cursor-pointer transition ${
                            isPending
                              ? "bg-amber-100/90 text-amber-950 border-amber-500 hover:bg-amber-200"
                              : isDone
                              ? "bg-slate-100 text-slate-500 border-slate-400 line-through"
                              : "bg-indigo-100/90 text-indigo-950 border-indigo-600 hover:bg-indigo-200"
                          }`}
                        >
                          <span className="font-semibold">{ev.start_time}</span> {ev.patient_name}
                        </button>
                      );
                    })}

                    {day.more_appointments_count > 0 && (
                      <div className="text-[10px] font-semibold text-slate-600 px-1">
                        +{day.more_appointments_count} more
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}

          {Array.from({ length: trailingBlanks }).map((_, idx) => (
            <div
              key={`trail-${idx}`}
              className="min-h-[104px] bg-slate-50/50 border-r border-b border-slate-200"
            />
          ))}
        </div>
      </div>

      {/* Selected Day Strip + Legend */}
      {data && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Hourly Doctor Schedule — {formatLongDayLabel(data.selected_date)}
              </h3>
              <p className="text-xs text-slate-500">
                Click any green empty slot to book a patient directly with Lily, or Manage on an appointment
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs bg-emerald-500" /> Empty Slot (Click to Book)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs bg-indigo-600" /> Existing Appointment
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs bg-amber-500" /> Pending Approval
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-4">
              <div className="text-xs text-emerald-800 font-medium">
                Empty Slots ({data.selected_date})
              </div>
              <div className="text-2xl font-bold text-emerald-950 mt-1">
                {data.summary.empty_slots}
              </div>
            </div>
            <div className="rounded-2xl bg-indigo-50 border border-indigo-200 p-4">
              <div className="text-xs text-indigo-800 font-medium">Existing Appointments</div>
              <div className="text-2xl font-bold text-indigo-950 mt-1">
                {data.summary.booked_appointments}
              </div>
            </div>
            <div className="rounded-2xl bg-amber-50 border border-amber-200 p-4">
              <div className="text-xs text-amber-800 font-medium">Pending Staff Approval</div>
              <div className="text-2xl font-bold text-amber-950 mt-1">
                {data.summary.pending_approval}
              </div>
            </div>
            <div className="rounded-2xl bg-white border border-slate-200 p-4">
              <div className="text-xs text-slate-500 font-medium">Doctors Displayed</div>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {data.summary.doctors_count}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Hourly Doctor Matrix */}
      <div className="rounded-2xl bg-white border border-slate-200 shadow-2xs overflow-x-auto">
        {data && data.time_hours.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Hospital outpatient clinics are closed on Sundays ({data.selected_date}). Select Monday–Saturday to view hourly slots.
          </div>
        ) : (
          <table className="w-full text-left text-xs border-collapse min-w-[980px]">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-slate-600">
                <th className="p-3.5 font-semibold sticky left-0 bg-slate-50 z-10 min-w-[230px] border-r border-slate-200">
                  Doctor & Live Activity
                </th>
                {(data?.time_hours || []).map((hm) => (
                  <th
                    key={hm}
                    className="p-3 font-semibold text-center min-w-[128px] border-r border-slate-100"
                  >
                    {hm}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {(data?.doctors || []).map((doc) => (
                <tr key={doc.doctor_id} className="hover:bg-slate-50/40">
                  <td className="p-3.5 sticky left-0 bg-white z-10 border-r border-slate-200 align-top">
                    <div className="font-semibold text-slate-900 text-sm">{doc.name}</div>
                    <div className="text-teal-700 font-medium">{doc.department}</div>
                    <div className="text-[11px] text-slate-500 mt-0.5">{doc.room}</div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          doc.status_tone === "delayed" || doc.status_tone === "busy"
                            ? "bg-amber-100 text-amber-800"
                            : doc.status_tone === "off"
                            ? "bg-slate-200 text-slate-700"
                            : "bg-emerald-100 text-emerald-800"
                        }`}
                      >
                        {doc.live_status}
                      </span>
                    </div>
                    <div className="mt-1.5 text-[11px] text-slate-600">
                      <strong>{doc.free_count}</strong> empty · <strong>{doc.booked_count}</strong> booked
                    </div>
                  </td>

                  {(data?.time_hours || []).map((hm) => {
                    const cell = doc.cells[hm];
                    if (!cell) {
                      return (
                        <td
                          key={hm}
                          className="p-2 text-center text-slate-300 border-r border-slate-100"
                        >
                          —
                        </td>
                      );
                    }

                    if (cell.status === "available") {
                      return (
                        <td key={hm} className="p-1.5 border-r border-slate-100 align-top">
                          <button
                            onClick={() =>
                              onBookSlotInChat(
                                `I'd like to book ${cell.slot_id} (${cell.treatment_label} with ${doc.name} on ${data?.selected_date} at ${cell.start_time})`
                              )
                            }
                            className="w-full h-full text-left rounded-lg border border-emerald-200 bg-emerald-50/70 hover:bg-emerald-100 p-2 transition cursor-pointer space-y-1"
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold text-emerald-950 text-[11px]">
                                Empty
                              </span>
                              <span className="font-mono text-[10px] text-emerald-700">
                                {cell.slot_id}
                              </span>
                            </div>
                            <div className="text-[11px] text-slate-700 line-clamp-2 leading-tight">
                              {cell.treatment_label}
                            </div>
                            <div className="text-[10px] font-medium text-emerald-800">
                              {cell.existing_before_count} appt
                              {cell.existing_before_count === 1 ? "" : "s"} before
                            </div>
                          </button>
                        </td>
                      );
                    }

                    if (cell.status === "completed") {
                      return (
                        <td key={hm} className="p-1.5 border-r border-slate-100 align-top">
                          <div className="rounded-lg border border-slate-200 bg-slate-100/80 p-2 space-y-1 opacity-75">
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold text-[11px] text-slate-600">
                                Done
                              </span>
                              <span className="font-mono text-[10px] text-slate-500">
                                {cell.appointment?.appointment_ref}
                              </span>
                            </div>
                            <div className="text-[11px] text-slate-600 truncate">
                              {cell.appointment?.patient_name}
                            </div>
                            <div className="text-[10px] text-slate-500 truncate">
                              {cell.treatment_label}
                            </div>
                          </div>
                        </td>
                      );
                    }

                    const isPending = cell.status === "pending_approval";
                    return (
                      <td key={hm} className="p-1.5 border-r border-slate-100 align-top">
                        <div
                          className={`rounded-lg border p-2 space-y-1 ${
                            isPending
                              ? "border-amber-300 bg-amber-50"
                              : "border-indigo-200 bg-indigo-50"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span
                              className={`font-semibold text-[11px] ${
                                isPending ? "text-amber-900" : "text-indigo-900"
                              }`}
                            >
                              {isPending ? "Pending" : "Booked"}
                            </span>
                            <span className="font-mono text-[10px] text-slate-600">
                              {cell.appointment?.appointment_ref}
                            </span>
                          </div>
                          <div className="text-[11px] font-medium text-slate-900 truncate">
                            {cell.appointment?.patient_name}
                          </div>
                          <div className="text-[10px] text-slate-600 truncate">
                            {cell.treatment_label}
                          </div>
                          <div className="flex items-center gap-2 pt-0.5">
                            {cell.appointment && (
                              <button
                                onClick={() =>
                                  onInspectAppointment(cell.appointment!.appointment_ref)
                                }
                                className="text-[10px] font-semibold text-teal-800 hover:underline cursor-pointer"
                              >
                                Manage
                              </button>
                            )}
                            {cell.appointment?.google_calendar_url && (
                              <a
                                href={cell.appointment.google_calendar_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-0.5 text-[10px] text-indigo-700 hover:underline ml-auto"
                              >
                                GCal <ExternalLink className="h-2.5 w-2.5" />
                              </a>
                            )}
                          </div>
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
