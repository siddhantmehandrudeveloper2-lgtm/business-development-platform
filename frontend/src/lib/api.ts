export interface ProviderStatus {
  cloudflare_live: boolean;
  instantly_live: boolean;
  workspace_live: boolean;
  database_engine: string;
}

export interface DomainItem {
  id: string;
  name: string;
  brand: "capi" | "eag";
  registrar: string;
  cloudflare_zone_id: string | null;
  status: string;
  renews_in_days: number | null;
  mx_ok: boolean;
  spf_ok: boolean;
  dkim_ok: boolean;
  dmarc_ok: boolean;
  dns_provider: string;
  last_dns_check_at: string | null;
  dns_notes: string | null;
  mailbox_count: number;
}

export interface DomainSearchResult {
  domain: string;
  available: boolean;
  owned: boolean;
  price_usd: number;
  registrar: string;
  mode: string;
}

export interface MailboxItem {
  id: string;
  address: string;
  domain_id: string;
  domain_name: string;
  brand: "capi" | "eag";
  provider: string;
  instantly_account_id: string | null;
  status: string;
  status_reason: string;
  warmup_enabled: boolean;
  warmup_day: number;
  warmup_target_days: number;
  warmup_emails_today: number;
  inbox_placement_pct: number | null;
  bounce_rate_14d: number | null;
  daily_send_cap: number;
  last_synced_at: string | null;
}

export interface MailboxHealthSummary {
  ready_count: number;
  daily_send_capacity: number;
  warming_count: number;
  new_count: number;
  paused_or_disconnected_count: number;
  monitoring_count: number;
  total_mailboxes: number;
  total_domains: number;
  active_domains: number;
}

export interface ActionResult {
  ok: boolean;
  message: string;
  mode: string;
  details?: Record<string, unknown>;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  getProviderStatus: () => request<ProviderStatus>("/api/settings/providers"),
  getDomains: () => request<DomainItem[]>("/api/domains"),
  searchDomains: (query: string) =>
    request<DomainSearchResult[]>("/api/domains/search", {
      method: "POST",
      body: JSON.stringify({ query }),
    }),
  purchaseDomain: (domain: string, brand: "capi" | "eag") =>
    request<DomainItem>("/api/domains/purchase", {
      method: "POST",
      body: JSON.stringify({ domain, brand, registrar: "Cloudflare" }),
    }),
  approveDomain: (id: string) =>
    request<DomainItem>(`/api/domains/${id}/approve`, { method: "POST" }),
  setupDomainDns: (id: string, provider: string, dkimValue?: string) =>
    request<ActionResult>(`/api/domains/${id}/dns/setup`, {
      method: "POST",
      body: JSON.stringify({
        provider,
        dkim_value: dkimValue || null,
        dmarc_policy: "none",
      }),
    }),
  verifyDomainDns: (id: string) =>
    request<ActionResult>(`/api/domains/${id}/dns/verify`, { method: "POST" }),
  syncCloudflare: () =>
    request<ActionResult>("/api/domains/sync-cloudflare", { method: "POST" }),

  getMailboxes: () => request<MailboxItem[]>("/api/mailboxes"),
  getMailboxHealth: () => request<MailboxHealthSummary>("/api/mailboxes/health"),
  provisionMailbox: (payload: {
    local_part: string;
    domain_id: string;
    provider: string;
    auto_start_warmup: boolean;
  }) =>
    request<MailboxItem>("/api/mailboxes/provision", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  warmupAction: (id: string, action: "start" | "pause" | "resume") =>
    request<ActionResult>(`/api/mailboxes/${id}/warmup/${action}`, {
      method: "POST",
    }),
  simulateWarmupDay: () =>
    request<ActionResult>("/api/mailboxes/warmup/simulate-day", {
      method: "POST",
    }),
  syncInstantly: () =>
    request<ActionResult>("/api/mailboxes/sync-instantly", { method: "POST" }),
};
