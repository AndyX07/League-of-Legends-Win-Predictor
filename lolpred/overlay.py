"""Win-probability graph, live during your games or replayed for past ones.

    python -m lolpred.overlay                               # live: start it, then play a game
    python -m lolpred.overlay --window                      # same, in a small always-on-top window
    python -m lolpred.overlay --player "Name#TAG"           # start on that player's last ranked game
    python -m lolpred.overlay --replay NA1_5663972693       # start on a specific game
    python -m lolpred.overlay --replay NA1_... --speed 30   # ...animated at 30x

The graph:          http://127.0.0.1:4317
Pick a game:        http://127.0.0.1:4317/#/games   (or the "Games" button on the graph)
API docs:           http://127.0.0.1:4317/docs

Open the graph in a browser on a second monitor, add it to OBS as a Browser Source (add
?transparent=1 for a see-through background), or use --window to float it over League (set
League's display mode to Borderless or Windowed; nothing can draw over exclusive fullscreen).
"""
import argparse
import json
import socket
import threading
import time
import webbrowser
from pathlib import Path

import requests
import uvicorn

from . import config
from .catalog import Catalog
from .graph import GameStore, NotAvailable, OverlayController, latest_game_of
from .riot_api import RiotClient
from .server import create_app, openapi_schema


def port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def wait_until_started(server: uvicorn.Server, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)


def run_window(url: str, picker_url: str) -> None:
    """Small frameless always-on-top window. Drag it anywhere; close with its x or Alt+F4."""
    try:
        import webview
    except ImportError:
        raise SystemExit("--window needs pywebview:  pip install pywebview")

    class Api:  # called from the page as window.pywebview.api.*
        def close(self):
            webview.windows[0].destroy()

        def open_picker(self):
            webbrowser.open(picker_url)  # the game list needs more room than the overlay

    webview.create_window("Win probability", url, width=760, height=240, on_top=True,
                          frameless=True, easy_drag=True, background_color="#0d1117", js_api=Api())
    webview.start()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root")
    ap.add_argument("--port", type=int, default=4317)
    ap.add_argument("--replay", metavar="MATCH_ID", help="start on a finished game instead of a live one")
    ap.add_argument("--player", metavar="NAME#TAG", help="start on this player's most recent ranked game")
    ap.add_argument("--speed", type=float, help="replay playback speed, e.g. 30 = 30x (default: whole game at once)")
    ap.add_argument("--interval", type=float, default=3, help="seconds between live updates")
    ap.add_argument("--window", action="store_true", help="show in an always-on-top window")
    ap.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    ap.add_argument("--dump-openapi", metavar="PATH", help="write the API schema (for the UI's TypeScript types) and exit")
    args = ap.parse_args(argv)

    if args.dump_openapi:
        Path(args.dump_openapi).write_text(json.dumps(openapi_schema(), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {args.dump_openapi}")
        return

    paths = config.get_paths(args.root)
    if not port_free(args.port):
        raise SystemExit(f"Port {args.port} is busy. Is another overlay running? Try --port 4318.")
    client = RiotClient() if config.API_KEY else None
    store = GameStore(paths, client)
    controller = OverlayController(paths, store, live_interval=args.interval)
    try:
        if args.player:
            if client is None:
                raise NotAvailable("--player needs RIOT_API_KEY in .env.")
            match_id, puuid = latest_game_of(client, args.player)
            controller.start_replay(match_id, args.speed, puuid)
        elif args.replay:
            controller.start_replay(args.replay, args.speed)
            if store.in_dataset(args.replay) and not config.is_test_match(args.replay):
                print("Note: the models were trained on this game, so the graph will look more certain "
                      "than it would for a new game.")
        else:
            controller.start_live()
    except NotAvailable as exc:
        raise SystemExit(str(exc))
    except requests.HTTPError as exc:
        raise SystemExit(f"Riot API error: {exc}. If it's 401/403, put a fresh key in .env.")

    app = create_app(controller, Catalog(paths, store))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning"))
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Win-probability graph: {url}\n"
          f"  pick a game:  {url}#/games\n"
          f"  OBS source:   {url}?transparent=1\n"
          f"  API docs:     {url}docs\n"
          f"Ctrl+C to stop")

    if args.window:  # the window needs the main thread, so the server runs beside it
        threading.Thread(target=server.run, daemon=True).start()
        wait_until_started(server)
        run_window(url, url + "#/games")
        server.should_exit = True
    else:
        if not args.no_browser:
            threading.Thread(target=lambda: (wait_until_started(server), webbrowser.open(url)), daemon=True).start()
        server.run()
    controller.stop()


if __name__ == "__main__":
    main()
