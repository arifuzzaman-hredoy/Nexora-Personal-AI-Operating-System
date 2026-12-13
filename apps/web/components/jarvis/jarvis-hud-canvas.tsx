"use client";

import { useEffect, useRef, useState } from "react";

import {
  JARVIS_VISUAL_MODES,
  clampAudioLevel,
  hudStatusLabel,
  orbPulseMultiplier,
  visualModeLabel,
  type JarvisVisualMode,
} from "@/lib/jarvis";
import { voiceStateLabel, type VoiceState } from "@/lib/voice";

type JarvisHudCanvasProps = {
  // Ref (not state): the analyser updates it per frame without re-rendering
  // the HUD tree. The canvas draw loops and the level readout read it
  // directly; SSR initialises the readout text from the ref's first value.
  audioLevelRef: { current: number };
  voiceState: VoiceState;
  visualMode: JarvisVisualMode;
  onVisualModeChange: (mode: JarvisVisualMode) => void;
  autonomyPaused: boolean;
  terminated: boolean;
  terminateBusy?: boolean;
  onTerminate: () => void;
};

function webglAvailable(): boolean {
  try {
    const probe = document.createElement("canvas");
    return Boolean(
      probe.getContext("webgl2") ??
        probe.getContext("webgl") ??
        probe.getContext("experimental-webgl"),
    );
  } catch {
    return false;
  }
}

const LEVEL_THRESHOLDS = [0.18, 0.36, 0.54, 0.72, 0.9] as const;

export function JarvisHudCanvas({
  audioLevelRef,
  voiceState,
  visualMode,
  onVisualModeChange,
  autonomyPaused,
  terminated,
  terminateBusy = false,
  onTerminate,
}: JarvisHudCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const fallbackCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<VoiceState>(voiceState);
  const levelTextRef = useRef<HTMLSpanElement | null>(null);
  const levelSrRef = useRef<HTMLSpanElement | null>(null);
  const barRefs = useRef<Array<HTMLSpanElement | null>>([]);
  const [fallback, setFallback] = useState(false);

  // Level readout updates the DOM directly from the ref — no React state,
  // so a 60fps analyser tick never re-renders this (or the parent HUD) tree.
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const level = clampAudioLevel(audioLevelRef.current);
      const pct = Math.round(level * 100);
      if (levelTextRef.current) levelTextRef.current.textContent = `${pct}%`;
      if (levelSrRef.current) levelSrRef.current.textContent = `${pct}`;
      barRefs.current.forEach((el, index) => {
        const threshold = LEVEL_THRESHOLDS[index] ?? 0;
        if (el) {
          el.style.backgroundColor = level >= threshold ? "#54f1ca" : "#173b37";
        }
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [audioLevelRef]);

  useEffect(() => {
    stateRef.current = voiceState;
  }, [voiceState]);

  // Real WebGL renderer. The module is imported lazily so SSR and headless
  // tests never need a GPU or a browser WebGL context.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (!webglAvailable()) {
      setFallback(true);
      return;
    }

    let disposed = false;
    let frame = 0;
    let renderer: import("three").WebGLRenderer | null = null;
    let resizeObserver: ResizeObserver | null = null;
    let disposeScene: (() => void) | null = null;

    void (async () => {
      let THREE: typeof import("three");
      try {
        THREE = await import("three");
      } catch {
        if (!disposed) setFallback(true);
        return;
      }
      if (disposed) return;

      try {
        renderer = new THREE.WebGLRenderer({
          canvas,
          alpha: true,
          antialias: true,
          powerPreference: "high-performance",
        });
      } catch {
        if (!disposed) setFallback(true);
        return;
      }

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
      camera.position.set(0, 0.1, 6.4);
      const root = new THREE.Group();
      scene.add(root);

      const isOrb = visualMode === "orb";
      const primary =
        visualMode === "female" ? "#ff7ad9" : visualMode === "male" ? "#63d7ff" : "#54f1ca";
      const secondary =
        visualMode === "female" ? "#6de8ff" : visualMode === "male" ? "#3c8cff" : "#2a9dff";
      const accent = new THREE.Color(primary);
      const accentTwo = new THREE.Color(secondary);

      const wireMaterial = (color: string | import("three").Color, opacity: number) =>
        new THREE.MeshBasicMaterial({
          color,
          wireframe: true,
          transparent: true,
          opacity,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });

      const additiveMaterial = (
        color: string | import("three").Color,
        opacity: number,
      ) =>
        new THREE.MeshBasicMaterial({
          color,
          transparent: true,
          opacity,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });

      const shells: import("three").Mesh[] = [];
      const rings: import("three").Mesh[] = [];
      let particleField: import("three").Points | null = null;
      let jaw: import("three").Mesh | null = null;
      let core: import("three").Mesh | null = null;
      let head: import("three").Mesh | null = null;

      if (isOrb) {
        const coreMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.92, 32, 24),
          additiveMaterial(accent, 0.08),
        );
        root.add(coreMesh);
        core = coreMesh;

        const shellSpecs: Array<[number, number, number]> = [
          [1.35, 2, 0.32],
          [1.72, 1, 0.24],
          [2.08, 1, 0.16],
        ];
        for (const [radius, detail, opacity] of shellSpecs) {
          const shell = new THREE.Mesh(
            new THREE.IcosahedronGeometry(radius, detail),
            wireMaterial(accent, opacity),
          );
          root.add(shell);
          shells.push(shell);
        }

        const ringSpecs: Array<[number, [number, number, number]]> = [
          [2.35, [Math.PI / 2, 0.22, 0]],
          [2.62, [Math.PI / 2.8, 0.7, 0.4]],
          [2.85, [Math.PI / 1.75, -0.4, 0.9]],
        ];
        for (const [radius, rotation] of ringSpecs) {
          const ring = new THREE.Mesh(
            new THREE.TorusGeometry(radius, 0.009, 6, 180),
            additiveMaterial(accentTwo, 0.55),
          );
          ring.rotation.set(rotation[0], rotation[1], rotation[2]);
          root.add(ring);
          rings.push(ring);
        }

        const positions = new Float32Array(420 * 3);
        for (let index = 0; index < 420; index += 1) {
          const theta = Math.random() * Math.PI * 2;
          const phi = Math.acos(2 * Math.random() - 1);
          const radius = 1.9 + Math.random() * 0.9;
          positions[index * 3] = radius * Math.sin(phi) * Math.cos(theta);
          positions[index * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta);
          positions[index * 3 + 2] = radius * Math.cos(phi);
        }
        const particleGeometry = new THREE.BufferGeometry();
        particleGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
        particleField = new THREE.Points(
          particleGeometry,
          new THREE.PointsMaterial({
            color: accent,
            size: 0.022,
            transparent: true,
            opacity: 0.75,
            blending: THREE.AdditiveBlending,
            depthWrite: false,
          }),
        );
        root.add(particleField);
      } else {
        const female = visualMode === "female";
        const headMesh = new THREE.Mesh(
          new THREE.SphereGeometry(1.02, 22, 16),
          wireMaterial(accent, 0.34),
        );
        headMesh.scale.set(female ? 0.78 : 0.84, 1.08, 0.94);
        headMesh.position.y = 0.42;
        root.add(headMesh);
        head = headMesh;

        const innerHead = new THREE.Mesh(
          new THREE.SphereGeometry(1.0, 22, 16),
          additiveMaterial(accent, 0.035),
        );
        innerHead.scale.set(female ? 0.77 : 0.83, 1.06, 0.93);
        innerHead.position.y = 0.42;
        root.add(innerHead);

        const jawMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.6, 16, 10),
          wireMaterial(accentTwo, 0.26),
        );
        jawMesh.scale.set(female ? 0.8 : 0.9, 0.5, 0.74);
        jawMesh.position.y = -0.44;
        root.add(jawMesh);
        jaw = jawMesh;

        const neck = new THREE.Mesh(
          new THREE.CylinderGeometry(0.25, 0.34, 0.58, 12, 3),
          wireMaterial(accent, 0.22),
        );
        neck.position.y = -1.02;
        root.add(neck);

        const shoulders = new THREE.Mesh(
          new THREE.TorusGeometry(female ? 1.32 : 1.52, 0.04, 6, 64, Math.PI),
          wireMaterial(accentTwo, 0.3),
        );
        shoulders.scale.y = 0.62;
        shoulders.position.y = -1.48;
        root.add(shoulders);

        const halo = new THREE.Mesh(
          new THREE.TorusGeometry(1.34, 0.006, 4, 120),
          additiveMaterial(accent, 0.32),
        );
        halo.rotation.x = Math.PI / 2.25;
        halo.position.y = 0.5;
        root.add(halo);
        rings.push(halo);

        for (const direction of [-1, 1]) {
          const eye = new THREE.Mesh(
            new THREE.SphereGeometry(0.035, 10, 8),
            additiveMaterial("#eaffff", 0.9),
          );
          eye.position.set(direction * (female ? 0.27 : 0.29), 0.56, 0.84);
          root.add(eye);
        }

        const coreMesh = new THREE.Mesh(
          new THREE.SphereGeometry(0.09, 16, 12),
          additiveMaterial(accent, 0.9),
        );
        coreMesh.position.y = -1.32;
        root.add(coreMesh);
        core = coreMesh;
      }

      root.position.y = isOrb ? 0 : -0.08;

      const clockStart = performance.now();
      const animate = () => {
        if (disposed || !renderer) return;
        frame = requestAnimationFrame(animate);
        const elapsed = (performance.now() - clockStart) / 1000;
        const level = clampAudioLevel(audioLevelRef.current);
        const state = stateRef.current;
        const speaking = state === "speaking";
        const listening = state === "listening";
        const pulse = orbPulseMultiplier(level, state, elapsed);

        if (isOrb) {
          root.rotation.y = elapsed * (state === "thinking" ? 0.38 : 0.16);
          root.rotation.x = Math.sin(elapsed * 0.32) * 0.1;
          root.scale.setScalar(pulse);
          shells.forEach((shell, index) => {
            const direction = index % 2 === 0 ? 1 : -1;
            shell.rotation.y = elapsed * direction * (0.09 + index * 0.04);
            shell.rotation.x = Math.sin(elapsed * 0.4 + index) * 0.28;
          });
          rings.forEach((ring, index) => {
            ring.rotation.z = elapsed * (0.12 + index * 0.07) * (listening ? 1.8 : 1);
            ring.rotation.y += 0.0012 + level * 0.008;
          });
          if (particleField) {
            particleField.rotation.y = -elapsed * 0.06;
            particleField.rotation.x = elapsed * 0.03;
          }
          if (core) {
            const material = core.material as import("three").MeshBasicMaterial;
            material.opacity = 0.07 + level * 0.22 + (speaking ? 0.06 : 0);
          }
        } else {
          root.rotation.y = Math.sin(elapsed * 0.28) * 0.15;
          root.position.y = -0.08 + Math.sin(elapsed * 0.8) * 0.02;
          root.scale.setScalar(1 + level * 0.06);
          if (head) {
            head.rotation.y = Math.sin(elapsed * 0.5) * 0.06;
          }
          if (jaw) {
            const open = speaking || listening ? level * 0.22 : 0;
            jaw.scale.y = (visualMode === "female" ? 0.5 : 0.5) + open;
            jaw.position.y = -0.44 - open * 0.25;
          }
          if (core) {
            const material = core.material as import("three").MeshBasicMaterial;
            material.opacity = 0.55 + level * 0.4;
            core.scale.setScalar(1 + level * 1.8 + (speaking ? 0.35 : 0));
          }
          rings.forEach((ring) => {
            ring.rotation.z = elapsed * 0.18;
          });
        }

        renderer.render(scene, camera);
      };

      const resize = () => {
        if (!renderer) return;
        const width = Math.max(1, canvas.clientWidth);
        const height = Math.max(1, canvas.clientHeight);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.updateProjectionMatrix();
      };

      resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(canvas);
      resize();
      animate();

      disposeScene = () => {
        cancelAnimationFrame(frame);
        scene.traverse((object) => {
          const mesh = object as import("three").Mesh;
          mesh.geometry?.dispose?.();
          const material = mesh.material;
          if (Array.isArray(material)) material.forEach((item) => item.dispose());
          else material?.dispose?.();
        });
        renderer?.dispose();
      };
    })();

    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      resizeObserver?.disconnect();
      disposeScene?.();
      renderer = null;
    };
  }, [visualMode]);

  // Lightweight 2D fallback: no WebGL, no GPU, still audio-reactive.
  useEffect(() => {
    if (!fallback) return;
    const canvas = fallbackCanvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;

    let frame = 0;
    let width = 0;
    let height = 0;
    const start = performance.now();

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, canvas.clientWidth);
      height = Math.max(1, canvas.clientHeight);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const draw = () => {
      frame = requestAnimationFrame(draw);
      if (!width || !height) resize();
      const elapsed = (performance.now() - start) / 1000;
      const level = clampAudioLevel(audioLevelRef.current);
      const state = stateRef.current;
      const pulse = orbPulseMultiplier(level, state, elapsed);
      const primary =
        visualMode === "female"
          ? "rgba(255, 122, 217, 0.9)"
          : visualMode === "male"
            ? "rgba(99, 215, 255, 0.9)"
            : "rgba(84, 241, 202, 0.9)";
      const soft =
        visualMode === "female"
          ? "rgba(255, 122, 217, 0.28)"
          : visualMode === "male"
            ? "rgba(99, 215, 255, 0.28)"
            : "rgba(84, 241, 202, 0.28)";
      const cx = width / 2;
      const cy = height / 2;

      context.clearRect(0, 0, width, height);
      context.save();
      context.translate(cx, cy);
      context.lineWidth = 1.2;
      context.shadowBlur = 18;
      context.shadowColor = primary;

      if (visualMode === "orb") {
        const base = Math.min(width, height) * 0.18 * pulse;
        for (const [index, radius] of [base, base * 1.28, base * 1.55].entries()) {
          context.beginPath();
          context.strokeStyle = index === 0 ? primary : soft;
          context.arc(0, 0, radius, 0, Math.PI * 2);
          context.stroke();
        }
        for (let index = 0; index < 4; index += 1) {
          context.save();
          context.rotate(elapsed * (0.14 + index * 0.05) + index * 0.8);
          context.beginPath();
          context.strokeStyle = soft;
          context.ellipse(0, 0, base * (1.7 + index * 0.14), base * 0.42, 0, 0, Math.PI * 2);
          context.stroke();
          context.restore();
        }
        const bars = 56;
        for (let index = 0; index < bars; index += 1) {
          const angle = (index / bars) * Math.PI * 2 + elapsed * 0.18;
          const wave = 0.35 + 0.65 * Math.abs(Math.sin(elapsed * 2.4 + index));
          const length = 8 + level * 46 * wave;
          const inner = base * 1.72;
          context.beginPath();
          context.strokeStyle = index % 3 === 0 ? primary : soft;
          context.moveTo(Math.cos(angle) * inner, Math.sin(angle) * inner);
          context.lineTo(
            Math.cos(angle) * (inner + length),
            Math.sin(angle) * (inner + length),
          );
          context.stroke();
        }
      } else {
        const female = visualMode === "female";
        const scale = Math.min(width, height) * 0.26;
        context.strokeStyle = primary;
        context.lineWidth = 1.4;
        context.beginPath();
        context.ellipse(0, -scale * 0.25, scale * (female ? 0.7 : 0.76), scale * 0.95, 0, 0, Math.PI * 2);
        context.stroke();
        context.strokeStyle = soft;
        context.beginPath();
        context.ellipse(0, scale * 0.56, scale * (female ? 0.56 : 0.64), scale * (0.2 + level * 0.12), 0, 0, Math.PI);
        context.stroke();
        context.beginPath();
        context.arc(0, scale * 1.04, scale * 1.32, Math.PI * 1.05, Math.PI * 1.95);
        context.stroke();
        context.fillStyle = "rgba(234, 255, 255, 0.9)";
        for (const direction of [-1, 1]) {
          context.beginPath();
          context.arc(
            direction * scale * (female ? 0.23 : 0.25),
            -scale * 0.38,
            2.2,
            0,
            Math.PI * 2,
          );
          context.fill();
        }
        context.fillStyle = primary;
        context.beginPath();
        context.arc(0, scale * 1.16, 3 + level * 8, 0, Math.PI * 2);
        context.fill();
      }

      context.restore();
    };

    resize();
    draw();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [fallback, visualMode]);

  const status = hudStatusLabel(terminated, autonomyPaused);
  const initialLevelPct = Math.round(clampAudioLevel(audioLevelRef.current) * 100);

  return (
    <section
      className="relative overflow-hidden rounded-2xl border border-[#1d4a46] bg-[#04090b] text-[#d8f7ef] shadow-[0_0_60px_-18px_rgba(84,241,202,0.45)]"
      aria-label="Jarvis 3D audio-reactive viewport"
    >
      <div
        className="pointer-events-none absolute inset-0 opacity-40"
        aria-hidden="true"
        style={{
          backgroundImage:
            "linear-gradient(rgba(84,241,202,0.045) 1px, transparent 1px), linear-gradient(90deg, rgba(84,241,202,0.045) 1px, transparent 1px)",
          backgroundSize: "32px 32px",
        }}
      />
      <header className="relative flex flex-wrap items-center justify-between gap-2 border-b border-[#123432] px-3 py-2.5">
        <p className="font-mono text-[10px] tracking-[0.28em] text-[#54f1ca]">
          JARVIS // AUDIO-REACTIVE CORE
        </p>
        <div className="flex items-center gap-1" role="group" aria-label="Visual mode">
          {JARVIS_VISUAL_MODES.map((mode) => {
            const active = mode === visualMode;
            return (
              <button
                key={mode}
                type="button"
                onClick={() => onVisualModeChange(mode)}
                aria-pressed={active}
                className={`rounded-md border px-2.5 py-1 font-mono text-[10px] tracking-widest transition-colors ${
                  active
                    ? "border-[#54f1ca]/70 bg-[#54f1ca]/15 text-[#9dffe3]"
                    : "border-[#1d4a46] text-[#6fa9a2] hover:border-[#54f1ca]/40 hover:text-[#c7fff0]"
                }`}
              >
                {visualModeLabel(mode)}
              </button>
            );
          })}
        </div>
      </header>

      <div className="relative h-[38vh] max-h-[380px] min-h-[240px]">
        <canvas
          ref={canvasRef}
          className={`absolute inset-0 h-full w-full ${fallback ? "hidden" : ""}`}
          aria-hidden="true"
          data-jarvis-renderer="webgl"
        />
        <canvas
          ref={fallbackCanvasRef}
          className={`absolute inset-0 h-full w-full ${fallback ? "" : "hidden"}`}
          aria-hidden="true"
          data-jarvis-renderer="canvas2d"
        />
        <div className="pointer-events-none absolute left-3 top-3 font-mono text-[10px] uppercase tracking-[0.24em] text-[#8fe8d4]">
          <span className="mb-1 block text-[#54f1ca]">● {status}</span>
          <span className="block text-[#608f89]">
            {visualModeLabel(visualMode)} · {voiceStateLabel(voiceState)} · <span ref={levelTextRef}>{initialLevelPct}%</span>
          </span>
        </div>
        <div className="pointer-events-none absolute bottom-3 right-3 flex items-end gap-1" aria-hidden="true">
          {LEVEL_THRESHOLDS.map((threshold, index) => (
            <span
              key={threshold}
              ref={(el) => {
                barRefs.current[index] = el;
              }}
              className="w-1.5 rounded-sm bg-[#173b37] transition-colors"
              style={{ height: `${8 + threshold * 28}px` }}
            />
          ))}
        </div>
        {fallback ? (
          <span className="absolute bottom-3 left-3 rounded border border-[#5f4b1c] bg-[#211a08]/80 px-2 py-1 font-mono text-[9px] tracking-widest text-[#e7c56b]">
            2D CANVAS FALLBACK
          </span>
        ) : null}
        <span className="sr-only">
          Audio level <span ref={levelSrRef}>{initialLevelPct}</span> percent. Voice state{" "}
          {voiceStateLabel(voiceState)}.
        </span>
      </div>

      <footer className="relative flex flex-wrap items-center justify-between gap-2 border-t border-[#123432] px-3 py-2.5">
        <div className="font-mono text-[10px] tracking-[0.18em]">
          <span className={terminated || autonomyPaused ? "text-[#ff8f8f]" : "text-[#54f1ca]"}>
            {status}
          </span>
          <span className="ml-2 text-[#608f89]">
            MODE {visualModeLabel(visualMode)} · VOICE {voiceStateLabel(voiceState)}
          </span>
        </div>
        <button
          type="button"
          onClick={onTerminate}
          disabled={terminated || terminateBusy}
          className="rounded-md border border-[#ff5b5b]/70 bg-[#ff3b3b]/15 px-4 py-1.5 font-mono text-[11px] font-semibold tracking-[0.24em] text-[#ff9c9c] transition-colors hover:bg-[#ff3b3b]/30 hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
          title="Stop voice, abort streaming, pause autonomy, and cancel active workflows."
        >
          {terminateBusy ? "TERMINATING…" : "TERMINATE"}
        </button>
      </footer>
    </section>
  );
}
