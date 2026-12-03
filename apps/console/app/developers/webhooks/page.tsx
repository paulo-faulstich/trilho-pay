import { api, type Delivery, type Endpoint, type List, type TrilhoEvent } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { Nav, Pill } from "@/components/ui";
import { resendDelivery } from "../../actions";

export const dynamic = "force-dynamic";

export default async function WebhooksPage() {
  const [endpoints, deliveries, events] = await Promise.all([
    api<List<Endpoint>>("/v1/webhook_endpoints"),
    api<List<Delivery>>("/v1/webhook_deliveries?limit=30"),
    api<List<TrilhoEvent>>("/v1/events?limit=100"),
  ]);
  const eventType = new Map(events.data.map((e) => [e.id, e.type]));
  const url = new Map(endpoints.data.map((e) => [e.id, e.url.replace(/^https?:\/\//, "")]));

  return (
    <>
      <Nav active="Webhooks" />
      <section className="row">
        <div className="card grow-1">
          <h1 className="h2">Endpoints</h1>
          {endpoints.data.length === 0 && (
            <p className="empty">No endpoint yet. Register one with POST /v1/webhook_endpoints.</p>
          )}
          <ul style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 12 }}>
            {endpoints.data.map((endpoint) => (
              <li key={endpoint.id} style={{ padding: 16, borderRadius: 18, background: "var(--well)" }}>
                <div className="mono" style={{ overflowWrap: "anywhere" }}>{endpoint.url}</div>
                <div className="small mute" style={{ marginTop: 6 }}>
                  {endpoint.enabled_events.includes("*") ? "All events" : endpoint.enabled_events.join(", ")}
                </div>
              </li>
            ))}
          </ul>
          <p className="small mute" style={{ marginTop: 18 }}>
            Every delivery is signed. A failed delivery is retried up to 8 times over about 21 hours.
          </p>
        </div>

        <div className="card grow-2">
          <h2 className="h2">Latest deliveries</h2>
          {deliveries.data.length === 0 ? (
            <p className="empty">Nothing has been sent yet.</p>
          ) : (
            <div className="scroll" style={{ marginTop: 10 }}>
              <table style={{ minWidth: 640 }}>
                <thead>
                  <tr><th>Event</th><th>To</th><th>Result</th><th className="right">Created</th><th /></tr>
                </thead>
                <tbody>
                  {deliveries.data.map((delivery) => {
                    const last = delivery.attempt_log.at(-1);
                    return (
                      <tr key={delivery.id}>
                        <td className="mono">{eventType.get(delivery.event) ?? delivery.event}</td>
                        <td className="small mute">{url.get(delivery.endpoint) ?? "Deleted endpoint"}</td>
                        <td>
                          {delivery.status === "succeeded" && <Pill tone="ok">Delivered</Pill>}
                          {delivery.status === "failed" && <Pill tone="bad">Failed</Pill>}
                          {delivery.status === "pending" && <Pill tone="warn">{delivery.attempts ? "Retrying" : "Queued"}</Pill>}
                          <span className="small mute" style={{ marginLeft: 10 }}>
                            {delivery.attempts === 1 ? "1 attempt" : `${delivery.attempts} attempts`}
                            {last ? `, last answer ${last.status_code ?? "none"}` : ""}
                          </span>
                        </td>
                        <td className="right small mute" style={{ whiteSpace: "nowrap" }}>{dateTime(delivery.created_at)}</td>
                        <td className="right">
                          <form action={resendDelivery}>
                            <input type="hidden" name="delivery" value={delivery.id} />
                            <button className="btn btn-soft">Resend</button>
                          </form>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
