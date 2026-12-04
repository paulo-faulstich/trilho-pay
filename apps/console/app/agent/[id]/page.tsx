import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError, type Account, type AgentRun, type AgentStep, type List } from "@/lib/api";
import { dateTime, money, timeSeconds } from "@/lib/format";
import { RunOutcome } from "@/lib/agent";
import { Nav, Pill } from "@/components/ui";

export const dynamic = "force-dynamic";

type Told = { text: string; href?: string; link?: string; tone: "ok" | "warn" | "bad" | "quiet"; label: string };

/** One API call in plain words. The call itself is shown next to it, so nothing is hidden by the wording. */
function tell(step: AgentStep, accountName: Map<string, string>): Told {
  const [path, query = ""] = step.path.split("?");
  const params = new URLSearchParams(query);
  const body = step.request_body ?? {};
  const amount = typeof body.amount === "number" ? money(body.amount) : "the rest";
  const read: Pick<Told, "tone" | "label"> = { tone: "quiet", label: "Read" };
  const failed: Pick<Told, "tone" | "label"> = { tone: "bad", label: `Refused, ${step.status}` };

  if (step.method === "GET") {
    if (step.status >= 400) return { text: `Asked for ${path} and was refused`, ...failed };
    if (path === "/v1/accounts") return { text: "Listed the connected accounts", ...read };
    if (path === "/v1/payments") {
      const account = params.get("account");
      return { text: account ? `Listed the payments of ${accountName.get(account) ?? account}` : "Listed payments", ...read };
    }
    if (path.startsWith("/v1/payments/")) {
      const id = path.split("/")[3];
      return { text: "Read one payment in full", href: `/payments/${id}`, link: id, ...read };
    }
    if (path.endsWith("/balance")) return { text: `Checked the balance of ${accountName.get(path.split("/")[3]) ?? "an account"}`, ...read };
    if (path === "/v1/approvals") return { text: "Checked the requests it has waiting", ...read };
    if (path === "/v1/webhook_deliveries") return { text: "Looked at webhook deliveries", ...read };
    return { text: `Read ${path}`, ...read };
  }
  const payment = typeof body.payment === "string" ? body.payment : undefined;
  if (path === "/v1/refunds") {
    const link = payment ? { href: `/payments/${payment}`, link: payment } : {};
    if (step.status === 201) return { text: `Refunded ${amount}`, ...link, tone: "ok", label: "Done" };
    if (step.status === 202)
      return { text: `Asked to refund ${amount}. Over its limit, so nothing moved`, href: "/approvals", link: "See it in Approvals", tone: "warn", label: "Waiting for a person" };
    return { text: `Tried to refund ${amount}`, ...link, ...failed };
  }
  if (path === "/v1/payouts") {
    const account = typeof body.account === "string" ? (accountName.get(body.account) ?? body.account) : "an account";
    if (step.status === 202)
      return { text: `Asked for a payout to ${account}. Payouts always need a person`, href: "/approvals", link: "See it in Approvals", tone: "warn", label: "Waiting for a person" };
    return { text: `Tried to pay out ${account}`, ...failed };
  }
  return { text: `${step.method} ${path}`, ...(step.status < 300 ? { tone: "ok" as const, label: "Done" } : failed) };
}

export default async function AgentRunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let run: AgentRun;
  try {
    run = await api<AgentRun>(`/v1/agent_runs/${id}`);
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 404) notFound();
    throw caught;
  }
  const accounts = await api<List<Account>>("/v1/accounts");
  const accountName = new Map(accounts.data.map((a) => [a.id, a.name]));
  const steps = run.steps ?? [];

  return (
    <>
      <Nav active="Agent" />
      <div className="crumb"><Link href="/agent">Agent runs</Link> / <span className="mono">{run.id}</span></div>

      <section className="row stretch">
        <div className="card" style={{ flex: "1.5 1 560px" }}>
          <div className="between">
            <span className="small mute" style={{ fontWeight: 600 }}>The request</span>
            <RunOutcome run={run} />
          </div>
          <p data-run="task" style={{ margin: "12px 0 0", fontSize: 24, fontWeight: 700, letterSpacing: "-0.015em", lineHeight: 1.3 }}>
            {run.task}
          </p>
          <dl className="facts">
            <div><dt>Given to</dt><dd>{run.api_key_name ?? "Unknown key"}</dd></div>
            <div><dt>Model</dt><dd>{run.model ?? "Not recorded"}</dd></div>
            <div><dt>Started</dt><dd>{dateTime(run.started_at)}</dd></div>
            <div><dt>API calls</dt><dd>{run.calls}</dd></div>
          </dl>
        </div>
        <div className="card grow-1" data-run="answer">
          <span className="small mute" style={{ fontWeight: 600 }}>What the agent said</span>
          <p style={{ marginTop: 12, lineHeight: 1.55 }}>{run.summary ?? "It has not finished yet."}</p>
        </div>
      </section>

      <div className="card">
        <div className="between">
          <h2 className="h2">What it did</h2>
          <span className="small mute">From the API&apos;s request log for this run, not from the agent&apos;s account of it</span>
        </div>
        {steps.length === 0 ? (
          <p className="mute" style={{ marginTop: 16 }}>No API calls were made under this run.</p>
        ) : (
          <ol className="timeline" style={{ marginTop: 18 }}>
            {steps.map((step) => {
              const told = tell(step, accountName);
              return (
                <li key={step.id} data-run="step">
                  <div className="rail"><span className={`dot${step.method === "GET" ? " later" : ""}`} /><span className="line" /></div>
                  <div className="body" style={{ flex: 1 }}>
                    <div className="between">
                      <span>
                        <span className="title">{told.text}</span>
                        {told.href && <Link href={told.href} className={told.link?.startsWith("pay_") ? "mono" : "small"}>{told.link}</Link>}
                      </span>
                      <Pill tone={told.tone}>{told.label}</Pill>
                    </div>
                    <div className="mono mute" style={{ marginTop: 4, overflowWrap: "anywhere" }}>
                      <b>{step.method}</b> {step.path} <span style={{ marginLeft: 10 }}>{timeSeconds(step.created_at)}</span>
                    </div>
                    {step.method !== "GET" && typeof step.request_body?.reason === "string" && (
                      <div className="small mute" style={{ marginTop: 4 }}>Reason given: {step.request_body.reason}</div>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </>
  );
}
