"use server";

import { randomUUID } from "node:crypto";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, ApiError, type Account, type List, type Payment } from "@/lib/api";

const ITEMS: [string, number][] = [
  ["Spin class", 3800],
  ["Reformer class, 2 guests", 7600],
  ["Day pass", 2800],
  ["Monthly pass", 18900],
  ["Drop-in", 6000],
];

function back(path: string, params: Record<string, string>): never {
  redirect(`${path}?${new URLSearchParams(params)}`);
}

export async function createTestPayment() {
  const accounts = await api<List<Account>>("/v1/accounts");
  // Only a verified account can take any payment; one in onboarding or restricted would refuse it.
  const verified = accounts.data.filter((item) => item.status === "active");
  if (verified.length === 0) back("/", { error: "Create a connected account and finish its onboarding first." });
  const account = verified[Math.floor(Math.random() * verified.length)];
  const [description, amount] = ITEMS[Math.floor(Math.random() * ITEMS.length)];
  const payment = await api<Payment>("/v1/payments", {
    method: "POST",
    idempotencyKey: `console-${randomUUID()}`,
    body: JSON.stringify({ account: account.id, amount, payment_method: "pm_test_approved", description }),
  });
  redirect(`/payments/${payment.id}`);
}

export async function refundPayment(formData: FormData) {
  const payment = String(formData.get("payment"));
  const dollars = Number(formData.get("amount"));
  const path = `/payments/${payment}`;
  if (!Number.isFinite(dollars) || dollars <= 0) back(path, { error: "Enter a refund amount above zero." });
  try {
    await api("/v1/refunds", {
      method: "POST",
      // One key per form render: a double click cannot refund twice.
      idempotencyKey: String(formData.get("idempotency_key")),
      body: JSON.stringify({
        payment,
        amount: Math.round(dollars * 100),
        reason: String(formData.get("reason") || "") || null,
      }),
    });
  } catch (error) {
    if (error instanceof ApiError) back(path, { error: error.message });
    throw error;
  }
  revalidatePath(path);
  redirect(path);
}

export async function resendDelivery(formData: FormData) {
  await api(`/v1/webhook_deliveries/${formData.get("delivery")}/resend`, { method: "POST" });
  const path = String(formData.get("back") || "/developers/webhooks");
  revalidatePath(path);
  redirect(path);
}

export type KeyFormState = { secret?: string; error?: string };

export async function createKey(_: KeyFormState, formData: FormData): Promise<KeyFormState> {
  const limit = (name: string) => {
    const value = String(formData.get(name) || "");
    return value ? Math.round(Number(value) * 100) : null;
  };
  try {
    const created = await api<{ secret: string }>("/v1/api_keys", {
      method: "POST",
      body: JSON.stringify({
        name: String(formData.get("name") || "").trim() || "Restricted key",
        scopes: formData.getAll("scopes").map(String),
        refund_limit_per_action: limit("per_action"),
        refund_limit_per_day: limit("per_day"),
      }),
    });
    revalidatePath("/developers/keys");
    // Returned to the form that asked, shown once, never put in a URL or stored.
    return { secret: created.secret };
  } catch (error) {
    if (error instanceof ApiError) return { error: error.message };
    throw error;
  }
}

export async function revokeKey(formData: FormData) {
  try {
    await api(`/v1/api_keys/${formData.get("key")}`, { method: "DELETE" });
  } catch (error) {
    if (error instanceof ApiError) back("/developers/keys", { error: error.message });
    throw error;
  }
  revalidatePath("/developers/keys");
  redirect("/developers/keys");
}

export async function payOut(formData: FormData) {
  try {
    await api("/v1/payouts", {
      method: "POST",
      idempotencyKey: String(formData.get("idempotency_key")),
      body: JSON.stringify({ account: String(formData.get("account")) }),
    });
  } catch (error) {
    if (error instanceof ApiError) back("/accounts", { error: error.message });
    throw error;
  }
  revalidatePath("/accounts");
  redirect("/accounts");
}

export async function decideApproval(formData: FormData) {
  const decision = formData.get("decision") === "approve" ? "approve" : "reject";
  try {
    await api(`/v1/approvals/${formData.get("approval")}/${decision}`, { method: "POST" });
  } catch (error) {
    if (error instanceof ApiError) back("/approvals", { error: `Not ${decision === "approve" ? "approved" : "rejected"}: ${error.message}` });
    throw error;
  }
  revalidatePath("/approvals");
  redirect("/approvals");
}

export async function createAccount(formData: FormData) {
  let id: string;
  try {
    const account = await api<{ id: string }>("/v1/accounts", {
      method: "POST",
      body: JSON.stringify({ name: String(formData.get("name") || "").trim(), flow: String(formData.get("flow")) }),
    });
    id = account.id;
  } catch (error) {
    if (error instanceof ApiError) back("/accounts/new", { error: error.message });
    throw error;
  }
  redirect(`/accounts/${id}`);
}

export async function submitOnboarding(formData: FormData) {
  const account = String(formData.get("account"));
  const path = `/accounts/${account}`;
  try {
    await api(`/v1/accounts/${account}/onboarding`, {
      method: "POST",
      body: JSON.stringify({
        business_type: String(formData.get("business_type")),
        years_operating: Number(formData.get("years_operating") || 0),
        expected_monthly_volume: Math.round(Number(formData.get("expected_monthly_volume") || 0) * 100),
        sells_prepaid: formData.get("sells_prepaid") === "on",
        website: String(formData.get("website") || "").trim() || null,
      }),
    });
  } catch (error) {
    if (error instanceof ApiError) back(path, { error: error.message });
    throw error;
  }
  revalidatePath(path);
  redirect(path);
}

export async function reviewAccount(formData: FormData) {
  const account = String(formData.get("account"));
  const path = `/accounts/${account}`;
  try {
    await api(`/v1/accounts/${account}/review`, {
      method: "POST",
      body: JSON.stringify({ approve: formData.get("decision") === "approve" }),
    });
  } catch (error) {
    if (error instanceof ApiError) back(path, { error: error.message });
    throw error;
  }
  revalidatePath(path);
  redirect(path);
}
