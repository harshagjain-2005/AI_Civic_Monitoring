// Follow exact, camera-local AI frames during the first pass. Replay at 1×.
(() => {
  "use strict";
  const CG = window.CivicGuard = window.CivicGuard || {};
  const players = new Map(), failed = new WeakMap();
  const red = "#da1c24";

  function dispose(img) {
    const state = players.get(img);
    if (!state) return;
    players.delete(img);
    const {video,canvas,controller} = state;
    controller.abort();
    clearTimeout(state.retry);
    video.onerror = null;
    video.pause();
    video.removeAttribute("src");
    video.load();
    video.remove();
    canvas.remove();
    img.classList.remove("demo-replaced");
  }

  function caption(ctx, text, x, y, color, size=23, centered=false) {
    ctx.font = "bold "+size+"px Arial, sans-serif";
    const width=ctx.measureText(text).width+18, height=size+12;
    const transform=ctx.getTransform();
    x=Math.max(0,Math.min(ctx.canvas.width/transform.a-width,centered?x-width/2:x));
    y=Math.max(height,Math.min(ctx.canvas.height/transform.d,y));
    ctx.fillStyle=color;
    ctx.fillRect(x,y-height,width,height);
    ctx.fillStyle="white";
    ctx.fillText(text,x+9,y-8);
  }

  function draw(ctx, regions, row, w, h) {
    ctx.lineWidth=Math.max(2,w/640);
    for(const zone of regions){
      ctx.beginPath();
      zone.polygon.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));
      ctx.closePath();
      ctx.fillStyle=ctx.strokeStyle=zone.color;
      ctx.globalAlpha=.15;
      ctx.fill();
      ctx.globalAlpha=1;
      ctx.stroke();
      ctx.font="bold 22px Arial";
      ctx.fillText(zone.name,Math.min(...zone.polygon.map(p=>p[0])),
        Math.max(22,Math.min(...zone.polygon.map(p=>p[1]))-6));
    }
    if(!row)return;
    function box(rect,color,label) {
      if(!rect)return;
      const [x,y,r,b]=rect;
      ctx.strokeStyle=color;
      ctx.strokeRect(x,y,r-x,b-y);
      if(label)caption(ctx,label,x,y,color);
    }
    const trackId=o=>o.track==null?"":" #"+o.track;
    const actor=o=>(o.inside_label||o.label?.toUpperCase()||"")+trackId(o);
    for(const p of row.persons)box(p.bbox,p.verified?red:"#0dbe55",actor(p));
    for(const v of row.vehicles)box(v.bbox,v.verified?red:"#0b9dba",actor(v));
    for(const g of row.garbage)box(g.bbox,"#b2770a",g.conf_label+trackId(g)+" "+g.stage_label);
    row.banners.forEach(([text],i)=>caption(ctx,text,w/2,h*.15+i*Math.max(50,w*.04),red,Math.max(28,Math.round(w*.024)),true));
    const a=row.alert;
    if(a){
      ctx.lineWidth=Math.max(4,w/320);
      box(a.actor_bbox,red,"PERSON");
      box(a.bbox,"#c25518","GARBAGE");
      caption(ctx,"LITTERING DETECTED",w/2,h*.9,red,Math.round(w*.024),true);
      caption(ctx,"RECORDED / "+a.subtype.toUpperCase()+" / "+Math.round(a.confidence*100)+"% DETECTOR",
              w/2,h*.956,"#171626",Math.round(w*.014),true);
    }
  }

  function paint(state, time) {
    const {video,canvas,ctx,cam,track} = state;
    if(!video.videoWidth || video.readyState<2 || time<0)return;
    const p=cam.playback, index=Math.round(time*p.fps);
    const row=Math.abs(index-time*p.fps)<.1 && track?.frames[index];
    // Never put an older result on a newer picture. While waiting for the
    // next result retain the complete last composite, including its pixels.
    if(cam.is_ai && !row && state.drawn!=null)return;
    if(row && index===state.drawn)return;
    if(canvas.width!==video.videoWidth || canvas.height!==video.videoHeight){
      canvas.width=video.videoWidth;
      canvas.height=video.videoHeight;
    }
    ctx.resetTransform();
    ctx.clearRect(0,0,canvas.width,canvas.height);
    if(row)ctx.drawImage(video,0,0);
    ctx.setTransform(canvas.width/cam.width,0,0,canvas.height/cam.height,0,0);
    draw(ctx,track?.regions || [],row,cam.width,cam.height);
    if(cam.is_ai){
      const rate=video.playbackRate.toFixed(2).replace(/\.?0+$/,"");
      const label=!row?"AI starting…":state.replay?"AI REPLAY · 1×":"AI · "+rate+"×";
      caption(ctx,label,12,62,"rgba(12,18,29,.85)",Math.round(cam.width*.02));
    }
    state.drawn=row?index:null;
    canvas.dataset.frame=row?index:"";
    canvas.dataset.pts=row?time:"";
    canvas.dataset.phase=row?(state.replay?"replay":"progressive"):"preview";
    canvas.dataset.alert=row?.alert?.subtype||row?.banners[0]?.[0]||"";
  }

  function pace(state) {
    const {video,track,cam}=state;
    if(!cam.is_ai || !track || state.replay)return;
    const {fps,count}=cam.playback;
    const ahead=track.frames.length-1-Math.round(Math.max(0,state.last)*fps);
    const complete=track.frames.length===count;
    if(!complete && ahead<1){
      if(!video.paused)video.pause();
      return;
    }
    // Keep about two measured inference intervals of headroom. Only vary
    // the display clock. The file worker still sees every source frame.
    const target=Math.max(2,Math.ceil(.10*Math.min(fps,state.hz)));
    const rate=complete?1:Math.min(1,Math.max(.0625,state.hz/fps*
      Math.max(.65,1+.2*(ahead-target))));
    if(complete || Math.abs(video.playbackRate-rate)>.1*video.playbackRate)
      video.playbackRate=rate;
    if(video.paused && (complete || ahead>=target-1))video.play().catch(()=>{});
  }

  function frame(state,meta){
    if(players.get(state.img)!==state)return;
    const t=meta.mediaTime;
    if(t<state.last && state.track?.frames.length===state.cam.playback.count)state.replay=true;
    if(state.cam.is_ai || state.last<0 || t<state.last)paint(state,t);
    state.last=t;
    pace(state);
    state.video.requestVideoFrameCallback((now,next)=>frame(state,next));
  }

  function append(state,chunk){
    const {cam,track}=state;
    if(chunk.from!==track.frames.length || chunk.from+chunk.frames.length>cam.playback.count)
      throw Error("Non-contiguous AI frames");
    track.frames.push(...chunk.frames);
    const now=performance.now(), n=track.frames.length;
    if(!state.sample)state.sample={now,n};
    const elapsed=now-state.sample.now;
    if(elapsed>=250){
      const hz=(n-state.sample.n)*1000/elapsed;
      state.hz=state.measured ? .65*state.hz+.35*hz : hz;
      state.sample={now,n};
      state.measured=true;
    }
    if(state.last>=0 && state.video.paused)paint(state,state.last);
    pace(state);
  }

  async function metadata(state) {
    const {img,cam,base,controller}=state;
    if(state.loading || (state.track && (!cam.is_ai || state.track.frames.length===cam.playback.count)))return;
    state.loading=true;
    let retry=0;
    clearTimeout(state.retry);
    try {
      const from=state.track?.frames.length||0;
      const url=base("json")+(cam.is_ai?"&follow=1&from="+from:"");
      const r=await CG.csrfFetch(url,{signal:controller.signal,cache:"no-store"});
      if(!r.ok)throw Error("Playback metadata unavailable");
      const current=h=>players.get(img)===state && h.token===cam.playback.token &&
        h.revision===state.cam.zone_revision && h.count===cam.playback.count;
      if(!cam.is_ai){
        const track=await r.json();
        if(current(track)){
          state.track=track;
          paint(state,state.last);
        }
        return;
      }
      const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();
      let pending="", header=false;
      while(players.get(img)===state){
        const {done,value}=await reader.read();
        if(done)break;
        if(controller.signal.aborted)return;
        const lines=(pending+value).split("\n");
        pending=lines.pop();
        for(const line of lines){
          const chunk=JSON.parse(line);
          if(!header){
            if(!current(chunk)){await reader.cancel();throw Error("Playback changed");}
            state.track ||= {...chunk,frames:[]};
            header=true;
          }else append(state,chunk);
        }
      }
      if(!header || state.track.frames.length===from)retry=500;
    } catch(e){
      retry=500;
    } finally {
      state.loading=false;
      if(cam.is_ai && players.get(img)===state && state.track?.frames.length!==cam.playback.count)
        state.retry=setTimeout(()=>metadata(state),retry);
    }
  }

  function sync(img,cam){
    let state=players.get(img);
    const p=cam?.playback;
    if(!p || !cam.running || cam.status!=="LIVE" || document.hidden ||
       failed.get(img)===p.token || !HTMLVideoElement.prototype.requestVideoFrameCallback){
      dispose(img);
      return false;
    }
    if(!state || state.cam.playback.token!==p.token || state.cam.zone_revision!==cam.zone_revision ||
       state.cam.id!==cam.id || state.cam.is_ai!==cam.is_ai){
      dispose(img);
      const video=document.createElement("video"),canvas=document.createElement("canvas");
      video.className=canvas.className="demo-media";
      video.muted=video.defaultMuted=video.playsInline=video.loop=true;
      video.dataset.source=cam.id;
      video.setAttribute("aria-label",cam.name);
      const base=ext=>"/api/cameras/"+encodeURIComponent(cam.id)+"/playback."+ext+"?token="+p.token;
      state={img,cam,video,canvas,base,ctx:canvas.getContext("2d"),controller:new AbortController(),
        last:-1,hz:Math.min(p.fps,10),replay:cam.is_ai && p.ready};
      players.set(img,state);
      img.removeAttribute("src");
      img.classList.add("demo-replaced");
      img.after(video,canvas);
      const clock=img.parentElement.querySelector('[data-role="tile-ts"]');
      if(clock){
        clock.textContent="";
        video.ontimeupdate=()=>{
          if(players.get(img)===state)clock.textContent=video.currentTime.toFixed(1)+" s";
        };
      }
      video.onerror=()=>{
        if(players.get(img)!==state)return;
        failed.set(img,p.token);
        dispose(img);
        CG.refreshZoneWall?.();
      };
      video.onplaying=()=>{
        img.parentElement.querySelector('[data-role="tile-placeholder"]')?.classList.add("hidden");
      };
      video.requestVideoFrameCallback((now,m)=>frame(state,m));
      video.src=base("mp4")+(img.dataset.role==="tile-img"?"&wall=1":"");
      video.preload="auto";
      if(!cam.is_ai || state.replay)video.play().catch(()=>{if(players.get(img)===state)video.onerror?.()});
    }
    state.cam=cam;
    metadata(state);
    return true;
  }

  function snapshot(img){
    const state=players.get(img);
    if(!state || state.video.readyState<2)return false;
    const {video,canvas,cam}=state;
    const output=document.createElement("canvas");
    output.width=video.videoWidth;
    output.height=video.videoHeight;
    const ctx=output.getContext("2d");
    ctx.drawImage(video,0,0);
    ctx.drawImage(canvas,0,0);
    const link=document.createElement("a");
    link.download="snapshot_"+cam.id+"_"+Date.now()+".jpg";
    link.href=output.toDataURL("image/jpeg",.92);
    link.click();
    return true;
  }

  CG.demoPlayback={sync,dispose,snapshot,active:img=>players.has(img)};
  for(const event of ["pagehide","visibilitychange"]){
    window.addEventListener(event,()=>{
      if(document.hidden || event==="pagehide")for(const img of players.keys())dispose(img);
    });
  }
})();
