import { envelopeOfBuffer } from "./audio";


export type Clip = {
  kind: "reply" | "filler" | "chime";
  url: string;
  env: number[] | null;
  text: string;
  i?: number;
  start?: number;
  end?: number;
  voiceAt?: number;
};

const STEP = 0.046;

export function speechBounds(env: number[] | null): { start: number; end: number; voiceAt: number } | undefined {
  if (!env?.length) return undefined;
  const peak = Math.max(...env);
  if (peak <= 0) return undefined;
  const floor = peak * 0.06;
  const first = env.findIndex((v) => v > floor);
  let last = env.length - 1;
  while (last > first && env[last] <= floor) last--;
  return { start: Math.max(0, (first - 1) * STEP), end: Math.min(env.length, last + 4) * STEP, voiceAt: first * STEP };
}

export function createSpeaker(el: HTMLAudioElement) {
  const queue: Clip[] = [];
  let current: Clip | null = null;
  let generation = 0;
  let ducked = false;
  let endWatch = 0;
  let pausedForDuck = false;
  const DUCK_VOLUME = 0.3;
  let onStart: (c: Clip) => void = () => undefined;
  let onIdle: () => void = () => undefined;
  let onError: (msg: string) => void = () => undefined;

  const next = () => {
    const clip = queue.shift();
    if (!clip) {
      current = null;
      onIdle();
      return;
    }
    current = clip;
    const gen = generation;
    el.src = clip.url;
    el.volume = ducked ? DUCK_VOLUME : 1;
    window.clearInterval(endWatch);
    if (clip.end) {
      endWatch = window.setInterval(() => {
        if (gen !== generation) return window.clearInterval(endWatch);
        if (!el.paused && el.currentTime >= clip.end!) {
          window.clearInterval(endWatch);
          el.pause();
          next();
        }
      }, 25);
    }
    el.onended = () => {
      window.clearInterval(endWatch);
      if (gen === generation) next();
    };
    el.onerror = () => {
      if (gen !== generation) return;
      onError("A piece of the reply could not be played on this device.");
      next();
    };
    if (clip.start) {
      if (el.readyState >= 1) el.currentTime = clip.start;
      else el.addEventListener("loadedmetadata", () => gen === generation && (el.currentTime = clip.start!), { once: true });
    }
    el.play().then(
      () => gen === generation && onStart(clip),
      () => {
        if (gen !== generation) return;
        onError("This browser blocked the reply from playing. Press Start again to allow audio.");
        next();
      }
    );
  };

  return {
    enqueue(clip: Clip) {
      queue.push(clip);
      if (!current) next();
    },
    stop() {
      generation++;
      queue.length = 0;
      const was = current;
      current = null;
      ducked = pausedForDuck = false;
      el.onended = el.onerror = null;
      window.clearInterval(endWatch);
      el.pause();
      return was;
    },
    duck(on: boolean) {
      if (on === ducked) return;
      ducked = on;
      if (!current) return;
      if (on) {
        el.volume = DUCK_VOLUME;
        if (el.volume > DUCK_VOLUME + 0.01) {
          pausedForDuck = true;
          el.pause();
        }
      } else {
        el.volume = 1;
        if (pausedForDuck) {
          pausedForDuck = false;
          void el.play().catch(() => undefined);
        }
      }
    },
    get ducked() {
      return ducked;
    },
    get busy() {
      return current !== null || queue.length > 0;
    },
    get playingKind() {
      return current?.kind ?? null;
    },
    level(ahead = 0) {
      if (!current?.env) return current ? 0.08 : 0;
      return current.env[Math.floor((el.currentTime + ahead) / 0.046)] ?? 0;
    },
    recentPeak(backSeconds = 0.3) {
      if (!current?.env) return current ? 0.15 : 0;
      const hi = Math.floor((el.currentTime + 0.05) / 0.046);
      const lo = Math.max(0, Math.floor((el.currentTime - backSeconds) / 0.046));
      let m = 0;
      for (let k = lo; k <= hi && k < current.env.length; k++) m = Math.max(m, current.env[k]);
      return m;
    },
    on(handlers: { start?: (c: Clip) => void; idle?: () => void; error?: (msg: string) => void }) {
      if (handlers.start) onStart = handlers.start;
      if (handlers.idle) onIdle = handlers.idle;
      if (handlers.error) onError = handlers.error;
    },
  };
}

export async function shapeOf(ctx: AudioContext | null, bytes: ArrayBuffer): Promise<number[] | null> {
  if (!ctx) return null;
  try {
    return envelopeOfBuffer(await ctx.decodeAudioData(bytes.slice(0)));
  } catch {
    return null;
  }
}
