import React,{useState,useEffect,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {analyzeBrowser,DEFAULT_QUESTION,QUESTIONS} from './browser-analysis.js'
import './style.css'

const money=new Intl.NumberFormat('en-IN',{maximumFractionDigits:2})
const show=(n)=>n==null||!Number.isFinite(Number(n))?'—':money.format(Number(n))
const signed=(n)=>n==null?'—':(Number(n)>0?'+':'')+show(n)
const nice=(x)=>String(x??'').replace(/_/g,' ').replace(/^[a-z]/,c=>c.toUpperCase())
const range=(d)=>typeof d==='string'?d:d?.start&&d?.end?d.start+' to '+d.end:''
const phrase=(x)=>typeof x==='string'?x:x?.text??x?.detail??''
const isReady=(state)=>['ready','ok','healthy'].includes(String(state?.status))
const safeJSON=async(url,options)=>{
  const response=await fetch(url,options)
  const body=await response.json().catch(()=>null)
  if(!response.ok||!body)throw new Error(typeof body?.detail==='string'?body.detail:body?.error??'The analysis service could not process this request.')
  return body
}
function Mark(){return <svg viewBox="0 0 34 34" width="34" height="34" fill="none" aria-hidden="true"><rect width="34" height="34" rx="10" fill="#aff5d2"/><path d="M9 23v-5m5 5v-8m5 8V9m5 14V13" stroke="#073b31" strokeWidth="2.6" strokeLinecap="round"/></svg>}
function Chart({kind,report}){
  const ref=useRef(null), [failed,setFailed]=useState(false)
  useEffect(()=>{
    let instance,active=true
    const node=ref.current
    if(!node)return
    import('plotly.js-basic-dist-min').then(async module=>{
      if(!active)return
      instance=module.default||module
      const drivers=(report.drivers||[]).filter(d=>d.change!=null).slice(0,9).reverse()
      const trend=report.trend||[], forecast=report.forecast||[], anchor=trend.at(-1)
      const series=kind==='delta'?[{
        type:'bar',orientation:'h',x:drivers.map(d=>d.change),y:drivers.map(d=>d.product),marker:{color:drivers.map(d=>d.change<0?'#9a492f':'#087359')},
        hovertemplate:'%{y}<br>Revenue change: %{x:,.2f}<extra></extra>',
      }]:[
        {type:'scatter',mode:'lines+markers',name:'Observed',x:trend.map(r=>r.month),y:trend.map(r=>r.revenue),line:{color:'#087359',width:3},hovertemplate:'%{x}<br>%{y:,.2f}<extra>Observed</extra>'},
        ...(forecast.length?[{type:'scatter',mode:'lines+markers',name:'Forecast',x:[...(anchor?[anchor.month]:[]),...forecast.map(r=>r.month)],y:[...(anchor?[anchor.revenue]:[]),...forecast.map(r=>r.revenue)],line:{color:'#946039',dash:'dash',width:3},hovertemplate:'%{x}<br>%{y:,.2f}<extra>Forecast</extra>'}]:[]),
      ]
      const layout={showlegend:kind!=='delta',legend:{orientation:'h',y:-.27},height:315,margin:{t:14,b:kind==='delta'?48:63,l:kind==='delta'?115:56,r:16},paper_bgcolor:'transparent',plot_bgcolor:'transparent',font:{family:'system-ui, sans-serif',color:'#25453f',size:11},hoverlabel:{bgcolor:'#143933',font:{color:'#fff'}},xaxis:{automargin:true,gridcolor:'#dbe9e4',zerolinecolor:'#acc7bd',tickformat:kind==='delta'?',.0f':undefined},yaxis:{automargin:true,gridcolor:'#dbe9e4',tickformat:kind==='delta'?undefined:',.0f'},dragmode:false}
      await instance.react(node,series,layout,{responsive:true,displayModeBar:false,scrollZoom:false})
    }).catch(()=>{if(active)setFailed(true)})
    return ()=>{active=false;if(instance&&node)instance.purge(node)}
  },[kind,report])
  return <>{failed?<p className="small">The interactive chart could not load. The data are in the table below.</p>:null}<div className="plot" ref={ref} aria-hidden="true" /></>
}
function Summary({report}){
  const m=report.metrics??{}, p=report.period??{}, d=report.dataset??{}, n=report.narrative??{}
  const trend=report.trend??[], future=report.forecast??[], drivers=report.drivers??[]
  const checks=report.validation?.checks??[]
  const download=()=>{
    const lines=['Ledger Studio analysis','',report.question??'',n.summary??'','',...(n.findings??[]).map(x=>'- '+phrase(x)),'','Recommendations:',...(n.recommendations??[]).map(x=>'- '+phrase(x)),'','Measured contributions do not establish causation.']
    const url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'})), anchor=document.createElement('a')
    anchor.href=url;anchor.download='ledger-studio-brief.txt';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  return <section aria-labelledby="analysis-title" className="analysis">
    <div className="sectionhead"><div><p className="kicker">02 · Results</p><h2 id="analysis-title">Revenue brief</h2></div><button type="button" className="quiet" onClick={download}>Download brief</button></div>
    <p className="provenance">{d.source||'Dataset'} · {show(d.rows)} usable rows {range(d.range)?'· '+range(d.range):''} {report.orchestration?'· '+report.orchestration:''}</p>
    <div className="metrics">
      <div><span>Current revenue · {p.current??'Latest'}</span><strong>{show(m.current_revenue)}</strong></div>
      <div><span>Previous revenue · {p.previous??'Prior'}</span><strong>{show(m.previous_revenue)}</strong></div>
      <div><span>Net movement</span><strong className={Number(m.change)<0?'negative':''}>{signed(m.change)}</strong></div>
      <div><span>Percent change</span><strong className={Number(m.pct_change)<0?'negative':''}>{m.pct_change==null?'—':signed(m.pct_change)+'%'}</strong></div>
    </div>
    <article className="insight">
      <h3>What changed?</h3><p className="lead">{n.summary}</p>
      {n.findings?.length?<ul>{n.findings.map((x,i)=><li key={i}>{phrase(x)}</li>)}</ul>:null}
      <p className="small">A revenue breakdown accounts for the change; it does not identify its cause.</p>
    </article>
    <div className="chart-grid">
      <article className="card"><div className="sectionhead"><h3>Product contributions</h3><span className="pill">Actuals</span></div><p className="small">Signed revenue differences, not causal effects.</p>
        {drivers.some(x=>x.change!=null)?<Chart kind="delta" report={report}/>:<p>No quarter pair is available for a change chart.</p>}
        <details><summary>View product data</summary><div className="tablewrap"><table><thead><tr><th>Product</th><th>Previous</th><th>Current</th><th>Change</th></tr></thead><tbody>{drivers.map((x,i)=><tr key={i}><th scope="row">{x.product}</th><td>{show(x.previous)}</td><td>{show(x.current)}</td><td>{signed(x.change)}</td></tr>)}</tbody></table></div></details>
      </article>
      <article className="card"><div className="sectionhead"><h3>Monthly revenue</h3><span className="pill">Trend · Forecast</span></div>
        <p className="small">{report.forecast_info?.method?nice(report.forecast_info.method)+'. ':'Forecast is an illustrative baseline. '}{report.forecast_info?.caveat||'It is not an estimate of causes or a certainty interval.'}</p>
        {trend.length?<Chart kind="trend" report={report}/>:null}
        <details><summary>View monthly data</summary><div className="tablewrap"><table><thead><tr><th>Month</th><th>Type</th><th>Revenue</th></tr></thead><tbody>{trend.map(x=><tr key={'a'+x.month}><th scope="row">{x.month}</th><td>Observed</td><td>{show(x.revenue)}</td></tr>)}{future.map(x=><tr key={'f'+x.month}><th scope="row">{x.month}</th><td>Forecast</td><td>{show(x.revenue)}</td></tr>)}</tbody></table></div></details>
      </article>
    </div>
    <article className="card next"><h3>What to check next</h3><ol>{(n.recommendations??[]).map((x,i)=><li key={i}>{phrase(x)}</li>)}</ol></article>
    <section className="evidence" aria-labelledby="evidence-title">
      <div className="sectionhead"><div><p className="kicker">03 · Audit trail</p><h2 id="evidence-title">Show the work</h2></div><span className={'pill '+(report.validation?.passed?'good':'warn')}>{report.validation?.passed?'Validation passed':'Validation needs review'}</span></div>
      <ol className="stages">{(report.stages??[]).map((x,i)=><li key={i}><span className="stepnum">{String(i+1).padStart(2,'0')}</span><div><div className="sectionhead"><strong>{x.agent}</strong><span className="pill">{nice(x.status)}</span></div><p>{x.detail}</p></div></li>)}</ol>
      <div className="audit-grid">
        <details className="card"><summary>Data cleaning</summary><dl>{Object.entries(d.cleaning??{}).map(([k,v])=><React.Fragment key={k}><dt>{nice(k)}</dt><dd>{typeof v==='number'?show(v):String(v)}</dd></React.Fragment>)}</dl></details>
        <details className="card"><summary>Validation checks</summary><ul>{checks.map((c,i)=><li key={i}>{typeof c==='string'?c:nice(c.name)+' · '+(c.passed?'Passed':'Needs review')+(c.detail?' — '+c.detail:'')}</li>)}</ul></details>
        <details className="card"><summary>Read-only query</summary>{report.sql?.query?<><p className="small">{report.sql.engine}</p><pre>{report.sql.query}</pre><p className="small">Bound parameters: {(report.sql.parameters??[]).join(', ')}</p></>:<p className="small">No SQL ran in this browser-only analysis.</p>}</details>
      </div>
    </section>
  </section>
}
function App(){
  const [question,setQuestion]=useState(DEFAULT_QUESTION),[sample,setSample]=useState(null),[report,setReport]=useState(null),[file,setFile]=useState(null),[api,setApi]=useState(false),[busy,setBusy]=useState(false),[notice,setNotice]=useState('Loading the bundled sales sample…'),[error,setError]=useState('')
  const output=useRef(null), fileInput=useRef(null), demoPath=import.meta.env.BASE_URL
  useEffect(()=>{
    let active=true
    safeJSON(demoPath+'demo.json').then(r=>{if(active){setSample(r);setReport(r);setNotice('Sample analysis ready.')}}).catch(()=>{if(active)setNotice('No sample report loaded. You can analyze a CSV below.')})
    safeJSON('/api/health',{cache:'no-store'}).then(x=>{if(active)setApi(isReady(x))}).catch(()=>{})
    return ()=>{active=false}
  },[demoPath])
  async function run(e){
    e.preventDefault();setError('');setBusy(true);setNotice('Running analysis…')
    try{
      const q=question.trim()
      if(!q||q.length>400)throw new Error('Enter a question under 400 characters.')
      if(file&&(file.size>3_000_000||!file.name.toLowerCase().endsWith('.csv')))throw new Error('Choose a CSV under 3 MB.')
      const csv=file?await file.text():null
      let next
      if(api)next=await safeJSON('/api/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q,...(csv!==null?{csv_text:csv}:{})})})
      else if(!file&&sample&&q===sample.question)next=sample
      else{let data=csv
        if(data===null){const res=await fetch(demoPath+'sample-sales.csv');if(!res.ok)throw new Error('Bundled CSV is unavailable. Choose a local CSV.');data=await res.text()}
        next=analyzeBrowser(q,data,file?'Your browser-local CSV':'Bundled synthetic sales')
      }
      if(!next?.metrics||!next?.validation)throw new Error('Analysis returned without measurement evidence.')
      setReport(next);setNotice('Analysis ready.');requestAnimationFrame(()=>output.current?.focus({preventScroll:true}))
    }catch(e){setError(e.message);setNotice('Analysis not run. Any existing report remains unchanged.')}
    finally{setBusy(false)}
  }
  function clearFile(){setFile(null);if(fileInput.current)fileInput.current.value='';setReport(sample);setQuestion(sample?.question||DEFAULT_QUESTION);setError('');setNotice(sample?'Sample analysis restored.':'CSV cleared.')}
  return <>
    <a href="#workbench" className="skip">Skip to workbench</a>
    <header className="masthead"><div className="brand"><Mark/><span>Ledger Studio</span></div><span className="mode"><i/>{api?'Local analysis server':'Public browser demo'}</span></header>
    <main>
      <section className="hero"><div className="hero-copy"><p className="kicker">Multi-agent Business Intelligence</p><h1>Trace the revenue shift.</h1><p>Ask a question, compare periods, and see the numbers each conclusion depends on.</p></div><aside className="hero-aside"><span>Measurements over guesses</span><strong>Seven stages.<br/>One auditable brief.</strong><p>Clean → query → analyze → visualize → forecast → report → validate.</p></aside></section>
      <section className="workbench card" id="workbench" aria-labelledby="workbench-title">
        <div className="sectionhead"><div><p className="kicker">01 · Workbench</p><h2 id="workbench-title">Ask your dataset</h2></div><span className="pill">{file?'CSV selected':'Synthetic sample'}</span></div>
        <form onSubmit={run}>
          <label htmlFor="question">Business question</label>
          <textarea id="question" required maxLength={400} rows={2} value={question} onChange={e=>setQuestion(e.target.value)}/>
          <div className="chips" aria-label="Example questions">{QUESTIONS.map((x,i)=><button type="button" className="chip" key={x} onClick={()=>setQuestion(x)}>{['Revenue decline','Compare products','Trend & forecast','Data quality'][i]}</button>)}</div>
          <div className="formfoot">
            <div className="upload"><label htmlFor="source">Optional CSV</label><input id="source" ref={fileInput} type="file" accept=".csv,text/csv" onChange={e=>{setFile(e.target.files?.[0]||null);setError('')}} aria-describedby="upload-note"/><p className="small" id="upload-note">Use date (YYYY-MM-DD), product, and revenue. {api?'Analyze sends it to this same-origin server.':'Your file stays in this tab and is not sent to a server.'}</p></div>
            <div className="formactions">{file?<button type="button" className="quiet" onClick={clearFile}>Clear CSV</button>:null}<button type="submit" className="primary" disabled={busy}>{busy?'Analyzing…':'Run analysis'}</button></div>
          </div>
        </form>
        <p role="status" aria-live="polite" className="small screenstatus">{notice}</p>
        {error?<p className="error" role="alert">{error}</p>:null}
      </section>
      <div tabIndex={-1} ref={output}>{report?<Summary report={report}/>:null}</div>
      <footer><strong>Ledger Studio</strong><span>Numeric analysis, not financial advice. Use fictional or authorized data only.</span></footer>
    </main>
  </>
}
createRoot(document.getElementById('root')).render(<App/>)
