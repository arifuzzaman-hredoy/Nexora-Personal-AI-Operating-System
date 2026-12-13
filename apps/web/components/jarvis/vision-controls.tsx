"use client";

import { useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api";
import { mutate } from "@/lib/client";
import type { VisionAnalyzeResult, VisionLanguage, VisionSource } from "@/lib/types";
import {
  MAX_VISION_IMAGE_BYTES,
  SOUL_LANGUAGES,
  soulLanguageLabel,
  validateVisionImage,
} from "@/lib/vision";

type CapturedFrame = {
  dataUrl: string;
  source: VisionSource;
  mediaType: string;
  sizeBytes: number;
};

type Facing = "user" | "environment";

function estimatedDecodedBytes(dataUrl: string): number {
  const payload = dataUrl.slice(dataUrl.indexOf(",") + 1);
  const padding = payload.endsWith("==") ? 2 : payload.endsWith("=") ? 1 : 0;
  return Math.max(0, Math.floor((payload.length * 3) / 4) - padding);
}

function friendlyCaptureError(error: unknown): string {
  if (error instanceof DOMException) {
    if (error.name === "NotAllowedError") {
      return "Camera/screen permission was denied. Allow it in the browser prompt, then try again.";
    }
    if (error.name === "NotFoundError") {
      return "No camera was found on this device.";
    }
    if (error.name === "NotReadableError") {
      return "The camera or screen source is already in use by another app.";
    }
  }
  return "Could not start capture. Check the device and browser permission, then try again.";
}

/**
 * Explicit, consent-gated still-frame capture for Jarvis.
 *
 * A stream only starts from a button tap, a still is only sent when the
 * user taps Look & Analyze / Analyze Screen, and Stop halts every track
 * immediately. Nothing is captured in the background and no frame is kept
 * beyond the request (the preview is the in-memory data URL only).
 */
export function VisionControls() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [streamKind, setStreamKind] = useState<VisionSource | null>(null);
  const [facing, setFacing] = useState<Facing>("environment");
  const [prompt, setPrompt] = useState("");
  const [language, setLanguage] = useState<VisionLanguage>("auto");
  const [frame, setFrame] = useState<CapturedFrame | null>(null);
  const [result, setResult] = useState<VisionAnalyzeResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const stopStream = () => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setStreamKind(null);
    const video = videoRef.current;
    if (video) video.srcObject = null;
  };

  // Stop every track if the panel unmounts (navigation away, sign-out...).
  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    };
  }, []);

  const attach = async (stream: MediaStream, kind: VisionSource) => {
    streamRef.current = stream;
    setStreamKind(kind);
    setFrame(null);
    setResult(null);
    setError(null);
    for (const track of stream.getTracks()) {
      track.onended = () => {
        if (streamRef.current === stream) {
          streamRef.current = null;
          setStreamKind(null);
          const video = videoRef.current;
          if (video) video.srcObject = null;
        }
      };
    }
    const video = videoRef.current;
    if (video) {
      video.srcObject = stream;
      await video.play().catch(() => undefined);
    }
  };

  const startCamera = async (nextFacing: Facing) => {
    stopStream();
    setFacing(nextFacing);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera capture is not available in this browser or origin (HTTPS is required).");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: nextFacing },
        audio: false,
      });
      await attach(stream, "camera");
    } catch (captureError) {
      setError(friendlyCaptureError(captureError));
    }
  };

  const startScreen = async () => {
    stopStream();
    if (!navigator.mediaDevices?.getDisplayMedia) {
      setError("Screen sharing is not supported in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: false,
      });
      await attach(stream, "screen");
    } catch (captureError) {
      if (captureError instanceof DOMException && captureError.name === "AbortError") {
        setError("Screen sharing was cancelled.");
      } else {
        setError(friendlyCaptureError(captureError));
      }
    }
  };

  const flipCamera = (nextFacing: Facing) => {
    if (nextFacing === facing && streamKind === "camera") return;
    setFacing(nextFacing);
    if (streamKind === "camera") {
      void startCamera(nextFacing);
    }
  };

  const captureFrame = (source: VisionSource) => {
    const video = videoRef.current;
    if (!video || video.readyState < 2 || video.videoWidth === 0) {
      setError("The preview is not ready yet. Wait a moment, then capture again.");
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const context = canvas.getContext("2d");
    if (!context) {
      setError("Could not read the preview frame.");
      return;
    }
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.85);
    const sizeBytes = estimatedDecodedBytes(dataUrl);
    const invalid = validateVisionImage({ mediaType: "image/jpeg", sizeBytes });
    if (invalid) {
      setError(invalid);
      return;
    }
    setError(null);
    setResult(null);
    setFrame({ dataUrl, source, mediaType: "image/jpeg", sizeBytes });
  };

  const analyze = async () => {
    if (!frame) return;
    const invalid = validateVisionImage({
      mediaType: frame.mediaType,
      sizeBytes: frame.sizeBytes,
    });
    if (invalid) {
      setError(invalid);
      return;
    }
    if (frame.sizeBytes > MAX_VISION_IMAGE_BYTES) {
      setError("The captured frame exceeds the 4 MB limit.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const analyzed = await mutate<VisionAnalyzeResult>("/api/v1/ai/vision/analyze", {
        method: "POST",
        json: {
          image_base64: frame.dataUrl,
          prompt: prompt.trim() || undefined,
          source: frame.source,
          language,
        },
      });
      setResult(analyzed);
    } catch (analyzeError) {
      setError(
        analyzeError instanceof ApiRequestError
          ? analyzeError.message
          : "Vision analysis failed. Try capturing the frame again.",
      );
    } finally {
      setBusy(false);
    }
  };

  const active = streamKind !== null;

  return (
    <section className="card overflow-hidden" aria-label="Live vision controls">
      <header className="flex items-center justify-between border-b border-line px-3 py-2.5">
        <div>
          <h2 className="font-mono text-[11px] tracking-[0.2em] text-accent">LIVE VISION</h2>
          <p className="mt-0.5 text-[11px] text-muted">
            You tap Capture — NEXORA looks at that still frame only.
          </p>
        </div>
        {active ? (
          <span className="inline-flex items-center gap-1.5 rounded-md bg-danger-soft px-2 py-1 font-mono text-[10px] tracking-[0.14em] text-danger">
            <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-red-500" aria-hidden="true" />
            CAPTURING
          </span>
        ) : (
          <Badge tone="neutral">IDLE</Badge>
        )}
      </header>

      <div className="space-y-3 p-3">
        <div className="relative aspect-[2/1] max-h-44 overflow-hidden rounded-lg bg-black">
          <video
            ref={videoRef}
            className="h-full w-full object-contain"
            muted
            playsInline
            aria-label="Capture preview"
          />
          {active ? (
            <span
              className="absolute left-2 top-2 inline-flex items-center gap-1.5 rounded bg-black/70 px-2 py-1 font-mono text-[10px] tracking-[0.16em] text-red-400"
              role="status"
            >
              <span className="h-2 w-2 animate-pulse rounded-full bg-red-500" aria-hidden="true" />
              REC
            </span>
          ) : (
            <span className="absolute inset-x-0 bottom-0 bg-black/60 px-2 py-1.5 text-center text-[11px] text-white/80">
              No live preview — start the camera or share your screen.
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            onClick={() => void startCamera(facing)}
            disabled={streamKind === "camera" || busy}
          >
            LIVE CAMERA
          </Button>
          <div className="flex overflow-hidden rounded-lg border border-line" role="group" aria-label="Camera facing">
            <button
              type="button"
              onClick={() => flipCamera("user")}
              aria-pressed={facing === "user"}
              className={`px-2.5 py-1.5 font-mono text-[10px] tracking-[0.12em] ${
                facing === "user" ? "bg-accent text-white" : "text-muted hover:bg-elevated hover:text-ink"
              }`}
            >
              FRONT
            </button>
            <button
              type="button"
              onClick={() => flipCamera("environment")}
              aria-pressed={facing === "environment"}
              className={`px-2.5 py-1.5 font-mono text-[10px] tracking-[0.12em] ${
                facing === "environment" ? "bg-accent text-white" : "text-muted hover:bg-elevated hover:text-ink"
              }`}
            >
              BACK
            </button>
          </div>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void startScreen()}
            disabled={streamKind === "screen" || busy}
          >
            SHARE SCREEN
          </Button>
          <Button size="sm" variant="danger" onClick={stopStream} disabled={!active}>
            Stop
          </Button>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => captureFrame("camera")}
            disabled={streamKind !== "camera"}
          >
            Capture Frame
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => captureFrame("screen")}
            disabled={streamKind !== "screen"}
          >
            Capture Screen
          </Button>
        </div>

        {frame ? (
          <figure className="space-y-1">
            {/* In-memory still preview only; the frame is never uploaded until Analyze is tapped. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={frame.dataUrl}
              alt="Captured frame preview"
              className="max-h-44 w-full rounded-lg border border-line object-contain"
            />
            <figcaption className="font-mono text-[10px] text-muted">
              {frame.source === "screen" ? "Screen" : "Camera"} frame ·{" "}
              {(frame.sizeBytes / 1024).toFixed(0)} KB · waiting for analysis
            </figcaption>
          </figure>
        ) : null}

        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Ask about this frame… (optional)"
            maxLength={1000}
            className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2.5 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none"
            aria-label="Vision prompt"
          />
          <select
            value={language}
            onChange={(event) => setLanguage(event.target.value as VisionLanguage)}
            className="h-9 rounded-lg border border-line bg-surface px-2 text-sm text-ink focus:border-accent focus:outline-none"
            aria-label="Analysis language"
          >
            {SOUL_LANGUAGES.map((option) => (
              <option key={option} value={option}>
                {soulLanguageLabel(option)}
              </option>
            ))}
          </select>
        </div>

        <Button
          size="sm"
          className="w-full sm:w-auto"
          onClick={() => void analyze()}
          disabled={!frame || busy}
        >
          {busy ? "Analyzing…" : frame?.source === "screen" ? "Analyze Screen" : "Look & Analyze"}
        </Button>

        {result ? (
          <div className="space-y-2 rounded-lg border border-line bg-elevated p-3" aria-live="polite">
            <p className="whitespace-pre-wrap text-sm text-ink">{result.analysis}</p>
            <p className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted">
              <Badge tone={result.mode === "live" ? "ok" : "warn"}>
                {result.mode.toUpperCase()}
              </Badge>
              <span>
                {result.provider}:{result.model_id} · cost ${result.cost_usd.toFixed(2)}
              </span>
            </p>
          </div>
        ) : null}

        {error ? (
          <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">
            {error}
          </p>
        ) : null}
      </div>
    </section>
  );
}
