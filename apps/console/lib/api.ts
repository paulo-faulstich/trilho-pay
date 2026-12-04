import "server-only";

// The console talks to the API from the server only. The secret key lives in
// .env.local and never reaches the browser.
const API_URL = process.env.TRILHO_API_URL ?? "http://127.0.0.1:8417";
const KEY = process.env.TRILHO_CONSOLE_KEY ?? "";
export const TZ = process.env.TRILHO_TZ ?? "America/New_York";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit & { idempotencyKey?: string } = {}): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${KEY}` };
  if (init.body) headers["Content-Type"] = "application/json";
  if (init.idempotencyKey) headers["Idempotency-Key"] = init.idempotencyKey;
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(0, "api_unreachable", `The API at ${API_URL} is not answering.`);
  }
  const body = await response.json();
  if (!response.ok) {
    throw new ApiError(response.status, body?.error?.code ?? "error", body?.error?.message ?? "Request failed.");
  }
  return body as T;
}

export type List<T> = { data: T[]; has_more: boolean };

export type Account = { id: string; name: string; created_at: string; status: string };

export type Payment = {
  id: string;
  account: string;
  amount: number;
  fee: number;
  net: number;
  amount_refunded: number;
  status: "succeeded" | "failed" | "processing" | "partially_refunded" | "refunded";
  payment_method: string;
  decline_code: string | null;
  description: string | null;
  created_at: string;
};

export type KeyRef = { name: string; kind: "secret" | "restricted" } | null;

export type Refund = {
  id: string;
  amount: number;
  reason: string | null;
  created_at: string;
  created_by: KeyRef;
};

export type LedgerLine = {
  kind: string;
  reference_id: string;
  ledger_account: string;
  direction: "debit" | "credit";
  amount: number;
};

export type PaymentDetail = Payment & { created_by: KeyRef; refunds: Refund[]; ledger: LedgerLine[] };

export type TrilhoEvent = { id: string; type: string; created_at: string };

export type Delivery = {
  id: string;
  event: string;
  endpoint: string;
  status: "pending" | "succeeded" | "failed";
  attempts: number;
  next_attempt_at: string | null;
  created_at: string;
  attempt_log: { attempt: number; status_code: number | null; error: string | null; duration_ms: number; created_at: string }[];
};

export type Endpoint = { id: string; url: string; enabled_events: string[]; created_at: string };

export type ApiKey = {
  id: string;
  kind: "secret" | "restricted";
  name: string;
  last4: string;
  scopes: string[];
  refund_limit_per_action: number | null;
  refund_limit_per_day: number | null;
  created_at: string;
  revoked_at: string | null;
};

export type RequestLog = {
  id: string;
  method: string;
  path: string;
  status: number;
  api_key: string | null;
  idempotency_key: string | null;
  replayed: boolean;
  resource: string | null;
  request_body: Record<string, unknown> | null;
  duration_ms: number;
  created_at: string;
};

export type Overview = {
  last_24_hours: {
    volume: number;
    previous_volume: number;
    attempts: number;
    approved: number;
    declined: number;
    approval_rate: number | null;
    top_decline_code: string | null;
    top_decline_count: number;
    refund_count: number;
    refund_volume: number;
  };
  daily_volume: { date: string; volume: number }[];
  time_to_first_payment_seconds: number | null;
  accounts: { total: number; created_last_7_days: number };
  webhooks: { attempted: number; first_attempt_rate: number | null; retrying: number; failed: number };
};

export async function accountNames(): Promise<Map<string, string>> {
  const accounts = await api<List<Account>>("/v1/accounts");
  return new Map(accounts.data.map((a) => [a.id, a.name]));
}

export type AgentStep = {
  id: string; method: string; path: string; status: number; resource: string | null;
  request_body: Record<string, unknown> | null; duration_ms: number; created_at: string;
};

export type AgentRun = {
  id: string; task: string; model: string | null; summary: string | null; status: "running" | "finished";
  api_key_name: string | null; calls: number; executed: number; waiting_for_approval: number; refused: number;
  started_at: string; finished_at: string | null; steps?: AgentStep[];
};
