// Exercise the normal dashboard with a disposable six-file registry and admin.
const fs=require("node:fs"),path=require("node:path");
module.exports=async function({api,js,until,sleep,shot,init,assert,mode,out}){
  const read=()=>api("stage2-progress");
  const {groups,frames}=await read();
  const full=mode==="mixed" && process.argv.includes("--full");
  const index=full?1:0;
  const [a,b]=groups.garbage_throwing.slice(index),t=groups.trespassing[index],p=groups.no_parking[index];
  const checks=[];
  const save=()=>fs.writeFileSync(path.join(out,"wall.json"),JSON.stringify(checks,null,2));
  async function waitFor(test,seconds=40){
    const end=Date.now()+seconds*1000;
    let data;
    do {
      try { data=await read(); }
      catch(e) {
        if(!String(e).includes("Failed to fetch")) throw e;
        console.log("Retrying dashboard progress GET");
        await sleep(1000);
        continue;
      }
      if(test(data))return data;
      await sleep(900);
    }while(Date.now()<end);
    throw Error("Wall timeout "+JSON.stringify(data));
  }
  await js(`location.hash='dashboard';window.slotButton=id=>qa('.wall-tile').find(
    t=>t.querySelector('[data-role="tile-picker"]').value===id)?.querySelector('[data-action="toggle-ai"]');true`);
  await until("q('#dashboard').classList.contains('active')");
  await waitFor(d=>d.wall.filter(c=>c.running&&c.is_preview).length===6);
  const playback=process.argv.includes("--playback")?require("./playback.cjs"):null;
  if(playback)await playback.start(js);
  async function toggle(id,on){
    const btn="slotButton("+JSON.stringify(id)+")";
    await until(btn+"?.getAttribute('aria-pressed')==='"+!on+"'");
    await js(btn+".click();true");
    await until(btn+"?.getAttribute('aria-pressed')==='"+on+"'");
  }
  async function pair(ids,tag){
    const start=await read();
    const live=await waitFor(d=>ids.every(id=>d.wall.some(c=>c.id===id&&c.ai_state==="active"&&
      c.ai_completed>=start.wall.find(v=>v.id===id).ai_completed+(full?frames[id]:15))),full?230:90);
    assert.equal(live.wall.filter(c=>c.running&&c.is_preview).length,4);
    assert.deepEqual(live.wall.filter(c=>c.is_ai).map(c=>c.id).sort(),ids.slice().sort());
    checks.push({tag,...live});save();
    console.log(tag,live.stats);
    await shot(tag);
  }
  await toggle(a,true);
  await toggle(mode==="slots"?b:t,true);
  await pair(mode==="slots"?[a,b]:[a,t],"pair");
  if(playback)await playback.mark(js);
  const refused=await api("cameras/"+p+"/ai",{enabled:true});
  assert.ok(!refused.ok && refused.active_ai_ids.length===2);
  checks.push({thirdRefused:true});save();
  if(mode==="mixed"){
    for(const [id,old,peer] of [[p,a,t],[a,t,p]]){
      const result=await api("cameras/"+id+"/ai",{enabled:true,swap_camera_id:old});
      assert.ok(result.ok,JSON.stringify(result));
      await pair([id,peer],id);
    }
    await toggle(a,false);
    await toggle(p,false);
    await waitFor(d=>d.wall.every(c=>c.is_preview));
    checks.push({incidents:(await api("incidents")).items.map(r=>[r.id,r.source,r.state,r.review,r.scope])});
    checks.push({deactivated:true});save();
    console.log("PASS mixed");
    return;
  }
  const seen=new Set(),captures=[];
  async function captureAlert(id){
    // Confirm that a worker alert has reached the browser's snapshot tile.
    for(let i=0;i<15;i++){
      const red=await js(`(()=>{
        const tile=slotButton(${JSON.stringify(id)}).closest('.wall-tile');
        const feed=tile.querySelector("canvas.demo-media")||tile.querySelector('[data-role="tile-img"]');
        if(!feed.width)return 0;
        const cv=document.createElement('canvas'), ctx=cv.getContext('2d');
        ctx.drawImage(feed,0,0,200,100);
        const data=ctx.getImageData(76,84,48,6).data;
        let n=0;
        for(let k=0;k<data.length;k+=4)if(data[k]>150 && data[k+1]<95 && data[k+2]<95)n++;
        return n;
      })()`);
      if(red>80){
        checks.push({tileAlert:id,red});save();
        await shot(id+"-alert");
        return;
      }
      await sleep(150);
    }
  }
  const both=await waitFor(asyncCheck,540);
  if(playback)await playback.finish({js,sleep,shot,out,a,b,read,until});
  function asyncCheck(d){
    for(const id of [a,b]){
      if(d.stats[id]?.alert && !seen.has(id)){
        seen.add(id);
        console.log("ALERT",id,d.stats[id]);
        // Capture before the next polling cycle.
        if(!playback || process.argv.includes("--baseline"))captures.push(captureAlert(id));
      }
    }
    return [a,b].every(id=>d.stats[id]?.loops);
  }
  await Promise.all(captures);
  checks.push({tag:"complete",...both});save();
  for(const id of [a,b])assert.ok((await api("cameras/"+id+"/stop",{})).ok);
  for(let i=0;i<150;i++){
    if((await api("incidents")).items.every(r=>!["pending","processing"].includes(r.state)))break;
    await sleep(500);
  }
  const rows=(await api("incidents?review=ai_detected")).items;
  checks.push({published:rows.map(r=>[r.id,r.source,r.state,r.review,r.scope])});save();
  console.log("Published",checks.at(-1));
  await init();
};
