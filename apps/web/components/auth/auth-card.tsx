import type { ReactNode } from "react";

export function AuthCard({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center px-6 py-10">
      <div className="mb-6">
        <p className="text-sm font-semibold tracking-[0.22em]">NEXORA</p>
        <p className="mt-1 text-xs text-muted">Personal AI Operating System</p>
      </div>
      <div className="card p-6">
        <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 text-sm text-muted">{description}</p>
        <div className="mt-5">{children}</div>
      </div>
      {footer ? <div className="mt-4 text-center text-xs text-muted">{footer}</div> : null}
    </main>
  );
}
