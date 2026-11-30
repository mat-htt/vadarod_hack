# web — фронтенд «Ассистента ИП»

Vite + React + TypeScript + Tailwind. Порт 5173, `/api` проксируется на агент `http://localhost:8000`.

```bash
npm install
npm run dev        # с настоящим агентом на :8000
npm run dev:mock   # без бэкенда: проигрывает contracts/fixtures/*.jsonl (то же, что VITE_MOCK=1 npm run dev)
npm run build      # tsc + сборка
npm run lint
```

В PowerShell вместо `VITE_MOCK=1 npm run dev`: `$env:VITE_MOCK=1; npm run dev` или просто `npm run dev:mock`.

## Устройство

- `src/api/` — типы и функции строго по контракту (`CLAUDE.md`, `contracts/events.md`).
  `http.ts` — настоящий агент, поток `/api/chat` читается через `fetch` + `ReadableStream` (`sse.ts`).
  `mock.ts` — режим заглушек: выбирает сценарий по словам, как `ScriptedProvider`.
- `src/mocks/*.jsonl` — временные потоки для сценариев, которых ещё нет в `contracts/fixtures/`
  (баланс, «Иванов» с уточнением, ошибка `INSUFFICIENT_FUNDS`, «пока не умею»).
  Файл с тем же именем в `contracts/fixtures/` автоматически главнее.
- `src/state/reducer.ts` — один reducer: состояние чата и хода агента строится из событий.
- `src/components/` — `AccountPanel`, `Chat`, `TracePanel`, `ConfirmCard`, `ClarifyOptions`, `ErrorCard`, `AuditLog`.

Суммы приходят строками и только форматируются (`Intl.NumberFormat('ru-RU')`), на фронте ничего не считается.
