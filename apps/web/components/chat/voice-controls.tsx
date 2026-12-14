"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { API_URL, apiFetch } from "@/lib/api";
import { getCsrfToken } from "@/lib/client";
import {
  fetchLocalSpeech,
  probeLocalBridge,
  type BridgeHealth,
} from "@/lib/local-bridge";
import {
  ECHO_WINDOW_MS,
  POST_SPEECH_COOLDOWN_MS,
  normalizeVoiceEngine,
  normalizeVoiceGender,
  normalizeVoiceLanguage,
  pickVoiceEngine,
  resolveServerLanguage,
  selectBrowserVoice,
  speechRecognitionLanguage,
  takeSpeakableSentences,
  toSpeechText,
  transcriptOverlapsSpoken,
  voiceStateLabel,
  type VoiceEngine,
  type VoiceGender,
  type VoiceLanguage,
  type VoiceState,
} from "@/lib/voice";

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

type AudioContextCtor = new () => AudioContext;

type VoiceStatus = {
  edge_tts_available?: boolean;
  local_whisper_installed?: boolean;
  groq_configured?: boolean;
  supported_languages?: string[];
};

export type VoiceControlsProps = {
  onTranscript: (text: string) => void;
  onWakeCommand?: (text: string) => void;
  /** Conversation mode: auto-send a finished transcript without review. */
  onVoiceSend?: (text: string) => void;
  /** Called when STOP is pressed while a chat run is streaming. */
  onStop?: () => void;
  /** Normalized 0..1 playback/recording amplitude for the Step 3 HUD. */
  onAudioLevel?: (level: number) => void;
  /** idle | listening | thinking | speaking, mirrored to the HUD. */
  onVoiceState?: (state: VoiceState) => void;
  /** Interim browser speech text, mirrored to the Step 3 live transcript. */
  onLiveTranscript?: (text: string) => void;
  /** Increment when the owner types or sends, to interrupt speech instantly. */
  interruptToken?: number;
  /** Increment from a kill switch to stop listening and playback immediately. */
  stopSignal?: number;
  lastReply: string | null;
  /** Partial assistant text while a reply streams in; enables sentence-level TTS. */
  liveReplyText?: string;
  streaming?: boolean;
  disabled?: boolean;
};

function getRecognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as Record<string, unknown>;
  const ctor = w.SpeechRecognition ?? w.webkitSpeechRecognition;
  return typeof ctor === "function" ? (ctor as RecognitionCtor) : null;
}

function getAudioContextCtor(): AudioContextCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    AudioContext?: AudioContextCtor;
    webkitAudioContext?: AudioContextCtor;
  };
  const ctor = w.AudioContext ?? w.webkitAudioContext;
  return typeof ctor === "function" ? ctor : null;
}

function readStored(key: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  try {
    return window.localStorage.getItem(key) || fallback;
  } catch {
    return fallback;
  }
}

function store(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* storage unavailable (private mode) — setting applies to this session */
  }
}

function hasServerRecordingSupport(): boolean {
  if (typeof window === "undefined") return false;
  if (typeof MediaRecorder === "undefined") return false;
  return Boolean(
    navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function",
  );
}

/**
 * Voice controls for chat (Phase 6 + Step 2).
 *
 * - Server voice: MediaRecorder → `/api/v1/voice/transcribe`, replies spoken
 *   with free Edge neural TTS via `/api/v1/voice/synthesize`.
 * - Browser voice: instant Web Speech fallback when the server has no STT key.
 * - VOICE / AGENT mode: listen → auto-send → stream reply → natural speech →
 *   resume listening, until STOP or the owner types/sends.
 * - Playback is analysed for the Step 3 3D HUD (`onAudioLevel`) and can be
 *   interrupted instantly; approvals/permissions are identical to typing.
 * - Nothing records in the background: every microphone pass is an explicit
 *   click or an explicitly armed conversation/wake mode with a visible bar.
 */
export function VoiceControls({
  onTranscript,
  onWakeCommand,
  onVoiceSend,
  onStop,
  onAudioLevel,
  onVoiceState,
  onLiveTranscript,
  interruptToken,
  stopSignal,
  lastReply,
  liveReplyText = "",
  streaming = false,
  disabled = false,
}: VoiceControlsProps) {
  const recognitionRef = useRef<RecognitionLike | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const audioContextRef = useRef<AudioContext | null>(null);
  const playbackSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const recordGraphRef = useRef<{
    source: MediaStreamAudioSourceNode;
    analyser: AnalyserNode;
    sink: GainNode;
  } | null>(null);
  const recordRafRef = useRef<number | null>(null);
  const meterRafRef = useRef<number | null>(null);
  const pulseTimerRef = useRef<number | null>(null);
  const wakeTimerRef = useRef<number | null>(null);
  const restartTimerRef = useRef<number | null>(null);
  const thinkingTimerRef = useRef<number | null>(null);
  const maxRecordTimerRef = useRef<number | null>(null);
  const lastVoiceAtRef = useRef(0);
  const recordStartedAtRef = useRef(0);
  const heardSpeechRef = useRef(false);
  const discardRecordingRef = useRef(false);
  const startingServerRef = useRef(false);
  const wantsListeningRef = useRef(false);
  const convModeRef = useRef(false);
  const wakeModeRef = useRef(false);
  const voiceStateRef = useRef<VoiceState>("idle");
  const turnBaselineRef = useRef<string | null>(null);
  const lastInterruptRef = useRef<number | undefined>(undefined);
  const playbackGenerationRef = useRef(0);
  const lastLevelAtRef = useRef(0);
  const engineRef = useRef<VoiceEngine>("auto");
  const voiceLangRef = useRef<VoiceLanguage>("auto");
  const voiceGenderRef = useRef<VoiceGender>("female");
  const serverSttRef = useRef(false);
  const serverTtsRef = useRef(false);
  const localBridgeRef = useRef<BridgeHealth | null>(null);
  const localTtsBrokenUntilRef = useRef(0);
  const streamingRef = useRef(streaming);
  const disabledRef = useRef(disabled);
  const lastReplyRef = useRef(lastReply);

  const callbacksRef = useRef({
    onTranscript,
    onWakeCommand,
    onVoiceSend,
    onStop,
    onAudioLevel,
    onVoiceState,
    onLiveTranscript,
  });
  const stopSignalRef = useRef(stopSignal);

  const [supported] = useState(() => getRecognitionCtor() !== null);
  const [listening, setListening] = useState(false);
  const [speakEnabled, setSpeakEnabled] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceLang, setVoiceLang] = useState<VoiceLanguage>(() =>
    normalizeVoiceLanguage(readStored("nexora-voice-lang", "auto")),
  );
  const [voiceGender, setVoiceGender] = useState<VoiceGender>(() =>
    normalizeVoiceGender(readStored("nexora-voice-gender", "female")),
  );
  const [engine, setEngine] = useState<VoiceEngine>(() =>
    normalizeVoiceEngine(readStored("nexora-voice-engine", "auto")),
  );
  const [conversationMode, setConversationMode] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [liveTranscript, setLiveTranscript] = useState("");
  const [wakeMode, setWakeMode] = useState(false);
  const [wakeListening, setWakeListening] = useState(false);
  const [wakePhrase, setWakePhrase] = useState<string>(() =>
    readStored("nexora-wake-phrase", "hey nexora"),
  );
  const [serverStatus, setServerStatus] = useState<VoiceStatus | null>(null);
  const [localBridge, setLocalBridge] = useState<BridgeHealth | null>(null);
  const [serverSttOverride, setServerSttOverride] = useState<boolean | null>(null);
  const [serverTtsOverride, setServerTtsOverride] = useState<boolean | null>(null);
  // Mini HUD pill (shown after the Tauri global hotkey fires): a compact
  // always-on-top status overlay inside the webview so Jarvis can be woken
  // and controlled from any Windows app without switching windows.
  const [hudVisible, setHudVisible] = useState(false);
  const toggleListeningRef = useRef<() => void>(() => undefined);
  const spokenRef = useRef<string | null>(null);
  // Streaming sentence-TTS state: raw prefix already queued, the sequential
  // playback chain, a generation counter (interrupt cancels queued items),
  // and the number of sentences still pending playback.
  const spokenRawRef = useRef("");
  const sentenceQueueRef = useRef<Promise<void>>(Promise.resolve());
  const sentenceGenRef = useRef(0);
  const sentencePendingRef = useRef(0);
  const prevStreamingRef = useRef(streaming);
  const currentSpokenTextRef = useRef("");
  // Single-playback mutex: one shared <audio> element for all blob playback,
  // a generation counter claimed before every sentence, and echo/cooldown
  // tracking so recognition never captures NEXORA's own voice or its tail.
  const audioElementRef = useRef<HTMLAudioElement | null>(null);
  const playbackGraphRef = useRef<{ source: MediaElementAudioSourceNode; analyser: AnalyserNode } | null>(
    null,
  );
  const playbackStartedRef = useRef(false);
  const pendingPlaybackFinishRef = useRef<((ok: boolean) => void) | null>(null);
  const lastSpokenTextRef = useRef("");
  const lastSpeechEndedAtRef = useRef(0);
  const speechCooldownUntilRef = useRef(0);

  const serverSttAvailable =
    serverSttOverride ??
    Boolean(serverStatus?.local_whisper_installed || serverStatus?.groq_configured);
  const serverTtsAvailable =
    serverTtsOverride ??
    Boolean(serverStatus?.edge_tts_available || serverStatus?.groq_configured);

  // Keep refs in sync so async audio callbacks never read stale props.
  useEffect(() => {
    callbacksRef.current = {
      onTranscript,
      onWakeCommand,
      onVoiceSend,
      onStop,
      onAudioLevel,
      onVoiceState,
      onLiveTranscript,
    };
  });
  useEffect(() => {
    if (stopSignal === undefined) return;
    if (stopSignalRef.current === stopSignal) return;
    stopSignalRef.current = stopSignal;
    stopEverything();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stopSignal]);
  useEffect(() => {
    streamingRef.current = streaming;
    disabledRef.current = disabled;
    lastReplyRef.current = lastReply;
  }, [streaming, disabled, lastReply]);
  useEffect(() => {
    engineRef.current = engine;
  }, [engine]);
  useEffect(() => {
    voiceLangRef.current = voiceLang;
    voiceGenderRef.current = voiceGender;
  }, [voiceLang, voiceGender]);
  useEffect(() => {
    serverSttRef.current = serverSttAvailable;
    serverTtsRef.current = serverTtsAvailable;
  }, [serverSttAvailable, serverTtsAvailable]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const status = await apiFetch<VoiceStatus>("/api/v1/voice/status");
        if (!cancelled) setServerStatus(status);
      } catch {
        // Browser Web Speech remains the instant fallback.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Probe the paired desktop agent once per page load (300ms budget). When it
  // is reachable, voice and PC commands bypass Vercel/Render entirely.
  useEffect(() => {
    let cancelled = false;
    void probeLocalBridge(300, true).then((health) => {
      if (cancelled) return;
      localBridgeRef.current = health;
      setLocalBridge(health);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  function refreshLocalBridge(force = false): void {
    void probeLocalBridge(300, force).then((health) => {
      localBridgeRef.current = health;
      setLocalBridge(health);
    });
  }

  useEffect(() => {
    wakeModeRef.current = wakeMode;
  }, [wakeMode]);

  useEffect(() => {
    try {
      window.localStorage.setItem("nexora-wake-phrase", wakePhrase);
    } catch {
      /* storage unavailable - applies to this session */
    }
  }, [wakePhrase]);

  useEffect(() => {
    return () => {
      convModeRef.current = false;
      wantsListeningRef.current = false;
      wakeModeRef.current = false;
      if (typeof window === "undefined") return;
      releaseVoiceResources();
      const ctx = audioContextRef.current;
      audioContextRef.current = null;
      if (ctx) void ctx.close().catch(() => undefined);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Typing or sending always interrupts speech immediately.
  useEffect(() => {
    if (interruptToken === undefined) return;
    if (lastInterruptRef.current === undefined) {
      lastInterruptRef.current = interruptToken;
      return;
    }
    if (interruptToken === lastInterruptRef.current) return;
    lastInterruptRef.current = interruptToken;
    if (!convModeRef.current && voiceStateRef.current === "idle") return;
    stopEverything();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [interruptToken]);

  // Escape is the quick interrupt hotkey: abort TTS + any active stream now.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (
        !convModeRef.current &&
        !wantsListeningRef.current &&
        voiceStateRef.current === "idle"
      ) {
        return;
      }
      handleStop();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Non-conversation "speak replies": use natural server TTS when available.
  useEffect(() => {
    if (!speakEnabled || conversationMode || !lastReply || streaming) return;
    if (spokenRef.current === lastReply) return;
    spokenRef.current = lastReply;
    void speakReply(lastReply);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastReply, speakEnabled, conversationMode, streaming]);

  // Conversation loop: reply finished streaming → speak → resume listening.
  useEffect(() => {
    if (!conversationMode || streaming) return;
    // Sentence streaming may already be speaking queued sentences; the final
    // speakReply pass (remainder) still owns the turn-ending restart.
    if (voiceState !== "thinking" && sentencePendingRef.current === 0) return;
    const reply = lastReply;
    if (!reply || reply === turnBaselineRef.current) return;
    clearThinkingWatchdog();
    void speakReply(reply);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationMode, lastReply, streaming, voiceState]);

  // Stream-failure recovery: if streaming ends while still THINKING and no
  // unspoken reply is pending (e.g. the SSE stream failed), reset to idle
  // instead of leaving the UI stuck on THINKING forever.
  useEffect(() => {
    const wasStreaming = prevStreamingRef.current;
    prevStreamingRef.current = streaming;
    if (!wasStreaming || streaming) return;
    if (voiceStateRef.current !== "thinking") return;
    const reply = lastReplyRef.current;
    if (!reply || reply === spokenRef.current) {
      updateVoiceState("idle");
      if (convModeRef.current) scheduleRestartListening();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [streaming]);

  function emitLevel(level: number, force = false): void {
    const now = typeof performance !== "undefined" ? performance.now() : Date.now();
    if (!force && now - lastLevelAtRef.current < 80) return;
    lastLevelAtRef.current = now;
    callbacksRef.current.onAudioLevel?.(Math.max(0, Math.min(1, level)));
  }

  function emitLiveTranscript(text: string): void {
    callbacksRef.current.onLiveTranscript?.(text);
  }

  function updateVoiceState(next: VoiceState): void {
    voiceStateRef.current = next;
    setVoiceState(next);
    callbacksRef.current.onVoiceState?.(next);
  }

  function clearThinkingWatchdog(): void {
    if (thinkingTimerRef.current !== null) {
      window.clearTimeout(thinkingTimerRef.current);
      thinkingTimerRef.current = null;
    }
  }

  function startThinkingWatchdog(): void {
    clearThinkingWatchdog();
    thinkingTimerRef.current = window.setTimeout(() => {
      thinkingTimerRef.current = null;
      if (voiceStateRef.current !== "thinking") return;
      setVoiceError("The voice reply timed out. Type, or try again.");
      updateVoiceState("idle");
      if (convModeRef.current) scheduleRestartListening();
    }, 120_000);
  }

  function stopLevelPulse(): void {
    if (pulseTimerRef.current !== null) {
      window.clearInterval(pulseTimerRef.current);
      pulseTimerRef.current = null;
    }
  }

  function startLevelPulse(mode: "listening" | "speaking"): void {
    stopLevelPulse();
    let phase = 0;
    pulseTimerRef.current = window.setInterval(() => {
      phase += 0.8;
      const base = mode === "listening" ? 0.12 : 0.28;
      const swing = mode === "listening" ? 0.2 : 0.4;
      emitLevel(base + Math.abs(Math.sin(phase)) * swing, true);
    }, 120);
  }

  function markSpeechEnded(): void {
    const now = Date.now();
    lastSpeechEndedAtRef.current = now;
    speechCooldownUntilRef.current = now + POST_SPEECH_COOLDOWN_MS;
  }

  /**
   * Self-echo guard: true when a transcript substantially matches what
   * NEXORA itself just spoke (within the echo window, or while speaking).
   * Such transcripts are speaker/reverb captures of our own TTS and must
   * never be sent back as an owner turn (that caused the reply loop).
   */
  function isRecentlySpokenEcho(text: string): boolean {
    if (!lastSpokenTextRef.current) return false;
    const withinWindow = Date.now() - lastSpeechEndedAtRef.current <= ECHO_WINDOW_MS;
    if (!withinWindow && voiceStateRef.current !== "speaking") return false;
    return transcriptOverlapsSpoken(text, lastSpokenTextRef.current);
  }

  function finishPendingPlayback(ok: boolean): void {
    const finish = pendingPlaybackFinishRef.current;
    pendingPlaybackFinishRef.current = null;
    finish?.(ok);
  }

  /** Pause + reset the shared audio element (single-playback mutex). */
  function stopSharedAudioElement(): void {
    const el = audioElementRef.current;
    if (!el) return;
    try {
      el.pause();
      el.currentTime = 0;
    } catch {
      /* element already stopped */
    }
  }

  /**
   * Claim the single playback slot for one sentence/reply. Bumping the
   * generation invalidates every earlier async playback attempt, and all
   * other audio (browser voices + the shared element) is stopped BEFORE
   * anything new starts — overlapping voices become impossible.
   */
  function beginPlaybackClaim(): number {
    const gen = playbackGenerationRef.current + 1;
    playbackGenerationRef.current = gen;
    playbackStartedRef.current = false;
    finishPendingPlayback(false);
    stopSharedAudioElement();
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* noop */
      }
    }
    return gen;
  }

  function ensureSharedAudioElement(): HTMLAudioElement | null {
    if (typeof window === "undefined" || typeof document === "undefined") return null;
    if (!audioElementRef.current) {
      const el = document.createElement("audio");
      el.preload = "auto";
      el.crossOrigin = "anonymous";
      audioElementRef.current = el;
    }
    return audioElementRef.current;
  }

  /**
   * Lazily wire the shared element into the WebAudio graph exactly once
   * (element -> analyser -> gain -> destination) for HUD level metering.
   * Returns null when WebAudio is unavailable; element playback still works.
   */
  function ensurePlaybackGraph(): AnalyserNode | null {
    if (playbackGraphRef.current) {
      const ctx = audioContextRef.current;
      if (ctx && ctx.state === "suspended") void ctx.resume().catch(() => undefined);
      return playbackGraphRef.current.analyser;
    }
    const Ctor = getAudioContextCtor();
    const el = ensureSharedAudioElement();
    if (!Ctor || !el) return null;
    const ctx = audioContextRef.current ?? new Ctor();
    audioContextRef.current = ctx;
    try {
      const source = ctx.createMediaElementSource(el);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      const gain = ctx.createGain();
      gain.gain.value = 1;
      source.connect(analyser);
      analyser.connect(gain);
      gain.connect(ctx.destination);
      playbackGraphRef.current = { source, analyser };
      return analyser;
    } catch {
      return null;
    }
  }

  function stopAudioPlayback(): void {
    sentenceGenRef.current += 1;
    sentencePendingRef.current = 0;
    sentenceQueueRef.current = Promise.resolve();
    spokenRawRef.current = "";
    playbackGenerationRef.current += 1;
    finishPendingPlayback(false);
    stopSharedAudioElement();
    markSpeechEnded();
    const source = playbackSourceRef.current;
    playbackSourceRef.current = null;
    if (source) {
      try {
        source.stop();
      } catch {
        /* already ended */
      }
      try {
        source.disconnect();
      } catch {
        /* already disconnected */
      }
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* noop */
      }
    }
    if (meterRafRef.current !== null) {
      window.cancelAnimationFrame(meterRafRef.current);
      meterRafRef.current = null;
    }
    stopLevelPulse();
    emitLevel(0, true);
  }

  function releaseVoiceResources(): void {
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
    if (thinkingTimerRef.current !== null) {
      window.clearTimeout(thinkingTimerRef.current);
      thinkingTimerRef.current = null;
    }
    if (maxRecordTimerRef.current !== null) {
      window.clearTimeout(maxRecordTimerRef.current);
      maxRecordTimerRef.current = null;
    }
    if (wakeTimerRef.current !== null) {
      window.clearTimeout(wakeTimerRef.current);
      wakeTimerRef.current = null;
    }
    if (recordRafRef.current !== null) {
      window.cancelAnimationFrame(recordRafRef.current);
      recordRafRef.current = null;
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      /* already stopped */
    }
    recognitionRef.current = null;
    const recorder = mediaRecorderRef.current;
    if (recorder) {
      recorder.onstop = null;
      recorder.ondataavailable = null;
      recorder.onerror = null;
      if (recorder.state !== "inactive") {
        try {
          recorder.stop();
        } catch {
          /* already stopped */
        }
      }
    }
    mediaRecorderRef.current = null;
    mediaStreamRef.current?.getTracks().forEach((track) => track.stop());
    mediaStreamRef.current = null;
    chunksRef.current = [];
    stopAudioPlayback();
  }

  function stopEverything(): void {
    convModeRef.current = false;
    setConversationMode(false);
    wantsListeningRef.current = false;
    wakeModeRef.current = false;
    setWakeMode(false);
    setWakeListening(false);
    setListening(false);
    setLiveTranscript("");
    emitLiveTranscript("");
    releaseVoiceResources();
    updateVoiceState("idle");
  }

  function handleStop(): void {
    const wasStreaming = streamingRef.current;
    stopEverything();
    setVoiceError(null);
    if (wasStreaming) callbacksRef.current.onStop?.();
  }

  function scheduleRestartListening(delay = 550): void {
    if (restartTimerRef.current !== null) {
      window.clearTimeout(restartTimerRef.current);
      restartTimerRef.current = null;
    }
    if (!convModeRef.current) return;
    // Post-speech cooldown: never resume the mic inside the 450ms tail window
    // (or the caller's longer delay) so speaker reverb is not captured.
    const cooldownLeft = Math.max(0, speechCooldownUntilRef.current - Date.now());
    const wait = Math.max(delay, cooldownLeft);
    restartTimerRef.current = window.setTimeout(() => {
      restartTimerRef.current = null;
      if (!convModeRef.current || voiceStateRef.current !== "idle") return;
      if (disabledRef.current || streamingRef.current) return;
      startListening();
    }, wait);
  }

  function finishListeningTurn(sent: boolean): void {
    setListening(false);
    if (sent) return;
    updateVoiceState("idle");
    if (convModeRef.current) scheduleRestartListening();
  }

  function resolveBrowserLang(): string {
    return speechRecognitionLanguage(
      voiceLangRef.current,
      typeof navigator !== "undefined" ? navigator.language : undefined,
    );
  }

  function unlockAudioContext(): void {
    const Ctor = getAudioContextCtor();
    if (!Ctor) return;
    const ctx = audioContextRef.current ?? new Ctor();
    audioContextRef.current = ctx;
    void ctx.resume().catch(() => undefined);
  }

  function handleTranscript(raw: string): void {
    const text = raw.trim();
    wantsListeningRef.current = false;
    setListening(false);
    if (!text) {
      finishListeningTurn(false);
      return;
    }
    // Self-echo filter: the recognizer heard NEXORA's own TTS (speaker tail
    // after playback ended). Discard it and resume listening after cooldown
    // instead of replying to ourselves in a loop.
    if (isRecentlySpokenEcho(text)) {
      finishListeningTurn(false);
      return;
    }
    setLiveTranscript(text);
    emitLiveTranscript(text);
    callbacksRef.current.onTranscript(text);
    if (convModeRef.current && callbacksRef.current.onVoiceSend) {
      turnBaselineRef.current = lastReplyRef.current;
      updateVoiceState("thinking");
      startThinkingWatchdog();
      callbacksRef.current.onVoiceSend(text);
      return;
    }
    updateVoiceState("idle");
  }

  async function transcribeBlob(blob: Blob): Promise<string> {
    const csrf = await getCsrfToken();
    const form = new FormData();
    const extension = blob.type.includes("mp4")
      ? "m4a"
      : blob.type.includes("ogg")
        ? "ogg"
        : "webm";
    form.append("audio", blob, `clip.${extension}`);
    form.append("language", voiceLangRef.current);
    const response = await fetch(`${API_URL}/api/v1/voice/transcribe`, {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      headers: { "X-CSRF-Token": csrf },
      body: form,
    });
    if (!response.ok) {
      throw new Error(`Server transcription failed (HTTP ${response.status}).`);
    }
    const payload = (await response.json()) as { text?: unknown };
    return typeof payload.text === "string" ? payload.text.trim() : "";
  }

  async function fetchServerSpeech(text: string): Promise<Blob | null> {
    const language = resolveServerLanguage(voiceLangRef.current, text);
    // Desktop owner: Edge Neural TTS runs on the paired PC, so the first
    // audio chunk arrives without the Vercel -> Render -> Edge round-trip.
    if (
      localBridgeRef.current?.tts &&
      Date.now() >= localTtsBrokenUntilRef.current
    ) {
      const local = await fetchLocalSpeech(text, language, voiceGenderRef.current);
      if (local) return local;
      // A failed/timed-out local attempt falls through to cloud TTS on this
      // same sentence. Do not pay that cost on every sentence; retry in 60s.
      localTtsBrokenUntilRef.current = Date.now() + 60_000;
    }
    // Cloud fallback is bounded: a stalled Render/Edge call must not block the
    // sentence forever — the caller can then use browser speechSynthesis.
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 12_000);
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`${API_URL}/api/v1/voice/synthesize`, {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
        },
        body: JSON.stringify({
          text: text.slice(0, 4000),
          language,
          gender: voiceGenderRef.current,
        }),
      });
      if (!response.ok) return null;
      const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
      if (!contentType.includes("audio") && !contentType.includes("mpeg")) return null;
      return await response.blob();
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function playBlob(blob: Blob, gen: number): Promise<boolean> {
    const el = ensureSharedAudioElement();
    if (!el) return false;
    const analyser = ensurePlaybackGraph();
    const ctx = audioContextRef.current;
    if (ctx && ctx.state === "suspended") {
      try {
        await ctx.resume();
      } catch {
        /* playback may still work after the next gesture */
      }
    }
    if (gen !== playbackGenerationRef.current) return false;
    const url = URL.createObjectURL(blob);
    let settled = false;

    // HUD level meter from the shared graph while the element plays. The
    // single element is the only blob-audio sink, so sentences can never
    // overlap each other.
    if (analyser) {
      const samples = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        if (settled || el.paused || el.ended) return;
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (let index = 0; index < samples.length; index += 1) {
          const normalized = ((samples[index] ?? 128) - 128) / 128;
          sum += normalized * normalized;
        }
        emitLevel(Math.min(1, Math.sqrt(sum / samples.length) * 3.2));
        meterRafRef.current = window.requestAnimationFrame(tick);
      };
      meterRafRef.current = window.requestAnimationFrame(tick);
    } else {
      startLevelPulse("speaking");
    }

    const played = await new Promise<boolean>((resolve) => {
      const finish = (ok: boolean) => {
        if (settled) return;
        settled = true;
        pendingPlaybackFinishRef.current = null;
        el.onended = null;
        el.onerror = null;
        resolve(ok);
      };
      pendingPlaybackFinishRef.current = finish;
      el.onended = () => finish(true);
      el.onerror = () => finish(false);
      el.src = url;
      el.currentTime = 0;
      el.play()
        .then(() => {
          playbackStartedRef.current = true;
        })
        .catch(() => finish(false));
      // A stalled decoder must never keep voice mode stuck — and must never
      // leave audio playing underneath the next sentence.
      window.setTimeout(() => {
        if (settled) return;
        stopSharedAudioElement();
        finish(playbackStartedRef.current);
      }, 90_000);
    });

    if (meterRafRef.current !== null) {
      window.cancelAnimationFrame(meterRafRef.current);
      meterRafRef.current = null;
    }
    stopLevelPulse();
    try {
      URL.revokeObjectURL(url);
    } catch {
      /* already revoked */
    }
    if (el.src === url) {
      el.removeAttribute("src");
      el.load();
    }
    emitLevel(0, true);
    return played && gen === playbackGenerationRef.current;
  }

  async function playBrowserSpeech(text: string, gen: number): Promise<boolean> {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return false;
    if (gen !== playbackGenerationRef.current || playbackStartedRef.current) return false;
    // Mutex: silence the shared element before any browser voice can start.
    stopSharedAudioElement();
    try {
      window.speechSynthesis.cancel();
    } catch {
      /* noop */
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = resolveBrowserLang();
    // Strict locale + selected-gender selection. No matching voice (missing
    // Bangla voice, or only opposite-gender voices installed) fails over to
    // Edge Neural TTS instead of speaking in the wrong OS voice.
    let voice: SpeechSynthesisVoice | null = null;
    try {
      voice = selectBrowserVoice(
        window.speechSynthesis.getVoices(),
        utterance.lang,
        voiceGenderRef.current,
      );
    } catch {
      voice = null;
    }
    if (!voice) return false;
    utterance.voice = voice;
    utterance.rate = 1;
    utterance.pitch = 1;
    startLevelPulse("speaking");
    return await new Promise<boolean>((resolve) => {
      let settled = false;
      let timer = 0;
      const finish = (ok: boolean) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        stopLevelPulse();
        resolve(ok);
      };
      utterance.onend = () => finish(true);
      utterance.onerror = () => finish(false);
      try {
        window.speechSynthesis.speak(utterance);
        playbackStartedRef.current = true;
      } catch {
        finish(false);
        return;
      }
      // On stall, cancel rather than reporting success while the OS voice
      // may still be talking underneath the next sentence.
      timer = window.setTimeout(() => {
        try {
          window.speechSynthesis.cancel();
        } catch {
          /* noop */
        }
        finish(false);
      }, Math.min(120_000, 10_000 + text.length * 90));
    });
  }

  async function speakSentence(
    rawText: string,
    sentenceGen: number,
    prefetched?: Promise<Blob | null> | null,
  ): Promise<void> {
    const text = toSpeechText(rawText);
    if (!text || sentenceGen !== sentenceGenRef.current) return;
    currentSpokenTextRef.current = text;
    lastSpokenTextRef.current = `${lastSpokenTextRef.current} ${text}`.trim();
    // Claim the single playback slot: cancels browser voices + pauses the
    // shared element before anything new starts (no overlapping voices).
    // Recognition stays OFF while speaking (self-echo loop fix).
    const gen = beginPlaybackClaim();
    if (voiceStateRef.current !== "speaking") updateVoiceState("speaking");
    let played = false;
    // Natural Edge audio first (local PC bridge, then cloud) unless the owner
    // explicitly chose the browser engine. Browser speech remains the instant
    // fallback when natural audio is unavailable — and only when no audio
    // has actually started yet (never fire a second voice over the first).
    const naturalFirst =
      engineRef.current !== "browser" &&
      (serverTtsRef.current || Boolean(localBridgeRef.current?.tts));
    if (naturalFirst) {
      try {
        const blob = prefetched ? await prefetched : await fetchServerSpeech(text);
        if (sentenceGen === sentenceGenRef.current && gen === playbackGenerationRef.current && blob) {
          played = await playBlob(blob, gen);
        }
      } catch {
        played = false;
      }
    }
    if (
      !played &&
      !playbackStartedRef.current &&
      sentenceGen === sentenceGenRef.current &&
      gen === playbackGenerationRef.current
    ) {
      try {
        played = await playBrowserSpeech(text, gen);
      } catch {
        played = false;
      }
    }
    // Auto mode fell through (e.g. no Bangla browser voice): Edge Neural next,
    // still only if nothing has started playing this sentence yet.
    if (
      !played &&
      !playbackStartedRef.current &&
      sentenceGen === sentenceGenRef.current &&
      gen === playbackGenerationRef.current &&
      (serverTtsRef.current || localBridgeRef.current?.tts)
    ) {
      try {
        const blob = prefetched ? await prefetched : await fetchServerSpeech(text);
        if (blob && sentenceGen === sentenceGenRef.current && gen === playbackGenerationRef.current) {
          played = await playBlob(blob, gen);
        }
      } catch {
        played = false;
      }
    }
    void played;
    if (gen === playbackGenerationRef.current) markSpeechEnded();
  }

  function enqueueSentence(rawText: string): void {
    const gen = sentenceGenRef.current;
    // Parallel prefetch: start the Edge TTS request NOW (while the previous
    // sentence is still playing) instead of fetching sequentially per turn.
    let prefetched: Promise<Blob | null> | null = null;
    if (
      (engineRef.current === "server" || localBridgeRef.current?.tts) &&
      (serverTtsRef.current || localBridgeRef.current?.tts)
    ) {
      const text = toSpeechText(rawText);
      if (text) prefetched = fetchServerSpeech(text).catch(() => null);
    }
    sentencePendingRef.current += 1;
    sentenceQueueRef.current = sentenceQueueRef.current
      .then(() => speakSentence(rawText, gen, prefetched))
      .catch(() => undefined)
      .finally(() => {
        sentencePendingRef.current = Math.max(0, sentencePendingRef.current - 1);
        if (
          sentencePendingRef.current === 0 &&
          gen === sentenceGenRef.current &&
          voiceStateRef.current === "speaking" &&
          !streamingRef.current
        ) {
          markSpeechEnded();
          updateVoiceState("idle");
        }
      });
  }

  // Sentence-level streaming TTS: as the reply token-streams in, speak each
  // completed sentence immediately (queued sequentially) instead of waiting
  // for the whole response — first audio in ~1.5–2s instead of 8–10s.
  useEffect(() => {
    if (!liveReplyText) return;
    if (!conversationMode && !speakEnabled) return;
    if (spokenRawRef.current && !liveReplyText.startsWith(spokenRawRef.current)) {
      spokenRawRef.current = "";
      lastSpokenTextRef.current = "";
    }
    const fresh = liveReplyText.slice(spokenRawRef.current.length);
    if (!fresh) return;
    const { sentences } = takeSpeakableSentences(fresh);
    for (const sentence of sentences) {
      spokenRawRef.current += sentence.raw;
      enqueueSentence(sentence.raw);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveReplyText, speakEnabled, conversationMode]);

  async function speakReply(raw: string): Promise<void> {
    // If sentence streaming already spoke a prefix of this reply, only the
    // remainder (after the queue drains) still needs the final speak pass.
    let rawToSpeak = raw;
    if (spokenRawRef.current && raw.startsWith(spokenRawRef.current)) {
      await sentenceQueueRef.current.catch(() => undefined);
      rawToSpeak = raw.slice(spokenRawRef.current.length);
    }
    spokenRawRef.current = "";
    const text = toSpeechText(rawToSpeak);
    if (!text) {
      updateVoiceState("idle");
      if (convModeRef.current) scheduleRestartListening();
      return;
    }
    const gen = beginPlaybackClaim();
    updateVoiceState("speaking");
    currentSpokenTextRef.current = text;
    lastSpokenTextRef.current = text;
    setLiveTranscript(text.slice(0, 180));

    let played = false;
    // Same order as sentence streaming: local PC bridge -> cloud Edge ->
    // browser speech. The browser engine keeps browser speech first. Never
    // start a second voice once one has actually started (mutex by claim).
    const naturalFirst =
      engineRef.current !== "browser" &&
      (serverTtsRef.current || Boolean(localBridgeRef.current?.tts));
    if (naturalFirst) {
      try {
        const blob = await fetchServerSpeech(text);
        if (gen === playbackGenerationRef.current && blob) {
          played = await playBlob(blob, gen);
        }
      } catch {
        // Fall through to browser speech synthesis.
      }
    }
    if (gen !== playbackGenerationRef.current) return;
    if (!played && !playbackStartedRef.current) {
      try {
        played = await playBrowserSpeech(text, gen);
      } catch {
        played = false;
      }
    }
    if (gen !== playbackGenerationRef.current) return;
    if (!played && !playbackStartedRef.current && (serverTtsRef.current || localBridgeRef.current?.tts)) {
      // Instant browser speech unavailable/failed: fall back to Edge Neural.
      try {
        const blob = await fetchServerSpeech(text);
        if (blob && gen === playbackGenerationRef.current) {
          played = await playBlob(blob, gen);
        }
      } catch {
        played = false;
      }
    }
    if (!played) {
      setVoiceError("Natural audio could not play here. The text reply is still available.");
    }
    markSpeechEnded();
    updateVoiceState("idle");
    if (convModeRef.current) scheduleRestartListening();
  }

  async function sendRecordingForTranscription(blob: Blob): Promise<void> {
    if (!wantsListeningRef.current && !convModeRef.current) {
      updateVoiceState("idle");
      return;
    }
    try {
      const text = await transcribeBlob(blob);
      if (!wantsListeningRef.current && !convModeRef.current) {
        updateVoiceState("idle");
        return;
      }
      if (!text) {
        setServerSttOverride(false);
        if (getRecognitionCtor()) {
          setVoiceError(
            "Server speech recognition is not configured here — using browser speech for this turn.",
          );
          startBrowserListening();
        } else {
          setVoiceError("No speech was detected. Try again or type instead.");
          finishListeningTurn(false);
        }
        return;
      }
      handleTranscript(text);
    } catch (caught) {
      setServerSttOverride(false);
      const message = caught instanceof Error ? caught.message : "Transcription failed.";
      if (convModeRef.current && getRecognitionCtor()) {
        setVoiceError(`${message} Using browser speech instead.`);
        startBrowserListening();
      } else {
        setVoiceError(message);
        finishListeningTurn(false);
      }
    }
  }

  function cleanupRecordingStream(): void {
    if (recordRafRef.current !== null) {
      window.cancelAnimationFrame(recordRafRef.current);
      recordRafRef.current = null;
    }
    const graph = recordGraphRef.current;
    recordGraphRef.current = null;
    if (graph) {
      try {
        graph.source.disconnect();
        graph.analyser.disconnect();
        graph.sink.disconnect();
      } catch {
        /* already disconnected */
      }
    }
    mediaStreamRef.current?.getTracks().forEach((track) => track.stop());
    mediaStreamRef.current = null;
    mediaRecorderRef.current = null;
    chunksRef.current = [];
    emitLevel(0, true);
  }

  function stopServerRecording(discard: boolean): void {
    discardRecordingRef.current = discard;
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
        return;
      } catch {
        /* fall through to cleanup */
      }
    }
    cleanupRecordingStream();
    finishListeningTurn(false);
  }

  async function startServerListening(): Promise<void> {
    if (startingServerRef.current || disabledRef.current || streamingRef.current) return;
    if (!hasServerRecordingSupport()) {
      startBrowserListening();
      return;
    }
    startingServerRef.current = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      if (!wantsListeningRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      mediaStreamRef.current = stream;

      const Ctor = getAudioContextCtor();
      const ctx = audioContextRef.current ?? (Ctor ? new Ctor() : null);
      if (ctx) {
        audioContextRef.current = ctx;
        if (ctx.state === "suspended") {
          try {
            await ctx.resume();
          } catch {
            /* analyser level is optional */
          }
        }
      }
      let analyser: AnalyserNode | null = null;
      if (ctx) {
        const source = ctx.createMediaStreamSource(stream);
        analyser = ctx.createAnalyser();
        analyser.fftSize = 512;
        // Silent sink keeps the analyser graph pulled by the audio engine
        // without ever routing the microphone to the speakers (no feedback).
        const sink = ctx.createGain();
        sink.gain.value = 0;
        source.connect(analyser);
        analyser.connect(sink);
        sink.connect(ctx.destination);
        recordGraphRef.current = { source, analyser, sink };
      }

      const candidates = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/ogg;codecs=opus",
        "audio/mp4",
      ];
      const mimeType = candidates.find(
        (candidate) =>
          typeof MediaRecorder.isTypeSupported === "function" &&
          MediaRecorder.isTypeSupported(candidate),
      );
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      chunksRef.current = [];
      discardRecordingRef.current = false;
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        setVoiceError("Microphone recording failed. Check permissions and try again.");
        stopEverything();
      };
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, {
          type: recorder.mimeType || "audio/webm",
        });
        const discard = discardRecordingRef.current;
        cleanupRecordingStream();
        setListening(false);
        if (discard || blob.size < 800) {
          finishListeningTurn(false);
          return;
        }
        void sendRecordingForTranscription(blob);
      };
      mediaRecorderRef.current = recorder;
      recorder.start(250);
      recordStartedAtRef.current = performance.now();
      lastVoiceAtRef.current = performance.now();
      heardSpeechRef.current = false;
      setListening(true);
      updateVoiceState("listening");

      if (analyser) {
        const samples = new Uint8Array(analyser.fftSize);
        const tick = () => {
          if (mediaRecorderRef.current !== recorder) return;
          analyser.getByteTimeDomainData(samples);
          let sum = 0;
          for (let index = 0; index < samples.length; index += 1) {
            const value = ((samples[index] ?? 128) - 128) / 128;
            sum += value * value;
          }
          const rms = Math.sqrt(sum / samples.length);
          emitLevel(Math.min(1, rms * 4));
          const now = performance.now();
          if (rms > 0.02) {
            heardSpeechRef.current = true;
            lastVoiceAtRef.current = now;
          }
          if (heardSpeechRef.current && now - lastVoiceAtRef.current > 1_400) {
            stopServerRecording(false);
            return;
          }
          if (
            now - recordStartedAtRef.current > 20_000 ||
            (!heardSpeechRef.current && now - recordStartedAtRef.current > 9_000)
          ) {
            stopServerRecording(!heardSpeechRef.current);
            return;
          }
          recordRafRef.current = window.requestAnimationFrame(tick);
        };
        recordRafRef.current = window.requestAnimationFrame(tick);
      } else {
        maxRecordTimerRef.current = window.setTimeout(
          () => stopServerRecording(false),
          12_000,
        );
      }
    } catch (caught) {
      const denied =
        caught instanceof DOMException &&
        (caught.name === "NotAllowedError" || caught.name === "SecurityError");
      setVoiceError(
        denied
          ? "Microphone permission was denied. Allow microphone access, or type instead."
          : "Microphone could not be started. Check browser permissions, or type instead.",
      );
      stopEverything();
    } finally {
      startingServerRef.current = false;
    }
  }

  function startBrowserListening(): void {
    if (disabledRef.current || streamingRef.current) return;
    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Voice input is not supported in this browser. Type your message instead.");
      if (convModeRef.current) stopEverything();
      return;
    }
    wantsListeningRef.current = true;
    setVoiceError(null);
    setLiveTranscript("");
    emitLiveTranscript("");
    stopAudioPlayback();
    const recognition = new Ctor();
    recognition.lang = resolveBrowserLang();
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;
    let finalText = "";
    let sent = false;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      setListening(false);
      if (recognitionRef.current === recognition) recognitionRef.current = null;
      stopLevelPulse();
      emitLevel(0, true);
      if (sent) return;
      updateVoiceState("idle");
      if (convModeRef.current && wantsListeningRef.current) scheduleRestartListening();
    };
    recognition.onresult = (event) => {
      let interim = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const piece = result?.[0]?.transcript ?? "";
        const isFinal = Boolean(
          (result as unknown as { isFinal?: boolean } | undefined)?.isFinal,
        );
        if (isFinal) finalText += piece;
        else interim += piece;
      }
      const live = (finalText || interim).trim();
      if (live) {
        setLiveTranscript(live);
        emitLiveTranscript(live);
      }
      if (finalText.trim() && !sent) {
        sent = true;
        wantsListeningRef.current = false;
        try {
          recognition.stop();
        } catch {
          /* noop */
        }
        handleTranscript(finalText.trim());
      }
    };
    recognition.onerror = (event) => {
      const error = event.error ?? "";
      if (error === "aborted") {
        finish();
        return;
      }
      if (error === "not-allowed" || error === "service-not-allowed") {
        setVoiceError(
          "Microphone permission was denied. Allow microphone access for this site, or type instead.",
        );
        if (convModeRef.current) stopEverything();
        else finish();
        return;
      }
      if (error === "no-speech") {
        if (!convModeRef.current) {
          setVoiceError("No speech detected. Try again or type your message.");
        }
      } else if (error) {
        setVoiceError(`Voice input ended (${error}). You can type your message instead.`);
      }
      finish();
    };
    recognition.onend = () => finish();
    recognitionRef.current = recognition;
    try {
      recognition.start();
      setListening(true);
      updateVoiceState("listening");
      startLevelPulse("listening");
    } catch {
      setVoiceError(
        "Microphone could not be started. Check browser permissions, or type instead.",
      );
      if (convModeRef.current) stopEverything();
    }
  }

  function startListening(): void {
    if (disabledRef.current || streamingRef.current) return;
    // Recognition stays paused while NEXORA is speaking (self-echo), and
    // resumes only after the post-speech cooldown tail has passed.
    if (voiceStateRef.current === "speaking") return;
    const cooldownLeft = speechCooldownUntilRef.current - Date.now();
    if (cooldownLeft > 0 && convModeRef.current) {
      scheduleRestartListening(cooldownLeft);
      return;
    }
    refreshLocalBridge();
    if (wakeModeRef.current) stopWakeMode();
    wantsListeningRef.current = true;
    setVoiceError(null);
    setLiveTranscript("");
    emitLiveTranscript("");
    stopAudioPlayback();
    // Auto engine: browser Web Speech first (near-zero latency, clean
    // Bangla/Banglish in Chrome/Edge); server Whisper only when explicitly
    // selected or when browser recognition is unavailable.
    const choice =
      engineRef.current === "auto" && getRecognitionCtor()
        ? "browser"
        : pickVoiceEngine(engineRef.current, serverSttRef.current);
    if (choice === "server" && hasServerRecordingSupport()) {
      void startServerListening();
    } else {
      startBrowserListening();
    }
  }

  function stopListening(): void {
    wantsListeningRef.current = false;
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      discardRecordingRef.current = true;
      try {
        recorder.stop();
      } catch {
        cleanupRecordingStream();
      }
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      /* noop */
    }
    recognitionRef.current = null;
    setListening(false);
    stopLevelPulse();
    if (voiceStateRef.current === "listening") updateVoiceState("idle");
  }

  function stopWakeMode(): void {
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

  function startWakeLoop(): void {
    const Ctor = getRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Wake word needs browser speech support. Type your message instead.");
      stopWakeMode();
      return;
    }
    const recognition = new Ctor();
    recognition.lang = resolveBrowserLang();
    recognition.interimResults = false;
    // Explicit opt-in only: continuous listening runs ONLY while the owner has
    // turned wake mode on, and the UI shows a recording indicator.
    recognition.continuous = true;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      // Never wake on NEXORA's own TTS output while it is speaking.
      if (voiceStateRef.current === "speaking") return;
      const transcript = String(event.results?.[event.resultIndex]?.[0]?.transcript ?? "").trim();
      if (!transcript) return;
      const phrase = (wakePhrase || "hey nexora").toLowerCase().trim();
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

  function toggleWake(): void {
    if (wakeMode) {
      stopWakeMode();
      return;
    }
    if (conversationMode) stopEverything();
    if (listening || wantsListeningRef.current) stopListening();
    setVoiceError(null);
    wakeModeRef.current = true;
    setWakeMode(true);
    startWakeLoop();
  }

  function toggleListening(): void {
    if (conversationMode) {
      stopEverything();
      return;
    }
    if (listening || wantsListeningRef.current) {
      stopListening();
      return;
    }
    if (wakeMode) stopWakeMode();
    startListening();
  }

  // Keep the hotkey listener pointed at the freshest toggle closure.
  useEffect(() => {
    toggleListeningRef.current = toggleListening;
  });

  // System-wide Jarvis hotkey (desktop shell): the Tauri main process
  // registers Ctrl+Shift+Space globally and emits "nexora:toggle-voice"
  // WITHOUT focusing the NEXORA window, so listening toggles from any app.
  // Loaded dynamically: in a plain browser the import simply fails and the
  // hotkey is a no-op. NOTE: recognition deliberately does NOT pause on
  // window blur — VOICE / AGENT stays live while the owner works in other
  // apps (the post-speech cooldown + spoken-text echo filter still apply).
  useEffect(() => {
    let cancelled = false;
    let unlisten: (() => void) | undefined;
    void (async () => {
      try {
        const mod = await import("@tauri-apps/api/event");
        const off = await mod.listen("nexora:toggle-voice", () => {
          if (cancelled) return;
          setHudVisible(true);
          toggleListeningRef.current();
        });
        if (cancelled) {
          off();
        } else {
          unlisten = off;
        }
      } catch {
        // Not running inside the Tauri shell — global hotkey unavailable.
      }
    })();
    return () => {
      cancelled = true;
      unlisten?.();
    };
  }, []);

  function toggleConversationMode(): void {
    if (conversationMode) {
      stopEverything();
      return;
    }
    if (disabledRef.current) return;
    if (!callbacksRef.current.onVoiceSend) {
      setVoiceError("VOICE / AGENT mode needs the chat send hook. Type your message instead.");
      return;
    }
    if (wakeMode) stopWakeMode();
    const canServer = serverSttRef.current && hasServerRecordingSupport();
    const canBrowser = getRecognitionCtor() !== null;
    if (!canServer && !canBrowser) {
      setVoiceError(
        "VOICE / AGENT mode needs microphone speech support. Type instead, or configure a server STT key.",
      );
      return;
    }
    setVoiceError(null);
    // VOICE / AGENT always speaks: turn reply speech on and unlock audio
    // output while the click gesture is still active (autoplay policy).
    setSpeakEnabled(true);
    spokenRef.current = null;
    unlockAudioContext();
    refreshLocalBridge(true);
    convModeRef.current = true;
    setConversationMode(true);
    startListening();
  }

  function changeVoiceLang(next: string): void {
    const value = normalizeVoiceLanguage(next);
    setVoiceLang(value);
    voiceLangRef.current = value;
    store("nexora-voice-lang", value);
  }

  function changeVoiceGender(next: string): void {
    const value = normalizeVoiceGender(next);
    setVoiceGender(value);
    voiceGenderRef.current = value;
    store("nexora-voice-gender", value);
  }

  function changeEngine(next: string): void {
    const value = normalizeVoiceEngine(next);
    setEngine(value);
    engineRef.current = value;
    store("nexora-voice-engine", value);
    if (conversationMode || listening || wantsListeningRef.current) stopEverything();
    if (value === "server" && !serverSttRef.current) {
      setVoiceError(
        "Server speech recognition is not configured; Auto uses browser STT and natural server TTS.",
      );
    } else {
      setVoiceError(null);
    }
  }

  function toggleSpeak(): void {
    const next = !speakEnabled;
    if (next) {
      spokenRef.current = null; // allow replay of the current reply
      unlockAudioContext();
    } else {
      stopAudioPlayback();
    }
    setSpeakEnabled(next);
  }

  const showStatusBar = conversationMode || voiceState !== "idle";
  const statusHint =
    liveTranscript ||
    (voiceState === "listening"
      ? "Speak now…"
      : voiceState === "thinking"
        ? "Waiting for NEXORA…"
        : voiceState === "speaking"
          ? "Playing the reply…"
          : "Ready");

  return (
    <div className="flex min-w-0 flex-col gap-2">
      {hudVisible ? (
        <div
          className="fixed left-1/2 top-3 z-50 flex -translate-x-1/2 items-center gap-2 rounded-full border border-white/20 bg-black/80 px-4 py-2 text-sm text-white shadow-2xl backdrop-blur"
          role="status"
          aria-label="NEXORA mini HUD"
        >
          <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" aria-hidden="true" />
          <span className="font-medium">NEXORA</span>
          <span className="max-w-56 truncate text-white/70">{statusHint}</span>
          <button
            type="button"
            className="rounded-full bg-white/15 px-3 py-1 text-xs font-medium hover:bg-white/25"
            onClick={toggleListening}
          >
            {listening || conversationMode ? "Stop listening" : "Listen"}
          </button>
          <button
            type="button"
            className="rounded-full bg-white/15 px-3 py-1 text-xs font-medium hover:bg-white/25"
            onClick={handleStop}
          >
            STOP
          </button>
          <button
            type="button"
            className="rounded-full bg-white/15 px-2 py-1 text-xs hover:bg-white/25"
            aria-label="Hide mini HUD"
            onClick={() => setHudVisible(false)}
          >
            ×
          </button>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={toggleListening}
          disabled={disabled || (!supported && !serverSttAvailable)}
          aria-pressed={listening || conversationMode}
          title={
            supported || serverSttAvailable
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
          onClick={toggleConversationMode}
          disabled={disabled}
          aria-pressed={conversationMode}
          title="VOICE / AGENT mode: listen, auto-send, speak the reply, and resume listening until STOP. Approvals stay exactly the same."
        >
          {conversationMode ? "🤖 VOICE / AGENT: on" : "🤖 VOICE / AGENT mode"}
        </Button>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={toggleWake}
          disabled={disabled || (!supported && !serverSttAvailable) || conversationMode}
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
          title="Speak finished assistant replies aloud (natural server TTS, browser fallback)"
        >
          {speakEnabled ? "🔊 Speaking replies: on" : "🔇 Speak replies"}
        </Button>
        <label className="flex items-center gap-1.5 text-[11px] text-muted">
          <span>Voice engine</span>
          <select
            className="input !w-auto !py-1 text-[11px]"
            value={engine}
            onChange={(event) => changeEngine(event.target.value)}
            disabled={disabled}
            title="Auto uses server audio when a server STT provider exists, otherwise browser speech. Server TTS (free Bangla/English neural voices) is used whenever available."
            aria-label="Voice engine"
          >
            <option value="auto">Auto (server first)</option>
            <option value="server">Server audio</option>
            <option value="browser">Browser speech</option>
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-[11px] text-muted">
          <span>Voice language</span>
          <select
            className="input !w-auto !py-1 text-[11px]"
            value={voiceLang}
            onChange={(event) => changeVoiceLang(event.target.value)}
            title="Auto detects Bangla script for TTS and lets Whisper detect Bangla, English, or Banglish. Banglish (Roman Bangla) works best with English recognition."
            aria-label="Voice language"
          >
            <option value="auto">Auto</option>
            <option value="bn-BD">Bangla</option>
            <option value="en-US">English</option>
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-[11px] text-muted">
          <span>Voice</span>
          <select
            className="input !w-auto !py-1 text-[11px]"
            value={voiceGender}
            onChange={(event) => changeVoiceGender(event.target.value)}
            title="Natural Edge neural voice gender: Bangla Nabanita/Pradeep, English Aria/Guy."
            aria-label="Voice gender"
          >
            <option value="female">Female</option>
            <option value="male">Male</option>
          </select>
        </label>
      </div>

      {showStatusBar ? (
        <div
          className="flex min-w-0 items-center gap-2 rounded-lg border border-line bg-elevated px-2.5 py-1.5"
          role="status"
          aria-live="polite"
        >
          <span className="shrink-0 rounded-full bg-surface px-2 py-0.5 font-mono text-[10px] tracking-wide text-accent">
            {voiceStateLabel(voiceState)}
          </span>
          {conversationMode ? (
            <span className="shrink-0 font-mono text-[10px] text-muted">VOICE / AGENT</span>
          ) : null}
          {localBridge?.ok ? (
            <span
              className="hidden shrink-0 rounded-full bg-ok-soft px-2 py-0.5 font-mono text-[10px] text-ok sm:inline"
              title={`Direct local bridge: ${localBridge.device}${
                localBridge.tts ? " · local Edge TTS" : ""
              }`}
            >
              PC LINK
            </span>
          ) : null}
          <span className="min-w-0 flex-1 truncate text-[11px] text-muted" title={statusHint}>
            {statusHint}
          </span>
          <Button type="button" variant="danger" size="sm" onClick={handleStop}>
            STOP
          </Button>
        </div>
      ) : null}

      {!supported && engine === "browser" ? (
        <span className="text-[11px] text-muted">
          Browser voice input is unsupported — server voice or typing works as before.
        </span>
      ) : null}
      {voiceError ? (
        <span className="text-[11px] text-danger" role="alert">
          {voiceError}
        </span>
      ) : null}
    </div>
  );
}
