// Measure the real canvas, UI notifications and native player with the machine clock.
const fs=require('node:fs'),path=require('node:path');
const baseline=process.argv.includes("--baseline");
exports.install=js=>js(`(()=>{
  window.metrics={};
  const ctx=CanvasRenderingContext2D.prototype;
  const orig=ctx.drawImage,box=ctx.strokeRect,fill=ctx.fillText;
  const row=c=>metrics[c.canvas.previousElementSibling?.dataset?.source];
  ctx.drawImage=function(img,...args){
    const m=row(this);
    if(m&&img.tagName==="VIDEO"){
      const c=this.canvas;
      queueMicrotask(()=>m.frames.push([Date.now(),c.dataset.frame,c.dataset.pts,c.dataset.phase]));
    }
    return orig.call(this,img,...args);
  };
  ctx.strokeRect=function(...args){
    const m=row(this);
    if(m&&!m.firstBox)m.firstBox=Date.now();
    return box.apply(this,args);
  };
  ctx.fillText=function(str,...args){
    const m=row(this);
    if(m&&str.endsWith(" DETECTED")&&!m.alert)m.alert=Date.now();
    return fill.call(this,str,...args);
  };
  const toast=CivicGuard.showToast;
  CivicGuard.showToast=function(event){
    const m=metrics[event.camera_id];
    if(m)m.toasts.push([Date.now(),event.incident_id]);
    return toast(event);
  };
  const rv=HTMLVideoElement.prototype.requestVideoFrameCallback;
  HTMLVideoElement.prototype.requestVideoFrameCallback=function(cb){
    return rv.call(this,(now,data)=>{
      const m=metrics[this.dataset.source];
      if(m)m.native.push([Date.now(),data.mediaTime,this.playbackRate]);
      cb(now,data);
    });
  };
  return true
})()`);
exports.start=(js,id)=>js("metrics['"+id+"']={start:Date.now(),frames:[],native:[],toasts:[]};true");
// Exercise the wall's actual Enable AI buttons and inspect an in-progress clip.
exports.toast=async({js,pair,out,assert,api,until,click,sleep,shot})=>{
  for(const id of pair){
    const btn='.wall-tile[data-camera-id="'+id+'"] [data-action="toggle-ai"]';
    await until("q("+JSON.stringify(btn)+")");
    await exports.start(js,id);
    await click(btn);
    await until("q("+JSON.stringify(btn)+").getAttribute('aria-pressed')==='true'");
  }
  await until("Object.values(metrics).every(m=>m.firstBox)");
  await shot("progressive");
  for(let i=0;i<300 && !await js("q('.toast[data-incident]')!==null");i++)await sleep(150);
  const uid=await js("q('.toast[data-incident]').dataset.incident");
  await shot("toast");
  await click(".toast[data-incident] .toast-link");
  await until("q('#inc-detail').open && q('#inc-detail').textContent.includes('"+uid+"')");
  console.log("Toast opened",uid,(await api("incidents/"+uid)).state);
  await until("q('#inc-detail [data-role=clip]')");
  await click("#inc-detail [data-role=clip]");
  await until("q('#inc-screen video')?.currentTime>0.05");
  await click("#inc-close");
  for(let i=0;i<420 && !await js("Object.values(metrics).every(m=>m.alert)");i++)await sleep(150);
  await shot("verified");
  await click("#notif-bell");
  await shot("bell");
  assert.ok(await js("q('#notif-popover.open').getBoundingClientRect().bottom <= q('#toast-stack').getBoundingClientRect().top"));
  await click("#notif-bell");
  const {frames}=await api("stage2-progress");
  for(let i=0;i<160;i++){
    const {stats}=await api("stage2-progress");
    if(pair.every(id=>stats[id]?.calls>=frames[id]))break;
    await sleep(250);
  }
  await exports.end({js,pair,pass:1,out,assert,api,until,click});
  assert.ok(await js("Object.values(metrics).every(m=>m.firstBox && m.alert)"));
  assert.equal((await api("incidents")).total,pair.length);
  for(const id of pair)await api("cameras/"+id+"/stop",{});
  console.log("PASS toast");
};
exports.end=async({js,pair,pass,out,assert,api,until,click})=>{
  const read=()=>js("Object.fromEntries("+JSON.stringify(pair)+".map(k=>[k,metrics[k]]))");
  const rows=await read();
  const badge=await js("q('#notif-badge').textContent");
  const items=(await api("incidents")).items;
  fs.writeFileSync(path.join(out,"progress-"+pass+"-"+pair[0]+".json"),JSON.stringify({rows,badge,items:items.map(x=>[x.id,x.source,x.created])}));
  for(const id of pair){
    const d=rows[id];
    console.log("DISPLAY",id,d.firstBox-d.start,d.alert-d.start,d.toasts,badge);
    if(!baseline){
      const item=items.find(r=>r.source===id);
      assert.equal(d.toasts.length,1);
      assert.equal(d.toasts[0][1],item.id);
      assert.equal(+badge,items.length);
      await click("#notif-bell");
      await until("q('#notif-popover.open')");
      await click('[data-notif-incident="'+item.id+'"]');
      await until("q('#inc-detail').open && q('#inc-detail').textContent.includes('"+item.id+"')");
      await click("#inc-close");
    }
  }
};
