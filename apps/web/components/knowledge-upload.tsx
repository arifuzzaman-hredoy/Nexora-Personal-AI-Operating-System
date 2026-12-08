"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { mutate } from "@/lib/client";

export function KnowledgeUpload() {
  const [file, setFile] = useState<File | null>(null);
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setError("Choose a document.");
      return;
    }
    setBusy(true);
    setError(null);
    setDone(false);
    try {
      const formData = new FormData();
      formData.append("file", file);
      if (tags.trim()) formData.append("tags", tags); // tags query param handled separately
      const params = tags.trim() ? `?tags=${encodeURIComponent(tags.trim())}` : "";
      await mutate<unknown>(`/api/v1/knowledge/upload${params}`, { method: "POST", body: formData });
      setFile(null);
      setTags("");
      setDone(true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title="Upload document" description="PDF, DOCX, TXT, CSV, JSON, Markdown where supported; content is data, never executed." />
      <CardBody>
        <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => void onSubmit(event)}>
          <div>
            <label className="label mb-1 block" htmlFor="knowledge-file">Document</label>
            <input id="knowledge-file" type="file" className="input" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <div>
            <label className="label mb-1 block" htmlFor="knowledge-tags">Tags (comma separated)</label>
            <input id="knowledge-tags" className="input" value={tags} onChange={(e) => setTags(e.target.value)} />
          </div>
          <Button type="submit" disabled={busy || !file}>{busy ? "Uploading…" : "Upload"}</Button>
        </form>
        {error ? <p className="mt-2 text-xs text-danger" role="alert">{error}</p> : null}
        {done ? <p className="mt-2 text-xs text-ok" role="status">Document registered.</p> : null}
      </CardBody>
    </Card>
  );
}
