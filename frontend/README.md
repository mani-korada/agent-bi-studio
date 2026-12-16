# Ledger Studio React frontend

Use Node.js 20.19+ or 22.12+ (Vite minimum). From this folder:

```bash
npm ci
cp ../demo.json ../sample-sales.csv public/
npm test
npm run build
npm run preview
```

Build output: `dist/` with React, locally bundled Plotly basic, and the synthetic sample artifacts. No external fonts, CDN scripts, or analytics. The preview reads authorized UTF-8 files up to 3 MB locally: date, product, revenue. It supports revenue trends, latest calendar-quarter comparisons, product accounting contributions, a baseline forecast and data quality. Its in-memory calculations are not the server’s LangGraph/SQL pipeline. An explicit quarter can be analyzed on the server instead. On a same-origin FastAPI server that reports ready, the frontend calls `POST /api/analyze` only when a user submits the form. In that mode, uploading an authorized file and clicking Run analysis sends its CSV text to that server. In static mode, selected files are held only in tab memory and never sent to a server.

The default sample shows a real generated backend report; other supported questions in static mode run independent browser-local analysis. The trend baseline does not establish causation or constitute financial advice. Charts have data tables as a text alternative.
