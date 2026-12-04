import { api } from "@/lib/api";
import { money, percent } from "@/lib/format";
import { Nav, Pill } from "@/components/ui";

export const dynamic = "force-dynamic";

type Arm = {
  flow: string; signups: number; activated: number; activation_rate: number; verified: number; verified_rate: number;
  median_hours_to_first_payment: number | null; exposure_per_1000_cents: number;
};
type Experiment = {
  seed: number; question: string; primary_metric: string; guardrail: string; guardrail_limit_cents: number;
  minimum_lift: number; alpha: number; power: number; sample_size_per_arm: number; arms: Arm[]; lift: number;
  confidence_interval: [number, number]; p_value: number; guardrail_ok: boolean; decision: string; decision_reason: string;
  assumptions: Record<string, number>;
};

const NAMES: Record<string, string> = { upfront: "Verify first", pay_first: "Payments first" };
const DECISIONS: Record<string, [string, "ok" | "warn" | "bad"]> = {
  ship: ["Ship payments first", "ok"], keep_testing: ["Keep testing", "warn"], do_not_ship: ["Do not ship", "bad"],
};
const points = (value: number) => `${(value * 100).toFixed(1)} points`;

export default async function ExperimentPage() {
  const e = await api<Experiment>("/v1/experiments/onboarding");
  const [control, treatment] = e.arms;
  const [label, tone] = DECISIONS[e.decision];
  const verifiedDrop = control.verified_rate - treatment.verified_rate;

  return (
    <>
      <Nav active="Experiment" />
      <div className="card notice" style={{ borderLeftColor: "#b9770e" }}>
        <b>Simulated accounts, not market data.</b>{" "}
        <span className="mute">
          The numbers below come from a model with stated assumptions and a fixed seed ({e.seed}). The page shows the method:
          a metric and a decision rule fixed before the run, a guardrail, and an interval instead of a single number.
        </span>
      </div>

      <section className="row stretch">
        <div className="card" style={{ flex: "1.3 1 520px" }}>
          <div className="small mute" style={{ fontWeight: 600 }}>Onboarding experiment</div>
          <h1 style={{ margin: "6px 0 14px", fontSize: 30, fontWeight: 800, letterSpacing: "-0.02em", lineHeight: 1.15 }}>{e.question}</h1>
          <dl style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div><dt className="small mute" style={{ fontWeight: 600 }}>Primary metric</dt><dd style={{ margin: 0 }}>{e.primary_metric}</dd></div>
            <div><dt className="small mute" style={{ fontWeight: 600 }}>Guardrail</dt><dd style={{ margin: 0 }}>{e.guardrail}, at most {money(e.guardrail_limit_cents)}</dd></div>
            <div>
              <dt className="small mute" style={{ fontWeight: 600 }}>Rule, written before the run</dt>
              <dd style={{ margin: 0 }}>
                Ship payments first only if the whole {percent(1 - e.alpha, 0)} interval of the lift is above {points(e.minimum_lift)} and the guardrail holds.
              </dd>
            </div>
          </dl>
        </div>
        <div className="card grow-1" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="small mute" style={{ fontWeight: 600 }}>Decision</div>
          <div><Pill tone={tone}>{label}</Pill></div>
          <div style={{ fontSize: 44, fontWeight: 800, letterSpacing: "-0.03em", lineHeight: 1, color: "var(--accent)", marginTop: 6 }}>
            +{points(e.lift)}
          </div>
          <div className="small mute">
            {percent(1 - e.alpha, 0)} interval: {points(e.confidence_interval[0])} to {points(e.confidence_interval[1])}
          </div>
          <p className="small" style={{ marginTop: 6 }}>{e.decision_reason}</p>
        </div>
      </section>

      <section className="row stretch">
        {e.arms.map((arm) => (
          <div key={arm.flow} className="card" style={{ flex: "1 1 420px" }}>
            <div className="between">
              <h2 className="h2">{NAMES[arm.flow]}</h2>
              <span className="small mute">{arm.signups.toLocaleString("en-US")} sign-ups</span>
            </div>
            <div style={{ marginTop: 18, display: "flex", flexDirection: "column", gap: 16 }}>
              {[
                ["Took a first payment within 7 days", arm.activation_rate, "#5b4fe0"],
                ["Verified", arm.verified_rate, "#9a85f5"],
              ].map(([name, rate, color]) => (
                <div key={name as string}>
                  <div className="between small"><span>{name}</span><b style={{ fontSize: 15 }}>{percent(rate as number)}</b></div>
                  <div style={{ marginTop: 6, height: 12, borderRadius: 99, background: "var(--well)" }} role="img" aria-label={`${name}: ${percent(rate as number)}`}>
                    <div style={{ width: `${(rate as number) * 100}%`, height: "100%", borderRadius: 99, background: color as string }} />
                  </div>
                </div>
              ))}
            </div>
            <dl className="facts">
              <div><dt>Time to first payment</dt><dd>{arm.median_hours_to_first_payment} hours, median</dd></div>
              <div><dt>Exposure per 1,000 sign-ups</dt><dd>{money(arm.exposure_per_1000_cents)}</dd></div>
            </dl>
          </div>
        ))}
      </section>

      <section className="row">
        <div className="card grow-1">
          <h2 className="h2">What the rule did not ask about</h2>
          <p style={{ marginTop: 10 }}>
            Payments first activates more merchants, and fewer of them end up verified: {percent(treatment.verified_rate)} against{" "}
            {percent(control.verified_rate)}, a drop of {points(verifiedDrop)}. The decision rule looked at first payments and at exposure, so it says ship.
          </p>
          <p className="mute" style={{ marginTop: 10 }}>
            A merchant who takes payments and never verifies cannot be paid out. Before a full rollout, the next test should make
            verified within 14 days a second guardrail.
          </p>
        </div>
        <div className="card grow-1">
          <h2 className="h2">How it was sized</h2>
          <p style={{ marginTop: 10 }}>
            {e.sample_size_per_arm.toLocaleString("en-US")} sign-ups per arm: enough to detect a lift of {points(e.minimum_lift)} with{" "}
            {percent(e.power, 0)} power at a {percent(e.alpha, 0)} significance level.
          </p>
          <h2 className="h2" style={{ marginTop: 22 }}>Assumptions of the simulation</h2>
          <ul className="small" style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 8 }}>
            <li className="between"><span className="mute">Sign-ups that turn out bad</span><b>{percent(e.assumptions.share_of_bad_signups, 0)}</b></li>
            <li className="between"><span className="mute">Verify first: finish the form</span><b>{percent(e.assumptions.upfront_finish_form, 0)}</b></li>
            <li className="between"><span className="mute">Verify first: then take a payment</span><b>{percent(e.assumptions.upfront_pay_after_verified, 0)}</b></li>
            <li className="between"><span className="mute">Payments first: take a payment</span><b>{percent(e.assumptions.pay_first_first_payment, 0)}</b></li>
            <li className="between"><span className="mute">Payments first: verify afterwards</span><b>{percent(e.assumptions.pay_first_verify_later, 0)}</b></li>
            <li className="between"><span className="mute">Bad actors who use the window</span><b>{percent(e.assumptions.bad_actors_who_take_payments, 0)}</b></li>
            <li className="between"><span className="mute">Cap on unverified volume</span><b>{money(e.assumptions.unverified_cap_cents)}</b></li>
          </ul>
        </div>
      </section>
    </>
  );
}
