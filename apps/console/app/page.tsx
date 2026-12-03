import Link from "next/link";
import { accountNames, api, type Delivery, type Endpoint, type List, type Overview, type Payment } from "@/lib/api";
import { day, duration, declineReason, money, moneyShort, percent, time, todayLong } from "@/lib/format";
import { Nav, Notice, PaymentStatus, Pill } from "@/components/ui";
import { createTestPayment, decideApproval } from "./actions";
import { approvalTitle, plainWhy, type Approval } from "@/lib/approvals";

export const dynamic = "force-dynamic";

function change(now: number, before: number): string | null {
  if (!before) return null;
  const delta = Math.round(((now - before) / before) * 100);
  if (delta === 0) return "Level with the 24 hours before";
  return `${Math.abs(delta)}% ${delta > 0 ? "above" : "below"} the 24 hours before`;
}

export default async function OverviewPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  const [overview, payments, names, endpoints, retrying, approvals] = await Promise.all([
    api<Overview>(`/v1/overview?tz=${encodeURIComponent(process.env.TRILHO_TZ ?? "America/New_York")}`),
    api<List<Payment>>("/v1/payments?limit=6"),
    accountNames(),
    api<List<Endpoint>>("/v1/webhook_endpoints"),
    api<List<Delivery>>("/v1/webhook_deliveries?status=pending&limit=50"),
    api<List<Approval>>("/v1/approvals?status=pending&limit=50"),
  ]);
  const last = overview.last_24_hours;
  const peak = Math.max(...overview.daily_volume.map((d) => d.volume), 1);
  const comparison = change(last.volume, last.previous_volume);
  const waiting = new Map<string, number>();
  for (const delivery of retrying.data) waiting.set(delivery.endpoint, (waiting.get(delivery.endpoint) ?? 0) + 1);

  return (
    <>
      <Nav
        active="Overview"
        waiting={approvals.data.length}
        action={
          <form action={createTestPayment}>
            <button className="btn">Create test payment</button>
          </form>
        }
      />
      {error && <Notice>{error}</Notice>}

      <section className="row stretch">
        <div className="hero">
          <span className="hero-art a" aria-hidden="true" />
          <span className="hero-art b" aria-hidden="true" />
          <span className="hero-art c" aria-hidden="true" />
          <span className="hero-art d" aria-hidden="true" />
          <div>
            <div className="hero-date">{todayLong()}</div>
            <h1>Payment volume, last 24 hours</h1>
            <div className="hero-figure">{money(last.volume)}</div>
            <div className="hero-pills">
              <span>{last.approved} payments</span>
              {comparison && <span>{comparison}</span>}
            </div>
          </div>
        </div>

        <div className="card approval">
          <div className="approval-text">
            <h2 className="h2">Approval rate</h2>
            <div className="approval-rate">{last.approval_rate === null ? "No data" : percent(last.approval_rate)}</div>
            <p className="small mute" style={{ marginTop: 8 }}>
              {last.declined === 0
                ? "No payments declined in the last 24 hours."
                : `${last.declined} declined in the last 24 hours, ${last.top_decline_count} for ${declineReason(last.top_decline_code)}.`}
            </p>
            <Link href="/payments?status=failed">See declined payments</Link>
          </div>
          <div className="chart">
            <div className="small mute" style={{ fontWeight: 600 }}>Volume by day, last 7 days</div>
            <div
              className="bars"
              role="img"
              aria-label={`Bar chart of daily payment volume. ${overview.daily_volume
                .map((d) => `${day(d.date + "T12:00:00Z")}: ${money(d.volume)}`)
                .join(", ")}`}
            >
              {overview.daily_volume.map((d, index) => {
                const today = index === overview.daily_volume.length - 1;
                return (
                  <div key={d.date} className={today ? "bar now" : "bar"}>
                    <b>{moneyShort(d.volume)}</b>
                    <i style={{ height: `${Math.round((d.volume / peak) * 190)}px` }} />
                    <span>{today ? "Today" : day(d.date + "T12:00:00Z")}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      <section className="stats" aria-label="Key numbers">
        <div className="card stat">
          <div>
            <div className="stat-label">Time to first payment</div>
            <div className="stat-value">
              {overview.time_to_first_payment_seconds === null ? "No data" : duration(overview.time_to_first_payment_seconds)}
            </div>
            <div className="stat-note">Median for accounts created in the last 7 days</div>
          </div>
        </div>
        <div className="card stat" style={{ "--tone": "#f0719a" } as React.CSSProperties}>
          <div>
            <div className="stat-label">Refunds, last 24 hours</div>
            <div className="stat-value">{money(last.refund_volume)}</div>
            <div className="stat-note">{last.refund_count === 1 ? "1 refund" : `${last.refund_count} refunds`}</div>
          </div>
        </div>
        <div className="card stat" style={{ "--tone": "#3fae8a" } as React.CSSProperties}>
          <div>
            <div className="stat-label">Webhook delivery</div>
            <div className="stat-value">
              {overview.webhooks.first_attempt_rate === null ? "No data" : percent(overview.webhooks.first_attempt_rate)}
            </div>
            <div className="stat-note">Delivered on the first attempt</div>
          </div>
        </div>
        <div className="card stat" style={{ "--tone": "#9a85f5" } as React.CSSProperties}>
          <div>
            <div className="stat-label">Connected accounts</div>
            <div className="stat-value">{overview.accounts.total}</div>
            <div className="stat-note">{overview.accounts.created_last_7_days} added in the last 7 days</div>
          </div>
        </div>
      </section>

      <section className="row">
        <div className="card grow-2">
          <div className="between">
            <h2 className="h2">Latest payments</h2>
            <Link href="/payments" className="btn btn-soft">All payments</Link>
          </div>
          <div className="scroll" style={{ marginTop: 12 }}>
            <table style={{ minWidth: 600 }}>
              <tbody>
                {payments.data.map((payment) => (
                  <tr key={payment.id}>
                    <td>
                      <Link href={`/payments/${payment.id}`} className="name">
                        {names.get(payment.account) ?? payment.account}
                      </Link>
                      <div className="sub">{payment.description}</div>
                    </td>
                    <td className="amount">{money(payment.amount)}</td>
                    <td><PaymentStatus payment={payment} /></td>
                    <td className="right small mute" style={{ whiteSpace: "nowrap" }}>{time(payment.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="stack grow-1">
        {approvals.data.length > 0 && (
          <div className="card">
            <div className="between">
              <h2 className="h2">Waiting for you</h2>
              <Link href="/approvals" className="btn btn-soft">Review all</Link>
            </div>
            <ul style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 12 }}>
              {approvals.data.slice(0, 2).map((approval) => (
                <li key={approval.id} style={{ padding: 16, borderRadius: 18, background: "var(--well)" }}>
                  <div className="between">
                    <span style={{ fontWeight: 700 }}>{approvalTitle(approval, names)}</span>
                    <span style={{ fontSize: 18, fontWeight: 800 }}>{money(approval.params.amount)}</span>
                  </div>
                  <div style={{ margin: "8px 0 12px" }}><Pill tone="warn">{plainWhy(approval.why)}</Pill></div>
                  <div style={{ display: "flex", gap: 8 }}>
                    <form action={decideApproval}>
                      <input type="hidden" name="approval" value={approval.id} />
                      <input type="hidden" name="decision" value="approve" />
                      <button className="btn">Approve</button>
                    </form>
                    <Link href="/approvals" className="btn btn-quiet">See details</Link>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="card">
          <div className="between">
            <h2 className="h2">Webhook endpoints</h2>
            <Link href="/developers/webhooks" className="btn btn-soft">Deliveries</Link>
          </div>
          {endpoints.data.length === 0 && <p className="empty">No endpoint registered yet.</p>}
          <ul style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 12 }}>
            {endpoints.data.map((endpoint) => (
              <li key={endpoint.id} style={{ padding: 16, borderRadius: 18, background: "var(--well)" }}>
                <div className="between">
                  <span className="mono" style={{ overflowWrap: "anywhere" }}>{endpoint.url.replace(/^https?:\/\//, "")}</span>
                  {waiting.get(endpoint.id) ? (
                    <Pill tone="warn">{waiting.get(endpoint.id)} retrying</Pill>
                  ) : (
                    <Pill tone="ok">Delivering</Pill>
                  )}
                </div>
                <div className="small mute" style={{ marginTop: 6 }}>
                  {endpoint.enabled_events.includes("*") ? "All events" : endpoint.enabled_events.join(", ")}
                </div>
              </li>
            ))}
          </ul>
        </div>
        </div>
      </section>
    </>
  );
}
