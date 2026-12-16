"""Seven-stage, bounded, evidence-first business intelligence workflow."""
from dataclasses import dataclass, asdict
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from datetime import date
from typing import TypedDict, Literal
import csv
import io
import math
import re
import sqlite3
import json
import os
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 1_500_000
MAX_ROWS = 15_000
MAX_PRODUCTS = 500
DEFAULT = "Why did revenue decrease last quarter, and which products contributed most?"
NODES = ("Data Cleaning", "SQL", "Analytics", "Visualization", "Forecasting", "Reporting", "Validation")
ALIASES = {
    "date": ("date","order_date","transaction_date","sales_date"),
    "product": ("product","product_name","sku","item"),
    "revenue": ("revenue","sales","sales_amount","net_sales","amount"),
    "quantity": ("quantity","units","qty"),
    "unit_price": ("unit_price","price"),
}

class InputError(ValueError):
    pass

@dataclass(frozen=True)
class Plan:
    intent: Literal["compare","forecast","quality"] = "compare"
    quarter: str | None = None
    planner: str = "local"

class State(TypedDict, total=False):
    question: str
    source: str
    csv_text: str
    plan: Plan
    dataset: dict
    frame: pd.DataFrame
    stage_log: list
    result: dict
    grouped: list

def parse_question(q: str) -> Plan:
    norm=q.casefold()
    q_patterns=re.search(r'\bq([1-4])\s*[-/,]?\s*(20\d{2})\b|\b(20\d{2})\s*[-/,]?\s*q([1-4])\b',norm)
    quarter=None
    if q_patterns:
        a,b,c,d=q_patterns.groups()
        quarter=f"{b or c}Q{a or d}"
    if re.search(r'\b(profit|margin|region|customer|inventory|employees?|units)\b', norm):
        raise InputError("This version answers revenue, product contribution, forecast, or data-quality questions; that measure or grouping is not supported.")
    if re.search(r'\b(last|previous)\s+month\b|\byear over year\b|\byoy\b|\b(specific date|by day|hourly)\b',norm):
        raise InputError("This version compares consecutive calendar quarters and forecasts monthly revenue.")
    if re.search(r'\b(forecast|predict|projection)\b',norm):
        return Plan("forecast",quarter)
    if re.search(r'\b(clean|missing|quality|duplicates)\b',norm):
        return Plan("quality",quarter)
    if re.search(r'\b(revenue|sales|products?|contribut\w+|quarter|trend)\b',norm):
        return Plan("compare",quarter)
    # Optional external planner sends only the question; never CSV, rows, SQL,
    # or analysis results. The model can select an intent, nothing executable.
    if os.getenv("BI_ALLOW_EXTERNAL_PLANNER")=="1" and os.getenv("OPENAI_API_KEY"):
        if re.search(r'\b(delete|alter|insert|download|password|export|drop)\b',norm):
            raise InputError("Only supported read-only BI questions can be planned.")
        payload={"model":os.getenv("BI_OPENAI_MODEL","gpt-4o-mini"),"temperature":0,
            "messages":[{"role":"system","content":"Classify the question as compare, forecast, quality, or unsupported for a revenue dashboard. Return exactly one word. Do not generate SQL."},{"role":"user","content":q}]}
        request=Request("https://api.openai.com/v1/chat/completions",data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+os.environ["OPENAI_API_KEY"],"Content-Type":"application/json"})
        try:
            with urlopen(request,timeout=10) as response:
                outcome=json.loads(response.read(500_000))["choices"][0]["message"]["content"].strip()
        except Exception:
            raise InputError("The optional intent service is unavailable. Try a supported revenue or forecasting question.") from None
        if outcome in {"compare","forecast","quality"}:
            return Plan(outcome,quarter,"LLM intent classifier (question only)")
    raise InputError("Try a revenue comparison, a monthly revenue forecast, or a data-quality question.")

def _log(s,name,detail):
    return [*s.get("stage_log",[]),{"agent":name,"status":"completed","detail":detail}]

def _one_currency(value):
    if not re.fullmatch(r'-?\d{1,10}(?:\.\d{1,2})?',value):
        raise InputError("Invalid amount")
    try:return int(Decimal(value)*100)
    except InvalidOperation:raise InputError("Invalid amount") from None

def _headers(header):
    normalized=[re.sub(r'[^a-z0-9]+','_',x.strip().casefold()).strip("_") for x in header]
    if len(normalized)>40 or len(set(normalized))!=len(normalized):
        raise InputError("Use at most 40 distinct CSV headers.")
    fields={}
    for k,names in ALIASES.items():
        positions=[i for i,h in enumerate(normalized) if h in names]
        if len(positions)>1:raise InputError(f"Ambiguous columns for {k}.")
        if positions: fields[k]=positions[0]
    if "date" not in fields or "product" not in fields or ("revenue" not in fields and not {"quantity","unit_price"}<=fields.keys()):
        raise InputError("CSV needs date and product columns, plus revenue or quantity and unit_price.")
    return fields

def clean(s: State):
    raw=s["csv_text"]
    try: size=len(raw.encode("utf-8"))
    except UnicodeError:raise InputError("CSV is not valid UTF-8.") from None
    if size>MAX_BYTES:
        raise InputError("CSV exceeds 1.5 MB.")
    if "\0" in raw:
        raise InputError("CSV contains invalid binary data.")
    reader=csv.reader(io.StringIO(raw.lstrip("\ufeff")),strict=True)
    try:
        header=next(reader,[])
        fields=_headers(header)
        rows=[]
        missing=invalid=dupes=seen=0
        exact=set()
        for row in reader:
            if not row or not any(x.strip() for x in row):continue
            seen+=1
            if seen>MAX_ROWS:raise InputError("CSV exceeds 15,000 rows.")
            if len(row)!=len(header):
                invalid+=1
                continue
            take={k:row[i].strip() for k,i in fields.items()}
            required=("date","product","revenue") if "revenue" in fields else ("date","product","quantity","unit_price")
            if any(not take[k] for k in required):
                missing+=1
                continue
            try:
                day=date.fromisoformat(take["date"])
                if not 1900<=day.year<=2100:raise ValueError()
                prod=" ".join(take["product"].split())
                if not prod or len(prod)>80 or any(ord(x)<32 for x in prod):
                    raise ValueError()
                if "revenue" in fields:
                    val=_one_currency(take["revenue"])
                else:
                    quantity=take["quantity"]
                    if not re.fullmatch(r'-?\d{1,7}',quantity):raise ValueError()
                    val=int(quantity)*_one_currency(take["unit_price"])
                if abs(val)>1_000_000_000_000:raise ValueError()
            except (ValueError, OverflowError):
                invalid+=1
                continue
            x=(day.isoformat(),prod,val)
            if x in exact:dupes+=1
            exact.add(x)
            rows.append(x)
    except csv.Error:
        raise InputError("Malformed CSV. Check quoted fields and row lengths.") from None
    df=pd.DataFrame(rows, columns=["date","product","cents"])
    if df.empty:raise InputError("No usable sales rows. Use ISO dates such as 2026-05-01 and decimal revenue.")
    if sum(abs(int(x)) for x in df.cents)>100_000_000_000_000:raise InputError("Total absolute revenue is too large for reliably displaying cents.")
    if df["product"].nunique()>MAX_PRODUCTS:raise InputError("At most 500 products are supported.")
    quality={"input_rows":seen,"excluded_missing":missing,"excluded_invalid":invalid,
      "possible_duplicate_rows_retained":dupes,"revenue_input":"revenue column" if "revenue" in fields else "quantity × unit_price",
      "unknown_or_bad_rows_excluded":missing+invalid}
    dataset={"source":s["source"],"rows":len(df),"cleaning":quality,
             "range":{"start":str(df.date.min()),"end":str(df.date.max())}}
    return {"frame":df,"dataset":dataset,"stage_log":_log(s,"Data Cleaning",f"{len(df)} valid rows; {missing+invalid} excluded. Possible duplicates retained without order IDs.")}

def _calendar(df, requested):
    periods=pd.PeriodIndex(df.date, freq="D").asfreq("M")
    known=set(periods.astype(str))
    span=sorted(set(periods.asfreq("Q")))
    present=[]
    for q in span:
        months=set(pd.period_range(q.asfreq("M",how="start"),q.asfreq("M",how="end"),freq="M").astype(str))
        if months<=known:present.append(q)
    eligible=[q for q in present if q-1 in present]
    if requested:
        latter=pd.Period(requested,freq="Q")
        if latter not in eligible:raise InputError("The selected quarter and prior quarter must each contain sales rows in all three months.")
    else:
        if not eligible:raise InputError("Quarter comparison needs two consecutive calendar quarters with rows in all six months. Missing months are not treated as zero.")
        latter=eligible[-1]
    return latter-1,latter

SQL = """SELECT product,
 SUM(CASE WHEN date>=? AND date<? THEN cents ELSE 0 END) AS current_cents,
 SUM(CASE WHEN date>=? AND date<? THEN cents ELSE 0 END) AS previous_cents
FROM sales WHERE date>=? AND date<? GROUP BY product ORDER BY product"""
TREND = "SELECT substr(date,1,7) AS month,SUM(cents) FROM sales GROUP BY substr(date,1,7) ORDER BY month"

def _read_only(code,a,b,db,view):
    reads = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    if code not in reads:return sqlite3.SQLITE_DENY
    if code==sqlite3.SQLITE_READ and (a!="sales" or b not in {"date","product","cents",""}):
        return sqlite3.SQLITE_DENY
    if code==sqlite3.SQLITE_FUNCTION and b not in {"sum","substr"}:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK

def _execute(df, args):
    # Both engines import only a normalized, session-local table. No user
    # statement, identifier or connection string enters a SQL template.
    pg_dsn=os.getenv("BI_POSTGRES_DSN")
    if pg_dsn:
        try:
            import psycopg
            pg_sql=SQL.replace("?", "%s").replace("FROM sales","FROM pg_temp.sales")
            pg_trend=TREND.replace("FROM sales","FROM pg_temp.sales")
            create="CREATE TEMP TABLE sales (date TEXT NOT NULL, product TEXT NOT NULL, cents BIGINT NOT NULL)"
            with psycopg.connect(pg_dsn,connect_timeout=5,options="-c statement_timeout=7000",autocommit=False) as con:
                with con.cursor() as cursor:
                    cursor.execute(create)
                    cursor.executemany("INSERT INTO pg_temp.sales VALUES (%s,%s,%s)",df.itertuples(index=False,name=None))
                con.commit()
                with con.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
                    grouped=[]
                    if args:
                        cursor.execute(pg_sql,args)
                        grouped=[(p,int(a),int(b)) for p,a,b in cursor.fetchall()]
                    cursor.execute(pg_trend)
                    trend=[(m,int(n)) for m,n in cursor.fetchall()]
            return grouped,trend,pg_sql if args else None,pg_trend,"PostgreSQL; session-local temporary table and read-only analysis transaction"
        except Exception:
            raise RuntimeError("Configured PostgreSQL analysis is unavailable.") from None
    with closing(sqlite3.connect(":memory:")) as con:
        con.execute("CREATE TABLE sales (date TEXT NOT NULL, product TEXT NOT NULL, cents INTEGER NOT NULL)")
        con.executemany("INSERT INTO sales VALUES (?,?,?)",df.itertuples(index=False,name=None))
        con.commit()
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(_read_only)
        grouped = con.execute(SQL,args).fetchall() if args else []
        trend=con.execute(TREND).fetchall()
    return grouped,trend,SQL if args else None,TREND,"SQLite; in-memory, query-only with SQL authorizer"

def sql_node(s: State):
    df=s["frame"]; args=[]
    try:
        prev, cur = _calendar(df,s["plan"].quarter)
        lo,pivot,hi=[str(x.start_time.date()) for x in (prev,cur,cur+1)]
        args=[pivot,hi,lo,pivot,lo,hi]
        period={"current":str(cur),"previous":str(prev),"current_start":pivot,"previous_start":lo,"current_end_exclusive":hi,
                "policy":"Latest eligible calendar-quarter pair by default. Row coverage is not proof of final books."}
    except InputError:
        if s["plan"].intent=="compare" or s["plan"].quarter:raise
        period={"current":None,"previous":None,"policy":"Quarter comparison unavailable: two consecutive quarters need all six months represented."}
    grouped,trend,query,trend_query,engine=_execute(df,args)
    return {"grouped":grouped, "result":{"period":period,
      "sql":{"query":query,"parameters":args,"trend_query":trend_query,"engine":engine},
      "trend":[{"month":m,"revenue":n/100} for m,n in trend]},
      "stage_log":_log(s,"SQL","Predeclared read-only queries; dates bound as parameters. No user SQL executed.")}

def analytics(s: State):
    r=s["result"]
    a=sum(x[1] for x in s["grouped"])
    b=sum(x[2] for x in s["grouped"])
    d=a-b
    r["metrics"]={"current_revenue":a/100,"previous_revenue":b/100,"change":d/100,"pct_change":round(d/b*100,4) if b else None} if r["period"]["current"] else {"current_revenue":None,"previous_revenue":None,"change":None,"pct_change":None}
    r["drivers"]=sorted([{"product":p,"current":x/100,"previous":y/100,"change":(x-y)/100} for p,x,y in s["grouped"]],key=lambda a:(a["change"],a["product"]))
    return {"result":r,"stage_log":_log(s,"Analytics","Quarter revenue, signed delta, and per-product accounting contributions.")}

def viz(s: State):
    r=s["result"]
    drivers=sorted(r["drivers"],key=lambda x:abs(x["change"]),reverse=True)[:12]
    trace={"type":"bar","x":[e["product"] for e in drivers],"y":[e["change"] for e in drivers],
      "marker":{"color":["#dc5265" if e["change"]<0 else "#169486" for e in drivers]}}
    layout={"title":{"text":"Revenue change by product"},"xaxis":{"type":"category"},"yaxis":{"title":{"text":"Revenue change (dataset currency)"}}}
    try:
        import plotly.graph_objects as go
        fig=go.Figure(data=[trace],layout=layout)
        r["plotly"]=fig.to_plotly_json()
        # Plotly's full default theme is not needed by the dashboard.
        r["plotly"]["layout"].pop("template",None)
        engine="Plotly"
    except ImportError:
        r["plotly"]={"data":[trace],"layout":layout}
        engine="Plotly-compatible figure specification"
    return {"result":r,"stage_log":_log(s,"Visualization",f"{engine} chart using largest absolute changes.")}

def forecast_node(s: State):
    r=s["result"]
    trend=r["trend"]
    window=[]
    for row in reversed(trend):
        month=pd.Period(row["month"],freq="M")
        if window and month!=window[-1][0]-1:break
        window.append((month,row["revenue"]))
    window.reverse()
    r["forecast"]=[]
    r["forecast_info"]={"method":"not available","status":"insufficient consecutive data","horizon":3}
    if len(window)>=7:
        values=[p[1] for p in window]
        train,test=values[:-3],values[-3:]
        def pred(seq):return sum(seq[-3:])/3
        error_ma=sum(abs(y-pred(train)) for y in test)/3
        error_naive=sum(abs(y-train[-1]) for y in test)/3
        select="trailing three-month mean" if error_ma<error_naive else "last observed month"
        prediction = pred(values) if error_ma<error_naive else values[-1]
        r["forecast"]=[{"month":str(window[-1][0]+i),"revenue":round(prediction,2)} for i in range(1,4)]
        r["forecast_info"]={"method":select,"status":"illustrative","horizon":3,"holdout_months":3,
          "holdout_start":str(window[-3][0]),"moving_average_mae":round(error_ma,2),
          "last_value_mae":round(error_naive,2),"selected_mae":round(min(error_ma,error_naive),2),
          "caveat":"Three-month holdout model selection; no external test, causal explanation, or confidence interval."}
    return {"result":r,"stage_log":_log(s,"Forecasting",r["forecast_info"]["method"]+"; missing months not filled.")}

def reporting(s: State):
    r=s["result"]; metrics=r["metrics"]; period=r["period"]; drivers=r["drivers"]
    change=metrics["change"] or 0
    trend="decreased" if change<0 else "increased" if change>0 else "was unchanged"
    summary=f"Revenue {trend} from {metrics['previous_revenue']:,.2f} in {period['previous']} to {metrics['current_revenue']:,.2f} in {period['current']} (change: {change:+,.2f})." if period["current"] else "Quarter comparison unavailable."
    findings=[]
    for i in ([d for d in drivers if d["change"]<0][:3] if change<0 else [d for d in reversed(drivers) if d["change"]>0][:3]):
        findings.append(f"{i['product']}: {i['change']:+,.2f} revenue contribution.")
    findings.append("Product changes explain the arithmetic, not what caused the change.")
    if s["plan"].intent=="forecast":
        summary=(f"The monthly forecast uses {r['forecast_info']['method']}; its accuracy is not guaranteed." if r["forecast"] else "There are not enough consecutive months for the forecast.")
    if s["plan"].intent=="quality":
        c=s["dataset"]["cleaning"]
        summary=f"Validated {s['dataset']['rows']} rows; excluded {c['excluded_missing']} with missing values and {c['excluded_invalid']} invalid rows."
        findings=[f"{c['possible_duplicate_rows_retained']} possible duplicates retained because identical transactions can be legitimate."]
    r["narrative"]={"summary":summary,"findings":findings,
      "recommendations":["Check pricing, units, returns, stock and promotions against the biggest movements before assigning causes.",
                         "Confirm period coverage with the source system before acting on the comparison."]}
    return {"result":r,"stage_log":_log(s,"Reporting","Narrative generated from measured results; causal claims withheld.")}

def validation(s: State):
    r=s["result"]; m=r["metrics"]; df=s["frame"]
    validations={
      "trend_matches_cleaned_revenue":sum(round(row["revenue"]*100) for row in r["trend"])==int(df.cents.sum()),
      "forecast_only_future_months":all(x["month"]>r["trend"][-1]["month"] and math.isfinite(x["revenue"]) for x in r["forecast"]),
    }
    if r["sql"]["parameters"]:
        _,end,lo,cut,_,_=r["sql"]["parameters"]
        col=df.date
        raw_current=int(df[(col>=cut)&(col<end)].cents.sum())
        raw_previous=int(df[(col>=lo)&(col<cut)].cents.sum())
        validations.update(
            quarter_totals_match_pandas=(round(m["current_revenue"]*100),round(m["previous_revenue"]*100))==(raw_current,raw_previous),
            product_changes_reconcile_to_total=sum(round(d["change"]*100) for d in r["drivers"])==raw_current-raw_previous)
    logged=_log(s,"Validation","Reconciled SQL against pandas and checked quarter, product, trend, and forecast consistency.")
    r["validation"]={"passed":all(validations.values()),"checks":[{"name":k,"passed":v} for k,v in validations.items()]}
    if not r["validation"]["passed"]:
        raise RuntimeError("Reconciliation failed; results withheld.")
    return {"result":r,"stage_log":logged}

WORKFLOW=(clean,sql_node,analytics,viz,forecast_node,reporting,validation)
GRAPH=None
try:
    from langgraph.graph import StateGraph,START,END
    graph=StateGraph(State)
    previous=START
    for name,fn in zip(NODES,WORKFLOW):
        key=name.lower().replace(" ","_")
        graph.add_node(key,fn)
        graph.add_edge(previous,key)
        previous=key
    graph.add_edge(previous,END)
    GRAPH=graph.compile()
except ImportError:
    pass

def analyze(question, csv_text=None):
    question=question.strip()
    try: question.encode("utf-8")
    except UnicodeError:raise InputError("Question is not valid UTF-8.") from None
    if not 1<=len(question)<=500:raise InputError("Enter a question of 1–500 characters.")
    sample=csv_text is None
    state={"question":question,"plan":parse_question(question),"source":"Bundled synthetic sales" if sample else "Uploaded CSV",
          "csv_text":(ROOT/"sample-sales.csv").read_text(encoding="utf-8") if sample else csv_text,
          "stage_log":[]}
    if GRAPH is not None:
        from langsmith import tracing_context
        with tracing_context(enabled=False):
            state=GRAPH.invoke(state)
    else:
        for fn in WORKFLOW:
            state.update(fn(state))
    return {"question":question,"mode":"sample" if sample else "upload","orchestration":"LangGraph" if GRAPH is not None else "Sequential local fallback",
      "intent":asdict(state["plan"]),"dataset":state["dataset"],"stages":state["stage_log"],**state["result"]}

if __name__=="__main__":
    print(json.dumps(analyze(DEFAULT),ensure_ascii=False,allow_nan=False))
