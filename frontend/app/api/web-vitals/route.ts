import { NextResponse } from "next/server";

const MAX_BODY_BYTES = 2_048;
const LOG_WINDOW_MS = 60_000;
const MAX_LOGGED_METRICS_PER_WINDOW = 120;
const METRIC_NAMES = new Set(["TTFB", "FCP", "LCP", "FID", "CLS", "INP"]);
const RATINGS = new Set(["good", "needs-improvement", "poor"]);
const NAVIGATION_TYPES = new Set([
  "navigate",
  "reload",
  "prerender",
  "back-forward",
  "back-forward-cache",
  "restore",
]);

type WebVitalPayload = {
  id: string;
  name: string;
  value: number;
  delta: number;
  rating: string;
  navigationType: string;
};

type TelemetryWindow = {
  startedAt: number;
  count: number;
};

const telemetryGlobal = globalThis as typeof globalThis & {
  __agentMeshTelemetryWindow?: TelemetryWindow;
};

function takeTelemetrySlot(): boolean {
  const now = Date.now();
  const current = telemetryGlobal.__agentMeshTelemetryWindow;
  if (!current || now - current.startedAt >= LOG_WINDOW_MS) {
    telemetryGlobal.__agentMeshTelemetryWindow = { startedAt: now, count: 1 };
    return true;
  }
  if (current.count >= MAX_LOGGED_METRICS_PER_WINDOW) {
    return false;
  }
  current.count += 1;
  return true;
}

async function readBoundedBody(request: Request): Promise<string | null> {
  if (!request.body) {
    return "";
  }

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let totalBytes = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      totalBytes += value.byteLength;
      if (totalBytes > MAX_BODY_BYTES) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }

  const body = new Uint8Array(totalBytes);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder().decode(body);
}

function validNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && Math.abs(value) < 10_000_000;
}

function parseMetric(value: unknown): WebVitalPayload | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const metric = value as Record<string, unknown>;
  if (
    typeof metric.id !== "string" ||
    metric.id.length === 0 ||
    metric.id.length > 128 ||
    typeof metric.name !== "string" ||
    !METRIC_NAMES.has(metric.name) ||
    !validNumber(metric.value) ||
    !validNumber(metric.delta) ||
    typeof metric.rating !== "string" ||
    !RATINGS.has(metric.rating) ||
    typeof metric.navigationType !== "string" ||
    !NAVIGATION_TYPES.has(metric.navigationType)
  ) {
    return null;
  }
  return {
    id: metric.id,
    name: metric.name,
    value: metric.value,
    delta: metric.delta,
    rating: metric.rating,
    navigationType: metric.navigationType,
  };
}

export async function POST(request: Request) {
  const declaredLength = Number(request.headers.get("content-length") ?? 0);
  if (Number.isFinite(declaredLength) && declaredLength > MAX_BODY_BYTES) {
    return NextResponse.json({ detail: "Metric payload is too large" }, { status: 413 });
  }

  let metric: WebVitalPayload | null = null;
  try {
    const body = await readBoundedBody(request);
    if (body === null) {
      return NextResponse.json({ detail: "Metric payload is too large" }, { status: 413 });
    }
    metric = parseMetric(JSON.parse(body));
  } catch {
    return NextResponse.json({ detail: "Metric payload must be valid JSON" }, { status: 400 });
  }
  if (!metric) {
    return NextResponse.json({ detail: "Metric payload is invalid" }, { status: 400 });
  }

  if (takeTelemetrySlot()) {
    console.info(JSON.stringify({ event: "web_vital", ...metric }));
  }
  return new NextResponse(null, { status: 204 });
}
