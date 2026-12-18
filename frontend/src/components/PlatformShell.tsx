"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ProviderStatus } from "@/lib/api";
import InfrastructureView from "./InfrastructureView";

type TabId =
  | "infrastructure"
  | "overview"
  | "leads"
  | "verification"
  | "campaigns"
  | "inbox"
  | "pipeline";

const NAV_ITEMS: { id: TabId; label: string; sub: string; badge?: string; p1?: boolean }[] = [
  {
    id: "infrastructure",
    label: "Domains and mailboxes",
    sub: "Priority 1 — Cloudflare DNS, mailbox provisioning, and Instantly warm-up",
    badge: "P1 Live",
    p1: true,
  },
  {
    id: "overview",
    label: "Analytics",
    sub: "Outbound funnel, campaign performance, and BigQuery reporting (Phase 2)",
    badge: "Next",
  },
  {
    id: "leads",
    label: "Leads and lists",
    sub: "Multi-source discovery, enrichment, and static/dynamic lists (Phase 2)",
    badge: "Next",
  },
  {
    id: "verification",
    label: "Verification",
    sub: "ZeroBounce email verification and global suppression list (Phase 2)",
    badge: "Next",
  },
  {
    id: "campaigns",
    label: "Campaigns",
    sub: "AI per-lead copywriting, preflight checks, and Instantly launch (Phase 2)",
    badge: "Next",
  },
  {
    id: "inbox",
    label: "Inbox",
    sub: "Unified reply classification and follow-up stop rules (Phase 2)",
    badge: "Next",
  },
  {
    id: "pipeline",
    label: "Pipeline",
    sub: "Opportunities, meetings booked, and closed revenue CRM (Phase 2)",
    badge: "Next",
  },
];

export default function PlatformShell() {
  const [tab, setTab] = useState<TabId>("infrastructure");
  const [providers, setProviders] = useState<ProviderStatus | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3600);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    api
      .getProviderStatus()
      .then(setProviders)
      .catch(() => {
        // Backend may still be starting
      });
  }, []);

  const current = NAV_ITEMS.find((n) => n.id === tab) || NAV_ITEMS[0];

  return (
    <div className="app">
      <aside className="rail">
        <div className="brandmark">
          <span className="logo">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M5 17l5-5 3 3 6-7" />
              <path d="M15 8h4v4" />
            </svg>
          </span>
          <span>
            Business development
            <small>Eaglytics &amp; Dr. CAPI</small>
          </span>
        </div>

        <div className="navlabel">Workspace</div>
        <nav className="nav" aria-label="Work areas">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-current={tab === item.id ? "page" : undefined}
              onClick={() => setTab(item.id)}
            >
              <span>{item.label}</span>
              {item.badge && (
                <span className={`tag ${item.p1 ? "p1" : "soon"}`}>{item.badge}</span>
              )}
            </button>
          ))}
        </nav>

        <div className="railnote">
          <b>Backend status</b>
          <span>
            DB: {providers ? providers.database_engine : "Connecting…"}
          </span>
          <span>
            Add <code>CLOUDFLARE_API_TOKEN</code> and <code>INSTANTLY_API_KEY</code> in{" "}
            <code>backend/.env</code> to switch from sandbox to live APIs.
          </span>
        </div>
      </aside>

      <main className="main">
        <div className="top">
          <div>
            <h1>{current.label}</h1>
            <div className="sub">{current.sub}</div>
          </div>
          <div>
            <span
              className={`pill ${
                providers?.cloudflare_live && providers?.instantly_live ? "good" : "warn"
              }`}
            >
              {providers?.cloudflare_live && providers?.instantly_live
                ? "Live providers connected"
                : "Sandbox / Hybrid mode"}
            </span>
          </div>
        </div>

        {tab === "infrastructure" ? (
          <InfrastructureView onToast={showToast} providers={providers} />
        ) : (
          <div className="card">
            <h2>{current.label} — Queued for Phase 2</h2>
            <p className="hint" style={{ marginTop: 6 }}>
              Per Sid&apos;s priority order, <b>Domains and mailboxes</b> (Cloudflare DNS +
              mailbox provisioning + Instantly warm-up) is built first so mailboxes can begin their
              21-day warm-up ramp immediately.
            </p>
            <button
              className="btn primary"
              type="button"
              onClick={() => setTab("infrastructure")}
            >
              Go to Domains and mailboxes
            </button>
          </div>
        )}
      </main>

      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </div>
  );
}
