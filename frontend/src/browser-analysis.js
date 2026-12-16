export const DEFAULT_QUESTION = 'Why did revenue decrease last quarter, and which products contributed most?'
export const QUESTIONS = [
  DEFAULT_QUESTION,
  'Compare product revenue between the latest two quarters.',
  'Show the monthly revenue trend and forecast the next three months.',
  'Check this dataset for missing values and duplicate rows.',
]
const MAX_ROWS = 25000
const monthKey=(d)=>d.slice(0,7)
const group=(a)=>a.reduce((s,x)=>s+x,0)
const quarterOf=(d)=>Number(d.slice(0,4))*4+Math.floor((Number(d.slice(5,7))-1)/3)
const quarterName=(i)=>'Q'+(i%4+1)+' '+Math.floor(i/4)
const amount=(v)=>Number.isFinite(Number(v))&&/^-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$/.test(v)?Number(v):NaN
const round=(x)=>Math.round(x*100)/100
const fmt=(x)=>Number(x).toLocaleString('en-IN',{maximumFractionDigits:2})
const makeError=(e)=>new Error(e)

export function parseCSV(text) {
  if(typeof text!=='string'||text.length>3_000_000)throw makeError('Choose a UTF-8 CSV under 3 MB.')
  let row=[],rows=[],cell='',quoted=false,closed=false
  const scan=text.replace(/^\uFEFF/,'')
  const push=()=>{row.push(cell.trim());cell='';closed=false;if(row.length>64)throw makeError('CSV must have no more than 64 columns.')}
  const finish=()=>{push();if(row.some(v=>v!==''))rows.push(row);row=[];if(rows.length>MAX_ROWS+1)throw makeError('Use at most 25,000 data rows.')}
  for(let i=0;i<scan.length;i++){
    const c=scan[i]
    if(quoted){if(c==='"'){if(scan[i+1]==='"'){cell+='"';i++}else{quoted=false;closed=true}}else cell+=c;continue}
    if(closed&&c!==','&&c!=='\r'&&c!=='\n'&&c!==' '&&c!=='\t')throw makeError('Unexpected text after a quoted CSV field.')
    if(c==='"'){if(cell.trim())throw makeError('Quotes inside unquoted fields must be escaped as doubled quotes.');quoted=true;cell=''}
    else if(c===',')push()
    else if(c==='\r'||c==='\n'){if(c==='\r'&&scan[i+1]==='\n')i++;finish()}
    else cell+=c
    if(cell.length>4096)throw makeError('CSV contains an oversized field.')
  }
  if(quoted)throw makeError('CSV has an unclosed quote.')
  if(row.length||cell||closed)finish()
  if(rows.length<2)throw makeError('CSV must include a header and at least one data row.')
  return rows
}
function clean(text) {
  const [header,...body]=parseCSV(text)
  const names=header.map(x=>x.toLowerCase().replace(/[- ]+/g,'_'))
  const pick=(...list)=>list.map(x=>names.indexOf(x)).find(x=>x>=0)??-1
  const di=pick('date','order_date','sale_date','transaction_date','month'), pi=pick('product','item','product_name','sku')
  const ri=pick('revenue','sales','sales_amount','total','amount')
  if([di,pi,ri].some(x=>x<0))throw makeError('CSV needs date, product, and revenue columns (headers not case sensitive).')
  const oi=pick('order_id','transaction_id','id'), seen=new Set(), rows=[]
  const c={input_rows:body.length,invalid_rows:0,missing_rows:0,duplicate_rows:0,clean_rows:0}
  for(const v of body){
    if(v.length!==header.length){c.invalid_rows++;continue}
    let date=v[di],product=v[pi].normalize('NFKC').replace(/\s+/g,' ')
    if(!date||!product||!v[ri]){c.missing_rows++;continue}
    if(/^\d{4}-\d{2}$/.test(date))date+='-01'
    const t=Date.parse(date+'T00:00:00Z'), revenue=amount(v[ri])
    if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==date||!Number.isFinite(revenue)||Math.abs(revenue)>1e10||product.length>100){c.invalid_rows++;continue}
    const sig=oi>=0&&v[oi]?JSON.stringify([v[oi],date,product,revenue]):null
    if(sig&&seen.has(sig)){c.duplicate_rows++;continue}
    if(sig)seen.add(sig)
    rows.push({date,product,revenue:round(revenue)})
  }
  if(rows.length===0)throw makeError('No valid rows. Use ISO dates such as 2025-07-01 and plain numeric revenue.')
  c.clean_rows=rows.length
  return {rows:rows.sort((a,b)=>a.date.localeCompare(b.date)),c}
}
function forecasts(trend,n=3) {
  const history=trend.slice(-6)
  if(history.length<3)return []
  const ord=(k)=>Number(k.slice(0,4))*12+Number(k.slice(5,7))-1
  const first=ord(history[0].month), latest=ord(history.at(-1).month), xs=history.map(o=>ord(o.month)-first), ys=history.map(o=>o.revenue)
  const xm=group(xs)/xs.length, ym=group(ys)/ys.length, denom=group(xs.map(x=>(x-xm)**2))
  if(!denom)return []
  const slope=group(xs.map((x,i)=>(x-xm)*(ys[i]-ym)))/denom
  return Array.from({length:n},(_,i)=>{const k=latest+i+1;return {month:Math.floor(k/12)+'-'+String(k%12+1).padStart(2,'0'),revenue:round(ym+slope*(k-first-xm))}})
}
export function analyzeBrowser(question, text, source='Your browser-local CSV') {
  question=String(question).trim()
  if(!question||question.length>400)throw makeError('Enter a business question under 400 characters.')
  const query=question.toLowerCase()
  const metricsIntent=/(revenue|sales|quarter|forecast|trend|product|decreas|increas|contribut)/.test(query)
  const cleanIntent=/(missing|duplicat|quality|clean)/.test(query)
  if(/\b(?:19|20)[0-9]{2}(?:[- ]?q[1-4])?\b|\bq[1-4]\b|\b(january|february|march|april|june|july|august|september|october|november|december)\b/.test(query)) throw makeError('This preview only analyzes the latest calendar-quarter pair in the uploaded data. For an explicit quarter, use the FastAPI app.')
  if(!metricsIntent&&!cleanIntent) throw makeError('The local preview supports revenue comparisons, product contributions, trends, forecasts and data quality. It will not invent an answer outside those tasks.')
  if(/\b(profit|margin|cost|inventory|conversion|price elasticity)\b/.test(query))throw makeError('That measure is outside the supported revenue schema.')
  const {rows,c}=clean(text)
  const qs=[...new Set(rows.map(o=>quarterOf(o.date)))].sort((a,b)=>a-b), current=qs.at(-1), previous=current-1, hasPrior=qs.includes(previous)
  const pairs=new Map(), months=new Map()
  for(const o of rows){
    const q=quarterOf(o.date), k=monthKey(o.date)
    months.set(k,(months.get(k)||0)+o.revenue)
    if(q===current||q===previous){const p=pairs.get(o.product)||{product:o.product,current:0,previous:0};p[q===current?'current':'previous']+=o.revenue;pairs.set(o.product,p)}
  }
  const drivers=[...pairs.values()].map(x=>({product:x.product,current:round(x.current),previous:hasPrior?round(x.previous):null,change:hasPrior?round(x.current-x.previous):null})).sort((a,b)=>Math.abs(b.change??b.current)-Math.abs(a.change??a.current)||a.product.localeCompare(b.product))
  const cr=round(group(drivers.map(x=>x.current))), pr=hasPrior?round(group(drivers.map(x=>x.previous))):null, change=hasPrior?round(cr-pr):null
  const trend=[...months].map(([month,revenue])=>({month,revenue:round(revenue)})), forecast=forecasts(trend)
  const consistency=hasPrior?Math.abs(group(drivers.map(d=>d.change))-change)<0.02:true
  const rowBalance=c.clean_rows+c.invalid_rows+c.missing_rows+c.duplicate_rows===c.input_rows
  const currentMonths=new Set(rows.filter(x=>quarterOf(x.date)===current).map(x=>monthKey(x.date))).size
  const previousMonths=new Set(rows.filter(x=>quarterOf(x.date)===previous).map(x=>monthKey(x.date))).size
  const partial=currentMonths<3||previousMonths<3
  const summary=cleanIntent?'Data quality check: '+fmt(c.clean_rows)+' usable rows out of '+fmt(c.input_rows)+'.':!hasPrior?'There is no preceding calendar quarter in this CSV. A quarter-on-quarter change cannot be calculated.':'Revenue '+(change<0?'fell':change>0?'rose':'was unchanged')+' from '+fmt(pr)+' to '+fmt(cr)+' ('+(change>0?'+':'')+fmt(change)+').'
  const candidates=drivers.filter(d=>change<0?d.change<0:change>0?d.change>0:d.change!==0)
  const findings=[
    hasPrior?(partial?'At least one comparison quarter has fewer than three observed months. Totals cover available records only.':'Both quarters include records in three months. This does not prove completeness. “Latest” means the latest date in the CSV.'):null,
    hasPrior&&change!==0&&candidates.length?candidates[0].product+' had the largest product contribution in the direction of the net change ('+fmt(candidates[0].change)+'). These are contributions, not causal proof.':null,
    forecast.length?'The forecast extrapolates a line fitted to up to six observed months; it has not been back-tested and should not drive budget decisions on its own.':'At least three observed months are required for the baseline forecast.',
  ].filter(Boolean)
  return {question,mode:'browser-local',dataset:{source,rows:c.clean_rows,range:rows[0].date+' to '+rows.at(-1).date,cleaning:c},period:{current:quarterName(current),previous:hasPrior?quarterName(previous):'No prior quarter'},metrics:{current_revenue:cr,previous_revenue:pr,change,pct_change:hasPrior&&pr!==0?round(change/Math.abs(pr)*100):null},drivers,trend,forecast,
    narrative:{summary,findings,recommendations:[c.invalid_rows+c.missing_rows?'Review and correct rejected rows at the source, then rerun.':'Confirm the file covers both quarters fully before drawing conclusions.','Check volume, price and returns separately before attributing a cause.']},
    stages:[
      {agent:'Data Cleaning',status:'complete',detail:'Validated dates and amounts; accounted for rejected rows.'},
      {agent:'SQL',status:'skipped',detail:'No backend in this preview. Read-only in-memory aggregation instead.'},
      {agent:'Analytics',status:'complete',detail:'Aggregated product and monthly revenue.'},
      {agent:'Visualization',status:'complete',detail:'Prepared interactive data for Plotly.'},
      {agent:'Forecasting',status:forecast.length?'complete':'skipped',detail:forecast.length?'Produced an unvalidated trend baseline.':'Insufficient monthly history.'},
      {agent:'Reporting',status:'complete',detail:'Generated a constrained explanation from the measured totals.'},
      {agent:'Validation',status:consistency&&rowBalance?'complete':'review',detail:'Reconciled row accounting and product changes.'},
    ],
    validation:{passed:consistency&&rowBalance,checks:[{name:'Row accounting',passed:rowBalance},{name:'Product changes reconcile',passed:consistency,detail:hasPrior?'Numeric sum matched net change.':'Not applicable; preceding quarter absent.'}]},
    sql:{query:null,parameters:[]},
  }
}
