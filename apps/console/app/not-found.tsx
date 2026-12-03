import Link from "next/link";

export default function NotFound() {
  return (
    <div className="card notice">
      <h1 className="h2">Nothing here</h1>
      <p className="mute" style={{ marginTop: 8 }}>
        This page or payment does not exist. <Link href="/">Back to the overview</Link>
      </p>
    </div>
  );
}
