# The lesson in a browser

A React app for the daily HSK 4 lesson: the same lesson as the terminal app and the Telegram bot, with
buttons, a tutor panel, history and settings. The lesson itself runs in Python
(`scripts/study/web_server.py`); this page shows it and sends the answers back over a WebSocket.

```
src/
  protocol.ts     the messages between the page and the server (mirrors web_screen.py)
  lesson.ts       reduce(state, event): the page's picture of the lesson, rebuilt from the events
  backend.ts      the Backend interface, and `live` (WebSocket + fetch to web_server.py)
  settings.ts     settings in localStorage, turned into ai_lesson.py flags
  App.tsx         pages (#home, #lesson, #history, #settings), the tutor panel and the help sheet
  components/     one file per part of the page
```

## Working on it

```
python scripts/study/web_demo.py --serve    # an offline lesson on :8771 (no Ollama, no Anki, nothing saved)
npm run dev                                 # http://localhost:5173, hot reload; /api and /ws go to :8770
```

For `npm run dev` against a real lesson, run `python scripts/study/web_server.py --dev` instead; for the
offline one, change the proxy port in `vite.config.ts` to 8771, or open http://127.0.0.1:8771 after
`npm run build` (the Python server serves `dist/`).

```
npm test            # Vitest: the reducer, the settings, and the app driven like a user (Testing Library)
npm run lint        # oxlint
npm run typecheck   # tsc
npm run build       # dist/, which web_server.py serves
```

## The demo (GitHub Pages)

`src/demo/` is a third `Backend`: it replays `lesson.json`, a lesson recorded from the real code,
and checks answers against the recorded ones exactly (no LLM). `npm run build:demo` builds it into
`dist-demo/` for https://bryanluu.github.io/anki_mandarin/; `.github/workflows/deploy.yml` publishes it
when `web/` changes on main. To record a new lesson (from a day in `data/lessons/`):

```
python scripts/study/web_demo.py --date 2026-12-23 --record web/src/demo/lesson.json
```
