"use client";

import { useCallback, useEffect, useState } from "react";
import {
  api,
  DomainItem,
  DomainSearchResult,
  MailboxHealthSummary,
  MailboxItem,
  ProviderStatus,
} from "@/lib/api";

interface Props {
  onToast: (msg: string) => void;
  providers: ProviderStatus | null;
}

function dnsPill(status: string, ok: boolean) {
  if (status === "Awaiting approval") return <span className="note">n/a</span>;
  if (ok) return <span className="pill good">Pass</span>;
  return (
    <span className={`pill ${status === "DNS pending" ? "warn" : "crit"}`}>
      {status === "DNS pending" ? "Pending" : "Missing"}
    </span>
  );
}

function mailboxPill(status: string) {
  const cls =
    status === "Ready"
      ? "good"
      : status === "Warming"
        ? "info"
        : status === "New" || status === "Monitoring"
          ? "warn"
          : "crit";
  return <span className={`pill ${cls}`}>{status}</span>;
}

export default function InfrastructureView({ onToast, providers }: Props) {
  const [domains, setDomains] = useState<DomainItem[]>([]);
  const [mailboxes, setMailboxes] = useState<MailboxItem[]>([]);
  const [health, setHealth] = useState<MailboxHealthSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  // Domain search form
  const [searchQuery, setSearchQuery] = useState("");
  const [searchBrand, setSearchBrand] = useState<"capi" | "eag">("capi");
  const [searchResults, setSearchResults] = useState<DomainSearchResult[]>([]);

  // Mailbox provision form
  const [localPart, setLocalPart] = useState("");
  const [selectedDomainId, setSelectedDomainId] = useState("");
  const [mailboxProvider, setMailboxProvider] = useState("Google Workspace");
  const [autoWarmup, setAutoWarmup] = useState(true);
  const [mailboxErr, setMailboxErr] = useState("");

  const refresh = useCallback(async () => {
    try {
      const [d, m, h] = await Promise.all([
        api.getDomains(),
        api.getMailboxes(),
        api.getMailboxHealth(),
      ]);
      setDomains(d);
      setMailboxes(m);
      setHealth(h);
      const active = d.filter((x) => x.status === "Active");
      if (active.length && !active.some((x) => x.id === selectedDomainId)) {
        setSelectedDomainId(active[0].id);
      }
    } catch (e) {
      onToast(e instanceof Error ? e.message : "Failed to load infrastructure data.");
    } finally {
      setLoading(false);
    }
  }, [onToast, selectedDomainId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const runAction = async (key: string, fn: () => Promise<void>) => {
    setBusyKey(key);
    try {
      await fn();
      await refresh();
    } catch (e) {
      onToast(e instanceof Error ? e.message : "Action failed.");
    } finally {
      setBusyKey(null);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    setBusyKey("search");
    try {
      const res = await api.searchDomains(searchQuery);
      setSearchResults(res);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Domain search failed.");
    } finally {
      setBusyKey(null);
    }
  };

  const handleProvision = async (e: React.FormEvent) => {
    e.preventDefault();
    setMailboxErr("");
    if (!localPart.trim()) {
      setMailboxErr("Enter a mailbox address prefix (e.g. sid or aisha).");
      return;
    }
    if (!selectedDomainId) {
      setMailboxErr("Select an active domain with DNS configured first.");
      return;
    }
    setBusyKey("provision");
    try {
      const created = await api.provisionMailbox({
        local_part: localPart.trim(),
        domain_id: selectedDomainId,
        provider: mailboxProvider,
        auto_start_warmup: autoWarmup,
      });
      setLocalPart("");
      onToast(
        `${created.address} created${autoWarmup ? " and queued for warm-up" : ""}.`
      );
      await refresh();
    } catch (err) {
      setMailboxErr(err instanceof Error ? err.message : "Could not create mailbox.");
    } finally {
      setBusyKey(null);
    }
  };

  const activeDomains = domains.filter((d) => d.status === "Active");
  const sortedMailboxes = [...mailboxes].sort(
    (a, b) => Number(a.status === "Ready") - Number(b.status === "Ready")
  );

  if (loading) {
    return <div className="card">Loading Cloudflare domains and Instantly mailboxes…</div>;
  }

  return (
    <div className="stack">
      {/* Provider integration bar */}
      <div className="banner">
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <span className={`pill ${providers?.cloudflare_live ? "good" : "warn"}`}>
            Cloudflare: {providers?.cloudflare_live ? "Live API" : "Sandbox mode"}
          </span>
          <span className={`pill ${providers?.instantly_live ? "good" : "warn"}`}>
            Instantly V2: {providers?.instantly_live ? "Live API" : "Sandbox mode"}
          </span>
          <span className={`pill ${providers?.workspace_live ? "good" : "info"}`}>
            Mailboxes: {providers?.workspace_live ? "Live Admin SDK" : "Manual / Sandbox"}
          </span>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            className="btn small"
            disabled={busyKey === "sync-cf"}
            onClick={() =>
              runAction("sync-cf", async () => {
                const res = await api.syncCloudflare();
                onToast(res.message);
              })
            }
          >
            {busyKey === "sync-cf" ? "Syncing…" : "Sync Cloudflare Zones"}
          </button>
          <button
            className="btn small"
            disabled={busyKey === "sync-instantly"}
            onClick={() =>
              runAction("sync-instantly", async () => {
                const res = await api.syncInstantly();
                onToast(res.message);
              })
            }
          >
            {busyKey === "sync-instantly" ? "Syncing…" : "Sync Instantly Accounts"}
          </button>
        </div>
      </div>

      {/* KPI Tiles */}
      {health && (
        <div className="grid tiles">
          <div className="card tile">
            <div className="label">Ready to send</div>
            <div className="num">{health.ready_count}</div>
            <div className="foot">{health.daily_send_capacity} sends per day available</div>
          </div>
          <div className="card tile">
            <div className="label">Warming up</div>
            <div className="num">{health.warming_count}</div>
            <div className="foot">
              {health.warming_count ? "21-day ramp active" : "None in progress"}
            </div>
          </div>
          <div className="card tile">
            <div className="label">Not started</div>
            <div className="num">{health.new_count}</div>
            <div className="foot">New mailboxes awaiting warm-up</div>
          </div>
          <div className="card tile">
            <div className="label">Paused or attention</div>
            <div className="num">{health.paused_or_disconnected_count}</div>
            <div className="foot">{health.monitoring_count} in monitoring for DNS issues</div>
          </div>
        </div>
      )}

      {/* 1. Domains & Cloudflare DNS */}
      <div className="card">
        <h2>1. Domains &amp; Cloudflare DNS</h2>
        <p className="hint">
          Search brand-identifiable domains, approve purchases, and configure MX, SPF, DKIM, and
          DMARC records via Cloudflare API v4.
        </p>

        <form onSubmit={handleSearch} className="inline">
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            Domain name
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="drcapi or eaglytics"
            />
          </label>
          <label className="field">
            Brand
            <select
              value={searchBrand}
              onChange={(e) => setSearchBrand(e.target.value as "capi" | "eag")}
            >
              <option value="capi">Dr. CAPI</option>
              <option value="eag">Eaglytics</option>
            </select>
          </label>
          <button type="submit" className="btn primary" disabled={busyKey === "search"}>
            {busyKey === "search" ? "Checking…" : "Check availability"}
          </button>
        </form>

        {searchResults.length > 0 && (
          <div className="tablewrap" style={{ marginTop: 12 }}>
            <table>
              <thead>
                <tr>
                  <th>Domain</th>
                  <th>Availability</th>
                  <th className="n">First year</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {searchResults.map((r) => (
                  <tr key={r.domain}>
                    <td>
                      <b>{r.domain}</b>
                    </td>
                    <td>
                      {r.owned ? (
                        <span className="pill info">In your account</span>
                      ) : r.available ? (
                        <span className="pill good">Available</span>
                      ) : (
                        <span className="pill">Taken</span>
                      )}
                    </td>
                    <td className="n">${r.price_usd.toFixed(2)}</td>
                    <td className="n">
                      {r.available && !r.owned && (
                        <button
                          className="btn small primary"
                          disabled={busyKey === `buy-${r.domain}`}
                          onClick={() =>
                            runAction(`buy-${r.domain}`, async () => {
                              await api.purchaseDomain(r.domain, searchBrand);
                              setSearchResults((prev) =>
                                prev.map((item) =>
                                  item.domain === r.domain ? { ...item, owned: true } : item
                                )
                              );
                              onToast(`Purchase request recorded for ${r.domain}.`);
                            })
                          }
                        >
                          Request purchase
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="tablewrap" style={{ marginTop: 14 }}>
          <table>
            <thead>
              <tr>
                <th>Domain</th>
                <th>Brand</th>
                <th>Status</th>
                <th>Renews</th>
                <th>MX</th>
                <th>SPF</th>
                <th>DKIM</th>
                <th>DMARC</th>
                <th className="n">Mailboxes</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {domains.map((d) => {
                const needsDnsFix =
                  d.status === "Active" && !(d.mx_ok && d.spf_ok && d.dkim_ok && d.dmarc_ok);
                return (
                  <tr key={d.id}>
                    <td>
                      <b>{d.name}</b>
                      {d.dns_notes && <div className="note">{d.dns_notes}</div>}
                    </td>
                    <td>
                      <span className={`chip ${d.brand}`}>
                        {d.brand === "capi" ? "Dr. CAPI" : "Eaglytics"}
                      </span>
                    </td>
                    <td>
                      <span className={`pill ${d.status === "Active" ? "good" : "warn"}`}>
                        {d.status}
                      </span>
                    </td>
                    <td>
                      {d.status === "Awaiting approval" || d.renews_in_days == null ? (
                        <span className="note">n/a</span>
                      ) : d.renews_in_days <= 30 ? (
                        <span className="pill warn">In {d.renews_in_days} days</span>
                      ) : (
                        `In ${d.renews_in_days} days`
                      )}
                    </td>
                    <td>{dnsPill(d.status, d.mx_ok)}</td>
                    <td>{dnsPill(d.status, d.spf_ok)}</td>
                    <td>{dnsPill(d.status, d.dkim_ok)}</td>
                    <td>{dnsPill(d.status, d.dmarc_ok)}</td>
                    <td className="n">{d.mailbox_count}</td>
                    <td className="n" style={{ whiteSpace: "nowrap" }}>
                      {d.status === "Awaiting approval" ? (
                        <button
                          className="btn small primary"
                          disabled={busyKey === `approve-${d.id}`}
                          onClick={() =>
                            runAction(`approve-${d.id}`, async () => {
                              await api.approveDomain(d.id);
                              onToast(`Approved ${d.name}. Set up Cloudflare DNS next.`);
                            })
                          }
                        >
                          Approve purchase
                        </button>
                      ) : d.status === "DNS pending" || needsDnsFix ? (
                        <button
                          className={`btn small ${d.status === "DNS pending" ? "primary" : ""}`}
                          disabled={busyKey === `dns-${d.id}`}
                          onClick={() =>
                            runAction(`dns-${d.id}`, async () => {
                              const res = await api.setupDomainDns(d.id, "Google Workspace");
                              onToast(res.message);
                            })
                          }
                        >
                          {busyKey === `dns-${d.id}`
                            ? "Configuring…"
                            : d.status === "DNS pending"
                              ? "Set up SPF, DKIM, DMARC"
                              : "Fix DNS records"}
                        </button>
                      ) : (
                        <button
                          className="btn small"
                          disabled={busyKey === `verify-${d.id}`}
                          onClick={() =>
                            runAction(`verify-${d.id}`, async () => {
                              const res = await api.verifyDomainDns(d.id);
                              onToast(res.message);
                            })
                          }
                        >
                          Re-verify DNS
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* 2. Create a mailbox */}
      <div className="card">
        <h2>2. Create a mailbox</h2>
        <p className="hint">
          Mailboxes can be created on active domains that pass Cloudflare DNS authentication.
        </p>
        <form onSubmit={handleProvision} className="inline">
          <label className="field">
            Address
            <input
              value={localPart}
              onChange={(e) => setLocalPart(e.target.value)}
              placeholder="sid"
              style={{ minWidth: 160 }}
            />
          </label>
          <label className="field">
            Domain
            <select
              value={selectedDomainId}
              onChange={(e) => setSelectedDomainId(e.target.value)}
            >
              {activeDomains.map((d) => (
                <option key={d.id} value={d.id}>
                  @{d.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Provider
            <select
              value={mailboxProvider}
              onChange={(e) => setMailboxProvider(e.target.value)}
            >
              <option>Google Workspace</option>
              <option>Microsoft 365</option>
            </select>
          </label>
          <label
            style={{
              display: "flex",
              alignItems: "center",
              gap: 6,
              paddingBottom: 9,
              fontSize: 13,
              cursor: "pointer",
            }}
          >
            <input
              type="checkbox"
              checked={autoWarmup}
              onChange={(e) => setAutoWarmup(e.target.checked)}
            />
            Start Instantly warm-up immediately
          </label>
          <button type="submit" className="btn primary" disabled={busyKey === "provision"}>
            {busyKey === "provision" ? "Creating…" : "Create mailbox"}
          </button>
        </form>
        {mailboxErr && <div className="err">{mailboxErr}</div>}
      </div>

      {/* 3. Warm-up monitor */}
      <div className="card">
        <div className="xrow" style={{ marginBottom: 12 }}>
          <div>
            <h2>3. Warm-up monitor (Instantly)</h2>
            <p className="hint" style={{ margin: 0 }}>
              21-day ramp before a mailbox joins outbound campaigns. Connect{" "}
              <code>INSTANTLY_API_KEY</code> in <code>backend/.env</code> for live warm-up stats.
            </p>
          </div>
          {!providers?.instantly_live && (
            <button
              className="btn small"
              disabled={!health?.warming_count || busyKey === "sim-day"}
              onClick={() =>
                runAction("sim-day", async () => {
                  const res = await api.simulateWarmupDay();
                  onToast(res.message);
                })
              }
            >
              Advance one day (sandbox)
            </button>
          )}
        </div>

        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Mailbox</th>
                <th>Status</th>
                <th>Warm-up progress</th>
                <th className="n">Warm-up today</th>
                <th className="n">Inbox placement</th>
                <th className="n">Bounce rate (14d)</th>
                <th className="n">Daily cap</th>
                <th>Note</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {sortedMailboxes.map((m) => {
                const day = Math.min(m.warmup_target_days, m.warmup_day);
                const pct = Math.round((100 * day) / m.warmup_target_days);
                const complete = day >= m.warmup_target_days;
                return (
                  <tr key={m.id}>
                    <td>
                      <b>{m.address}</b>
                      <div className="note">{m.provider}</div>
                    </td>
                    <td>{mailboxPill(m.status)}</td>
                    <td>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 8,
                          minWidth: 160,
                        }}
                      >
                        <span style={{ whiteSpace: "nowrap", fontSize: 12.5 }}>
                          {complete ? "Complete" : `Day ${day} of ${m.warmup_target_days}`}
                        </span>
                        <span className="bar">
                          <i className={complete ? "done" : ""} style={{ width: `${pct}%` }} />
                        </span>
                      </div>
                    </td>
                    <td className="n">{m.warmup_emails_today}</td>
                    <td className="n">
                      {m.inbox_placement_pct == null ? "n/a" : `${m.inbox_placement_pct}%`}
                    </td>
                    <td className="n">
                      {m.bounce_rate_14d == null ? "n/a" : `${m.bounce_rate_14d.toFixed(1)}%`}
                    </td>
                    <td className="n">{m.daily_send_cap}</td>
                    <td>
                      {m.status_reason ? (
                        m.status_reason
                      ) : (
                        <span className="note">None</span>
                      )}
                    </td>
                    <td className="n" style={{ whiteSpace: "nowrap" }}>
                      {m.status === "New" && (
                        <button
                          className="btn small primary"
                          disabled={busyKey === `warm-${m.id}`}
                          onClick={() =>
                            runAction(`warm-${m.id}`, async () => {
                              const res = await api.warmupAction(m.id, "start");
                              onToast(res.message);
                            })
                          }
                        >
                          Start warm-up
                        </button>
                      )}
                      {(m.status === "Warming" || m.status === "Ready") && (
                        <button
                          className="btn small"
                          disabled={busyKey === `warm-${m.id}`}
                          onClick={() =>
                            runAction(`warm-${m.id}`, async () => {
                              const res = await api.warmupAction(m.id, "pause");
                              onToast(res.message);
                            })
                          }
                        >
                          {m.status === "Warming" ? "Pause warm-up" : "Pause"}
                        </button>
                      )}
                      {(m.status === "Paused" || m.status === "Disconnected") && (
                        <button
                          className="btn small primary"
                          disabled={busyKey === `warm-${m.id}`}
                          onClick={() =>
                            runAction(`warm-${m.id}`, async () => {
                              const res = await api.warmupAction(m.id, "resume");
                              onToast(res.message);
                            })
                          }
                        >
                          {m.status === "Disconnected"
                            ? "Reconnect"
                            : complete
                              ? "Resume"
                              : "Resume warm-up"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
