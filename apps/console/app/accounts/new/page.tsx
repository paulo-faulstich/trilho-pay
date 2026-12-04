import { Nav } from "@/components/ui";
import { createAccount } from "../../actions";

export default async function NewAccountPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return (
    <>
      <Nav active="Accounts" />
      {error && <div className="card notice bad" role="alert">{error}</div>}
      <div className="card" style={{ maxWidth: 720 }}>
        <h1 className="h2">Add an account</h1>
        <p className="small mute" style={{ margin: "6px 0 20px" }}>
          A connected account is one of your merchants. Pick how it starts: that choice is what the onboarding experiment compares.
        </p>
        <form action={createAccount} style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <label>
            Business name
            <input name="name" required maxLength={120} placeholder="Slate Boxing Club" />
          </label>
          <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="small mute" style={{ fontWeight: 600, marginBottom: 10, padding: 0 }}>How it starts</legend>
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <label style={{ flexDirection: "row", gap: 12, alignItems: "flex-start", color: "var(--ink)", fontWeight: 500, padding: 16, borderRadius: 16, background: "var(--well)" }}>
                <input type="radio" name="flow" value="upfront" defaultChecked style={{ minHeight: 0, width: 18, height: 18, marginTop: 3, accentColor: "var(--accent)" }} />
                <span>
                  <b>Verify first</b>
                  <span className="small mute" style={{ display: "block", fontWeight: 400 }}>
                    No payments until the business details are in and the checks pass.
                  </span>
                </span>
              </label>
              <label style={{ flexDirection: "row", gap: 12, alignItems: "flex-start", color: "var(--ink)", fontWeight: 500, padding: 16, borderRadius: 16, background: "var(--well)" }}>
                <input type="radio" name="flow" value="pay_first" style={{ minHeight: 0, width: 18, height: 18, marginTop: 3, accentColor: "var(--accent)" }} />
                <span>
                  <b>Take payments first</b>
                  <span className="small mute" style={{ display: "block", fontWeight: 400 }}>
                    Payments start at once, up to $500.00 in total. Payouts wait until the account is verified.
                  </span>
                </span>
              </label>
            </div>
          </fieldset>
          <div><button className="btn">Create account</button></div>
        </form>
      </div>
    </>
  );
}
