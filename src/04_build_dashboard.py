"""Day 4: build a self-contained interactive web dashboard.

Power BI Desktop is not available in this environment, so the dashboard
is built as a single HTML file with real data embedded and working
slicers (contract / internet / tenure). The same KPIs and layout are
documented for Power BI in dashboard/powerbi-guide.md.

Run from the project root:
    python src/04_build_dashboard.py
Output: dashboard/index.html
"""
import json
from pathlib import Path

import pandas as pd

df = pd.read_csv("data/processed/customers_clean.csv")
records = df[["Contract", "InternetService", "tenure_band", "PaymentMethod",
              "MonthlyCharges", "churn_flag"]].values.tolist()

html = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RetainIQ — Customer Churn & Revenue Retention</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:Inter,Segoe UI,Arial,sans-serif;background:#F7F9FB;color:#1A2B3C}
header{background:#fff;border-bottom:1px solid #E2E8F0;padding:18px 24px}
h1{margin:0;font-size:24px}header p{margin:4px 0 0;color:#8A97A5;font-size:13px}
main{padding:20px 24px;max-width:1280px;margin:auto}
.filters{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px}
.filters label{font-size:12px;color:#8A97A5;display:flex;flex-direction:column;gap:4px}
select{padding:8px 10px;border:1px solid #E2E8F0;border-radius:8px;background:#fff;font-size:14px}
button{padding:8px 14px;border:1px solid #E2E8F0;border-radius:8px;background:#fff;cursor:pointer;align-self:flex-end}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:16px;margin-bottom:16px}
.card{background:#fff;border:1px solid #E2E8F0;border-radius:12px;padding:16px;box-shadow:0 1px 3px rgba(26,43,60,.06)}
.kpi .label{font-size:12px;color:#8A97A5}.kpi .value{font-size:30px;font-weight:700;margin-top:6px}
.kpi .sub{font-size:12px;color:#8A97A5;margin-top:4px}.red{color:#D64545}.teal{color:#0E7C7B}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
h2{font-size:15px;margin:0 0 12px}.bar-row{display:grid;grid-template-columns:150px 1fr 56px;gap:10px;align-items:center;margin:8px 0;font-size:13px}
.track{background:#EEF2F6;border-radius:6px;height:18px}.fill{height:18px;border-radius:6px}
.insight{margin-top:16px}.insight li{margin:6px 0;font-size:14px}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,1fr)}.grid{grid-template-columns:1fr}}
</style></head><body>
<header><h1>RetainIQ — Customer Churn &amp; Revenue Retention</h1>
<p>Telecom demo workspace · Sample data (IBM Telco, 7,043 customers) · Updated 29 Dec 2026</p></header>
<main>
<div class="filters">
<label>Contract<select id="fContract"><option>All</option></select></label>
<label>Internet service<select id="fInternet"><option>All</option></select></label>
<label>Tenure band<select id="fTenure"><option>All</option></select></label>
<button id="clear">Clear filters</button>
</div>
<section class="kpis">
<div class="card kpi"><div class="label">Customers</div><div class="value" id="kCustomers">–</div><div class="sub">in current filter</div></div>
<div class="card kpi"><div class="label">Churn rate</div><div class="value red" id="kChurn">–</div><div class="sub" id="kChurned"></div></div>
<div class="card kpi"><div class="label">Monthly revenue</div><div class="value" id="kRevenue">–</div><div class="sub">sum of monthly charges</div></div>
<div class="card kpi"><div class="label">Revenue at risk</div><div class="value red" id="kRisk">–</div><div class="sub" id="kRiskShare"></div></div>
<div class="card kpi"><div class="label">Avg monthly charge</div><div class="value teal" id="kAvg">–</div><div class="sub">per customer</div></div>
</section>
<section class="grid">
<div class="card"><h2>Churn by contract</h2><div id="cContract"></div></div>
<div class="card"><h2>Churn by tenure band</h2><div id="cTenure"></div></div>
<div class="card"><h2>Churn by internet service</h2><div id="cInternet"></div></div>
<div class="card"><h2>Churn by payment method</h2><div id="cPayment"></div></div>
</section>
<section class="card insight"><h2>Top insights</h2><ul>
<li>Month-to-month customers churn at 42.71% and hold 87% of revenue at risk.</li>
<li>52.94% churn in the first 6 months — early-life retention is the biggest lever.</li>
<li>Fiber optic without tech support/security churns at 55.01%, the worst segment.</li>
<li>Electronic check payers churn at 45.29% vs ~15% for automatic payment.</li>
</ul></section>
</main>
<script>
const DATA = __DATA__; // [Contract, InternetService, tenure_band, PaymentMethod, MonthlyCharges, churn_flag]
const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString('en-IN',{maximumFractionDigits:0});
function fillSelect(id, idx){
  [...new Set(DATA.map(r=>r[idx]))].sort().forEach(v=>{
    const o=document.createElement('option');o.textContent=v;$(id).appendChild(o);});
}
fillSelect('fContract',0);fillSelect('fInternet',1);fillSelect('fTenure',2);
function filtered(){
  return DATA.filter(r=>
    ($('fContract').value==='All'||r[0]===$('fContract').value)&&
    ($('fInternet').value==='All'||r[1]===$('fInternet').value)&&
    ($('fTenure').value==='All'||r[2]===$('fTenure').value));
}
function bars(el, rows, idx, order){
  const groups={};
  rows.forEach(r=>{groups[r[idx]]=groups[r[idx]]||[0,0];groups[r[idx]][0]++;groups[r[idx]][1]+=r[5];});
  const keys=order?order.filter(k=>groups[k]):Object.keys(groups).sort((a,b)=>groups[b][1]/groups[b][0]-groups[a][1]/groups[a][0]);
  el.innerHTML=keys.length?keys.map(k=>{
    const pct=100*groups[k][1]/groups[k][0];
    const color=pct>=26.54?'#D64545':'#0E7C7B';
    return `<div class="bar-row"><span>${k}</span><div class="track"><div class="fill" style="width:${pct}%;background:${color}"></div></div><b>${pct.toFixed(1)}%</b></div>`;
  }).join(''):'<p>No customers match the selected filters.</p>';
}
function render(){
  const rows=filtered();
  const churned=rows.filter(r=>r[5]===1);
  const revenue=rows.reduce((s,r)=>s+r[4],0);
  const risk=churned.reduce((s,r)=>s+r[4],0);
  $('kCustomers').textContent=fmt(rows.length);
  $('kChurn').textContent=rows.length?(100*churned.length/rows.length).toFixed(2)+'%':'–';
  $('kChurned').textContent=fmt(churned.length)+' churned customers';
  $('kRevenue').textContent=fmt(revenue);
  $('kRisk').textContent=fmt(risk);
  $('kRiskShare').textContent=revenue?(100*risk/revenue).toFixed(1)+'% of monthly revenue':'';
  $('kAvg').textContent=rows.length?(revenue/rows.length).toFixed(2):'–';
  bars($('cContract'),rows,0,['Month-to-month','One year','Two year']);
  bars($('cTenure'),rows,2,['0-6 months','7-12 months','13-24 months','25-48 months','49+ months']);
  bars($('cInternet'),rows,1);
  bars($('cPayment'),rows,3);
}
['fContract','fInternet','fTenure'].forEach(id=>$(id).addEventListener('change',render));
$('clear').addEventListener('click',()=>{['fContract','fInternet','fTenure'].forEach(id=>$(id).value='All');render();});
render();
</script></body></html>
"""

out = Path("dashboard/index.html")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html.replace("__DATA__", json.dumps(records)))
print(f"Saved {out} ({out.stat().st_size/1024:.0f} KB, {len(records)} customers embedded)")
