import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { dateTime, dayLong, money } from "@/lib/format";
import { AccountStatus, Nav, Pill } from "@/components/ui";
import { reviewAccount, submitOnboarding } from "../../actions";

export const dynamic = "force-dynamic";

type Check = { check: string; outcome: "pass" | "flag" | "fail"; note: string };
type Account = {
  id: string; name: string; status: string; risk_tier: string; flow: string | null;
  limits: { max_payment: number; settlement_days: number; unverified_volume_cap: number | null };
  onboarding: null | {
    business_type: string; years_operating: number; expected_monthly_volume: number;
    sells_prepaid: boolean; website: string | null; checks: Check[]; submitted_at: string;
  };
  verified_at: string | null; created_at: string; pending: number; available: number;
};

const TYPES: [string, string][] = [
  ["fitness_studio", "Fitness studio"], ["wellness", "Wellness"], ["sports_club", "Sports club"],
  ["education", "Education"], ["retail", "Retail"], ["gambling", "Gambling"], ["other", "Other"],
];
const TIER_NAMES: Record<string, string> = { standard: "Standard", review: "Review", restricted: "Restricted" };

export default async function AccountPage({
  params, searchParams,
}: { params: Promise<{ id: string }>; searchParams: Promise<{ error?: string }> }) {
  const { id } = await params;
  const { error } = await searchParams;
  let account: Account;
  try {
    account = await api<Account>(`/v1/accounts/${id}`);
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 404) notFound();
    throw caught;
  }
  const details = account.onboarding;
  const typeName = new Map(TYPES);

  return (
    <>
      <Nav active="Accounts" />
      <div className="crumb"><Link href="/accounts">Accounts</Link> / {account.name}</div>
      {error && <div className="card notice bad" role="alert">{error}</div>}

      <section className="row stretch">
        <div className="card" style={{ flex: "1.4 1 520px" }}>
          <div className="small mute" style={{ fontWeight: 600 }}>Connected {dayLong(account.created_at)}</div>
          <h1 style={{ margin: "6px 0 12px", fontSize: 40, fontWeight: 800, letterSpacing: "-0.03em", lineHeight: 1.1 }}>{account.name}</h1>
          <AccountStatus status={account.status} flow={account.flow} />
          <dl className="facts">
            <div><dt>Risk tier</dt><dd>{TIER_NAMES[account.risk_tier]}</dd></div>
            <div><dt>Largest payment</dt><dd>{account.limits.max_payment ? money(account.limits.max_payment) : "None allowed"}</dd></div>
            <div><dt>Funds settle in</dt><dd>{account.limits.settlement_days} days</dd></div>
            <div><dt>Started with</dt><dd>{account.flow === "pay_first" ? "Payments first" : account.flow === "upfront" ? "Verification first" : "No onboarding"}</dd></div>
          </dl>
        </div>
        <div className="card grow-1">
          <h2 className="h2">Balance</h2>
          <ul style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 14 }}>
            <li className="between"><span className="mute">Pending</span><b style={{ fontSize: 20 }}>{money(account.pending)}</b></li>
            <li className="between"><span className="mute">Available</span><b style={{ fontSize: 20 }}>{money(account.available)}</b></li>
          </ul>
          <p className="small mute" style={{ marginTop: 16 }}>
            {account.status === "active"
              ? "Available funds can be paid out from the Accounts screen."
              : account.limits.unverified_volume_cap
                ? `Unverified: it can take ${money(account.limits.unverified_volume_cap)} in total, and payouts wait until it is verified.`
                : "Payouts wait until the account is verified."}
          </p>
        </div>
      </section>

      {account.status === "review" && (
        <div className="card notice" style={{ borderLeftColor: "#b9770e" }}>
          <div className="between">
            <div>
              <h2 className="h2">The checks flagged this account</h2>
              <p className="small mute" style={{ marginTop: 4 }}>
                Until you decide it stays on the review tier: smaller payments and slower settlement.
              </p>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <form action={reviewAccount}>
                <input type="hidden" name="account" value={account.id} />
                <input type="hidden" name="decision" value="approve" />
                <button className="btn">Approve, move to standard</button>
              </form>
              <form action={reviewAccount}>
                <input type="hidden" name="account" value={account.id} />
                <input type="hidden" name="decision" value="restrict" />
                <button className="btn btn-quiet">Restrict</button>
              </form>
            </div>
          </div>
        </div>
      )}

      {details ? (
        <section className="row">
          <div className="card grow-2">
            <div className="between">
              <h2 className="h2">Verification checks</h2>
              <Pill tone="quiet">Simulated</Pill>
            </div>
            <div className="scroll" style={{ marginTop: 10 }}>
              <table style={{ minWidth: 520 }}>
                <tbody>
                  {details.checks.map((check) => (
                    <tr key={check.check}>
                      <td style={{ fontWeight: 700, whiteSpace: "nowrap" }}>{check.check}</td>
                      <td>
                        <Pill tone={check.outcome === "pass" ? "ok" : check.outcome === "flag" ? "warn" : "bad"}>
                          {check.outcome === "pass" ? "Passed" : check.outcome === "flag" ? "Flagged" : "Failed"}
                        </Pill>
                      </td>
                      <td className="small mute">{check.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small mute" style={{ marginTop: 14 }}>
              These checks read what was typed into the form and apply fixed rules. Nothing is verified against a registry or a document.
            </p>
          </div>
          <div className="card grow-1">
            <h2 className="h2">What the business told us</h2>
            <dl style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="between"><dt className="mute">Kind of business</dt><dd style={{ margin: 0, fontWeight: 700 }}>{typeName.get(details.business_type)}</dd></div>
              <div className="between"><dt className="mute">Years operating</dt><dd style={{ margin: 0, fontWeight: 700 }}>{details.years_operating}</dd></div>
              <div className="between"><dt className="mute">Expected volume a month</dt><dd style={{ margin: 0, fontWeight: 700 }}>{money(details.expected_monthly_volume)}</dd></div>
              <div className="between"><dt className="mute">Sells prepaid passes</dt><dd style={{ margin: 0, fontWeight: 700 }}>{details.sells_prepaid ? "Yes" : "No"}</dd></div>
              <div className="between"><dt className="mute">Website</dt><dd style={{ margin: 0, fontWeight: 700, overflowWrap: "anywhere" }}>{details.website ?? "None given"}</dd></div>
            </dl>
            <p className="small mute" style={{ marginTop: 14 }}>Submitted {dateTime(details.submitted_at)}</p>
          </div>
        </section>
      ) : account.status === "onboarding" ? (
        <div className="card" style={{ maxWidth: 760 }}>
          <h2 className="h2">Finish onboarding</h2>
          <p className="small mute" style={{ margin: "6px 0 20px" }}>
            Five questions about the business. The answers set its risk tier, and the tier sets its limits.
          </p>
          <form action={submitOnboarding} style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <input type="hidden" name="account" value={account.id} />
            <div className="form">
              <label style={{ flex: "1 1 200px" }}>
                Kind of business
                <select name="business_type" defaultValue="fitness_studio">
                  {TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <label style={{ flex: "1 1 140px" }}>
                Years operating
                <input name="years_operating" type="number" min="0" max="200" defaultValue="3" required />
              </label>
              <label style={{ flex: "1 1 200px" }}>
                Expected volume a month, in dollars
                <input name="expected_monthly_volume" type="number" min="0" step="1" defaultValue="12000" required />
              </label>
            </div>
            <label>
              Website
              <input name="website" type="url" maxLength={300} placeholder="https://slateboxing.example" />
            </label>
            <div className="checks">
              <label><input type="checkbox" name="sells_prepaid" />Sells passes or packs paid in advance</label>
            </div>
            <div><button className="btn">Run the checks</button></div>
          </form>
        </div>
      ) : (
        <div className="card"><p className="mute">This account was created without onboarding, so there are no checks to show.</p></div>
      )}
    </>
  );
}
