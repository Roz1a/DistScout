"""Portable, self-contained release report."""
import json
from pathlib import Path


def save_html(report, filename):
    # Keep path text inside the JSON block even for names containing HTML.
    payload = json.dumps(report, ensure_ascii=True).replace("<", "\\u003c")
    with Path(filename).open("x", encoding="utf-8") as file:
        file.write(TEMPLATE.replace("__DATA__", payload))


TEMPLATE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>DistScout · Build report</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#192f45;font:15px system-ui}
main,header div{max-width:1120px;margin:auto;padding:26px 4%}
header{background:#102638;color:#8ef0d2;font-size:21px;font-weight:750}
header small{float:right;color:#c5d6e1;font:14px monospace;margin-top:6px}
h1{font-size:clamp(23px,4vw,36px);letter-spacing:-.04em;margin:4px 0 20px}
section{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
article,.sheet{border:1px solid #dce5ed;background:white;border-radius:12px;overflow:auto}
article{padding:18px;color:#516779}strong{display:block;color:#162e45;font-size:22px;margin-top:6px}
nav,.tools{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0 12px}
button,input,select{font:inherit;border:1px solid #c9d6dd;background:white;color:#1c394b;padding:9px 13px;border-radius:8px}
button{cursor:pointer}button:disabled{opacity:.5;cursor:default}button[aria-pressed=true]{background:#135d58;color:white;border-color:#135d58}
input{flex:1;min-width:140px}table{width:100%;border-collapse:collapse;text-align:left}
th,td{padding:14px;border-bottom:1px solid #edf1f4;vertical-align:top;overflow-wrap:anywhere}
th{font-size:13px;color:#496073;background:#f9fbfc}
td{font:14px/1.5 ui-monospace,monospace;white-space:pre-wrap;min-width:90px}
td:first-child{font-weight:bold}.error,.removed{color:#b8392b}.warning,.modified{color:#925300}.added{color:#04765a}
footer{display:flex;align-items:center;gap:10px;margin-top:15px;color:#526679}output{flex:1}
p{color:#516779} @media(max-width:680px){section{grid-template-columns:1fr 1fr}td,th{padding:10px}article{padding:12px}button{font-size:13px}}
</style>
<header><div>DistScout <small id="ver"></small></div></header>
<main><h1 id="headline"></h1><section></section><p id="note"></p>
<nav aria-label="Report sections"></nav><div class="tools"><input type="search" aria-label="Search rows" placeholder="Search files, rules or details"><select aria-label="Filter results"></select></div>
<div class="sheet"><table><thead></thead><tbody></tbody></table></div>
<footer><output></output><button id="prev">Previous</button><button id="next">Next</button></footer></main>
<script type="application/json" id="data">__DATA__</script>
<script>
'use strict'
const $=s=>document.querySelector(s), d=JSON.parse($('#data').textContent)
const add=(el,tag,text)=>{const a=document.createElement(tag);a.textContent=text;el.append(a);return a}
const size=n=>{if(n==null)return '—';const k=Math.min(3,Math.floor(Math.log(Math.max(1,Math.abs(n)))/Math.log(1024)));return (n/1024**k).toFixed(k?2:0)+' '+['B','KiB','MiB','GiB'][k]}
const delta=n=>(n>0?'+':'')+size(n), warn=d.findings.length-d.errors
$('#ver').textContent='v'+d.version
$('#headline').textContent=d.errors?'Fix before shipping':warn?'Review warnings':'No findings'
for(const [k,v] of [['Files',d.files],['Unpacked',size(d.bytes)],['Errors',d.errors],['Warnings',warn]])add(add($('section'),'article',k),'strong',v)
$('#note').textContent=d.checked+' documents checked · '+d.external+' non-local URLs skipped'+(d.comparison?' · Size change '+delta(d.comparison.delta):'')
const tabs=[['Findings',['Level','Rule','File','Line','Details'],d.findings.map(x=>[x.level,x.code,x.path,x.line||'—',x.detail])]]
if(d.comparison)tabs.push(['Changes',['Status','Path','Previous','Current','Change'],d.comparison.changes.map(x=>[x.status,x.path,size(x.before),size(x.after),delta(x.delta)])])
if(d.duplicates_checked)tabs.push(['Duplicates',['Extra bytes','Copies','Paths'],d.duplicates.map(x=>[size(x.extra_bytes),x.paths.length,x.paths.join('\\n')])])
tabs.push(['Largest files',['Size','File'],d.largest.map(x=>[size(x.bytes),x.path])])
let page=0,active=0
function draw(){
 const [name,headers,rows]=tabs[active], search=$('input').value.toLowerCase(), filter=$('select').value
 const list=rows.filter(r=>(!filter||r[0]===filter)&&r.join(' ').toLowerCase().includes(search))
 const start=page*50, body=$('tbody');body.replaceChildren()
 for(const row of list.slice(start,start+50)){
   const tr=add(body,'tr','');for(const val of row)add(tr,'td',val)
   if(['Changes','Findings'].includes(name))tr.firstChild.className=row[0]
 }
 if(!list.length)add(add(body,'tr',''),'td',rows.length?'No matches':'No entries').colSpan=headers.length
 $('output').textContent=list.length?(start+1)+'–'+Math.min(start+50,list.length)+' of '+list.length:'0 results'
 $('#prev').disabled=!page;$('#next').disabled=start+50>=list.length
}
function openTab(i){
 active=i;page=0;$('input').value=''
 document.querySelectorAll('nav button').forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)))
 $('thead').replaceChildren();const tr=add($('thead'),'tr','')
 for(const label of tabs[i][1])add(tr,'th',label)
 const select=$('select');select.replaceChildren();select.hidden=!['Findings','Changes'].includes(tabs[i][0])
 add(select,'option','All').value=''
 if(!select.hidden)for(const level of new Set(tabs[i][2].map(r=>r[0])))add(select,'option',level)
 draw()
}
tabs.forEach(([name,cols,rows],i)=>{add($('nav'),'button',name+' · '+rows.length).onclick=()=>openTab(i)})
$('input').oninput=$('select').onchange=()=>{page=0;draw()}
$('#prev').onclick=()=>{page--;draw()};$('#next').onclick=()=>{page++;draw()}
openTab(0)
</script></html>"""
