# Multi-Agent Business Intelligence Analyst

**[Open the public browser demo](https://manikanta-agent-bi.vercel.app/).** It uses fictional sales records by default. Compatible CSVs are processed in your browser; public demo mode does not run server-side SQL or call an LLM.

Analyze a sales CSV locally or explore the fictional sample. Seven bounded workflow agents clean data, execute predefined read-only SQL plans, calculate revenue contributions, generate a Plotly figure, forecast monthly revenue, write a grounded narrative, and independently check the arithmetic. LangGraph routes these explicit stages; an LLM is not required and never writes SQL.

## Run locally

Python 3.11+ and Node.js 22 are recommended for the full stack.

```sh
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-test.txt
cd frontend
npm install
npm run build
cd ..
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. In the dashboard, use the included data or select a compatible CSV. Try “Why did revenue decrease last quarter, and which products contributed most?”, “Revenue from Q3 2025 vs previous quarter”, “Forecast monthly revenue”, or “Show data quality.” The latest quarter refers to the latest eligible pair **in the dataset**, not the current calendar date. For Python API-only use, skip Node and go to http://127.0.0.1:8000/docs.

For the full Docker build: `docker build -t bi-analyst .`, then `docker run --rm -p 127.0.0.1:8000:8000 bi-analyst`. No credentials needed for SQLite. Bind to loopback; this local app is not an authenticated multi-tenant service.

## CSV schema and limits

- Required: date (`YYYY-MM-DD`) and product, plus revenue or quantity and unit_price. Common aliases such as order_date, sku, and sales_amount are recognized.
- Revenue is a base-10 amount with up to two decimals, no separators or currency symbols. Currency/units are those provided; keep one currency per dataset. Negative revenue is treated as a signed return or correction, not an error.
- Up to 1.5 MB, 15,000 records, 40 distinct headers and 500 products. Missing/invalid rows are excluded and counted. Identical rows are counted and retained; without order IDs they may represent real duplicate-valued transactions.
- Quarter comparison requires rows in every month of both quarters; no rows do not imply zero sales. Month coverage is not proof of complete books. Forecast and data-quality questions can still run on sparse input, but the forecast needs seven consecutive months.
- The public-safe static demo uses only included sample assets; browser CSV handling, where enabled by the dashboard, uses a separate local fallback and stays on-device. The local FastAPI path runs this Python pipeline with LangGraph and pandas.

## Stages and decision boundaries

| Stage | Actual work |
|---|---|
| Data Cleaning | Parse CSV, normalize dates and decimal amounts to integer cents, report exclusions and possible duplicates. |
| SQL | Load one session-local table, then execute predefined parameterized read-only aggregations. No user or model SQL is executed. |
| Analytics | Compute consecutive-quarter revenue and percentage change; reconcile product contribution deltas. |
| Visualization | Generate a Plotly figure ranked by absolute product movement. |
| Forecasting | Compare trailing-three-month average to last-month persistence on a three-month holdout; project three further months with the better baseline. No out-of-sample validation beyond that comparison or confidence interval is claimed. |
| Reporting | Report arithmetic drivers and practical hypotheses to investigate. Product contributions do not establish real-world causation. |
| Validation | Independently aggregate the source in pandas; fail closed on discrepancy and verify forecast months. |

The sample is reproducible: `python generate_sample.py` creates 192 valid fictional rows and two invalid examples. Q4 revenue was 182,526 vs 222,582 in Q3 (−40,056, about −18.0%). Atlas Laptop and Harbor Monitor are the largest negative arithmetic contributors, partially offset by other products. Regenerate the tested demo with `python analyst.py > demo.json`.

## Optional PostgreSQL

SQLite in-memory is the zero-setup default. To choose PostgreSQL, install `requirements-postgres.txt` and point `BI_POSTGRES_DSN` to a **local or explicitly trusted** PostgreSQL server. Normalized transaction rows will be sent to that configured server. No persistence is requested from the database connection: rows are loaded into a temporary table and the subsequent analysis runs in a PostgreSQL read-only transaction. Use a restricted role allowed to create temporary tables. Do not point the app at your production business database.

For local development, set `BI_POSTGRES_PASSWORD` to a strong local-only value then run `docker compose up -d db`. Compose exposes it at 127.0.0.1:55432. Set a DSN using pg connection-string syntax, e.g. `host=127.0.0.1 port=55432 dbname=bi_lab user=bi_lab password=YOUR_LOCAL_PASSWORD`. Use `export BI_POSTGRES_DSN='…'` in Bash or `$env:BI_POSTGRES_DSN='…'` in PowerShell. No credentials are in the repository.

## Optional LLM intent classification

The default deterministic bounded parser sends nothing to providers. If both `BI_ALLOW_EXTERNAL_PLANNER=1` and `OPENAI_API_KEY` are configured, unclassified questions may be sent to the [OpenAI Chat Completions API](https://platform.openai.com/docs/api-reference/chat) to select a permitted intent. Only the question is sent, never CSV contents, rows, SQL, or results. Do not include sensitive information in questions with this option enabled. The parser validates the allowed intent and still uses the same deterministic query templates. No API-key mode was needed for the checked-in demo. LangGraph tracing is disabled.

## Verification

```sh
python -m unittest -v
```

Tests use real pandas/SQL arithmetic with the fixture, reach FastAPI routes, check the period and causal caveats, validate forecast output, reject out-of-scope input, and confirm writes are denied by the SQLite authorizer.

Verification here used SQLite. The optional PostgreSQL adapter is included, but the temporary PostgreSQL server could not start because the verification environment blocks local server sockets. The Docker image was not run in this environment.
