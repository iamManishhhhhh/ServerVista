const el = id => document.getElementById(id);
let active=false, timer=null, rows=[], generation=0, chart=null;
if (typeof Chart !== 'undefined') {
  chart=new Chart(el('chart'),{type:'line',data:{labels:[],datasets:[
    {label:'CPU %',data:[],borderColor:'#31f56c',pointRadius:0},
  ]},options:{responsive:true,maintainAspectRatio:false,animation:false,
    scales:{x:{ticks:{color:'#9ab6a0',maxTicksLimit:6}},y:{beginAtZero:true,ticks:{color:'#9ab6a0'}}}}});
}
function redraw(){
  if(chart){chart.data.labels=rows.map(r=>new Date(r.timestamp).toLocaleTimeString());chart.data.datasets[0].data=rows.map(r=>r.cpu_percent);chart.update();}
  el('chart-note').textContent=rows.length ? rows.length+' session samples · CPU %' : 'Enable monitoring to begin.';
}
function stop(){
  active=false;generation++;clearTimeout(timer);el('toggle').textContent='Enable monitoring';el('status').textContent='Monitoring off';
}
async function sample(g){
  if(!active || g!==generation)return;
  try{
    const response=await fetch('/api/snapshot',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({consent:true})});
    if(!response.ok)throw Error('Snapshot unavailable');
    const r=await response.json();
    if(!active || g!==generation)return;
    rows.push(r);if(rows.length>180)rows.shift();
    const val=(v,unit)=>v==null?'N/A':v+unit;
    el('cpu').textContent=val(r.cpu_percent,'%');el('memory').textContent=val(r.memory_mb,' MB');
    el('uptime').textContent=val(r.uptime_seconds,' s');el('duration').textContent=val(r.sample_ms,' ms');
    el('status').textContent='Sampling · 15s';redraw();
  }catch(e){if(active && g===generation)el('status').textContent='Request failed · retrying';}
  if(active && g===generation)timer=setTimeout(()=>sample(g),15000);
}
el('toggle').onclick=()=>{if(active){stop();return;}active=true;generation++;el('toggle').textContent='Pause monitoring';sample(generation);};
el('clear').onclick=()=>{rows=[];redraw();};
el('export').onclick=()=>{
  if(!rows.length){el('status').textContent='No samples to export';return;}
  const csv=['timestamp_utc,cpu_percent,memory_mb,uptime_seconds,sample_ms',...rows.map(r=>[new Date(r.timestamp).toISOString(),r.cpu_percent,r.memory_mb,r.uptime_seconds,r.sample_ms].join(','))].join('\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));const a=document.createElement('a');a.href=url;a.download='servervista-session.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
el('rain').onclick=()=>{const c=el('matrix-bg');c.classList.toggle('hidden');};
redraw();
