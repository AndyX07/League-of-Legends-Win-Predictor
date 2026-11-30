import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "./api";
import { WinProbabilityChart } from "./chart/WinProbabilityChart";
import { Header } from "./Header";
import { useAnimationClock } from "./hooks/useAnimationClock";
import { useGraphState } from "./hooks/useGraphState";
import { useHashRoute } from "./hooks/useHashRoute";
import { PlaybackBar } from "./PlaybackBar";
import { graphView, saveSpeed, SKIP_SECONDS } from "./playback";
import { GamePicker } from "./picker/GamePicker";
import type { PlaybackCommand } from "./types";

// ?transparent=1 is for an OBS Browser Source: see-through page, no buttons
const transparent = new URLSearchParams(window.location.search).has("transparent");

export default function App() {
  const route = useHashRoute();
  const { state, connected, apply } = useGraphState();
  const [error, setError] = useState<string | null>(null);
  const [scrub, setScrub] = useState<number | null>(null);

  const playback = state?.playback ?? null;
  // Redraw every frame while a replay plays (and isn't being scrubbed); otherwise stay still.
  const now = useAnimationClock(Boolean(playback?.playing) && scrub == null);
  const view = useMemo(() => (state ? graphView(state, now, scrub) : null), [state, now, scrub]);
  const controls = playback && view && !transparent;

  useEffect(() => {
    // on <html>, the outermost layer: if it kept its background, OBS would show a solid box
    document.documentElement.classList.toggle("transparent", transparent);
  }, []);

  async function run(action: () => Promise<unknown>) {
    try {
      await action();
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  const backToLive = () => run(async () => apply(await api.live()));

  const command = (cmd: PlaybackCommand) =>
    run(async () => {
      if (cmd.speed != null) saveSpeed(cmd.speed); // the next replay starts at this speed too
      apply(await api.playback(cmd));
      setScrub(null);
    });

  // Keyboard: Space plays/pauses, ←/→ skip 30 s, Home/End jump to the start/end.
  useEffect(() => {
    if (!controls) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.closest("input, select, textarea, button, a") || e.ctrlKey || e.metaKey || e.altKey) return;
      const cmd: PlaybackCommand | null =
        e.key === " " ? { play: !playback.playing }
        : e.key === "ArrowLeft" ? { seek: Math.max(0, view.clock - SKIP_SECONDS) }
        : e.key === "ArrowRight" ? { seek: view.clock + SKIP_SECONDS }
        : e.key === "Home" ? { seek: 0 }
        : e.key === "End" ? { seek: playback.duration }
        : null;
      if (cmd) {
        e.preventDefault();
        command(cmd);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const bar = (floating: boolean) =>
    controls && (
      <PlaybackBar playback={playback} clock={view.clock} onCommand={command} onScrub={setScrub} floating={floating} />
    );

  const graph = (
    <div className="panel">
      <Header state={state} view={view} connected={connected} route={route} showNav={!transparent} onLive={backToLive} />
      {error && <p className="error inline" role="alert">{error}</p>}
      <WinProbabilityChart view={view} onSeek={controls ? t => command({ seek: t }) : undefined} />
      {route === "overlay" && bar(true)}
    </div>
  );

  if (route === "games") {
    return (
      <div className="page">
        <div className="page-graph">{graph}</div>
        {bar(false)}
        <GamePicker state={state} onShow={apply} />
        <p className="footnote">
          <a href="#/">Graph only</a> · <a href="/docs" target="_blank" rel="noreferrer">API docs</a>
        </p>
      </div>
    );
  }
  return graph;
}
