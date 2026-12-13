"use strict";
const $=id=>document.getElementById(id), esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=n=>Number(n).toLocaleString(), opt=(v,t)=>'<option value="'+esc(v)+'">'+esc(t)+'</option>';
const btn=(a,t,v="",cl="")=>'<button type="button" data-do="'+a+'" data-v="'+esc(v)+'" class="'+cl+'">'+esc(t)+'</button>';
const tag=t=>'<span class="badge">'+esc(t)+'</span>', pre=t=>'<pre>'+esc(t)+'</pre>';
const dl=obj=>'<dl>'+Object.entries(obj).map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(typeof v==="object"&&v!==null?JSON.stringify(v):v??"∅")+'</dd>').join("")+'</dl>';
const table=(heads,rows)=>'<table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join("")+'</tr>').join("")+'</tbody></table>';
const fresh=()=>({search:"",filters:[],group:"",sort:"",desc:false,offset:0,limit:50});
const DEFAULT_COLUMNS=["ts","kind","ip","actor","action","target","name"];
let state,spec=fresh(),result=null,selected=new Set(),files=[],seq=0,timer,mode="sql",editing=null,busy=false;
const pinnedRecords=new Map();
let inspectedRecord=null,inspectorOpen=false;
let sourceLayouts=new Map(),columnView="auto";
const labels={ts:"Time (UTC)",kind:"Type",ip:"IP address",actor:"Actor",action:"Action",target:"Target",name:"File",ref:"Reference",count:"Records",value:"Value",first:"First seen",last:"Last seen"};
const title=k=>labels[k]||k,active=()=>state.sources.filter(s=>s.active),copy=o=>JSON.parse(JSON.stringify(o));
function message(t="",bad=false){$("status").textContent=t;$("status").classList.toggle("err",bad)}
function fail(e){if($("modal").open)$("notice").textContent=e.message;else message(e.message,true)}
async function api(action,data={}){
 const headers={"Content-Type":"application/json","X-Workbench":"1"};
 if(state)headers["X-Case"]=state.case;
 let r;
 try{r=await fetch("/api/"+action,{method:"POST",headers,body:JSON.stringify(data)})}
 catch{throw Error("Connection lost. Open Start Workbench.cmd, leave its window running and use the new browser tab. Check whether your last change was saved before trying again.")}
 const j=await r.json();if(!r.ok||j.error)throw Error(j.error||r.statusText);return j;
}
function show(t,html){$("title").textContent=t;$("body").innerHTML=html;$("notice").textContent="";if(!$("modal").open)$("modal").showModal();$("modal").scrollTop=0}
function closeModal(){$("modal").close()}
function download(name,content,type="text/plain"){
 const url=URL.createObjectURL(new Blob([content],{type})),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),15000)
}
function tab(t){for(const el of document.querySelectorAll("main>section"))el.hidden=el.id!==t;
 for(const b of document.querySelectorAll("nav button"))b.setAttribute("aria-current",b.dataset.v===t?"page":"false")}
function renderState(s){
 state=s;$("cases").innerHTML=s.cases.map(c=>opt(c,c)).join("");$("cases").value=s.case;
 $("summary").textContent=fmt(active().length)+" active files   ·   "+fmt(active().reduce((n,x)=>n+x.count,0))+" records   ·   "+s.evidence.length+" findings";
 $("path").textContent=s.path;$("folder").value=s.folder||"";$("linked").textContent=s.folder?"Linked folder  ·  "+s.folder:"No folder linked yet.";
 $("savedLabel").textContent="Saved queries ("+s.saved.length+")";
 $("versions").innerHTML=s.sources.length?table(["File","Version","Records","Imported","SHA-256"],s.sources.map(f=>[esc(f.name),tag(f.active?"Active":"Historical")+" #"+f.id,fmt(f.count),esc(f.imported_at),'<code>'+esc(f.hash)+'</code>'])):"No imports yet.";
 $("entries").innerHTML=s.evidence.map(e=>'<article><div class="row"><h3 class="grow">'+esc(e.id)+' &nbsp; '+esc(e.observed)+'</h3>'+btn("finding","Open finding",e.id)+'</div><p>'+esc(e.interpretation)+'</p><div class="row">'+tag(e.confidence||"Unrated")+' '+fmt(e.count)+' records · Revision '+e.revision+' · '+esc(e.analyst)+' · '+esc(e.created)+'</div></article>').join("")||'<div class="panel">In Explore, select records or filter a result set and choose Add to evidence.</div>';
}
async function start(s){
 clearTimeout(timer);
 if(state?.case!==s.case){
  pinnedRecords.clear();inspectedRecord=null;inspectorOpen=false;
  sourceLayouts=new Map();columnView="auto";
 }
 renderState(s);renderInspector();spec=fresh();files=[];$("staging").hidden=true;
 tab(active().length?"explore":"sources");message();await run();
}
function sourceMenu(){
 const pin=Array.isArray(spec.sources);
 $("source").innerHTML=opt("","All active files")+(pin&&spec.sources.length!==1?opt("pin","Pinned versions ("+spec.sources.length+")"):"")+state.sources.map(s=>opt(s.id,s.name+" · #"+s.id+(s.active?"":" (historical)"))).join("");
 $("source").value=!pin?"":spec.sources.length===1?String(spec.sources[0]):"pin";
 $("scope").textContent=pin?"Pinned versions  ·  "+spec.sources.map(i=>"#"+i).join(", "):"Latest imported versions";
}
function invalidate(){result=null;seq++;$("table").innerHTML="";$("count").textContent="Reading records…";$("range").textContent="";buttons()}
function buttons(){
 for(const a of ["code","save","commit","prev","next"])document.querySelector('[data-do="'+a+'"]').disabled=!result||(a==="commit"&&!result.matched)||(a==="prev"&&!spec.offset)||(a==="next"&&spec.offset+spec.limit>=result.total);
 $("chooseColumns").disabled=!result||!state.sources.length;
 $("chooseColumns").hidden=!!spec.group;
 $("columnView").disabled=!result||result.sources.length!==1;
 $("selected").textContent=selected.size?fmt(selected.size)+" selected across pages":"";$("clearSelection").hidden=!selected.size
}
async function run(page=false){
 clearTimeout(timer);if(!page){spec.offset=0;selected.clear()}
 invalidate();const serial=seq;sourceMenu();$("search").value=spec.search||"";
 try{
 const out=await api("run",{spec});if(serial!==seq)return;
 if(out.sources.length===1)await sourceLayout(out.sources[0]);
 if(serial!==seq)return;
 result=out;renderFieldOptions();draw();
 }catch(e){if(serial===seq){$("count").textContent="Query unavailable";fail(e)}}
}
async function sourceLayout(id){
 const layouts=sourceLayouts;
 if(!layouts.has(id)){
  const layout=await api("sourceFields",{source:id});
  layouts.set(id,{...layout,fields:layout.fields.map(key=>"extra."+key)});
 }
 return layouts.get(id);
}
function originalLayout(){
 if(result?.sources.length!==1||columnView==="normalized")return null;
 const layout=sourceLayouts.get(result.sources[0]);
 return layout?.fields.length?layout:null;
}
function fieldTitle(field){
 return originalLayout()?.fields.includes(field)?field.slice(6):title(field);
}
function renderFieldOptions(){
 const original=originalLayout();
 const previous=$("field").value;
 const other=result.fields.filter(field=>!original?.fields.includes(field));
 const options=fields=>fields.map(field=>opt(field,fieldTitle(field))).join("");
 const list=original
  ?'<optgroup label="Original fields">'+options(original.fields)+'</optgroup><optgroup label="Workbench fields">'+options(other)+'</optgroup>'
  :options(other);
 $("field").innerHTML=list;
 $("field").value=result.fields.includes(previous)?previous:original?.fields[0]??"ip";
 $("group").innerHTML=opt("","Individual records")+list;
 $("group").value=spec.group||"";
 $("columnView").options[0].textContent=result.sources.length===1?"Original fields":"Automatic";
 $("columnView").value=result.sources.length===1?columnView:"normalized";
 $("chips").innerHTML=spec.filters.map((f,i)=>btn("remove",fieldTitle(f.field)+" "+f.op+" "+JSON.stringify(f.value)+" ×",i)).join("");
}
function savedColumns(){
 const original=originalLayout();
 return original?original.columns:state.columns;
}
function visibleColumns(){
 const defaults=originalLayout()?.fields??DEFAULT_COLUMNS;
 const columns=(savedColumns()??defaults).filter(field=>result.fields.includes(field));
 return columns.length?columns:defaults;
}
function recordCells(row,columns){
 const original=originalLayout();
 const hasSourceFields=columns.some(field=>field.startsWith("extra."));
 const sourceFields=hasSourceFields ? JSON.parse(row.fields) : {};
 return columns.map(field=>{
  if(field==="ts")return '<span class="nowrap">'+esc(row.ts)+'</span>';
  const key=field.slice(6);
  const value=field.startsWith("extra.")
   ? (Object.hasOwn(sourceFields,key)?sourceFields[key]:undefined)
   : row[field];
  if(DEFAULT_COLUMNS.includes(field))return esc(String(value??"").slice(0,180));
  if(original?.fields.includes(field)){
   if(value===undefined)return '<span class="muted">—</span>';
   if(value==="")return '<span class="muted">(empty)</span>';
  }
  const scrollable=String(value??"").length>300;
  return '<div class="field-value"'+(scrollable?' tabindex="0" aria-label="'+esc(fieldTitle(field))+'"':'')+'>'+esc(value??"")+'</div>';
 });
}
function chooseColumns(){
 const selectedFields=new Set(visibleColumns());
 const originals=originalLayout()?.fields??[];
 const fields=[...originals,...result.fields.filter(field=>!originals.includes(field))];
 const options=fields.map(field=>'<label><input type="checkbox" name="column" value="'+esc(field)+'"'+
  (selectedFields.has(field)?' checked':'')+'><span>'+esc(fieldTitle(field))+'</span></label>').join("");
 show("Choose columns",'<form class="stack" id="columnPicker">'+
  '<label>Find a field<input type="search" id="columnSearch"></label>'+
  '<div class="column-options">'+options+'</div>'+
  '<div class="row"><button class="primary">Apply columns</button>'+btn("defaultColumns","Restore defaults")+'</div></form>');
 $("columnSearch").focus();
}
async function saveColumns(columns){
 const original=originalLayout();
 const source=original?result.sources[0]:null;
 const saved=await api("columns",{columns,source});
 if(original)original.columns=saved.columns;
 else state.columns=saved.columns;
 closeModal();
 draw();
 $("chooseColumns").focus();
}
function draw(){
 const r=result,g=!!spec.group;
 $("count").textContent=fmt(r.matched)+" matching records"+(g?" · "+fmt(r.total)+" groups":"");
 $("range").textContent=r.total?fmt(spec.offset+1)+"–"+fmt(spec.offset+r.rows.length)+" of "+fmt(r.total):"";
 const keys=g?["value","count","first","last"]:visibleColumns();
 const heads=keys.map(k=>{
  const sort=btn("sort",fieldTitle(k==="value"?spec.group:k)+(spec.sort===k?(spec.desc?" ↓":" ↑"):""),k,"flat");
  if(g)return sort;
  const label=esc("Group by "+fieldTitle(k));
  return '<div class="column-heading">'+sort+'<button type="button" class="group-column" data-do="groupColumn" data-v="'+esc(k)+'" aria-label="'+label+'" title="'+label+'">Group</button></div>';
 });
 if(!g)heads.unshift('<input type="checkbox" id="all" aria-label="Select this page">',"Inspect");
 const rows=r.rows.map((row,i)=>g?[btn("drill",row.value===null?"∅ Missing":row.value===""?"(empty)":row.value,i,"flat"),'<div class="frequency"><strong>'+fmt(row.count)+'</strong> '+(100*row.count/r.matched).toFixed(1)+'%<meter aria-label="Share of matching events" min="0" max="'+r.matched+'" value="'+row.count+'"></meter></div>',esc(row.first),esc(row.last)]:[
 '<input type="checkbox" data-id="'+row.id+'" aria-label="Select record '+row.id+'" '+(selected.has(row.id)?"checked":"")+'>',btn("inspect","#"+row.id,i,"flat"),...recordCells(row,keys) ]);
 $("table").innerHTML=rows.length?(g?'<p class="hint">Select a value to inspect its records. Percentages use all matching records.</p>':'')+table(heads,rows):'<p class="pad">'+(state.sources.length?"No records match. Try removing a filter.":"Link a folder and import records from Sources.")+'</p>';
 syncSelection()
}
function syncSelection(){if($("all")){const n=result.rows.filter(x=>selected.has(x.id)).length;$("all").checked=n===result.rows.length;$("all").indeterminate=n>0&&n<result.rows.length}buttons()}
function addFilter(field,op,value){spec.filters.push({field,op,value});return run()}
function groupBy(field){spec.group=field;spec.sort=field?"count":"ts";spec.desc=!!field;return run()}
function pinned(){return {...copy(spec),scopeAll:spec.scopeAll??!Array.isArray(spec.sources),sources:[...result.sources],offset:0}}
function load(q,latest=false){closeModal();spec={...fresh(),...copy(q)};if(latest){
 if(spec.scopeAll===false){
 const names=state.sources.filter(s=>spec.sources.includes(s.id)).map(s=>s.name);
 spec.sources=active().filter(s=>names.includes(s.name)).map(s=>s.id)
 }else delete spec.sources
 }tab("explore");message();return run()}
async function inspect(i){
 const {fields,...row}=result.rows[i];
 const layout=await sourceLayout(row.source_id);
 inspectedRecord={...row,fields:JSON.parse(fields),originalFields:new Set(layout.fields.map(key=>key.slice(6)))};
 inspectorOpen=true;
 renderInspector();
}
function renderInspector(){
 const current=inspectedRecord;
 const records=[...pinnedRecords.values()];
 if(current&&!pinnedRecords.has(current.id))records.push(current);
 const visible=inspectorOpen&&records.length>0;
 const toggle=$("showInspector");
 toggle.hidden=!records.length;
 toggle.textContent=pinnedRecords.size?"Record details · "+fmt(pinnedRecords.size)+" pinned":"Record details";
 toggle.setAttribute("aria-expanded",String(visible));
 $("exploreLayout").classList.toggle("with-inspector",visible);
 $("inspector").hidden=!visible;
 if(!visible){$("inspectorBody").replaceChildren();return}

 const headings=records.map(row=>{
  const pin=pinnedRecords.has(row.id);
  const action=btn(pin?"unpinRecord":"pinRecord",pin?"Unpin #"+row.id:"Pin #"+row.id,row.id,"compact");
  return '<th scope="col"><strong>#'+row.id+'</strong> <span class="record-source">'+esc(row.name)+'</span>'+
   '<div class="record-actions">'+action+'</div></th>';
 }).join("");
 const extra=[...new Set(records.flatMap(row=>Object.keys(row.fields)))];
 const comparisonRow=(label,values)=>{
  const display=values.map(value=>value===undefined?null:JSON.stringify(value));
  const differs=new Set(display).size>1;
  return '<tr'+(differs?' class="record-difference"':'')+'><th scope="row">'+esc(label)+'</th>'+
   values.map(value=>'<td>'+ (value===undefined?'<span class="muted">—</span>':
    value===""?'<span class="muted">(empty)</span>':esc(typeof value==="object"?JSON.stringify(value):value))+'</td>').join("")+'</tr>';
 };
 const core=["ts","kind","ip","actor","action","target","ref","source_id"];
 const rows=core.map(key=>comparisonRow(key==="source_id"?"Source version":title(key),records.map(row=>row[key]))).join("")+
  extra.map(key=>comparisonRow(records.some(row=>row.originalFields.has(key))?key:"extra."+key,
   records.map(row=>Object.hasOwn(row.fields,key)?row.fields[key]:undefined))).join("");
 const raw='<tr><th scope="row">Original record</th>'+records.map(row=>'<td><details><summary>Show original</summary>'+pre(row.raw)+'</details></td>').join("")+'</tr>';
 const tools=current?recordTools(current):"";
 $("inspectorBody").innerHTML='<div class="row inspector-tools">'+
  (pinnedRecords.size?btn("commitPinned","Add pinned to evidence", "", "compact"):"")+'</div>'+
  '<div class="record-scroll" tabindex="0" aria-label="Record comparison"><table class="record-compare">'+
  '<thead><tr><th scope="col">Field</th>'+headings+'</tr></thead><tbody>'+rows+raw+'</tbody></table></div>'+tools;
}
function recordTools(row){
 const choices=Object.keys(row.fields).map(key=>opt("extra."+key,key+" = "+String(row.fields[key]).slice(0,110)));
 const custom=choices.length?'<form id="fromRecord" class="row"><label class="grow">Source field<select name="key">'+choices.join("")+'</select></label>'+
  '<button>Filter to this value</button>'+btn("pivotField","Pivot by field")+'</form>':"";
 return '<div class="inspector-tools"><div class="row"><h3 class="grow">Use record #'+row.id+'</h3>'+
  btn("one","Add this record to evidence")+(row.ip?btn("ip","Filter on this IP"):"")+'</div>'+custom+'</div>';
}
function addInspectedEvidence(records){
 const sources=[...new Set(records.map(row=>row.source_id))];
 const ids=records.map(row=>row.id);
 const evidenceSpec={...fresh(),sources,scopeAll:false};
 if(ids.length===1)evidenceSpec.filters.push({field:"id",op:"eq",value:ids[0]});
 return editor(null,ids,evidenceSpec);
}
function code(reveal=false){
 const q=pinned(),hide=localStorage.getItem("practice")==="yes"&&!reveal;
 let html='<div class="row">'+btn("language","SQL","sql")+btn("language","Python","python")+btn("language","Explain","explain")+'<label><span><input type="checkbox" id="practice" '+(localStorage.getItem("practice")==="yes"?"checked":"")+'> Practice mode</span></label></div><p>Open this case database in VS Code.</p>'+pre(state.path);
 if(mode==="explain")html+='<h3>How the result is built</h3>'+dl({"File versions":q.sources.join(", "),"Search":q.search||"All records","Filters (all must match)":JSON.stringify(q.filters),"Group by":q.group||"None","Order":q.sort?q.sort+(q.desc?" descending":" ascending"):"Default","Matching events":result.matched,"Output rows":result.total})+'<p>A pivot counts matching records per value. Repeated events can describe the same underlying item. Inspect raw records before interpreting a count.</p>';
 else if(hide)html+='<p>Write your own query first. Compare record IDs or grouped counts when ready.</p>'+btn("reveal","Reveal "+mode);
 else html+=(mode==="python"?"<p>Download the script and run <code>python investigation.py</code> in VS Code. It reads this case, computes the result independently and checks every row against SQL.</p>":"<p>Open the database read-only in a SQLite extension and run this statement.</p>")+'<p>Runs against the pinned source versions across all pages. Checkbox selections do not change the query.</p><div class="row">'+btn("copy","Copy "+mode)+btn("download","Download ."+(mode==="sql"?"sql":"py"))+'</div>'+pre(result[mode]);
 show("Reproduce this view",html)
}
async function scan(){
 if(!state.folder)throw Error("Link a source folder first.");
 $("staging").hidden=true;message("Checking source files…");files=await api("scan");message();
 $("staging").hidden=false;$("staging").innerHTML='<div class="row"><h2 class="grow">Review files</h2>'+btn("import","Import selected","","primary")+'</div><p>Changed files create a new version. Missing files remain available in the case.</p><div class="scroll">'+table(["Import","File","Status","Bytes","Details / SHA-256"],files.map((f,i)=>[['new','changed'].includes(f.status)?'<input type="checkbox" name="file" value="'+i+'" checked aria-label="Import '+esc(f.name)+'">':"",esc(f.name),tag(f.status),fmt(f.size),esc(f.detail)+'<br><code>'+esc(f.hash)+'</code>']))+'</div>';
}
async function folder(path){renderState(await api("folder",{folder:path}));if(state.folder)await scan()}
function formName(action,t){show(t,'<form class="stack" id="'+action+'"><label>Name<input name="name" required autofocus autocomplete="off"></label><button class="primary">'+esc(t)+'</button></form>')}
function saved(){show("Saved queries",state.saved.map((s,i)=>'<article><h3>'+esc(s.name)+'</h3><div class="row">'+btn("loadSaved","Open pinned",i)+btn("latestSaved","Run on latest",i)+'</div></article>').join("")||"Save a query in Explore to return to its exact source versions.")}
function editor(old=null,ids=null,evidenceSpec=null){
 editing=old?{id:old.id,revision:old.revision}:{spec:evidenceSpec??pinned(),ids};
 const e=old||{};
 const scope=old?'The original records remain fixed. This edit creates a new revision.':ids?fmt(ids.length)+' selected records will be committed.':'All '+fmt(result.matched)+' matching records across every page will be committed, including the records behind any pivot.';
 show(old?"Revise "+old.id:"Add to evidence",'<p>'+scope+'</p><form class="stack" id="evidence"><label>Observation<textarea name="observed" required placeholder="What do the records show?">'+esc(e.observed)+'</textarea></label><label>Interpretation<textarea name="interpretation" placeholder="What do you infer, and why?">'+esc(e.interpretation)+'</textarea></label><div class="row"><label>Confidence in interpretation<select name="confidence">'+["Unrated","Low","Moderate","High"].map(x=>opt(x,x)).join("")+'</select></label><label class="grow">Analyst<input name="analyst" value="'+esc(e.analyst)+'" required></label></div><label>Notes<textarea name="notes" placeholder="Alternatives, limitations, related evidence IDs or reason for revision">'+esc(e.notes)+'</textarea></label><button class="primary">'+(old?"Save revision":"Commit to registry")+'</button></form>');
 document.querySelector('[name=confidence]').value=e.confidence||"Unrated"
}
const find=id=>state.evidence.find(e=>e.id===id);
function detail(e){return dl({"Revision":e.revision,"Recorded":e.created,"Analyst":e.analyst,"Observation":e.observed,"Interpretation":e.interpretation,"Confidence":e.confidence,"Notes":e.notes})}
function finding(id){
 const e=find(id);
 show(id+" · "+fmt(e.count)+" records",'<div class="row">'+btn("members","View committed records",id,"primary")+btn("original","Open original query",id)+btn("revise","Revise",id)+btn("history","History",id)+'</div>'+detail(e)+'<p>The original query shows the full matching set. Committed records preserve any narrower checkbox selection.</p><details><summary>Source manifest</summary>'+pre(JSON.stringify(e.manifest,null,2))+'</details><details><summary>Exact membership SQL</summary>'+pre(e.members_sql)+'</details><details><summary>Original view SQL</summary>'+pre(e.sql)+'</details>')
}
async function members(id,offset=0){
 const rows=await api("members",{id,offset}),n=find(id).count;
 show(id+" · Committed records",'<div class="row">'+btn("finding","Back to finding",id)+(offset?btn("members","Previous",id+" "+(offset-50)):"")+(offset+50<n?btn("members","Next",id+" "+(offset+50)):"")+' '+(offset+1)+'–'+(offset+rows.length)+' of '+fmt(n)+'</div>'+rows.map(r=>'<details><summary>#'+r.id+' · '+esc(r.name)+' · '+esc(r.ts)+' · '+esc(r.action)+'</summary>'+dl({Reference:r.ref,IP:r.ip,Actor:r.actor,Target:r.target})+pre(r.raw)+'</details>').join(""))
}
function csvCell(v){
 let s=typeof v==="object"&&v!==null?JSON.stringify(v):String(v??"");
 if(/^\s*[=+@-]|^[\r\n\t]/.test(s))s="'"+s;
 return '"'+s.replaceAll('"','""')+'"'
}
async function exportData(kind){
 if(kind==="json")return download(state.case+"-evidence.json",JSON.stringify(await api("export"),null,2),"application/json");
 const cols=["id","revision","created","analyst","observed","interpretation","confidence","notes","count","sources","ids","members_sql"],rows=(await Promise.all(state.evidence.map(e=>api("history",{id:e.id})))).flat();
 download(state.case+"-registry.csv","\uFEFF"+[cols.join(","),...rows.map(r=>cols.map(k=>csvCell(r[k])).join(","))].join("\r\n"),"text/csv")
}
async function click(a,v){
 switch(a){
 case "tab":return tab(v);
 case "logGuide":return show("Log field guide",$("logGuide").innerHTML);
 case "close":return closeModal();
 case "newCase":return formName("new","Create or open case");
 case "backup":return message("Backup saved to "+(await api("backup")).path);
 case "verify":{
 const report=await api("verify");
 const ok=report.database==="ok"&&!report.failed.length;
 show(ok?"Archive checks passed":"Review archive errors",dl({"Database integrity":report.database,"Archived files checked":report.checked,"SHA-256 mismatches":report.failed.join(", ")||"None"})+"<p>This checks stored copies against their import hashes. Scan the linked folder separately to detect changes on disk.</p>");return}
 case "browse":return folder("");
 case "scan":return scan();
 case "import":{
 const picks=Array.from(document.querySelectorAll('[name=file]:checked'),el=>files[+el.value]).map(({name,hash})=>({name,hash}));
 if(!picks.length)throw Error("Select at least one file.");
 message("Importing "+picks.length+" files…");
 const report=await api("import",{files:picks});await start(await api("state"));const imported=report.imported||[],errors=report.errors||[];
 show("Import report",'<p>'+fmt(imported.length)+' files imported or reactivated, '+fmt((report.skipped||[]).length)+' skipped, '+fmt(errors.length)+' errors. Explore shows active versions.</p>'+table(["File","Result","Details"],[...imported.map(f=>[esc(f.name),tag("Imported"),fmt(f.records)+" records"]),...errors.map(f=>[esc(f.name),"Error",esc(f.error)])])+'<details><summary>Full import details</summary>'+pre(JSON.stringify(report,null,2))+'</details>');return}
 case "reset":spec=fresh();$("value").value="";return run();
 case "chooseColumns":return chooseColumns();
 case "defaultColumns":return saveColumns(null);
 case "remove":spec.filters.splice(+v,1);return run();
 case "sort":spec.desc=spec.sort===v?!spec.desc:v==="count";spec.sort=v;spec.offset=0;return run(true);
 case "prev":case "next":spec.offset=Math.max(0,spec.offset+(a==="next"?1:-1)*spec.limit);return run(true);
 case "clearSelection":selected.clear();return draw();
 case "drill":{const k=spec.group;spec.group="";spec.sort="";spec.desc=false;return addFilter(k,"eq",result.rows[+v].value)}
 case "inspect":return inspect(+v);
 case "showInspector":inspectorOpen=!inspectorOpen;return renderInspector();
 case "hideInspector":inspectorOpen=false;renderInspector();$("showInspector").focus();return;
 case "pinRecord":
  if(inspectedRecord?.id===+v)pinnedRecords.set(+v,inspectedRecord);
  renderInspector();document.querySelector('[data-do="unpinRecord"][data-v="'+(+v)+'"]')?.focus();return;
 case "unpinRecord":
  pinnedRecords.delete(+v);renderInspector();
  (document.querySelector('[data-do="pinRecord"][data-v="'+(+v)+'"]')??$("showInspector")).focus();return;
 case "groupColumn":return groupBy(v);
 case "pivotField":return groupBy(document.querySelector("#fromRecord select").value);
 case "ip":return addFilter("ip","eq",inspectedRecord.ip);
 case "code":return code();
 case "language":mode=v;return code();
 case "reveal":return code(true);
 case "copy":await navigator.clipboard.writeText(result[mode]);$("title").textContent="Copied "+mode+" to clipboard";return;
 case "download":return download("investigation."+(mode==="sql"?"sql":"py"),result[mode]);
 case "save":return formName("saveQuery","Save query");
 case "saved":return saved();
 case "loadSaved":case "latestSaved":return load(state.saved[+v].spec,a==="latestSaved");
 case "one":return addInspectedEvidence([inspectedRecord]);
 case "commitPinned":return addInspectedEvidence([...pinnedRecords.values()]);
 case "commit":return editor(null,selected.size?[...selected]:null);
 case "finding":return finding(v);
 case "original":return load(find(v).spec);
 case "members":{const [id,n]=v.split(" ");return members(id,Number(n)||0)}
 case "revise":return editor(find(v));
 case "history":return show(v+" · Revision history",btn("finding","Back to finding",v)+(await api("history",{id:v})).map(e=>'<article>'+detail(e)+'</article>').join(""));
 case "export":return exportData(v);
 }
}
async function submit(form){
 const formData=new FormData(form),p=Object.fromEntries(formData);
 switch(form.id){
 case "columnPicker":{
 const columns=formData.getAll("column");
 if(!columns.length)throw Error("Select at least one column.");
 const unavailable=(savedColumns()??[]).filter(field=>!result.fields.includes(field));
 return saveColumns([...columns,...unavailable])}
 case "fromRecord":return addFilter(p.key,"eq",inspectedRecord.fields[p.key.slice(6)]);
 case "link":return folder($("folder").value);
 case "where":{const v=$("value").value;$("value").value="";return addFilter($("field").value,$("op").value,v)}
 case "new":{const s=await api("case",p);closeModal();return start(s)}
 case "saveQuery":{
 if(state.saved.some(s=>s.name===p.name.trim())&&!confirm("Replace this saved query?"))return;
 renderState(await api("save",{...p,spec:pinned()}));closeModal();message("Query saved with its current source versions.");return}
 case "evidence":{
 const revision=!!editing.id;renderState(await api(revision?"revise":"commit",{...editing,...p}));closeModal();tab("registry");message(revision?"Revision saved. Earlier assessments remain in History.":"Finding committed to the registry.");return}
 }
}
async function guard(fn){
 if(busy)return;
 busy=true;$("cases").disabled=true;$("notice").textContent="";
 try{await fn()}catch(e){fail(e)}finally{busy=false;$("cases").disabled=false;if(state)$("cases").value=state.case}
}
document.addEventListener("click",e=>{const b=e.target.closest("[data-do]");if(b)guard(()=>click(b.dataset.do,b.dataset.v))});
document.addEventListener("submit",e=>{e.preventDefault();guard(()=>submit(e.target))});
document.addEventListener("input",e=>{
 if(e.target.id!=="columnSearch")return;
 const search=e.target.value.trim().toLowerCase();
 for(const label of $("columnPicker").querySelectorAll(".column-options label")){
  label.hidden=!label.textContent.toLowerCase().includes(search);
 }
});
$("search").addEventListener("input",()=>{spec.search=$("search").value;clearTimeout(timer);invalidate();timer=setTimeout(()=>run().catch(fail),270)});
document.addEventListener("change",async e=>{
 const el=e.target;
 try{
 if(el.id==="cases")return await guard(async()=>{try{await start(await api("case",{name:el.value}))}finally{el.value=state.case}});
 if(el.id==="source"){delete spec.scopeAll;if(!el.value)delete spec.sources;else if(el.value!=="pin")spec.sources=[+el.value];return await run()}
 if(el.id==="columnView"){columnView=el.value;renderFieldOptions();return draw()}
 if(el.id==="group")return await groupBy(el.value);
 if(el.id==="practice"){localStorage.setItem("practice",el.checked?"yes":"no");return code()}
 if(el.id==="all"){for(const row of result.rows)el.checked?selected.add(row.id):selected.delete(row.id);return draw()}
 if(el.dataset.id){const id=+el.dataset.id;el.checked?selected.add(id):selected.delete(id);syncSelection()}
 }catch(err){fail(err)}
});
if(location.protocol==="file:"){
 document.body.innerHTML='<main class="wrap"><section class="panel accent"><div class="eyebrow">INVESTIGATION WORKBENCH</div><h1>Start the workbench from its folder</h1><p>This HTML file only displays the interface. The local Python service opens and saves your cases.</p><ol><li>Return to the folder containing this file.</li><li>Double-click <strong>Start Workbench.cmd</strong> (Windows may hide the .cmd extension).</li><li>Keep the command window open. Use the new browser tab whose address begins with <code>http://127.0.0.1</code>.</li></ol><p>For the exercise, open or create <strong>Harbor</strong>, then choose <strong>Sources → Scan folder → Import selected</strong>.</p></section></main>';
}else{
 api("state").then(start).catch(fail);
}
