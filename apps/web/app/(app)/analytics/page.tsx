"use client";

import { useState } from "react";

import { SimplePage } from "@/components/module-dashboard";
import { ReportView } from "@/components/report-view";
import { Button } from "@/components/ui/button";

const REPORTS = [
  ["overview", "Personal overview"],
  ["productivity", "Productivity"],
  ["academic-progress", "Academic progress"],
  ["learning-progress", "Learning progress"],
  ["career-progress", "Career progress"],
  ["project-progress", "Project progress"],
  ["financial-summary", "Financial summaries"],
  ["fitness-summary", "Fitness summaries"],
  ["goal-completion", "Goal completion"],
  ["digital-ecosystem-status", "Digital ecosystem status"],
  ["ai-usage-cost", "AI usage + cost"],
  ["extracurricular", "Extracurricular"],
] as const;

export default function AnalyticsPage() {
  const [period, setPeriod] = useState(30);
  const params = { period_days: String(period) };

  return (
    <SimplePage title="Analytics" description="Source-grounded cross-module reports. Clear calculations. Time-period filters. Charts + tables. Export. No fabricated data.">
      <div className="flex flex-wrap items-center gap-3">
        <label className="label" htmlFor="period-days">Period (days)</label>
        <input id="period-days" type="number" min={1} max={365} className="input max-w-[8rem]" value={period} onChange={(e) => setPeriod(Math.max(1, Number(e.target.value) || 30))} />
        <Button variant="secondary" size="sm" onClick={() => { window.location.href = `/api/v1/analytics/export?report=overview&format=json&period_days=${period}`; }}>Export JSON</Button>
        <Button variant="secondary" size="sm" onClick={() => { window.location.href = `/api/v1/analytics/export?report=productivity&format=csv&period_days=${period}`; }}>Export CSV</Button>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <ReportView title="Personal overview" path="/api/v1/analytics/overview" params={params} />
        {REPORTS.slice(1).map(([path, title]) => (
          <ReportView key={path} title={title} path={`/api/v1/analytics/${path}`} params={path === "fitness-summary" ? { period_days: "7" } : params} />
        ))}
      </div>
    </SimplePage>
  );
}
