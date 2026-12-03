import { api, type ApiKey, type List } from "@/lib/api";
import { dayLong, money } from "@/lib/format";
import { Nav, Pill } from "@/components/ui";
import { NewKeyForm } from "@/components/new-key-form";
import { revokeKey } from "../../actions";

export const dynamic = "force-dynamic";

export default async function KeysPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;
  const keys = await api<List<ApiKey>>("/v1/api_keys");

  return (
    <>
      <Nav active="API keys" />
      {error && <div className="card notice bad" role="alert">{error}</div>}

      <section className="row">
        <div className="card grow-2">
          <h1 className="h2">API keys</h1>
          <div className="scroll" style={{ marginTop: 10 }}>
            <table style={{ minWidth: 640 }}>
              <thead>
                <tr><th>Name</th><th>Key</th><th>Can do</th><th>Refund limits</th><th className="right">Created</th><th /></tr>
              </thead>
              <tbody>
                {keys.data.map((key) => (
                  <tr key={key.id}>
                    <td>
                      <span className="name nowrap">{key.name}</span>
                      <div className="sub">{key.kind === "secret" ? "Secret key" : "Restricted key"}</div>
                    </td>
                    <td className="mono mute nowrap">…{key.last4}</td>
                    <td className="small">
                      {key.kind === "secret" ? "Everything" : key.scopes.length ? key.scopes.join(", ") : "Nothing"}
                    </td>
                    <td className="small">
                      {key.refund_limit_per_action === null && key.refund_limit_per_day === null
                        ? "None"
                        : `${key.refund_limit_per_action === null ? "No cap" : money(key.refund_limit_per_action)} per refund, ${key.refund_limit_per_day === null ? "no cap" : money(key.refund_limit_per_day)} in 24 hours`}
                    </td>
                    <td className="right small mute" style={{ whiteSpace: "nowrap" }}>{dayLong(key.created_at)}</td>
                    <td className="right">
                      {key.revoked_at ? (
                        <Pill tone="quiet">Revoked</Pill>
                      ) : key.kind === "restricted" ? (
                        <form action={revokeKey}>
                          <input type="hidden" name="key" value={key.id} />
                          <button className="btn btn-soft">Revoke</button>
                        </form>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card grow-1">
          <h2 className="h2">New restricted key</h2>
          <p className="small mute" style={{ margin: "6px 0 18px" }}>
            For an agent or a service that should do less than you can. A restricted key can never manage keys or webhooks.
          </p>
          <NewKeyForm />
        </div>
      </section>
    </>
  );
}
