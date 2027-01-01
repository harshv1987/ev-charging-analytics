// Lightweight DOM/canvas simulation: checks JS logic, not browser rendering.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(process.argv[2],'utf8'),data=html.match(/<script id="data" type="application\/json">([\s\S]*?)<\/script>/)[1],code=html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
const ctx=new Proxy({}, {get:(o,k)=>()=>{},set:()=>true});
const elements={};
function el(id){return elements[id]??=( {id,value:'',innerHTML:'',textContent:'',clientWidth:600,clientHeight:270,style:{},dataset:{},attributes:{},append(){},setAttribute(k,v){this.attributes[k]=v},getContext(){return ctx},addEventListener(){}})}
el('data').textContent=data;el('threshold').value='5';
const pages=['overview','patterns','gap','quality'].map(id=>({...el(id+'-nav'),dataset:{page:id}}));
const metrics=['starts','energy_kwh'].map(id=>({...el(id+'-metric'),dataset:{metric:id}}));
const section=['overview','patterns','gap','quality'].map(el);
function all(s){if(s==='nav button')return pages;if(s==='[data-metric]')return metrics;if(s==='.section')return section;if(s==='#rank button')return [];return []}
const context={document:{querySelector:s=>el(s.slice(1)),querySelectorAll:all,createElement:s=>el(s+Math.random())},window:{devicePixelRatio:1,addEventListener(){}},setTimeout,clearTimeout,console};
vm.createContext(context);vm.runInContext(code,context);
assert(el('kpis').innerHTML.includes('47,731'));assert(el('kpis').innerHTML.includes('437,690.3'));assert(el('kpis').innerHTML.includes('134.8'));
el('year').value='2020';el('year').onchange();assert(el('kpis').innerHTML.includes('20,093'));el('reset').onclick();assert(el('kpis').innerHTML.includes('47,731'));
metrics[1].onclick();assert(el('monthCaption').textContent.includes('energy'));
pages[1].onclick();assert(el('patternKpis').innerHTML.includes('12:00–12:59'));pages[2].onclick();el('threshold').value='10';el('threshold').onchange();assert(el('gapStats').innerHTML.includes('Accommodating pairs'));
el('qualityYear').value='ALL';pages[3].onclick();assert(el('qualityTable').innerHTML.includes('258,823'));el('qualityYear').value='2019';el('qualityYear').onchange();assert(el('qualityTable').innerHTML.includes('47,731'));
console.log('PASS: data logic, default KPIs, year/reset, energy toggle, navigation, peak hour, threshold selection, coverage-year selection; simulated DOM/canvas only.');
