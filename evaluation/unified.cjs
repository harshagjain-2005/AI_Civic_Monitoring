// Run via evaluation.evidence_browser with an empty isolated six-file registry.
const fs=require("node:fs"),path=require("node:path");
module.exports=async function({api,js,until,sleep,shot,click,assert,out}){
  const read=()=>api("stage2-progress");
  const {groups,frames}=await read();
  const report=[];
  const save=()=>fs.writeFileSync(path.join(out,"unified.json"),JSON.stringify(report,null,2));
  async function page(name){
    await js("location.hash="+JSON.stringify(name)+";true");
    await until("q('#"+name+"').classList.contains('active')");
  }
  await page("dashboard");
  const measure=process.argv.includes("--progressive")?require("./progressive.cjs"):null;
  if(measure)await measure.install(js);
  if(measure && process.argv.includes("--toast"))
    return measure.toast({js,pair:groups.garbage_throwing,out,assert,api,until,click,sleep,shot});
  await js(`window.drawn={};window.confirm=()=>true;window.prompt=()=>"RESET DEMO";
    const fill=CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText=function(str,...args){
      const id=this.canvas.previousElementSibling?.dataset?.source;
      if(id && str.endsWith(" DETECTED"))window.drawn[id]=str;
      return fill.call(this,str,...args);
    };true`);
  async function run(pass){
    await page("dashboard");
    for(const cat of ["no_parking","trespassing","garbage_throwing"]){
      const pair=groups[cat], before=(await read()).stats;
      for(const id of pair){
        await api("cameras/"+id+"/stop",{});
        if(measure)await measure.start(js,id);
        const a=await api("cameras/"+id+"/ai",{enabled:true});
        assert.ok(a.ok,JSON.stringify(a.error));
      }
      console.log("START",pass,cat);
      let stats,drawn;
      const start=Date.now();
      do{
        await sleep(1200);
        stats=(await read()).stats;
        drawn=await js("window.drawn");
        if(pair.every(id=>stats[id]?.calls >= (before[id]?.calls||0)+frames[id]*(pass===1?2:1)
             && (pass===2 || drawn[id] || stats[id]?.calls>=frames[id]*2.5)))break;
      }while(Date.now()-start<(measure?300000:210000));
      if(measure)await measure.end({js,pair,pass,out,assert,api,until,click});
      for(const id of pair)await api("cameras/"+id+"/stop",{});
      for(let n=0;n<65;n++){
        if(!(await api("incidents")).items.some(r=>["pending","processing"].includes(r.state)))break;
        await sleep(500);
      }
      const data=await api("incidents");
      const rows=data.items.filter(r=>pair.includes(r.source)).map(r=>({
        source:r.source,id:r.id,review:r.review,category:r.category,status:r.state,error:r.error,
        roles:r.assets.filter(a=>a.valid).map(a=>a.role),start:r.start,confirmed:r.confirmed,model:r.meta.model,
        tracked:r.meta.track_id,confidence:r.meta.confidence,rule:r.meta.verification
      }));
      console.log("RESULT",pass,cat,JSON.stringify(rows),drawn);
      report.push({pass,cat,rows,drawn,stats});save();
      assert.deepEqual(rows.map(r=>r.source).sort(),pair.slice().sort());
      for(const id of pair){
        assert.ok(stats[id].calls >= (before[id]?.calls||0)+frames[id]*(pass===1?2:1));
        if(pass===1){
          assert.equal(stats[id].first_alert_pass,1);
          assert.ok(drawn[id],"Missing visible indication for "+id);
        }
      }
    }
    await page("violations");
    await until("q('#demo-history .demo-entry')");
    await sleep(1800);
    await shot("violations"+pass);
    const history=await js("qa('#demo-history .demo-entry').map(x=>x.dataset.incident)");
    const rows=(await api("incidents")).items;
    console.log("history",history);
    await page("evidence");
    await click("#inc-refresh");
    await until("qa('.inc-card').length==="+rows.length);
    await shot("dossier"+pass);
    assert.equal(rows.length,6);
    assert.equal(new Set(rows.map(r=>r.source)).size,6);
    for(const r of rows){
      assert.ok(history.includes(r.id));
      assert.equal(r.review,"ai_detected");
      assert.equal(r.state,"available");
      for(const role of ["original","annotated","clip"])assert.ok(r.assets.some(a=>a.role===role&&a.valid));
      await click('.inc-card[data-id="'+r.id+'"]');
      await until("q('#inc-detail [data-role=clip]')");
      await click('#inc-detail [data-role=clip]');
      await until("q('#inc-screen video')?.currentTime>0.05");
      await click("#inc-close");
    }
    return rows;
  }
  const first=await run(1);
  if(process.argv.includes("--baseline"))return;
  await click('.inc-card[data-id="'+first.find(x=>x.category==="garbage").id+'"]');
  await until("q('#inc-detail .inc-delete')");
  await click("#inc-detail .inc-delete");
  await until("qa('.inc-card').length===5");
  await click('[data-incident-category="noparking"]');
  await until("qa('.inc-card').length===2 && !q('#inc-category').hidden");
  await click("#inc-category");
  await until("qa('.inc-card').length===0");
  assert.equal((await api("incidents")).total,3);
  await click('[data-incident-category=""]');
  await until("qa('.inc-card').length===3");
  for(const row of first.filter(x=>x.category==="trespassing"))await click('[data-demo="'+row.id+'"]');
  await click("#inc-delete");
  await until("qa('.inc-card').length===1");
  await click("#inc-reset");
  await until("qa('.inc-card').length===0 && !q('#inc-reset').disabled");
  assert.equal((await api("incidents")).total,0);
  for(const row of first)assert.ok(!fs.existsSync(path.join(out,"evidence","incidents",row.id)));
  await shot("cleared");
  console.log("PASS deletion");
  if(measure)await until("q('#notif-badge').textContent==='0'");
  const second=await run(2);
  assert.ok(second.every(r=>!first.some(x=>x.id===r.id)));
  console.log("PASS unified");
};
