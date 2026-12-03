import { createHmac, timingSafeEqual } from "node:crypto";

// A demo receiver, so the sandbox has somewhere real to deliver webhooks.
// It does what any receiver should: verify the signature, reject old
// timestamps, and answer fast.
const SECRET = process.env.TRILHO_WEBHOOK_SECRET ?? "";

export async function POST(request: Request) {
  const body = await request.text();
  const header = request.headers.get("Trilho-Signature") ?? "";
  const parts = Object.fromEntries(header.split(",").map((part) => part.split("=", 2)));
  const timestamp = Number(parts.t);
  if (!SECRET || !parts.v1 || !Number.isFinite(timestamp)) {
    return new Response("Missing signature", { status: 400 });
  }
  if (Math.abs(Date.now() / 1000 - timestamp) > 300) {
    return new Response("Timestamp too old", { status: 400 });
  }
  const expected = createHmac("sha256", SECRET).update(`${timestamp}.${body}`).digest("hex");
  const given = Buffer.from(parts.v1);
  const wanted = Buffer.from(expected);
  if (given.length !== wanted.length || !timingSafeEqual(given, wanted)) {
    return new Response("Bad signature", { status: 400 });
  }
  return new Response(null, { status: 204 });
}
