# League of Legends Win Predictor

Predicts who wins a ranked solo queue game, first from the draft and then minute by minute while
it's being played. It can draw an esports-style win probability graph over your own games as they
happen, or replay any finished game.

![The Games page: the graph waiting for a game, above a list of past games sorted by biggest comeback, each with both teams' champions and a Replay button](screenshots/replay-page.png)

*The games page. You can pick any game from the dataset or search up any player's games to replay. For a live game, the graph will automatically start updating during your game.*



https://github.com/user-attachments/assets/007d7e13-7c84-46b8-8189-996bdc89c193



*A replay of one of my recent games. I lost :(*

Trained on about 24,500 Gold to Diamond games on NA, the live model picks the winner 68% of the
time at 10 minutes, 75% at 15 and 81% at 25.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
cd overlay-ui
npm install
npm run build
```

Then put your Riot API key from [developer.riotgames.com](https://developer.riotgames.com) in `.env`.
Development keys expire after 24 hours. The last three commands build the graph's front end and need [Node.js](https://nodejs.org).

## Building the models

```bash
python -m lolpred.collect --tiers GOLD PLATINUM EMERALD DIAMOND --players-per-tier 750 --matches-per-player 25
python -m lolpred.parse
python -m lolpred.train_draft
python -m lolpred.train_ingame
```

Parsing and training take a few minutes. Models end up in `models/` and calibration plots in
`reports/`.

`python -m lolpred.learning_curve` saves `reports/learning_curve.png`, a learning curve: a line chart
of each model's error (log loss) against the number of training games.

### Collecting games

The collector picks random players from the ranked ladder, lists their recent ranked solo games, and
downloads each game and its minute-by-minute timeline. You control what it grabs with these options:

| Option | Default | What it does |
|---|---|---|
| `--tiers` | `SILVER GOLD PLATINUM EMERALD DIAMOND` | Which ranks to sample players from. Any of `IRON BRONZE SILVER GOLD PLATINUM EMERALD DIAMOND MASTER GRANDMASTER CHALLENGER`, separated by spaces. |
| `--players-per-tier` | `200` | Players picked from each tier, spread evenly over its four divisions. |
| `--matches-per-player` | `20` | The most games to take from each player (Riot caps it at 100). |
| `--days` | `30` | Only games from the last N days. Shorter keeps the data closer to the current patch but finds fewer games. |
| `--no-timelines` | off | Skip timelines. About twice as fast, but only the draft model can be trained. |
| `--enrich-players` | off | Run this on its own after a crawl to fetch every player's rank and champion mastery. Optional and slow (two requests per player). |

## Using it

```bash
python -m lolpred.overlay            # opens the graph, then waits for you to start a game
python -m lolpred.overlay --window   # the same, in a small always-on-top window
```

The window only shows over League if the game is in Borderless or Windowed mode. To put the graph on
stream, add `http://127.0.0.1:4317/?transparent=1` to OBS as a browser source.

Click Games on the graph to replay a finished game instead. You can pick from your own dataset (sort
by biggest comeback, filter by champion) or look up anyone's recent games by Riot ID. Games the
models were trained on are tagged, because their graphs look more confident than they should.

Replays play like a video. There's play/pause, ±30 s, jump to start or end, a scrubber you can drag,
and speeds from 1× to 120× that you can change while it's playing. You can also click anywhere on
the graph to jump there. Keyboard: Space plays or pauses, ←/→ skip 30 s, Home/End jump to the
start or end. In the small window the controls only show while your mouse is over it.

If you just want numbers in a terminal, `python -m lolpred.live` prints the odds every 10 seconds.

## How it works

There are two models. The draft model guesses the winner before the game starts, and the in-game
model updates that guess as the game goes on. The graph is the in-game model's guesses over time.

**Draft model.** A logistic regression that learns a weight for every champion in every role, plus
how many games each player has on their pick. It's heavily regularised, so a champion needs a lot
of games behind it before its weight moves. Champion win rates, lane counters and team synergy were
tried too, but on 25,000 games they did worse than a coin flip.

**In-game model.** LightGBM (gradient-boosted trees) trained on one row per minute of every game.
Each row has:

- gold, XP, level and CS differences
- kills, towers, dragons, and which soul each team has
- Baron and Elder, and whether the buff is still up
- grubs, heralds and inhibitors that are down
- the draft model's prediction

There are two versions. Replays use one with gold; live games use one without, because your client
can't see enemy gold. Training data and live data go through the same code, so the live model sees
exactly the kind of input it learned from.

**Testing.** Games are split 80/20 into training and test sets by match, so minutes from the same
game never end up on both sides. Every accuracy number above comes from the test games.

**Overlay.** A small FastAPI server on `127.0.0.1` runs the models and keeps track of the graph,
and a React page draws it, checking for new points every second. While it's running, the API docs
are at http://127.0.0.1:4317/docs.

## Project layout

```
lolpred/      Python: crawling, parsing, training, live predictions and the overlay server
overlay-ui/   the React + TypeScript front end
tests/        pytest suite, which runs the whole pipeline on fake games
```

## Changing the UI

The Python server serves whatever `npm run build` last wrote to `lolpred/web/dist/` (which isn't
in git), so rebuild after changing anything in `overlay-ui/src/`.

```bash
cd overlay-ui
npm run dev      # hot reload on localhost:5173; run lolpred.overlay alongside it for data
npm run build    # type-check and write the build to lolpred/web/dist
```

If you change the API in `lolpred/server.py`, regenerate the TypeScript types (the tests will fail
until you do):

```bash
python -m lolpred.overlay --dump-openapi overlay-ui/openapi.json
cd overlay-ui && npm run gen:api
```

## Tests

```bash
python -m pytest
cd overlay-ui && npm test
```
