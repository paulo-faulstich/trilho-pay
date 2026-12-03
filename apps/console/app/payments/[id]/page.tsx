import { randomUUID } from "node:crypto";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  accountNames, api, ApiError,
  type Delivery, type Endpoint, type List, type PaymentDetail, type RequestLog, type TrilhoEvent,
} from "@/lib/api";
import { dayLong, declineReason, money, timeSeconds } from "@/lib/format";
import { Nav, Notice, PaymentStatus, Pill } from "@/components/ui";
import { refundPayment, resendDelivery } from "../../actions";

export const dynamic = "force-dynamic";

const LEDGER_NAMES: Record<string, string> = {
  customer_funds: "Customer funds",
  platform_fees: "Platform fee, 2.9% + $0.30",
  merchant_pending: "pending",
  merchant_available: "available",
};

type Step = { at: string; title: string; note: string; later?: boolean };

export default async function PaymentPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ error?: string }>;
}) {
  const { id } = await params;
  const { error } = await searchParams;
  let payment: PaymentDetail;
  try {
    payment = await api<PaymentDetail>(`/v1/payments/${id}`);
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 404) notFound();
    throw caught;
  }
  const resources = [payment.id, ...payment.refunds.map((r) => r.id)];
  const [names, endpoints, logs, ...eventLists] = await Promise.all([
    accountNames(),
    api<List<Endpoint>>("/v1/webhook_endpoints"),
    api<List<RequestLog>>(`/v1/request_logs?resource=${payment.id}&limit=5`),
    ...resources.map((resource) => api<List<TrilhoEvent>>(`/v1/events?resource=${resource}`)),
  ]);
  const events = eventLists.flatMap((list) => list.data);
  const deliveryLists = await Promise.all(
    events.map((event) => api<List<Delivery>>(`/v1/webhook_deliveries?event=${event.id}`)),
  );
  const deliveries = deliveryLists.flatMap((list, index) =>
    list.data.map((delivery) => ({ delivery, event: events[index] })),
  );
  const endpointUrl = new Map(endpoints.data.map((e) => [e.id, e.url.replace(/^https?:\/\//, "")]));
  const accountName = names.get(payment.account) ?? payment.account;
  const original = logs.data.findLast((log) => !log.replayed) ?? logs.data.at(-1);

  const approved = payment.status !== "failed" && payment.status !== "processing";
  const remaining = payment.amount - payment.amount_refunded;
  const kept = approved ? Math.max(payment.amount - payment.fee - payment.amount_refunded, 0) : 0;
  const share = (part: number) => (part / payment.amount) * 100;

  const steps: Step[] = [
    {
      at: payment.created_at,
      title: "Created",
      note: `${payment.created_by?.name ?? "API key"}${original?.idempotency_key ? `, idempotency key ${original.idempotency_key}` : ""}`,
    },
    approved
      ? { at: payment.created_at, title: "Approved", note: "Simulated processor" }
      : payment.status === "failed"
        ? { at: payment.created_at, title: "Declined", note: `Simulated processor: ${declineReason(payment.decline_code)}` }
        : { at: payment.created_at, title: "Processing", note: "Waiting for the simulated processor" },
    ...payment.refunds.map((refund) => ({
      at: refund.created_at,
      title: `${money(refund.amount)} refunded`,
      note: [
        refund.created_by?.kind === "restricted" ? `By ${refund.created_by.name}, inside its limit` : `By ${refund.created_by?.name ?? "API key"}`,
        refund.reason,
      ].filter(Boolean).join(". "),
    })),
  ].sort((a, b) => a.at.localeCompare(b.at));

  const debits = payment.ledger.filter((l) => l.direction === "debit").reduce((sum, l) => sum + l.amount, 0);
  const credits = payment.ledger.filter((l) => l.direction === "credit").reduce((sum, l) => sum + l.amount, 0);

  return (
    <>
      <Nav active="Payments" />
      <div className="crumb">
        <Link href="/payments">Payments</Link> / <span className="mono">{payment.id}</span>
      </div>
      {error && <div className="card notice bad" role="alert">{error}</div>}

      <section className="row stretch">
        <div className="card" style={{ flex: "1.6 1 560px" }}>
          <div className="between" style={{ alignItems: "flex-start" }}>
            <div>
              <div className="small mute" style={{ fontWeight: 600 }}>Payment on {dayLong(payment.created_at)}</div>
              <h1 className="amount-xl">{money(payment.amount)}</h1>
              <PaymentStatus payment={payment} />
            </div>
          </div>
          <dl className="facts">
            <div><dt>Account</dt><dd>{accountName}</dd></div>
            <div><dt>For</dt><dd>{payment.description ?? "No description"}</dd></div>
            <div><dt>Paid with</dt><dd className="mono">{payment.payment_method}</dd></div>
            <div><dt>Request</dt><dd className="mono">{original?.id ?? "Not logged"}</dd></div>
          </dl>
        </div>

        {approved ? (
          <div className="card ring-card grow-1">
            <div
              className="ring"
              role="img"
              aria-label={`${Math.round(share(kept))} percent kept by the account, ${Math.round(share(payment.amount_refunded))} percent refunded, ${Math.round(share(payment.fee))} percent platform fee`}
              style={{
                background: `conic-gradient(#5b4fe0 0 ${share(kept)}%, #f0719a ${share(kept)}% ${share(kept + payment.amount_refunded)}%, #8fd0f7 ${share(kept + payment.amount_refunded)}% 100%)`,
              }}
            >
              <div>
                <strong>{Math.round(share(kept))}%</strong>
                <span>to the account</span>
              </div>
            </div>
            <div className="split">
              <h2 className="h2">Where the {money(payment.amount)} went</h2>
              <ul style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                <li><span><i style={{ background: "#5b4fe0" }} />Net to account</span><b>{money(payment.amount - payment.fee - payment.amount_refunded)}</b></li>
                <li><span><i style={{ background: "#f0719a" }} />Refunded</span><b>{money(payment.amount_refunded)}</b></li>
                <li><span><i style={{ background: "#8fd0f7" }} />Platform fee</span><b>{money(payment.fee)}</b></li>
              </ul>
            </div>
          </div>
        ) : (
          <div className="card grow-1">
            <h2 className="h2">No money moved</h2>
            <p className="mute" style={{ marginTop: 8 }}>
              {payment.status === "failed"
                ? `The simulated processor declined this payment for ${declineReason(payment.decline_code)}. Nothing was written to the ledger.`
                : "This payment is still processing. Nothing is written to the ledger until it is approved."}
            </p>
          </div>
        )}
      </section>

      <section className="row">
        <div className="stack grow-1">
          <div className="card">
            <h2 className="h2" style={{ marginBottom: 20 }}>Timeline</h2>
            <ol className="timeline">
              {steps.map((step, index) => (
                <li key={index}>
                  <div className="rail">
                    <span className={step.later ? "dot later" : "dot"} aria-hidden="true" />
                    <span className="line" aria-hidden="true" />
                  </div>
                  <div className="body">
                    <span className="title">{step.title}</span>
                    <span className="small mute">{timeSeconds(step.at)}</span>
                    <div className="small mute" style={{ marginTop: 3 }}>{step.note}</div>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          {approved && remaining > 0 && (
            <div className="card">
              <h2 className="h2">Refund</h2>
              <p className="small mute" style={{ margin: "6px 0 16px" }}>
                Up to {money(remaining)} can still be refunded. The platform fee is not returned.
              </p>
              <form action={refundPayment} className="form">
                <input type="hidden" name="payment" value={payment.id} />
                <input type="hidden" name="idempotency_key" value={`console-refund-${randomUUID()}`} />
                <label>
                  Amount in dollars
                  <input name="amount" type="number" step="0.01" min="0.01" max={remaining / 100} defaultValue={(remaining / 100).toFixed(2)} required style={{ width: 150 }} />
                </label>
                <label style={{ flex: "1 1 180px" }}>
                  Reason
                  <input name="reason" maxLength={200} placeholder="One guest cancelled" />
                </label>
                <button className="btn">Refund</button>
              </form>
            </div>
          )}
        </div>

        <div className="stack" style={{ flex: "1.4 1 520px", minWidth: 0 }}>
          <div className="card">
            <div className="between">
              <h2 className="h2">Ledger</h2>
              {payment.ledger.length > 0 && (
                <Pill tone={debits === credits ? "ok" : "bad"}>
                  {debits === credits ? `Balanced, ${money(debits)} each side` : "Out of balance"}
                </Pill>
              )}
            </div>
            {payment.ledger.length === 0 ? (
              <p className="empty">No ledger lines. Only approved payments reach the ledger.</p>
            ) : (
              <div className="scroll" style={{ marginTop: 10 }}>
                <table style={{ minWidth: 460 }}>
                  <thead>
                    <tr><th>Entry</th><th>Ledger account</th><th className="amount">Debit</th><th className="amount">Credit</th></tr>
                  </thead>
                  <tbody>
                    {payment.ledger.map((line, index) => {
                      const first = index === 0 || payment.ledger[index - 1].reference_id !== line.reference_id;
                      const [kind] = line.ledger_account.split(":");
                      const label = kind.startsWith("merchant_") ? `${accountName}, ${LEDGER_NAMES[kind]}` : LEDGER_NAMES[kind];
                      return (
                        <tr key={index} className={first ? "group-start" : "group-rest"}>
                          <td style={{ fontWeight: 700, textTransform: "capitalize" }}>{first ? line.kind : ""}</td>
                          <td>{label}</td>
                          <td className="amount" style={{ fontWeight: 600 }}>{line.direction === "debit" ? money(line.amount) : ""}</td>
                          <td className="amount" style={{ fontWeight: 600 }}>{line.direction === "credit" ? money(line.amount) : ""}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="card">
            <h2 className="h2">Webhooks sent</h2>
            {deliveries.length === 0 ? (
              <p className="empty">No endpoint was subscribed when this happened.</p>
            ) : (
              <ul style={{ marginTop: 6 }}>
                {deliveries.map(({ delivery, event }) => {
                  const lastAttempt = delivery.attempt_log.at(-1);
                  return (
                    <li key={delivery.id} className="between" style={{ padding: "14px 0", borderTop: "1px solid var(--line)" }}>
                      <span>
                        <span className="mono">{event.type}</span>{" "}
                        <span className="small mute">to {endpointUrl.get(delivery.endpoint) ?? "a deleted endpoint"}</span>
                      </span>
                      <span style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <span className="small mute">
                          {delivery.attempts === 1 ? "1 attempt" : `${delivery.attempts} attempts`}
                          {lastAttempt ? `, ${lastAttempt.duration_ms} ms` : ""}
                        </span>
                        {delivery.status === "succeeded" && <Pill tone="ok">Delivered</Pill>}
                        {delivery.status === "failed" && <Pill tone="bad">Failed{lastAttempt?.status_code ? `, ${lastAttempt.status_code}` : ""}</Pill>}
                        {delivery.status === "pending" && <Pill tone="warn">{delivery.attempts ? "Retrying" : "Queued"}</Pill>}
                        <form action={resendDelivery}>
                          <input type="hidden" name="delivery" value={delivery.id} />
                          <input type="hidden" name="back" value={`/payments/${payment.id}`} />
                          <button className="btn btn-soft">Resend</button>
                        </form>
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {original && (
            <div className="card">
              <div className="between">
                <h2 className="h2">The request</h2>
                <span className="mono mute">
                  {original.method} {original.path}, {original.status} in {original.duration_ms} ms
                </span>
              </div>
              <pre>{JSON.stringify(original.request_body, null, 2)}</pre>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
