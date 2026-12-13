"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";

/** Minimal typings for the (still prefixed in some browsers) SpeechRecognition API. */
type RecognitionResultItem = { transcript: string };
type RecognitionResult = { 0: RecognitionResultItem; length: number };
type RecognitionEventLike = { results: ArrayLike<RecognitionResult>; resultIndex: number };
type RecognitionLike = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((event: RecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};
type RecognitionCtor = new () => RecognitionLike;

function getRecognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as Record<string, unknown>;
  const ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return typeof ctor === "function" ? (ctor as RecognitionCtor) : null;
}

/**
 * Voice controls for chat (Phase 6).
 * - Mic starts ONLY on an explicit click (consent), shows a clear recording
 *   indicator, and stops on click/end. Audio is processed by the browser's
 *   speech engine; the transcript lands in the draft for review — nothing is
 *   sent automatically, and approvals/permissions are identical to typing.
 * - "Speak replies" uses speechSynthesis on the finished assistant text and
 *   can be interrupted (Stop speaking / sending a new message cancels it).
 */
export function VoiceControls({
  onTranscript,
  onWakeCommand,
  lastReply,
  disabled,
}: {
  onTranscript: (text: string) => void;
  onWakeCommand?: (text: string) => void;
  lastReply: string | null;
  disabled?: boolean;
}) {
  const recognitionRef = useRef<RecognitionLike | null>(null);
  const [supported] = useState(() => getRecognitionCtor() !== null);
  const [listening, setListening] = useState(false);
  const [speakEnabled, setSpeakEnabled] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceLang, setVoiceLang] = useState<string>(() => {
    if (typeof window === "undefined") return "auto";
    try {
      return window.localStorage.getItem("nexora-voice-lang") || "auto";
    } catch {
      return "auto";
    }
  });
  const spokenRef = useRef<string | null>(null);
  const [wakeMode, setWakeMode] = useState(false);
  const [wakeListening, setWakeListening] = useState(false);
  const [wakePhrase, setWakePhrase] = useState<string>(() => {
    if (typeof window === "undefined") return "hey nexora";
    try {
      return window.localStorage.getItem("nexora-wake-phrase") || "hey nexora";
    } catch {
      return "hey nexora";
    }
  });
  const wakeModeRef = useRef(false);
  const wakePhraseRef = useRef(wakePhrase);
  const wakeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    wakeModeRef.current = wakeMode;
  }, [wakeMode]);

  useEffect(() => {
    wakePhraseRef.current = wakePhrase;
    try {
      window.localStorage.setItem("nexora-wake-phrase", wakePhrase);
    } catch {
      /* storage unavailable - applies to this session */
    }
  }, [wakePhrase]);

  function resolveLang(): string {
    if (voiceLang === "bn-BD" || voiceLang === "en-US") return voiceLang;
    return typeof navigator !== "undefined" ? navigator.language || "en-US" : "en-US";
  }

  function changeVoiceLang(next: string) {
    setVoiceLang(next);
    try {
      window.localStorage.setItem("nexora-voice-lang", next);
    } catch {
      /* storage unavailable (private mode) — setting applies to this session */
    }
  }

  useEffect(() => {
    return () => {
      if (wakeTimerRef.current !== null) window.clearTimeout(wakeTimerRef.current);
      try {
        recognitionRef.current?.stop();
      } catch {
        /* already stopped */
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  useEffect(() => {
    if (!speakEnabled || !lastReply || spokenRef.current === lastReply) return;
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    spokenRef.current = lastReply;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(lastReply.slice(0, 4000));
    utterance.lang = resolveLang();
    window.speechSynthesis.speak(utterance);
  }, [lastReply, speakEnabled]);

  function stopListening() {
    try {
      recognitionRef.current?.stop();
    } catch {
      /* noop */
    }
    setListening(false);
    setWakeListening(false);
  }

  function stopWakeMode() {
    wakeModeRef.current = false;
    setWakeMode(false);
    setWakeListening(false);
    if (wakeTimerRef.current !== null) {
      window.clearTimeout(wakeTimerRef.current);
      wakeTimerRef.current = null;
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      /* noop */
    }
  }

  function startWakeLoop() {
    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Wake word needs browser speech support. Type your message instead.");
      stopWakeMode();
      return;
    }
    const recognition = new Ctor();
    recognition.lang = resolveLang();
    recognition.interimResults = false;
    // Explicit opt-in only: continuous listening runs ONLY while the owner has
    // turned wake mode on, and the UI shows a recording indicator.
    recognition.continuous = true;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      const transcript = String(event.results?.[event.resultIndex]?.[0]?.transcript ?? "").trim();
      if (!transcript) return;
      const phrase = (wakePhraseRef.current || "hey nexora").toLowerCase().trim();
      const lower = transcript.toLowerCase();
      const at = lower.indexOf(phrase);
      if (at === -1) return;
      const command = transcript
        .slice(at + phrase.length)
        .replace(/^[\s,.:;!?-]+/, "")
        .trim();
      if (!command) {
        setVoiceError("Wake phrase detected. Say your command next.");
        return;
      }
      setVoiceError(null);
      stopWakeMode();
      if (onWakeCommand) onWakeCommand(command);
      else onTranscript(command);
    };
    recognition.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        setVoiceError("Microphone permission was denied. Allow microphone access, or type instead.");
        stopWakeMode();
      }
    };
    recognition.onend = () => {
      setWakeListening(false);
      if (wakeModeRef.current) {
        // Browsers stop recognition after silence; restart only while the
        // owner keeps wake mode explicitly enabled.
        wakeTimerRef.current = window.setTimeout(() => {
          if (wakeModeRef.current) startWakeLoop();
        }, 500);
      }
    };
    recognitionRef.current = recognition;
    try {
      recognition.start();
      setWakeListening(true);
    } catch {
      setVoiceError("Wake word could not start. Check microphone permissions.");
      stopWakeMode();
    }
  }

  function toggleWake() {
    if (wakeMode) {
      stopWakeMode();
      return;
    }
    if (listening) stopListening();
    setVoiceError(null);
    wakeModeRef.current = true;
    setWakeMode(true);
    startWakeLoop();
  }

  function toggleListening() {
    if (listening) {
      stopListening();
      return;
    }
    if (wakeMode) stopWakeMode();
    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Voice input is not supported in this browser. Type your message instead.");
      return;
    }
    setVoiceError(null);
    // Speaking a reply and listening at once would feed back; cancel first.
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    const recognition = new Ctor();
    recognition.lang = resolveLang();
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;
    let finalText = "";
    recognition.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const text = result?.[0]?.transcript ?? "";
        if (result && result.length > 0 && (result as unknown as { isFinal?: boolean }).isFinal) {
          finalText += text;
        } else {
          interim += text;
        }
      }
      if (finalText.trim()) onTranscript(finalText.trim());
      else if (interim.trim()) onTranscript(interim.trim());
    };
    recognition.onerror = (event) => {
      setListening(false);
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        setVoiceError("Microphone permission was denied. Allow microphone access for this site, or type instead.");
      } else if (event.error === "no-speech") {
        setVoiceError("No speech detected. Try again or type your message.");
      } else if (event.error) {
        setVoiceError(`Voice input ended (${event.error}). You can type your message instead.`);
      }
    };
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    try {
      recognition.start();
      setListening(true);
    } catch {
      setVoiceError("Microphone could not be started. Check browser permissions, or type instead.");
    }
  }

  function toggleSpeak() {
    setSpeakEnabled((prev) => {
      const next = !prev;
      if (!next && typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
      if (next) spokenRef.current = null; // allow replay of the current reply
      return next;
    });
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        type="button"
        variant="secondary"
        size="sm"
        onClick={toggleListening}
        disabled={disabled || !supported}
        aria-pressed={listening}
        title={
          supported
            ? "Voice input: click to start/stop listening. Nothing records in the background."
            : "Voice input is not supported in this browser"
        }
      >
        {listening ? (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 animate-pulse rounded-full bg-danger" aria-hidden="true" />
            Listening… click to stop
          </span>
        ) : (
          "🎤 Voice"
        )}
      </Button>
      <Button
        type="button"
        variant="secondary"
        size="sm"
        onClick={toggleWake}
        disabled={disabled || !supported}
        aria-pressed={wakeMode}
        title="Explicit wake-word mode: while on, the microphone stays open and NEXORA listens for your wake phrase only. Turn it off at any time."
      >
        {wakeListening ? (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 animate-pulse rounded-full bg-danger" aria-hidden="true" />
            Wake word on
          </span>
        ) : (
          "👂 Wake word off"
        )}
      </Button>
      {wakeMode ? (
        <label className="flex items-center gap-1.5 text-[11px] text-muted">
          <span>Phrase</span>
          <input
            className="input !w-36 !py-1 text-[11px]"
            value={wakePhrase}
            maxLength={40}
            onChange={(event) => setWakePhrase(event.target.value)}
            aria-label="Wake phrase"
            title="Custom wake phrase. Default: hey nexora. Turn wake mode off to stop the microphone."
          />
        </label>
      ) : null}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={toggleSpeak}
        aria-pressed={speakEnabled}
        title="Speak finished assistant replies aloud (browser speech synthesis)"
      >
        {speakEnabled ? "🔊 Speaking replies: on" : "🔇 Speak replies"}
      </Button>
      <label className="flex items-center gap-1.5 text-[11px] text-muted">
        <span>Voice language</span>
        <select
          className="input !w-auto !py-1 text-[11px]"
          value={voiceLang}
          onChange={(e) => changeVoiceLang(e.target.value)}
          title="Auto follows your browser language. Bangla uses bn-BD; Banglish (Roman Bangla) works best with English recognition."
          aria-label="Voice language"
        >
          <option value="auto">Auto</option>
          <option value="bn-BD">Bangla</option>
          <option value="en-US">English</option>
        </select>
      </label>
      {!supported ? (
        <span className="text-[11px] text-muted">Voice input unsupported in this browser — typing works as before.</span>
      ) : null}
      {voiceError ? (
        <span className="text-[11px] text-danger" role="alert">
          {voiceError}
        </span>
      ) : null}
    </div>
  );
}
