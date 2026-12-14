"use client";

import { useReportWebVitals } from "next/web-vitals";

type ReportWebVitalsCallback = Parameters<typeof useReportWebVitals>[0];

const configuredSampleRate = Number(process.env.NEXT_PUBLIC_WEB_VITALS_SAMPLE_RATE ?? "0.1");
const sampleRate = Number.isFinite(configuredSampleRate)
  ? Math.min(Math.max(configuredSampleRate, 0), 1)
  : 0.1;
const sampledForThisPage = Math.random() < sampleRate;

const reportWebVital: ReportWebVitalsCallback = (metric) => {
  if (process.env.NODE_ENV !== "production" || !sampledForThisPage) {
    return;
  }

  // PerformanceEntry objects can contain URLs and element detail. Keep the payload
  // intentionally limited to aggregate metric fields so telemetry cannot carry user data.
  const body = JSON.stringify({
    id: metric.id,
    name: metric.name,
    value: metric.value,
    delta: metric.delta,
    rating: metric.rating,
    navigationType: metric.navigationType,
  });

  if (navigator.sendBeacon) {
    const payload = new Blob([body], { type: "application/json" });
    if (navigator.sendBeacon("/api/web-vitals", payload)) {
      return;
    }
  }

  void fetch("/api/web-vitals", {
    method: "POST",
    body,
    headers: { "content-type": "application/json" },
    credentials: "omit",
    keepalive: true,
  }).catch(() => undefined);
};

export function WebVitals() {
  useReportWebVitals(reportWebVital);
  return null;
}
