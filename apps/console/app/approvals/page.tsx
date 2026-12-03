import Link from "next/link";
import { accountNames, api, type List } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import { Nav, Pill } from "@/components/ui";
import { approvalTitle, plainWhy, type Approval } from "@/lib/approvals";
import { decideApproval } from "../actions";

export const dynamic = "force-dynamic";

export default async function ApprovalsPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const [waiting, decided, names] = await Promise.all([
    api<List<Approval>>("/v1/approvals?status=pending&limit=50"),
    api<List<Approval>>("/v1/approvals?limit=30"),
    accountNames(),
  ]);
  const history = decided.data.filter((a) => a.status !== "pending").slice(0, 10);

  return (
    <>
      <Nav active="Approvals" />
      {error && <div className="card notice bad" role="alert">{error}</div>}
      <div style={{ paddingLeft: 6 }}>
        <h1 style={{ fontSize: 28, fontWeight: 800, letterSpacing: "-0.02em" }}>Waiting for you</h1>
        <p className="mute" style={{ marginTop: 4 }}>
          What an agent asked for and may not do alone. Nothing moves until you approve.
        </p>
      </div>

      {waiting.data.length === 0 && (
        <div className="card"><p className="mute">Nothing is waiting. Requests appear here when an agent goes over a refund limit or asks for a payout.</p></div>
      )}

      <section className="row">
        {waiting.data.map((approval) => (
          <article key={approval.id} className="card" style={{ flex: "1 1 420px", display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="between" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
              <div>
                <h2 className="h2">{approvalTitle(approval, names)}</h2>
                <div className="small mute" style={{ marginTop: 2 }}>
                  Asked by {approval.requested_by ?? "a key"}, {dateTime(approval.created_at)}
                </div>
              </div>
              <div style={{ fontSize: 28, fontWeight: 800, letterSpacing: "-0.02em", flex: "none" }}>{money(approval.params.amount)}</div>
            </div>
            <div><Pill tone="warn">{plainWhy(approval.why)}</Pill></div>
            <dl style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {approval.params.payment && (
                <div>
                  <dt className="small mute" style={{ fontWeight: 600 }}>Payment</dt>
                  <dd style={{ margin: 0 }}>
                    <Link href={`/payments/${approval.params.payment}`} className="mono">{approval.params.payment}</Link>
                  </dd>
                </div>
              )}
              {approval.params.reason && (
                <div>
                  <dt className="small mute" style={{ fontWeight: 600 }}>Reason given to the customer</dt>
                  <dd style={{ margin: 0 }}>{approval.params.reason}</dd>
                </div>
              )}
              <div>
                <dt className="small mute" style={{ fontWeight: 600 }}>What the agent says</dt>
                <dd style={{ margin: "4px 0 0", padding: "12px 14px", borderRadius: 14, background: "var(--well)" }}>
                  {approval.note ?? "The agent left no note."}
                </dd>
              </div>
            </dl>
            <div className="small mute">The note is the agent's own words. Check the payment or the balance before you decide.</div>
            <div style={{ display: "flex", gap: 8, marginTop: "auto" }}>
              <form action={decideApproval}>
                <input type="hidden" name="approval" value={approval.id} />
                <input type="hidden" name="decision" value="approve" />
                <button className="btn">Approve {money(approval.params.amount)}</button>
              </form>
              <form action={decideApproval}>
                <input type="hidden" name="approval" value={approval.id} />
                <input type="hidden" name="decision" value="reject" />
                <button className="btn btn-quiet">Reject</button>
              </form>
            </div>
          </article>
        ))}
      </section>

      {history.length > 0 && (
        <div className="card">
          <h2 className="h2">Decided</h2>
          <div className="scroll" style={{ marginTop: 10 }}>
            <table style={{ minWidth: 640 }}>
              <thead>
                <tr><th>Request</th><th className="amount">Amount</th><th>Decision</th><th>Asked by</th><th className="right">Decided</th></tr>
              </thead>
              <tbody>
                {history.map((approval) => (
                  <tr key={approval.id}>
                    <td>
                      <span className="name">{approvalTitle(approval, names)}</span>
                      <div className="sub">{plainWhy(approval.why)}</div>
                    </td>
                    <td className="amount">{money(approval.params.amount)}</td>
                    <td>
                      <Pill tone={approval.status === "approved" ? "ok" : "quiet"}>
                        {approval.status === "approved" ? "Approved" : "Rejected"}
                      </Pill>
                      <span className="small mute" style={{ marginLeft: 8 }}>by {approval.decided_by ?? "a key"}</span>
                    </td>
                    <td className="small">{approval.requested_by}</td>
                    <td className="right small mute nowrap">{approval.decided_at ? dateTime(approval.decided_at) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
