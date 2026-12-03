import { money } from "./format";

export type Approval = {
  id: string;
  kind: "refund" | "payout";
  status: "pending" | "approved" | "rejected";
  why: string;
  params: { payment?: string; account?: string; amount: number; reason?: string | null };
  note: string | null;
  requested_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  result: string | null;
  created_at: string;
};

export function approvalTitle(approval: Approval, names: Map<string, string>): string {
  return approval.kind === "payout"
    ? `Pay out to ${names.get(approval.params.account ?? "") ?? "an account"}`
    : "Refund a payment";
}

// The API states limits in cents. People read dollars.
export function plainWhy(why: string): string {
  return why.replace(/(\d+) cents/g, (_, cents) => money(Number(cents))).replace(/has already refunded (\d+)\./, (_, cents) => `has already refunded ${money(Number(cents))}.`);
}
