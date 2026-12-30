const fs=require("node:fs"),path=require("node:path");

exports.start=js=>js(`(()=>{
  const rec=window.playProbe={old:{},native:{},loops:{},start:Date.now()};
  const blobs=new WeakMap(), urls=new Map();
  const original=Response.prototype.blob,make=URL.createObjectURL,drop=URL.revokeObjectURL;
  Response.prototype.blob=async function(){
    const blob=await original.call(this);
    if(this.headers.has("X-Frame-Seq"))blobs.set(blob,Number(this.headers.get("X-Frame-Seq")));
    return blob;
  };
  URL.createObjectURL=function(blob){const u=make.call(URL,blob);urls.set(u,blobs.get(blob));return u};
  URL.revokeObjectURL=function(url){urls.delete(url);return drop.call(URL,url)};
  document.addEventListener('load',e=>{
    const img=e.target;
    if(!img.matches?.('[data-role="tile-img"]')||!urls.has(img.src))return;
    const id=img.closest(".wall-tile").dataset.cameraId,seq=urls.get(img.src);
    requestAnimationFrame(()=>{if(img.offsetWidth)(rec.old[id]??=[]).push([Date.now(),seq])});
  },true);
  const attached=new WeakSet();
  function attach(v){
    if(attached.has(v))return;
    attached.add(v);
    const id=v.dataset.source;
    const samples=rec.native[id]??=[];
    const key=performance.now();
    function tick(now,m){
      if(!v.isConnected)return;
      const c=v.nextElementSibling;
      const data=c?.dataset;
      const red=data?.alert;
      let pixels=0;
      if(red){
        const probe=document.createElement("canvas"),ctx=probe.getContext("2d");
        ctx.drawImage(c,0,0,200,100);
        const buf=ctx.getImageData(76,84,48,6).data;
        for(let j=0;j<buf.length;j+=4)if(buf[j]>150&&buf[j+1]<95&&buf[j+2]<95)pixels++;
      }
      const q=v.getVideoPlaybackQuality();
      samples.push([Date.now(),m.mediaTime,m.presentedFrames,m.expectedDisplayTime-m.presentationTime,
        1000*m.processingDuration,q.droppedVideoFrames,key,data?.frame||"",red||"",pixels,
        v.offsetWidth,now-m.expectedDisplayTime]);
      v.requestVideoFrameCallback(tick);
    }
    v.requestVideoFrameCallback(tick);
  }
  window.inspectVideos=()=>document.querySelectorAll('.wall-tile video.demo-media').forEach(attach);
  window.inspectVideos();
  window.playTimer=setInterval(window.inspectVideos,150);
  return true;
})()`);
exports.mark=js=>js("playProbe.mark=Date.now()");
exports.finish=async({js,sleep,shot,out,a,b,read,until})=>{
  const baseline=process.argv.includes("--baseline");
  if(baseline){
    while(await js("Date.now()-playProbe.mark<110000"))await sleep(1500);
  }else{
    const seen=new Set();
    for(let n=0;n<300;n++){
      const state=await js(`Object.fromEntries(Object.entries(playProbe.native).map(([id,rows])=>{
        const current=rows.at(-1);
        const overlay=rows.filter(r=>r[6]===current?.[6] && r[7]!=="");
        return [id,{red:current?.[9],frames:overlay.length,pass:overlay.some((r,i)=>i&&r[1]<overlay[i-1][1])}];
      }))`);
      for(const id of [a,b])if(state[id]?.red>80&&!seen.has(id)){
        seen.add(id);
        await shot(id+"-replay");
      }
      if(n%40===0)console.log("REPLAY",state[a],state[b]);
      if([a,b].every(id=>state[id]?.pass))break;
      await sleep(250);
    }
  }
  await js("clearInterval(playTimer);true");
  fs.writeFileSync(path.join(out,"display.json"), JSON.stringify(await js("playProbe")));
  await shot("playback");
  if(baseline)return;
  const timelines=await js(`Promise.all([...document.querySelectorAll('.wall-tile video.demo-media')].map(async v=>{
    const r=await fetch(v.src.replace('playback.mp4','playback.json'));
    const doc=await r.json();
    return {id:v.dataset.source,frames:doc.frames.length,ready:doc.ready,
      alerts:doc.frames.flatMap((f,i)=>f.alert?[i]:[]),width:v.videoWidth,duration:v.duration};
  }))`);
  fs.writeFileSync(path.join(out,"timelines.json"),JSON.stringify(timelines));
  if(process.argv.includes("--views")){
    await js(`slotButton('${a}').closest('.wall-tile').querySelector('[data-action="expand"]').click();true`);
    await until("q('.wall-expand-stage video')?.videoWidth>0");
    await sleep(1700);
    const expand=await js("[q('.wall-expand-stage video').videoWidth,q('.wall-expand-stage video').currentTime]");
    await shot("expand");
    await js("q('[data-close-modal=expand]').click();true");
    await js(`CivicGuard.openCameraInLive('${b}');true`);
    await until("q('#live-viewport-container video')?.videoWidth>0");
    await sleep(2400);
    const live=await js("[q('#live-viewport-container video').videoWidth,q('#live-viewport-container video').currentTime]");
    await shot("live");
    fs.writeFileSync(path.join(out,"views.json"),JSON.stringify({expand,live}));
  }
};
