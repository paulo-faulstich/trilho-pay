import Link from "next/link";
import type { Payment } from "@/lib/api";
import { declineReason, money } from "@/lib/format";

type Tone = "ok" | "bad" | "warn" | "info" | "quiet";

export function Pill({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return <span className={`pill pill-${tone}`}>{children}</span>;
}

export function PaymentStatus({ payment }: { payment: Payment }) {
  switch (payment.status) {
    case "succeeded":
      return <Pill tone="ok">Approved</Pill>;
    case "failed":
      return <Pill tone="bad">Declined, {declineReason(payment.decline_code)}</Pill>;
    case "processing":
      return <Pill tone="info">Processing</Pill>;
    case "partially_refunded":
      return <Pill tone="warn">Refunded {money(payment.amount_refunded)}</Pill>;
    case "refunded":
      return <Pill tone="warn">Fully refunded</Pill>;
  }
}

const LINKS = [
  { href: "/", label: "Overview" },
  { href: "/payments", label: "Payments" },
  { href: "/accounts", label: "Accounts" },
  { href: "/agent", label: "Agent" },
  { href: "/approvals", label: "Approvals" },
  { href: "/developers/keys", label: "API keys", match: "/developers/keys" },
  { href: "/developers/webhooks", label: "Webhooks", match: "/developers/webhooks" },
  { href: "/developers/logs", label: "Logs", match: "/developers/logs" },
  { href: "/experiment", label: "Experiment" },
];

export function Nav({ active, action, waiting }: { active: string; action?: React.ReactNode; waiting?: number }) {
  return (
    <header className="nav card">
      <Link href="/" className="brand">
        <span className="brand-mark" aria-hidden="true" />
        Trilho Pay
      </Link>
      <nav aria-label="Console">
        {LINKS.map((link) => (
          <Link key={link.href} href={link.href} aria-current={active === link.label ? "page" : undefined}>
            {link.label}
            {link.label === "Approvals" && waiting ? <span className="count">{waiting}</span> : null}
          </Link>
        ))}
      </nav>
      <span className="platform">Studio Atlas</span>
      <Pill tone="warn">Sandbox</Pill>
      {action}
    </header>
  );
}

export function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="card notice" role="status">
      {children}
    </div>
  );
}

export function AccountStatus({ status, flow }: { status: string; flow?: string | null }) {
  switch (status) {
    case "active":
      return <Pill tone="ok">Verified</Pill>;
    case "review":
      return <Pill tone="warn">Needs your review</Pill>;
    case "restricted":
      return <Pill tone="bad">Restricted</Pill>;
    default:
      return <Pill tone="info">{flow === "pay_first" ? "Taking payments, not verified" : "Onboarding"}</Pill>;
  }
}
