import { randomUUID } from "node:crypto";
import { api, type List } from "@/lib/api";
import { dateTime, dayLong, money } from "@/lib/format";
import Link from "next/link";
import { AccountStatus, Nav, Pill } from "@/components/ui";
import { payOut } from "../actions";

export const dynamic = "force-dynamic";

type AccountRow = {
  id: string; name: string; created_at: string; pending: number; available: number; paid_out: number;
  status: string; flow: string | null;
};
type Payout = { id: string; account: string; amount: number; status: string; created_at: string };

export default async function AccountsPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const [accounts, payouts] = await Promise.all([
    api<List<AccountRow>>("/v1/accounts"),
    api<List<Payout>>("/v1/payouts?limit=8"),
  ]);
  const name = new Map(accounts.data.map((a) => [a.id, a.name]));
  const totals = accounts.data.reduce(
    (sum, a) => ({ pending: sum.pending + a.pending, available: sum.available + a.available, paid: sum.paid + a.paid_out }),
    { pending: 0, available: 0, paid: 0 },
  );

  return (
    <>
      <Nav active="Accounts" />
      {error && <div className="card notice bad" role="alert">{error}</div>}

      <section className="stats" aria-label="Balances across all accounts">
        <div className="card stat">
          <div>
            <div className="stat-label">Pending</div>
            <div className="stat-value">{money(totals.pending)}</div>
            <div className="stat-note">Settles 2 days after each payment, later on riskier tiers</div>
          </div>
        </div>
        <div className="card stat" style={{ "--tone": "#3fae8a" } as React.CSSProperties}>
          <div>
            <div className="stat-label">Available</div>
            <div className="stat-value">{money(totals.available)}</div>
            <div className="stat-note">Settled and ready to pay out</div>
          </div>
        </div>
        <div className="card stat" style={{ "--tone": "#9a85f5" } as React.CSSProperties}>
          <div>
            <div className="stat-label">Paid out</div>
            <div className="stat-value">{money(totals.paid)}</div>
            <div className="stat-note">Sent to the accounts' banks so far</div>
          </div>
        </div>
      </section>

      <section className="row">
        <div className="card grow-2">
          <div className="between">
            <h1 className="h2">Connected accounts</h1>
            <Link href="/accounts/new" className="btn btn-soft">Add an account</Link>
          </div>
          <div className="scroll" style={{ marginTop: 10 }}>
            <table style={{ minWidth: 680 }}>
              <thead>
                <tr>
                  <th>Account</th>
                  <th className="amount">Pending</th>
                  <th className="amount">Available</th>
                  <th className="amount">Paid out</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {accounts.data.map((account) => (
                  <tr key={account.id}>
                    <td>
                      <Link href={`/accounts/${account.id}`} className="name">{account.name}</Link>
                      <div className="sub">Connected {dayLong(account.created_at)}</div>
                      {account.status !== "active" && (
                        <div style={{ marginTop: 6 }}><AccountStatus status={account.status} flow={account.flow} /></div>
                      )}
                    </td>
                    <td className="amount" style={{ fontWeight: 600 }}>{money(account.pending)}</td>
                    <td className="amount">{money(account.available)}</td>
                    <td className="amount" style={{ fontWeight: 600 }}>{money(account.paid_out)}</td>
                    <td className="right">
                      {account.status !== "active" ? (
                        <span className="small mute nowrap">After verification</span>
                      ) : account.available > 0 ? (
                        <form action={payOut}>
                          <input type="hidden" name="account" value={account.id} />
                          <input type="hidden" name="idempotency_key" value={`console-payout-${randomUUID()}`} />
                          <button className="btn btn-soft nowrap">Pay out {money(account.available)}</button>
                        </form>
                      ) : (
                        <span className="small mute nowrap">Nothing to pay out</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card grow-1">
          <h2 className="h2">Latest payouts</h2>
          {payouts.data.length === 0 ? (
            <p className="empty">No payout yet. Funds can be paid out once they settle.</p>
          ) : (
            <ul style={{ marginTop: 6 }}>
              {payouts.data.map((payout) => (
                <li key={payout.id} className="between" style={{ padding: "13px 0", borderTop: "1px solid var(--line)" }}>
                  <span>
                    <span className="name">{name.get(payout.account) ?? payout.account}</span>
                    <div className="sub">{dateTime(payout.created_at)}</div>
                  </span>
                  <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <b>{money(payout.amount)}</b>
                    <Pill tone="ok">Paid</Pill>
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p className="small mute" style={{ marginTop: 14 }}>
            The bank is simulated, so a payout is paid the moment it is created.
          </p>
        </div>
      </section>
    </>
  );
}
