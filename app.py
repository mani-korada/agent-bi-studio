"""FastAPI surface, same-origin and with bounded in-memory request processing."""
import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from analyst import analyze, DEFAULT, InputError, MAX_BYTES

ROOT=Path(__file__).resolve().parent
app=FastAPI(title="Multi-Agent Business Intelligence Lab",version="1.0",
    description="Controlled revenue analysis of local sales CSVs. No training or external data transmission.")

app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost","testserver"] +
    [x.strip() for x in os.getenv("BI_ALLOWED_HOSTS","").split(",") if x.strip() and "*" not in x])

@app.middleware("http")
async def private_responses(request: Request, call_next):
    response=await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"]="no-store"
    return response

@app.get("/api/health")
def health():
    return {"status":"ready"}

@app.get("/api/demo")
def demo():
    return analyze(DEFAULT)

@app.post("/api/analyze")
async def analysis(request: Request):
    if request.headers.get("content-type","").split(";",1)[0].strip().lower()!="application/json":
        raise HTTPException(415,"Use application/json.")
    total=bytearray()
    # Allow JSON escaping overhead while enforcing raw CSV limits independently.
    async for chunk in request.stream():
        if len(total)+len(chunk)>MAX_BYTES*3+4096:
            raise HTTPException(413,"Request too large.")
        total.extend(chunk)
    try:
        body=json.loads(total)
    except (ValueError,UnicodeError):
        raise HTTPException(400,"Expected a JSON body.") from None
    if not isinstance(body,dict) or not isinstance(body.get("question"),str) or not (body.get("csv_text") is None or isinstance(body["csv_text"],str)):
        raise HTTPException(422,"Expected {question: string, csv_text?: string}.")
    try:
        return await run_in_threadpool(analyze,body["question"],body.get("csv_text"))
    except InputError as exc:
        raise HTTPException(422,str(exc)) from None

@app.get("/demo.json", include_in_schema=False)
def demo_file():
    return FileResponse(ROOT/"demo.json",media_type="application/json")

@app.get("/sample-sales.csv", include_in_schema=False)
def sample_file():
    return FileResponse(ROOT/"sample-sales.csv",media_type="text/csv")

@app.get("/", include_in_schema=False)
def interface():
    targets=(ROOT/"frontend"/"dist"/"index.html", ROOT/"dashboard"/"index.html",ROOT/"index.html")
    for entry in targets:
        if entry.is_file():return FileResponse(entry)
    return {"app":"Multi-Agent Business Intelligence Lab","demo":"/api/demo","docs":"/docs"}


# Mount after routes so API routing always wins. Only compiled assets are served.
for directory in (ROOT/"frontend"/"dist"/"assets", ROOT/"dashboard"/"assets"):
    if directory.is_dir():
        app.mount("/assets",StaticFiles(directory=directory),name="frontend-assets")
        break
