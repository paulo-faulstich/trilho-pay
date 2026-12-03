"use client";

import { useActionState } from "react";
import { createKey, type KeyFormState } from "@/app/actions";

const SCOPES: [string, string][] = [
  ["payments:read", "Read payments, events and deliveries"],
  ["payments:write", "Create payments"],
  ["refunds:write", "Refund payments"],
  ["accounts:read", "Read accounts and balances"],
  ["payouts:read", "Read payouts"],
  ["payouts:request", "Ask for payouts, which a person approves"],
];

export function NewKeyForm() {
  const [state, action, pending] = useActionState<KeyFormState, FormData>(createKey, {});
  return (
    <form action={action} style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {state.secret && (
        <div role="status" style={{ padding: 16, borderRadius: 16, background: "var(--accent-soft)" }}>
          <strong>Copy this key now</strong>
          <p className="small mute" style={{ marginTop: 4 }}>
            It is stored hashed and cannot be shown again.
          </p>
          <div className="secret" style={{ background: "#fff" }}>{state.secret}</div>
        </div>
      )}
      {state.error && <div role="alert" className="small" style={{ color: "#a8324a", fontWeight: 600 }}>{state.error}</div>}
      <label>
        Name
        <input name="name" required maxLength={80} placeholder="Support agent" />
      </label>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="small mute" style={{ fontWeight: 600, marginBottom: 8, padding: 0 }}>What it can do</legend>
        <div className="checks" style={{ flexDirection: "column", gap: 4 }}>
          {SCOPES.map(([scope, label]) => (
            <label key={scope}>
              <input type="checkbox" name="scopes" value={scope} defaultChecked={scope === "payments:read"} />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="form">
        <label style={{ flex: "1 1 120px" }}>
          Most per refund, in dollars
          <input name="per_action" type="number" min="0" step="0.01" defaultValue="50.00" />
        </label>
        <label style={{ flex: "1 1 120px" }}>
          Most in 24 hours, in dollars
          <input name="per_day" type="number" min="0" step="0.01" defaultValue="200.00" />
        </label>
      </div>
      <div>
        <button className="btn" disabled={pending}>{pending ? "Creating key" : "Create key"}</button>
      </div>
    </form>
  );
}
