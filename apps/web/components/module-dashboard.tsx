"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

export type FieldType =
  | "text"
  | "textarea"
  | "number"
  | "boolean"
  | "date"
  | "datetime"
  | "list"
  | "select"
  | "uuid";

export interface FieldDef {
  name: string;
  label: string;
  type?: FieldType;
  required?: boolean;
  placeholder?: string;
  options?: string[];
  defaultValue?: string | boolean | number;
  hint?: string;
}

export interface ModuleConfig {
  title: string;
  description?: string;
  apiPath: string;
  fields: FieldDef[];
  /** Field shown as each row's title. */
  titleField: string;
  /** Optional secondary line. */
  subtitleFields?: string[];
  createLabel?: string;
  emptyText?: string;
  /** Extra static query params for listing. */
  listParams?: Record<string, string>;
  /** Whether search query `q` is supported server-side. */
  searchable?: boolean;
  /** Render extra sections inside the page. */
  children?: React.ReactNode;
}

interface Item {
  id: string;
  status?: string;
  created_at?: string;
  updated_at?: string;
  [key: string]: unknown;
}

function fieldId(name: string): string {
  return `field-${name}`;
}

function initialForm(fields: FieldDef[]): Record<string, string | boolean | number> {
  const form: Record<string, string | boolean | number> = {};
  for (const field of fields) {
    form[field.name] = field.defaultValue ?? (field.type === "boolean" ? false : "");
  }
  return form;
}

function serialize(fields: FieldDef[], form: Record<string, string | boolean | number>): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  for (const field of fields) {
    const value = form[field.name];
    if (field.type === "boolean") {
      payload[field.name] = Boolean(value);
      continue;
    }
    const stringValue = typeof value === "string" ? value.trim() : String(value ?? "");
    if (!stringValue) {
      if (!field.required) continue;
      payload[field.name] = "";
      continue;
    }
    switch (field.type ?? "text") {
      case "number":
        payload[field.name] = Number(stringValue);
        break;
      case "datetime":
        payload[field.name] = new Date(stringValue).toISOString();
        break;
      case "date":
        payload[field.name] = stringValue;
        break;
      case "list":
        payload[field.name] = stringValue
          .split(",")
          .map((part) => part.trim())
          .filter(Boolean);
        break;
      default:
        payload[field.name] = stringValue;
    }
  }
  return payload;
}

function renderValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.map((item) => String(item)).join(", ") || "—";
  if (typeof value === "object") return JSON.stringify(value).slice(0, 160);
  return String(value);
}

export function ModuleDashboard(config: ModuleConfig) {
  const [items, setItems] = useState<Item[]>([]);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState<Record<string, string | boolean | number>>(() => initialForm(config.fields));
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams(config.listParams ?? {});
      if (query.trim()) params.set("q", query.trim());
      if (status) params.set("status", status);
      params.set("limit", "50");
      const qs = params.toString();
      const rows = await apiFetch<Item[]>(`${config.apiPath}${qs ? `?${qs}` : ""}`);
      setItems(rows);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load records.");
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [config.apiPath, config.listParams, query, status]);

  useEffect(() => {
    void load();
  }, [load]);

  const title = useMemo(() => renderValue(items[0]?.[config.titleField] ?? ""), [items, config.titleField]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setNotice(null);
    // Client-side validation (server validation still enforced).
    for (const field of config.fields) {
      if (field.required && field.type !== "boolean") {
        const value = form[field.name];
        if (value === "" || value === null || value === undefined) {
          setFormError(`${field.label} is required.`);
          return;
        }
      }
    }
    setSubmitting(true);
    try {
      await mutate<Item>(config.apiPath, { method: "POST", json: serialize(config.fields, form) });
      setForm(initialForm(config.fields));
      setShowForm(false);
      setNotice("Saved.");
      await load();
    } catch (caught) {
      setFormError(caught instanceof Error ? caught.message : "Could not save.");
    } finally {
      setSubmitting(false);
    }
  }

  async function remove(id: string) {
    if (!window.confirm("Remove this record? This marks it deleted; nothing external is affected.")) return;
    setError(null);
    try {
      await mutate<void>(`${config.apiPath}/${id}`, { method: "DELETE" });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not remove.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{config.title}</h1>
          {config.description ? <p className="mt-1 text-sm text-muted">{config.description}</p> : null}
        </div>
        <Button onClick={() => setShowForm((value) => !value)} size="sm">
          {showForm ? "Close" : (config.createLabel ?? "Add record")}
        </Button>
      </div>

      {showForm ? (
        <Card>
          <CardHeader title={config.createLabel ?? "Add record"} />
          <CardBody>
            <form className="grid gap-4 sm:grid-cols-2" onSubmit={(event) => void onSubmit(event)} noValidate>
              {config.fields.map((field) => {
                const id = fieldId(field.name);
                const value = form[field.name] ?? "";
                const common = {
                  id,
                  name: field.name,
                  required: field.required,
                  className: "input w-full",
                  placeholder: field.placeholder,
                };
                return (
                  <div key={field.name} className={field.type === "textarea" ? "sm:col-span-2" : ""}>
                    <label htmlFor={id} className="label mb-1 block">
                      {field.label}
                      {field.required ? <span aria-hidden="true"> *</span> : null}
                    </label>
                    {field.type === "boolean" ? (
                      <input
                        id={id}
                        type="checkbox"
                        checked={Boolean(value)}
                        onChange={(event) => setForm((prev) => ({ ...prev, [field.name]: event.target.checked }))}
                      />
                    ) : field.type === "textarea" ? (
                      <textarea
                        {...common}
                        className="input min-h-24 w-full"
                        value={String(value)}
                        onChange={(event) => setForm((prev) => ({ ...prev, [field.name]: event.target.value }))}
                      />
                    ) : field.type === "select" ? (
                      <select
                        {...common}
                        value={String(value)}
                        onChange={(event) => setForm((prev) => ({ ...prev, [field.name]: event.target.value }))}
                      >
                        <option value="">Select…</option>
                        {(field.options ?? []).map((option) => (
                          <option key={option} value={option}>
                            {option}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        {...common}
                        type={
                          field.type === "number"
                            ? "number"
                            : field.type === "date"
                              ? "date"
                              : field.type === "datetime"
                                ? "datetime-local"
                                : "text"
                        }
                        value={String(value)}
                        onChange={(event) => setForm((prev) => ({ ...prev, [field.name]: event.target.value }))}
                      />
                    )}
                    {field.hint ? <p className="mt-1 text-[11px] text-muted">{field.hint}</p> : null}
                  </div>
                );
              })}
              <div className="sm:col-span-2 flex items-center gap-3">
                <Button type="submit" disabled={submitting}>
                  {submitting ? "Saving…" : "Save"}
                </Button>
                {formError ? (
                  <p className="text-xs text-danger" role="alert">
                    {formError}
                  </p>
                ) : null}
              </div>
            </form>
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title={config.title}
          description={
            loading ? "Loading…" : `${items.length} record${items.length === 1 ? "" : "s"}${title ? "" : ""}`
          }
        />
        <CardBody className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <input
              className="input max-w-xs"
              placeholder="Search…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Search"
            />
            <select className="input max-w-[12rem]" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Status filter">
              <option value="">All statuses</option>
              <option value="active">active</option>
              <option value="todo">todo</option>
              <option value="in_progress">in_progress</option>
              <option value="done">done</option>
              <option value="completed">completed</option>
              <option value="open">open</option>
              <option value="closed">closed</option>
              <option value="applied">applied</option>
              <option value="saved">saved</option>
              <option value="archived">archived</option>
            </select>
            <Button variant="secondary" size="sm" onClick={() => void load()}>
              Refresh
            </Button>
          </div>

          {error ? (
            <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">
              {error}
            </p>
          ) : null}
          {notice ? (
            <p className="rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok" role="status">
              {notice}
            </p>
          ) : null}

          {loading ? (
            <p className="text-sm text-muted">Loading…</p>
          ) : items.length === 0 ? (
            <p className="text-sm text-muted">{config.emptyText ?? "No records yet."}</p>
          ) : (
            <ul className="divide-y divide-line">
              {items.map((item) => {
                const itemTitle = renderValue(item[config.titleField] ?? item.title ?? item.name ?? item.id);
                const subtitle = (config.subtitleFields ?? [])
                  .map((name) => renderValue(item[name]))
                  .filter((part) => part !== "—")
                  .join(" · ");
                return (
                  <li key={item.id} className="flex items-start justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{itemTitle}</p>
                      {subtitle ? <p className="mt-0.5 truncate text-xs text-muted">{subtitle}</p> : null}
                      <p className="mt-0.5 text-[11px] text-muted">
                        {item.created_at ? new Date(item.created_at).toLocaleString() : ""}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {item.status ? <Badge tone="neutral">{String(item.status)}</Badge> : null}
                      <Button variant="ghost" size="sm" onClick={() => void remove(item.id)}>
                        Remove
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </CardBody>
      </Card>

      {config.children}
    </div>
  );
}

export function SimplePage({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description ? <p className="mt-1 text-sm text-muted">{description}</p> : null}
      </div>
      {children}
    </div>
  );
}
