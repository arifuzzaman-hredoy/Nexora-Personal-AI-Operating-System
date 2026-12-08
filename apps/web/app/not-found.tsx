import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-6">
      <p className="text-xs font-semibold tracking-[0.22em] text-muted">NEXORA</p>
      <h1 className="mt-2 text-2xl font-semibold tracking-tight">Page not found</h1>
      <p className="mt-2 text-sm text-muted">
        That route does not exist. Modules arrive in later phases.
      </p>
      <Link
        href="/dashboard"
        className="mt-5 inline-flex w-fit items-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
      >
        Back to dashboard
      </Link>
    </main>
  );
}
