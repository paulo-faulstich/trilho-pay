import Link from "next/link";
import { api, type ApiKey, type List, type RequestLog } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { Nav, Pill } from "@/components/ui";

export const dynamic = "force-dynamic";

export default async function LogsPage({ searchParams }: { searchParams: Promise<{ show?: string }> }) {
  const { show } = await searchParams;
  const all = show === "all";
  const [logs, keys] = await Promise.all([
    api<List<RequestLog>>(`/v1/request_logs?limit=40${all ? "" : "&writes_only=true"}`),
    api<List<ApiKey>>("/v1/api_keys"),
  ]);
  const keyName = new Map(keys.data.map((k) => [k.id, k.name]));

  return (
    <>
      <Nav active="Logs" />
      <div className="card">
        <div className="between">
          <h1 className="h2">Request logs</h1>
          <div className="filters" role="navigation" aria-label="Filter requests">
            <Link href="/developers/logs" aria-current={all ? undefined : "true"}>Changes</Link>
            <Link href="/developers/logs?show=all" aria-current={all ? "true" : undefined}>Everything</Link>
          </div>
        </div>
        <p className="small mute" style={{ marginTop: 4 }}>
          Every API request is logged, failed ones included. Changes leaves out reads. Request bodies are kept. Responses are not, because some contain secrets.
        </p>
        <div className="scroll" style={{ marginTop: 10 }}>
          <table style={{ minWidth: 820 }}>
            <thead>
              <tr><th>Request</th><th>Status</th><th>Key</th><th>Idempotency key</th><th className="right">Took</th><th className="right">When</th></tr>
            </thead>
            <tbody>
              {logs.data.map((log) => (
                <tr key={log.id}>
                  <td>
                    <span className="mono"><b>{log.method}</b> {log.path}</span>
                    {log.resource?.startsWith("pay_") && (
                      <div className="sub"><Link href={`/payments/${log.resource}`}>{log.resource}</Link></div>
                    )}
                  </td>
                  <td>
                    <Pill tone={log.status < 300 ? "ok" : log.status === 402 ? "warn" : "bad"}>{log.status}</Pill>
                    {log.replayed && <span className="small mute" style={{ marginLeft: 8 }}>replayed</span>}
                  </td>
                  <td className="small">{log.api_key ? (keyName.get(log.api_key) ?? "Unknown key") : "No key"}</td>
                  <td className="mono mute">{log.idempotency_key ?? ""}</td>
                  <td className="right small mute">{log.duration_ms} ms</td>
                  <td className="right small mute" style={{ whiteSpace: "nowrap" }}>{dateTime(log.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
