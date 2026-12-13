import type { ReactNode } from "react";

/**
 * Standard page header: consistent title, subtitle, status badge and an
 * optional right-aligned action slot across every authenticated page.
 */
export function PageHeader({
  title,
  subtitle,
  badge,
  actions,
}: {
  title: string;
  subtitle?: string;
  badge?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-muted">{subtitle}</p> : null}
      </div>
      {badge || actions ? (
        <div className="flex flex-wrap items-center gap-2">
          {badge}
          {actions}
        </div>
      ) : null}
    </header>
  );
}
