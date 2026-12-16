import React, { useEffect, useState } from "react";
import {
  Building2,
  Calendar,
  Database,
  FileSpreadsheet,
  Headset,
  Menu,
  MessageSquareHeart,
  PanelLeftClose,
  PanelLeftOpen,
  PlusCircle,
  Stethoscope,
  X,
} from "lucide-react";
import { api } from "./api";
import { ArtIntegrationModal } from "./components/ArtIntegrationModal";
import { CalendarView } from "./components/CalendarView";
import { ChatPanel } from "./components/ChatPanel";
import { DirectoryView } from "./components/DirectoryView";
import { RecordsView } from "./components/RecordsView";
import { StaffDesk } from "./components/StaffDesk";
import type { ArtStatus } from "./types";

type Tab = "chat" | "calendar" | "directory" | "records" | "desk";

function createSessionId(): string {
  return `sess-${Math.random().toString(36).slice(2, 10)}`;
}

const NAV_ITEMS: Array<{ id: Tab; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "chat", label: "Patient Chat", icon: MessageSquareHeart },
  { id: "calendar", label: "Schedule Calendar", icon: Calendar },
  { id: "directory", label: "Departments & Slots", icon: Stethoscope },
  { id: "records", label: "Patient Records", icon: FileSpreadsheet },
  { id: "desk", label: "Staff Desk", icon: Headset },
];

export default function App() {
  const [tab, setTab] = useState<Tab>("chat");
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [sessionId, setSessionId] = useState<string>(() => {
    const saved = localStorage.getItem("harborview_session_id");
    if (saved) return saved;
    const fresh = createSessionId();
    localStorage.setItem("harborview_session_id", fresh);
    return fresh;
  });
  const [draftPrompt, setDraftPrompt] = useState<string>("");
  const [deskAppointmentRef, setDeskAppointmentRef] = useState<string>("");
  const [showArtModal, setShowArtModal] = useState(false);
  const [artStatus, setArtStatus] = useState<ArtStatus | null>(null);

  useEffect(() => {
    api.getArtStatus().then(setArtStatus).catch(() => {});
  }, []);

  const startNewChat = () => {
    const fresh = createSessionId();
    localStorage.setItem("harborview_session_id", fresh);
    setSessionId(fresh);
    setTab("chat");
    setMobileMenuOpen(false);
  };

  const selectTab = (next: Tab) => {
    setTab(next);
    setMobileMenuOpen(false);
  };

  const activeNav = NAV_ITEMS.find((n) => n.id === tab)!;

  return (
    <div className="min-h-screen bg-slate-100/80 text-slate-900 flex">
      {/* Mobile Sidebar Backdrop */}
      {mobileMenuOpen && (
        <div
          onClick={() => setMobileMenuOpen(false)}
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-xs lg:hidden"
        />
      )}

      {/* Collapsible Left Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex flex-col border-r border-slate-200 bg-white transition-all duration-200 lg:sticky lg:top-0 lg:h-screen ${
          sidebarCollapsed ? "lg:w-[72px]" : "lg:w-64"
        } ${mobileMenuOpen ? "translate-x-0 w-64" : "-translate-x-full lg:translate-x-0"}`}
      >
        {/* Brand + Collapse Toggle */}
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-3.5 py-3.5">
          <div className={`flex items-center gap-2.5 overflow-hidden ${sidebarCollapsed ? "lg:justify-center lg:w-full" : ""}`}>
            <div className="h-9 w-9 shrink-0 rounded-xl bg-teal-700 text-white flex items-center justify-center shadow-xs">
              <Building2 className="h-5 w-5" />
            </div>
            {!sidebarCollapsed && (
              <div className="min-w-0">
                <div className="font-bold text-slate-900 text-sm truncate">Harborview</div>
                <div className="text-[11px] text-slate-500 truncate">AI Receptionist</div>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>

          {!sidebarCollapsed && (
            <button
              type="button"
              onClick={() => setSidebarCollapsed(true)}
              title="Collapse sidebar"
              aria-label="Collapse sidebar"
              className="hidden lg:inline-flex rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 cursor-pointer"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          )}
        </div>

        {sidebarCollapsed && (
          <div className="hidden lg:flex justify-center border-b border-slate-100 py-2">
            <button
              type="button"
              onClick={() => setSidebarCollapsed(false)}
              title="Expand sidebar"
              aria-label="Expand sidebar"
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800 cursor-pointer"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Navigation Items */}
        <nav className="flex-1 p-2.5 space-y-1 overflow-y-auto" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                title={sidebarCollapsed ? item.label : undefined}
                onClick={() => selectTab(item.id)}
                className={`w-full flex items-center gap-3 rounded-xl px-3 py-2.5 text-xs font-medium transition cursor-pointer ${
                  sidebarCollapsed ? "lg:justify-center lg:px-0" : ""
                } ${
                  active
                    ? "bg-teal-50 text-teal-800 border border-teal-200 shadow-2xs"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 border border-transparent"
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? "text-teal-700" : "text-slate-500"}`} />
                {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
        </nav>

        {/* Bottom Actions */}
        <div className="border-t border-slate-200 p-2.5 space-y-1.5">
          <button
            type="button"
            title={sidebarCollapsed ? "New Visit Chat" : undefined}
            onClick={startNewChat}
            className={`w-full flex items-center gap-2.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer ${
              sidebarCollapsed ? "lg:justify-center lg:px-0" : ""
            }`}
          >
            <PlusCircle className="h-4 w-4 shrink-0 text-teal-700" />
            {!sidebarCollapsed && <span className="truncate">New Visit Chat</span>}
          </button>

          <button
            type="button"
            title={sidebarCollapsed ? (artStatus?.datalake_reachable ? "ART Datalake Active" : "ART Setup") : undefined}
            onClick={() => setShowArtModal(true)}
            className={`w-full flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium border cursor-pointer ${
              sidebarCollapsed ? "lg:justify-center lg:px-0" : ""
            } ${
              artStatus?.datalake_reachable
                ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                : "border-slate-300 bg-slate-900 text-white hover:bg-slate-800"
            }`}
          >
            <Database className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && (
              <span className="truncate">
                {artStatus?.datalake_reachable ? "ART Datalake Active" : "ART Setup"}
              </span>
            )}
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-xs px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation"
              className="rounded-lg border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-100 lg:hidden cursor-pointer"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h1 className="font-bold text-slate-900 text-sm sm:text-base truncate">
                Harborview Medical Center — {activeNav.label}
              </h1>
              <p className="text-[11px] text-slate-500 truncate">
                Multi-Department Scheduling · Live ART Datalake · Front-Desk Governance
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium border ${
                artStatus?.datalake_reachable
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-slate-200 bg-slate-100 text-slate-700"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  artStatus?.datalake_reachable ? "bg-emerald-600" : "bg-slate-400"
                }`}
              />
              {artStatus?.datalake_reachable ? "ART Datalake" : "Local Mode"}
            </span>
          </div>
        </header>

        <main className="flex-1 mx-auto w-full max-w-7xl px-4 sm:px-6 py-5">
          {tab === "chat" && (
            <ChatPanel
              sessionId={sessionId}
              draftPrompt={draftPrompt}
              onDraftConsumed={() => setDraftPrompt("")}
            />
          )}
          {tab === "calendar" && (
            <CalendarView
              onBookSlotInChat={(prompt) => {
                setDraftPrompt(prompt);
                setTab("chat");
              }}
              onInspectAppointment={(ref) => {
                setDeskAppointmentRef(ref);
                setTab("desk");
              }}
            />
          )}
          {tab === "directory" && (
            <DirectoryView
              onBookInChat={(prompt) => {
                setDraftPrompt(prompt);
                setTab("chat");
              }}
            />
          )}
          {tab === "records" && <RecordsView />}
          {tab === "desk" && <StaffDesk initialAppointmentRef={deskAppointmentRef} />}
        </main>
      </div>

      {showArtModal && (
        <ArtIntegrationModal
          onClose={() => setShowArtModal(false)}
          onStatusChange={setArtStatus}
        />
      )}
    </div>
  );
}
