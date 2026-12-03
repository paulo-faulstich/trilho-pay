import Link from "next/link";
import { accountNames, api, type List, type Payment } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import { Nav, PaymentStatus } from "@/components/ui";

export const dynamic = "force-dynamic";

const FILTERS = [
  { label: "All", status: "" },
  { label: "Approved", status: "succeeded" },
  { label: "Declined", status: "failed" },
  { label: "Partly refunded", status: "partially_refunded" },
  { label: "Fully refunded", status: "refunded" },
];

export default async function PaymentsPage({
  searchParams,
}: {
  searchParams: Promise<{ status?: string; after?: string }>;
}) {
  const { status = "", after } = await searchParams;
  const query = new URLSearchParams({ limit: "25" });
  if (status) query.set("status", status);
  if (after) query.set("starting_after", after);
  const [payments, names] = await Promise.all([api<List<Payment>>(`/v1/payments?${query}`), accountNames()]);
  const last = payments.data.at(-1);

  return (
    <>
      <Nav active="Payments" />
      <div className="between">
        <h1 style={{ fontSize: 28, fontWeight: 800, letterSpacing: "-0.02em", paddingLeft: 6 }}>Payments</h1>
        <div className="filters" role="navigation" aria-label="Filter by status">
          {FILTERS.map((filter) => (
            <Link
              key={filter.label}
              href={filter.status ? `/payments?status=${filter.status}` : "/payments"}
              aria-current={filter.status === status ? "true" : undefined}
            >
              {filter.label}
            </Link>
          ))}
        </div>
      </div>
      <div className="card">
        {payments.data.length === 0 ? (
          <p className="empty">No payments match this filter.</p>
        ) : (
          <div className="scroll">
            <table style={{ minWidth: 760 }}>
              <thead>
                <tr>
                  <th>Account</th>
                  <th>Payment</th>
                  <th className="amount">Amount</th>
                  <th>Status</th>
                  <th className="right">Created</th>
                </tr>
              </thead>
              <tbody>
                {payments.data.map((payment) => (
                  <tr key={payment.id}>
                    <td>
                      <Link href={`/payments/${payment.id}`} className="name">
                        {names.get(payment.account) ?? payment.account}
                      </Link>
                      <div className="sub">{payment.description}</div>
                    </td>
                    <td className="mono mute">{payment.id}</td>
                    <td className="amount">{money(payment.amount)}</td>
                    <td><PaymentStatus payment={payment} /></td>
                    <td className="right small mute" style={{ whiteSpace: "nowrap" }}>{dateTime(payment.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {payments.has_more && last && (
          <div style={{ marginTop: 18 }}>
            <Link
              className="btn btn-soft"
              href={`/payments?${new URLSearchParams({ ...(status ? { status } : {}), after: last.id })}`}
            >
              Older payments
            </Link>
          </div>
        )}
      </div>
    </>
  );
}
