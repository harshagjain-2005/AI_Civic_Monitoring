// Only invoked by the disposable, file-only evidence_browser.py sandbox.
const fs=require("node:fs"),path=require("node:path");
module.exports=async function({api,js,until,sleep,shot,click,assert,out}){
  const read=()=>api("stage2-progress");
  const {groups,frames}=await read();
  const ids=groups.garbage_throwing;
  const report=[];
  await until("q('#inc-manage') && !q('#inc-manage').hidden");
  for(const id of ids)await api("cameras/"+id+"/stop",{});
  async function run(name,passes,who=ids){
    const start=(await read()).stats;
    for(const id of who)assert.ok((await api("cameras/"+id+"/ai",{enabled:true})).ok);
    let ready=false;
    for(let i=0;i<180;i++){
      await sleep(1000);
      const {stats}=await read();
      if(who.every(id=>stats[id]?.calls >= (start[id]?.calls||0)+passes*frames[id])){
        ready=true;
        break;
      }
    }
    for(const id of who)assert.ok((await api("cameras/"+id+"/stop",{})).ok);
    const {stats}=await read();
    console.log(name,stats);
    assert.ok(ready);
    let data;
    for(let i=0;i<50;i++){
      data=await api("incidents");
      if(data.items.every(r=>!["pending","processing"].includes(r.state)))break;
      await sleep(600);
    }
    const rows=data.items.map(r=>({id:r.id,source:r.source,review:r.review,state:r.state,assets:r.assets.length}));
    console.log(rows);
    report.push({name,rows,stats});
    fs.writeFileSync(path.join(out,"deletion.json"), JSON.stringify(report,null,2));
    assert.deepEqual(rows.map(r=>r.source).sort(),ids.slice().sort());
    for(const row of data.items){
      assert.equal(row.state,"available");
      assert.equal(row.review,"ai_detected");
      for(const role of ["original","annotated","clip"])assert.ok(row.assets.some(a=>a.role===role&&a.valid));
    }
    await click("#inc-refresh");
    await until("qa('#inc-grid input[data-demo]').length===2");
    await shot(name);
    return rows;
  }
  const first=await run("loops",2);
  await js("window.confirm=()=>true;window.prompt=()=>null;true");
  await click("#inc-reset");
  assert.equal((await api("incidents")).total,2);
  await js("window.prompt=()=>'RESET DEMO';true");
  await click("#inc-reset");
  await until("q('#inc-result').textContent.includes('Deleted 2') && !qa('.inc-card').length");
  assert.equal((await api("incidents")).total,0);
  for(const r of first){
    assert.ok(!fs.existsSync(path.join(out,"evidence","incidents",r.id)));
    assert.equal(await js("fetch('/api/incidents/"+r.id+"/assets/clip').then(r=>r.status)"),404);
  }
  await shot("reset");
  const second=await run("fresh",1);
  assert.ok(second.every(r=>!first.some(x=>x.id===r.id)));
  const short=ids.slice().sort((a,b)=>frames[a]-frames[b])[0];
  const single=second.find(r=>r.source===short);
  await click('[data-id="'+single.id+'"].inc-card');
  await until("q('#inc-detail .inc-delete')");
  await click("#inc-detail .inc-delete");
  await until("q('#inc-result').textContent.includes('Deleted 1') && qa('.inc-card').length===1");
  assert.ok(!fs.existsSync(path.join(out,"evidence","incidents",single.id)));
  const next=await run("single",1,[short]);
  assert.ok(next.some(r=>r.source===short&&r.id!==single.id));
  assert.ok(next.some(r=>r.source!==short&&second.some(s=>s.id===r.id)));
  await click("#inc-all");
  await click("#inc-delete");
  await until("q('#inc-result').textContent.includes('Deleted 2') && !qa('.inc-card').length");
  assert.equal((await api("incidents")).total,0);
  const final=await run("bulk",1);
  assert.ok(final.every(r=>!next.some(x=>x.id===r.id)));
  console.log("PASS demo deletion");
};
