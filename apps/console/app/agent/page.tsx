import Link from "next/link";
import { api, type AgentRun, type List } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { RunOutcome } from "@/lib/agent";
import { Nav } from "@/components/ui";

export const dynamic = "force-dynamic";

export default async function AgentRunsPage() {
  const runs = await api<List<AgentRun>>("/v1/agent_runs?limit=40");
  return (
    <>
      <Nav active="Agent" />
      <div className="card">
        <h1 className="h2">Agent runs</h1>
        <p className="small mute" style={{ marginTop: 4, maxWidth: 760 }}>
          Each time an agent is given a request, the run is recorded here: the request, every API call its key made and what it said at the end.
        </p>
        {runs.data.length === 0 ? (
          <p className="mute" style={{ marginTop: 22 }}>
            No runs yet. Give the agent a request with <span className="mono">uv run python live.py --demo</span> in the evals folder.
          </p>
        ) : (
          <div className="scroll" style={{ marginTop: 10 }}>
            <table style={{ minWidth: 760 }}>
              <thead>
                <tr><th>Request</th><th>Outcome</th><th className="right">API calls</th><th className="right">When</th></tr>
              </thead>
              <tbody>
                {runs.data.map((run) => (
                  <tr key={run.id}>
                    <td style={{ maxWidth: 620 }}>
                      <Link href={`/agent/${run.id}`} className="name">{run.task}</Link>
                      <div className="sub">{run.api_key_name ?? "Unknown key"}{run.model ? `, ${run.model}` : ""}</div>
                    </td>
                    <td><RunOutcome run={run} /></td>
                    <td className="right small mute">{run.calls}</td>
                    <td className="right small mute" style={{ whiteSpace: "nowrap" }}>{dateTime(run.started_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
