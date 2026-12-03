"use client";

export default function ErrorPage({ error }: { error: Error }) {
  const unreachable = error.message.includes("not answering");
  return (
    <div className="card notice bad" role="alert">
      <h1 className="h2">{unreachable ? "The API is not running" : "This page could not load"}</h1>
      <p className="mute" style={{ marginTop: 8 }}>
        {unreachable
          ? "Start it from apps/api with: uv run uvicorn app.main:app --port 8417. Then reload this page."
          : "Reload the page. If it keeps failing, check the API's terminal for the error."}
      </p>
    </div>
  );
}
