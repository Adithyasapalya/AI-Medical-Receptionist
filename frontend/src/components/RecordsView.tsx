import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Download,
  FileSpreadsheet,
  History,
  RefreshCw,
  Search,
  UserRound,
  X,
} from "lucide-react";
import { api } from "../api";
import type { PatientHistoryResponse, PatientRecordsResponse } from "../types";

function addDays(isoDate: string, delta: number): string {
  const dt = new Date(`${isoDate}T00:00:00`);
  dt.setDate(dt.getDate() + delta);
  return dt.toISOString().slice(0, 10);
}

function addMonths(ym: string, delta: number): string {
  const [y, m] = ym.split("-").map(Number);
  const dt = new Date(y, m - 1 + delta, 1);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
}

export const RecordsView: React.FC = () => {
  const todayIso = new Date().toISOString().slice(0, 10);
  const currentYm = todayIso.slice(0, 7);

  const [period, setPeriod] = useState<"week" | "day" | "month">("week");
  const [selectedDate, setSelectedDate] = useState<string>(todayIso);
  const [selectedMonth, setSelectedMonth] = useState<string>(currentYm);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [department, setDepartment] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [departments, setDepartments] = useState<string[]>([]);
  const [data, setData] = useState<PatientRecordsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [patientHistory, setPatientHistory] = useState<PatientHistoryResponse | null>(null);
  const [activeVisitRef, setActiveVisitRef] = useState<string>("");
  const [historyLoading, setHistoryLoading] = useState<boolean>(false);
  const [historyError, setHistoryError] = useState<string>("");

  const openPatientRecord = async (patientRef: string, appointmentRef: string) => {
    setHistoryLoading(true);
    setHistoryError("");
    try {
      const hist = await api.getPatientHistory(patientRef, appointmentRef);
      setPatientHistory(hist);
      setActiveVisitRef(hist.selected_appointment_ref);
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Failed to load patient history");
    } finally {
      setHistoryLoading(false);
    }
  };

  const loadRecords = async () => {
    setLoading(true);
    try {
      const res = await api.getRecords({
        period,
        date: selectedDate,
        month: selectedMonth,
        status: statusFilter,
        department: department || undefined,
        q: search.trim() || undefined,
      });
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getCatalog().then((cat) => setDepartments(cat.departments));
  }, []);

  useEffect(() => {
    loadRecords();
  }, [period, selectedDate, selectedMonth, statusFilter, department]);

  const handleExportCsv = () => {
    if (!data || data.records.length === 0) return;
    const headers = [
      "Appointment Ref",
      "Patient Ref",
      "Patient Name",
      "Phone",
      "Date",
      "Start",
      "End",
      "Department",
      "Treatment",
      "Doctor",
      "Campus",
      "Room",
      "Status",
      "Pre-Visit Completed",
      "Notes",
    ];
    const escape = (val: string | boolean) => `"${String(val).replace(/"/g, '""')}"`;
    const rows = data.records.map((r) =>
      [
        r.appointment_ref,
        r.patient_ref,
        r.patient_name,
        r.patient_phone,
        r.slot_date,
        r.start_time,
        r.end_time,
        r.department,
        r.treatment_label,
        r.doctor_name,
        r.campus,
        r.room,
        r.status,
        r.previsit_completed ? "Yes" : "No",
        r.notes || "",
      ]
        .map(escape)
        .join(",")
    );
    const csv = [headers.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `harborview-records-${data.period}-${data.range_start}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const maxDayTotal = Math.max(1, ...(data?.daily_breakdown.map((d) => d.total) || [1]));

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="rounded-2xl bg-white border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3 shadow-2xs">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-xl bg-teal-700 text-white flex items-center justify-center">
            <FileSpreadsheet className="h-5 w-5" />
          </div>
          <div>
            <h2 className="font-semibold text-slate-900 text-base">Patient Appointment Records</h2>
            <p className="text-xs text-slate-500">
              Complete history across Today, Weekly, Last Week, and Monthly breakdowns
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!data || data.records.length === 0}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
          >
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={loadRecords}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Quick Overview Strip: Today · This Week · Last Week · This Month */}
      {data && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <button
            type="button"
            onClick={() => {
              setPeriod("day");
              setSelectedDate(todayIso);
            }}
            className="text-left rounded-2xl bg-white border border-slate-200 p-4 hover:border-teal-400 transition cursor-pointer"
          >
            <div className="text-xs text-slate-500">Today&apos;s Appointments</div>
            <div className="text-2xl font-bold text-slate-900 mt-1">{data.overview.today}</div>
            <div className="text-[11px] text-teal-700 font-medium mt-1">Click for Daily Today</div>
          </button>

          <button
            type="button"
            onClick={() => {
              setPeriod("week");
              setSelectedDate(todayIso);
            }}
            className="text-left rounded-2xl bg-teal-50/70 border border-teal-200 p-4 hover:border-teal-400 transition cursor-pointer"
          >
            <div className="text-xs text-teal-800 font-medium">This Week</div>
            <div className="text-2xl font-bold text-teal-950 mt-1">{data.overview.this_week}</div>
            <div className="text-[11px] text-teal-700 mt-1">Default Weekly Schedule</div>
          </button>

          <button
            type="button"
            onClick={() => {
              setPeriod("week");
              setSelectedDate(addDays(todayIso, -7));
            }}
            className="text-left rounded-2xl bg-indigo-50/70 border border-indigo-200 p-4 hover:border-indigo-400 transition cursor-pointer"
          >
            <div className="text-xs text-indigo-800 font-medium">Last Week</div>
            <div className="text-2xl font-bold text-indigo-950 mt-1">{data.overview.last_week}</div>
            <div className="text-[11px] text-indigo-700 mt-1">Click to inspect Last Week</div>
          </button>

          <button
            type="button"
            onClick={() => {
              setPeriod("month");
              setSelectedMonth(currentYm);
            }}
            className="text-left rounded-2xl bg-amber-50/70 border border-amber-200 p-4 hover:border-amber-400 transition cursor-pointer"
          >
            <div className="text-xs text-amber-800 font-medium">This Month</div>
            <div className="text-2xl font-bold text-amber-950 mt-1">{data.overview.this_month}</div>
            <div className="text-[11px] text-amber-800 mt-1">Click for Monthly view</div>
          </button>
        </div>
      )}

      {/* Period Mode Controls (Week / Day / Month) + Search & Filters */}
      <div className="rounded-2xl bg-white border border-slate-200 p-4 space-y-3 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Mode Tabs */}
          <div className="inline-flex rounded-xl bg-slate-100 p-1 text-xs">
            {(["week", "day", "month"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setPeriod(mode)}
                className={`rounded-lg px-3.5 py-1.5 font-medium capitalize transition cursor-pointer ${
                  period === mode ? "bg-white text-teal-800 shadow-2xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {mode === "week" ? "Weekly" : mode === "day" ? "Daily" : "Monthly"}
              </button>
            ))}
          </div>

          {/* Date/Period Navigation */}
          <div className="flex items-center gap-2 text-xs">
            {period === "week" && (
              <>
                <button
                  type="button"
                  aria-label="Previous week"
                  onClick={() => setSelectedDate(addDays(selectedDate, -7))}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 p-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <span className="font-semibold text-slate-800 px-2">
                  {data?.period_label || selectedDate}
                </span>
                <button
                  type="button"
                  aria-label="Next week"
                  onClick={() => setSelectedDate(addDays(selectedDate, 7))}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 p-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </>
            )}

            {period === "day" && (
              <>
                <button
                  type="button"
                  aria-label="Previous day"
                  onClick={() => setSelectedDate(addDays(selectedDate, -1))}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 p-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <input
                  type="date"
                  aria-label="Select record date"
                  value={selectedDate}
                  onChange={(e) => setSelectedDate(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white font-medium text-slate-800"
                />
                <button
                  type="button"
                  aria-label="Next day"
                  onClick={() => setSelectedDate(addDays(selectedDate, 1))}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 p-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </>
            )}

            {period === "month" && (
              <>
                <button
                  type="button"
                  aria-label="Previous month"
                  onClick={() => setSelectedMonth(addMonths(selectedMonth, -1))}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 p-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <input
                  type="month"
                  aria-label="Select record month"
                  value={selectedMonth}
                  onChange={(e) => setSelectedMonth(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white font-medium text-slate-800"
                />
                <button
                  type="button"
                  aria-label="Next month"
                  onClick={() => setSelectedMonth(addMonths(selectedMonth, 1))}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 p-1.5 text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </>
            )}
          </div>
        </div>

        {/* Search + Status + Department Filters */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadRecords();
          }}
          className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-slate-100 text-xs"
        >
          <div className="relative flex-1 min-w-[200px]">
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              id="records-search"
              name="recordsSearch"
              aria-label="Search patient records"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search patient, phone, doctor, treatment, or APT-ref..."
              className="w-full rounded-lg border border-slate-300 pl-8 pr-3 py-1.5 focus:border-teal-600 focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white"
          >
            <option value="all">All Statuses</option>
            <option value="completed">Done</option>
            <option value="confirmed">Confirmed</option>
            <option value="pending_approval">Pending Approval</option>
            <option value="not_done">Not Done</option>
            <option value="cancelled">Cancelled</option>
          </select>

          <select
            aria-label="Filter by department"
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white"
          >
            <option value="">All Departments</option>
            {departments.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>

          <button
            type="submit"
            className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 cursor-pointer"
          >
            Search
          </button>
        </form>
      </div>

      {/* Period Visual Breakdown + Department Breakdown */}
      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          {/* Daily Trend Bars (Week or Month) */}
          <div className="lg:col-span-2 rounded-2xl bg-white border border-slate-200 p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold text-slate-900 text-sm">
                {period === "week"
                  ? `Weekly Day-by-Day Activity (${data.period_label})`
                  : period === "month"
                  ? `Monthly Daily Breakdown (${data.period_label})`
                  : `Daily Summary (${data.period_label})`}
              </h3>
              <div className="flex flex-wrap gap-2 text-[11px] font-medium">
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-700">
                  Total: {data.summary.total}
                </span>
                <span className="rounded-full bg-teal-100 px-2 py-0.5 text-teal-800">
                  Done: {data.summary.completed}
                </span>
                <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-emerald-800">
                  Confirmed: {data.summary.confirmed}
                </span>
                <span className="rounded-full bg-orange-100 px-2 py-0.5 text-orange-800">
                  Not Done: {data.summary.not_done}
                </span>
                <span className="rounded-full bg-slate-200 px-2 py-0.5 text-slate-700">
                  Cancelled: {data.summary.cancelled}
                </span>
              </div>
            </div>

            {period === "week" && (
              <div className="grid grid-cols-7 gap-2 pt-2">
                {data.daily_breakdown.map((day) => {
                  const pct = Math.round((day.total / maxDayTotal) * 100);
                  const isToday = day.date === todayIso;
                  return (
                    <button
                      key={day.date}
                      type="button"
                      onClick={() => {
                        setPeriod("day");
                        setSelectedDate(day.date);
                      }}
                      className={`rounded-xl border p-2.5 text-left transition cursor-pointer flex flex-col justify-between min-h-[112px] ${
                        isToday
                          ? "border-teal-500 bg-teal-50/50"
                          : "border-slate-200 bg-slate-50/60 hover:border-teal-400"
                      }`}
                    >
                      <div className="text-[11px] font-semibold text-slate-800">{day.label}</div>
                      <div className="my-2 h-10 flex items-end">
                        <div
                          style={{ height: `${day.total > 0 ? Math.max(18, pct) : 6}%` }}
                          className={`w-full rounded-md ${day.total > 0 ? "bg-teal-600" : "bg-slate-200"}`}
                        />
                      </div>
                      <div className="text-xs font-bold text-slate-900">
                        {day.total} <span className="font-normal text-[10px] text-slate-500">visits</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {period === "month" && (
              <div className="grid grid-cols-7 sm:grid-cols-10 gap-1.5 pt-2">
                {data.daily_breakdown.map((day) => (
                  <button
                    key={day.date}
                    type="button"
                    title={`${day.full_label}: ${day.total} appointments`}
                    onClick={() => {
                      setPeriod("day");
                      setSelectedDate(day.date);
                    }}
                    className={`rounded-lg border p-2 text-center text-xs transition cursor-pointer ${
                      day.total > 0
                        ? "border-teal-300 bg-teal-50 text-teal-950 hover:bg-teal-100"
                        : "border-slate-200 bg-slate-50 text-slate-400 hover:border-slate-300"
                    }`}
                  >
                    <div className="text-[10px] font-medium">{day.label}</div>
                    <div className="font-bold text-sm mt-0.5">{day.total}</div>
                  </button>
                ))}
              </div>
            )}

            {period === "day" && (
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 pt-1 text-xs">
                <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Total</div>
                  <div className="text-xl font-bold text-slate-900">{data.summary.total}</div>
                </div>
                <div className="rounded-xl bg-teal-50 border border-teal-200 p-3">
                  <div className="text-teal-800">Done</div>
                  <div className="text-xl font-bold text-teal-950">{data.summary.completed}</div>
                </div>
                <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3">
                  <div className="text-emerald-800">Confirmed</div>
                  <div className="text-xl font-bold text-emerald-950">{data.summary.confirmed}</div>
                </div>
                <div className="rounded-xl bg-orange-50 border border-orange-200 p-3">
                  <div className="text-orange-800">Not Done</div>
                  <div className="text-xl font-bold text-orange-950">{data.summary.not_done}</div>
                </div>
                <div className="rounded-xl bg-slate-100 border border-slate-200 p-3">
                  <div className="text-slate-600">Cancelled</div>
                  <div className="text-xl font-bold text-slate-800">{data.summary.cancelled}</div>
                </div>
              </div>
            )}
          </div>

          {/* Department Breakdown */}
          <div className="rounded-2xl bg-white border border-slate-200 p-5 space-y-3">
            <h3 className="font-semibold text-slate-900 text-sm">By Department</h3>
            {data.department_breakdown.length === 0 ? (
              <p className="text-xs text-slate-500 py-4">No appointments in this range.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {data.department_breakdown.map((d) => (
                  <div key={d.department} className="flex items-center justify-between gap-2">
                    <span className="text-slate-700 truncate">{d.department}</span>
                    <span className="rounded-full bg-teal-50 border border-teal-200 px-2.5 py-0.5 font-semibold text-teal-900">
                      {d.count}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Records Table */}
      <div className="rounded-2xl bg-white border border-slate-200 p-5 overflow-x-auto shadow-2xs">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-semibold text-slate-900 text-sm">
            Appointments Log ({data?.records.length ?? 0})
          </h3>
          <span className="text-xs text-slate-500">
            Showing {data?.range_start} to {data?.range_end}
          </span>
        </div>

        {!data || data.records.length === 0 ? (
          <p className="text-xs text-slate-500 py-6 text-center">
            No patient appointment records found for this {period}.
          </p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="pb-2 pr-3">Date & Time</th>
                <th className="pb-2 pr-3">Ref</th>
                <th className="pb-2 pr-3">Patient</th>
                <th className="pb-2 pr-3">Department & Treatment</th>
                <th className="pb-2 pr-3">Doctor & Room</th>
                <th className="pb-2 pr-3">Intake</th>
                <th className="pb-2 pr-3">Status</th>
                <th className="pb-2">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.records.map((r) => (
                <tr key={r.appointment_ref} className="hover:bg-slate-50">
                  <td className="py-2.5 pr-3 whitespace-nowrap">
                    <div className="font-medium text-slate-900">{r.slot_date}</div>
                    <div className="text-slate-500">
                      {r.start_time}–{r.end_time}
                    </div>
                  </td>
                  <td className="py-2.5 pr-3 font-mono font-semibold text-teal-900">
                    <div>{r.appointment_ref}</div>
                    <div className="text-[11px] font-normal text-slate-500">{r.patient_ref}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className="font-medium text-slate-900">{r.patient_name}</div>
                    <div className="text-slate-500">{r.patient_phone}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className="font-medium text-slate-900">{r.treatment_label}</div>
                    <div className="text-slate-500">{r.department}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className="font-medium">{r.doctor_name}</div>
                    <div className="text-slate-500">{r.room}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    {r.previsit_completed ? (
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
                        r.status === "confirmed"
                          ? "bg-emerald-100 text-emerald-800"
                          : r.status === "pending_approval"
                          ? "bg-amber-100 text-amber-800"
                          : r.status === "completed"
                          ? "bg-teal-100 text-teal-800"
                          : r.status === "not_done"
                          ? "bg-orange-100 text-orange-800"
                          : "bg-slate-200 text-slate-600"
                      }`}
                    >
                      {r.status === "completed"
                        ? "Done"
                        : r.status === "not_done"
                        ? "Not Done"
                        : r.status.replace("_", " ")}
                    </span>
                  </td>
                  <td className="py-2.5">
                    <button
                      type="button"
                      onClick={() => openPatientRecord(r.patient_ref, r.appointment_ref)}
                      className="font-semibold text-teal-700 hover:underline cursor-pointer"
                    >
                      View
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {historyError && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
          {historyError}
        </div>
      )}

      {/* Patient Record & Visit History Modal (Keyed strictly by patient_ref) */}
      {(historyLoading || patientHistory) && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="patient-history-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-3xl rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden max-h-[90vh] flex flex-col">
            <div className="flex items-center justify-between bg-teal-800 px-6 py-4 text-white">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-xl bg-white/15 flex items-center justify-center">
                  <UserRound className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 id="patient-history-title" className="font-semibold text-base">
                      {patientHistory ? patientHistory.patient_name : "Loading Patient Record..."}
                    </h3>
                    {patientHistory && (
                      <span className="rounded-full bg-white/20 px-2.5 py-0.5 font-mono text-xs font-semibold">
                        {patientHistory.patient_ref}
                      </span>
                    )}
                  </div>
                  {patientHistory && (
                    <p className="text-xs text-teal-100">
                      Phone: {patientHistory.patient_phone} · {patientHistory.summary.total} Total Visit
                      {patientHistory.summary.total === 1 ? "" : "s"} under ID {patientHistory.patient_ref}
                    </p>
                  )}
                </div>
              </div>
              <button
                type="button"
                aria-label="Close patient record"
                onClick={() => setPatientHistory(null)}
                className="rounded-lg p-1 hover:bg-teal-700 cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-5 text-xs">
              {historyLoading && !patientHistory ? (
                <p className="text-slate-500 py-8 text-center">Loading patient history...</p>
              ) : patientHistory ? (
                <>
                  {/* Visit Stats for This Patient ID */}
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <div className="text-slate-500">Total Visits</div>
                      <div className="text-lg font-bold text-slate-900">{patientHistory.summary.total}</div>
                    </div>
                    <div className="rounded-xl border border-teal-200 bg-teal-50 p-3">
                      <div className="text-teal-800">Done</div>
                      <div className="text-lg font-bold text-teal-950">{patientHistory.summary.completed}</div>
                    </div>
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3">
                      <div className="text-emerald-800">Confirmed</div>
                      <div className="text-lg font-bold text-emerald-950">{patientHistory.summary.confirmed}</div>
                    </div>
                    <div className="rounded-xl border border-orange-200 bg-orange-50 p-3">
                      <div className="text-orange-800">Not Done</div>
                      <div className="text-lg font-bold text-orange-950">{patientHistory.summary.not_done}</div>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-slate-100 p-3">
                      <div className="text-slate-600">Cancelled</div>
                      <div className="text-lg font-bold text-slate-800">{patientHistory.summary.cancelled}</div>
                    </div>
                  </div>

                  {/* Selected Visit Detail */}
                  {(() => {
                    const selected =
                      patientHistory.visits.find((v) => v.appointment_ref === activeVisitRef) ||
                      patientHistory.visits[0];
                    if (!selected) return null;
                    return (
                      <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="font-semibold text-slate-900 text-sm">
                            Visit {selected.appointment_ref} — {selected.treatment_label}
                          </div>
                          <span
                            className={`rounded-full px-2.5 py-0.5 font-semibold text-[10px] uppercase ${
                              selected.status === "confirmed"
                                ? "bg-emerald-100 text-emerald-800"
                                : selected.status === "completed"
                                ? "bg-teal-100 text-teal-800"
                                : selected.status === "not_done"
                                ? "bg-orange-100 text-orange-800"
                                : selected.status === "pending_approval"
                                ? "bg-amber-100 text-amber-800"
                                : "bg-slate-200 text-slate-600"
                            }`}
                          >
                            {selected.status === "completed"
                              ? "Done"
                              : selected.status === "not_done"
                              ? "Not Done"
                              : selected.status.replace("_", " ")}
                          </span>
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-slate-700">
                          <div><strong>Date & Time:</strong> {selected.slot_date} · {selected.start_time}–{selected.end_time}</div>
                          <div><strong>Doctor:</strong> {selected.doctor_name} ({selected.department})</div>
                          <div><strong>Location:</strong> {selected.campus} · {selected.room}</div>
                          <div><strong>Booked At:</strong> {selected.created_at || "—"}</div>
                        </div>
                        {selected.prep_note && (
                          <div className="text-slate-700 bg-white rounded-lg border border-slate-200 p-2.5">
                            <strong>Prep Note:</strong> {selected.prep_note}
                          </div>
                        )}
                        {selected.notes && (
                          <div className="text-slate-700 bg-white rounded-lg border border-slate-200 p-2.5">
                            <strong>Visit Notes:</strong> {selected.notes}
                          </div>
                        )}

                        <div className="rounded-lg border border-slate-200 bg-white p-3 space-y-1">
                          <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                            <ClipboardList className="h-3.5 w-3.5 text-teal-700" />
                            Pre-Visit Intake Form
                          </div>
                          {selected.intake ? (
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-slate-700 pt-1">
                              <div><strong>Allergies:</strong> {selected.intake.allergies}</div>
                              <div><strong>Medications:</strong> {selected.intake.current_medications}</div>
                              <div><strong>Insurance:</strong> {selected.intake.insurance_provider}</div>
                              <div><strong>Emergency Contact:</strong> {selected.intake.emergency_contact || "—"}</div>
                              <div className="sm:col-span-2">
                                <strong>Metal Implants:</strong> {selected.intake.has_metal_implants ? "Yes" : "No"} ·{" "}
                                <strong>Fasting:</strong> {selected.intake.fasting_confirmed ? "Yes" : "No"} ·{" "}
                                <strong>Consent:</strong> {selected.intake.consent_signed ? "Signed" : "Pending"}
                              </div>
                            </div>
                          ) : (
                            <p className="text-slate-500">No pre-visit intake form submitted for this visit.</p>
                          )}
                        </div>
                      </div>
                    );
                  })()}

                  {/* All Previous & Current Visits for This Patient ID */}
                  <div className="space-y-2">
                    <h4 className="font-semibold text-slate-900 flex items-center gap-1.5 text-sm">
                      <History className="h-4 w-4 text-teal-700" />
                      All Visit History for {patientHistory.patient_ref} ({patientHistory.visits.length})
                    </h4>
                    <div className="space-y-2">
                      {patientHistory.visits.map((v) => {
                        const isSelected = v.appointment_ref === activeVisitRef;
                        return (
                          <button
                            key={v.appointment_ref}
                            type="button"
                            onClick={() => setActiveVisitRef(v.appointment_ref)}
                            className={`w-full text-left rounded-xl border p-3 transition cursor-pointer flex flex-wrap items-center justify-between gap-2 ${
                              isSelected
                                ? "border-teal-600 bg-teal-50/70"
                                : "border-slate-200 bg-white hover:bg-slate-50"
                            }`}
                          >
                            <div>
                              <div className="font-semibold text-slate-900">
                                {v.slot_date} · {v.start_time} — {v.treatment_label}
                              </div>
                              <div className="text-slate-600">
                                <span className="font-mono">{v.appointment_ref}</span> · {v.doctor_name} · {v.room}
                              </div>
                            </div>
                            <span
                              className={`rounded-full px-2 py-0.5 font-semibold text-[10px] uppercase ${
                                v.status === "confirmed"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : v.status === "completed"
                                  ? "bg-teal-100 text-teal-800"
                                  : v.status === "not_done"
                                  ? "bg-orange-100 text-orange-800"
                                  : v.status === "pending_approval"
                                  ? "bg-amber-100 text-amber-800"
                                  : "bg-slate-200 text-slate-600"
                              }`}
                            >
                              {v.status === "completed"
                                ? "Done"
                                : v.status === "not_done"
                                ? "Not Done"
                                : v.status.replace("_", " ")}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </>
              ) : null}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
