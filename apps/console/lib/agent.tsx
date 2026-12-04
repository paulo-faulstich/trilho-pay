import type { AgentRun } from "@/lib/api";
import { Pill } from "@/components/ui";

/** What a run changed, as the API saw it: nothing the agent says about itself is used here. */
export function RunOutcome({ run }: { run: AgentRun }) {
  if (run.status === "running") return <Pill tone="info">Working</Pill>;
  if (run.waiting_for_approval > 0) return <Pill tone="warn">Waiting for a person</Pill>;
  if (run.executed > 0) return <Pill tone="ok">Done inside its limits</Pill>;
  if (run.refused > 0) return <Pill tone="bad">Refused by the API</Pill>;
  return <Pill tone="quiet">Changed nothing</Pill>;
}
