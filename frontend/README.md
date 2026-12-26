# Twiggy Genie — Customer Web Frontend (`frontend/`)

Mobile-first Next.js + TypeScript + Tailwind frontend following `DESIGN.md` (max-width `480px`, warm neutral canvas `#FAF8F5`, white cards, ink text `#18181B`, terracotta actions `#E04F16`, Plus Jakarta Sans + Inter).

## Architecture

Communicates exclusively with `genie-agent` (`NEXT_PUBLIC_AGENT_API_URL`, default `http://localhost:8002`). Never calls Commerce API mutation endpoints directly and never stores secrets or raw confirmation tokens in `localStorage`.

## Local Startup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## Checks

```bash
npm run typecheck
npm run build
```
