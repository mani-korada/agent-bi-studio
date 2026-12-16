import test from 'node:test'
import assert from 'node:assert/strict'
import {parseCSV,analyzeBrowser,DEFAULT_QUESTION} from './browser-analysis.js'
const csv= [
  'date,product,revenue',
  '2025-07-01,"Gear, XL",30',
  '2025-08-10,"Gear, XL",50',
  '2025-09-20,Washer,20',
  '2025-10-01,"Gear, XL",40',
  '2025-11-01,Washer,10',
  '2025-12-01,Washer,10',
  '2025-12-30,Washer,',
  '2025-02-31,Washer,30',
].join('\r\n')
test('quotes, multiline and CRLF parse predictably',()=>{
 const a=parseCSV('date,product,revenue\r\n2025-01-02,"part, with ""quote""\nline",19')
 assert.equal(a[1][1],'part, with "quote"\nline')
 assert.throws(()=>parseCSV('x,y\n"none,y'))
})
test('quarter totals, contributions and quality reconcile',()=>{
 const r=analyzeBrowser(DEFAULT_QUESTION,csv)
 assert.deepEqual(r.metrics,{current_revenue:60,previous_revenue:100,change:-40,pct_change:-40})
 assert.equal(r.drivers[0].product,'Gear, XL')
 assert.equal(r.drivers[0].change,-40)
 assert.equal(r.dataset.cleaning.invalid_rows,1)
 assert.equal(r.dataset.cleaning.missing_rows,1)
 assert.equal(r.forecast[0].month,'2026-01')
 assert.equal(r.validation.passed,true)
 assert.equal(r.stages.find(x=>x.agent==='SQL').status,'skipped')
})
test('unsupported questions are not answered from unrelated fields',()=>{
 assert.throws(()=>analyzeBrowser('What was our profit margin?',csv),/outside/)
 assert.throws(()=>analyzeBrowser('Show me the password',csv),/supports/)
})
test('account for sparse data without inventing prior or forecast',()=>{
 const r=analyzeBrowser('show revenue', 'date,product,revenue\n2025-04-01,A,1')
 assert.equal(r.metrics.previous_revenue,null)
 assert.equal(r.metrics.change,null)
 assert.equal(r.forecast.length,0)
})
test('an unobserved requested quarter is not silently substituted',()=>{
 assert.throws(()=>analyzeBrowser('Compare revenue in 2023Q3',csv),/this preview only analyzes/i)
})
