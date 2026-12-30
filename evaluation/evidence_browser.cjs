const {spawn}=require("node:child_process");
const fs=require("node:fs");
const pass=fs.readFileSync(0,"utf8");
const [port,dir,out,mode,user]=process.argv.slice(2);
const path=require("node:path");
const chrome=process.env.CHROME_PATH || (process.platform==="win32"
 ? path.join(process.env.ProgramFiles,"Google","Chrome","Application","chrome.exe")
 : "google-chrome");
const browser=spawn(chrome,[
 "--window-size=1500,930","--headless=new","--no-first-run","--disable-background-networking","--disable-sync","--disable-extensions",
 "--disable-gpu","--remote-debugging-port=0","--user-data-dir="+dir,"about:blank"
],{windowsHide:true,stdio:'ignore'});
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let ws,seq=0,pending=new Map();
function cmd(method,params={}) {
 return new Promise((res,rej)=>{
  pending.set(++seq,{res,rej});
  ws.send(JSON.stringify({id:seq,method,params}));
 });
}
async function js(expression){
 const r=await cmd('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true});
 if(r.exceptionDetails) throw Error(r.exceptionDetails.exception.description);
 return r.result.value;
}
async function until(expression) {
 for(let i=0;i<160;i++){
   if(await js(expression).catch(()=>false))return;
   await sleep(150);
 }
 console.log('DETAIL',await js("[location.pathname,document.querySelector('#inc-detail')?.open,document.querySelector('#inc-message')?.textContent,document.querySelector('#inc-error')?.textContent]"));throw Error('Timed out '+expression);
}
(async()=>{
 for(let i=0;i<100 && !fs.existsSync(dir+'/DevToolsActivePort');i++)await sleep(150);
 const dev=fs.readFileSync(dir+'/DevToolsActivePort','utf8').split(/\s/)[0];
 const pages=await (await fetch('http://127.0.0.1:'+dev+'/json/list')).json();
 ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
 await new Promise(r=>ws.onopen=r);
 ws.onmessage=e=>{
  const msg=JSON.parse(e.data);
  if(msg.method==='Runtime.exceptionThrown')console.log('page error',msg.params.exceptionDetails.exception.description);
  if(pending.has(msg.id)){
   const p=pending.get(msg.id);pending.delete(msg.id);
   if(msg.error)p.rej(msg.error);else p.res(msg.result);
  }
 };
 await cmd('Runtime.enable');
 await cmd('Emulation.setDeviceMetricsOverride',{width:1500,height:930,deviceScaleFactor:1,mobile:false});
 await cmd('Page.navigate',{url:'http://127.0.0.1:'+port+'/login?next=/'});
 await until("document.querySelector('#login-password')");
 await js("document.querySelector('#login-username').value='"+user+"';document.querySelector('#login-password').value="+JSON.stringify(pass)+";document.querySelector('#login-form').requestSubmit();true");
 await until("document.querySelector('#demo-video-select')");
 const assert=require('node:assert/strict');
 const shot=async name=>{
   await sleep(300);
   const {data}=await cmd("Page.captureScreenshot",{format:"png"});
   fs.writeFileSync(path.join(out,mode+"-"+name+".png"),Buffer.from(data,"base64"));
 };
 const init=async()=>{
   await until("window.CivicGuard && document.querySelector('#inc-grid')");
   await js("location.hash='evidence';window.q=s=>document.querySelector(s);window.qa=s=>[...document.querySelectorAll(s)];true");
   await until("q('#evidence').classList.contains('active')");
 };
 await init();
 const api=(route,payload)=>js("CivicGuard.csrfFetch('/api/"+route+"',"+JSON.stringify(payload===undefined?{}:
   {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)})+").then(r=>r.json())");
 const click=selector=>js("q("+JSON.stringify(selector)+").click();true");
 const dataset=await api("incidents");
 if(mode==="slots" && process.argv.includes("--unified")){
   assert.equal(dataset.total,0);
   return await require("./unified.cjs")({api,js,until,sleep,shot,click,assert,out});
 }
 if(mode==="slots" && process.argv.includes("--deletion")){
   assert.equal(dataset.total,0);
   return await require("./demo_delete.cjs")({api,js,until,sleep,shot,click,assert,out});
 }
 if(mode==="slots" || mode==="mixed"){
   await require("./ai_slot_browser.cjs")({api,js,until,sleep,shot,click,init,assert,mode,out});
   if(mode==="mixed")return;
 } else
 if(mode==="academic"){
   assert.ok(dataset.files.length && !dataset.total);
   await js("window.confirm=()=>true;true");
   for(const id of dataset.files) await api("cameras/"+id+"/stop",{});
   for(const id of dataset.files){
     await js("location.hash='live';true");
     await until("q('#live').classList.contains('active')");
     if(await js("q('#source-drawer').classList.contains('hidden')")) await click('#btn-toggle-source-drawer');
     await click('#tab-file');
     await js("q('#demo-video-select').value="+JSON.stringify(id)+";q('#demo-video-select').dispatchEvent(new Event('change'));true");
     await until("q('#file-path-input').value && !q('#btn-source-start').disabled");
     await click('#btn-source-start');
     let seen=false,obs;
     for(let j=0;j<1100;j++){
       await sleep(300);
       obs=(await api("stage2-progress"))[id];
       if(obs?.alert_frames && !seen){
         // Verify the browser's actual MJPEG pixels, separately from worker state.
         const red=await js("(()=>{const feed=q('#live-viewport-container canvas.demo-media')||q('#cctv-stream-img'),c=document.createElement('canvas');c.width=200;c.height=100;const ctx=c.getContext('2d');ctx.drawImage(feed,0,0,200,100);const data=ctx.getImageData(76,84,48,6).data;let count=0; for(let p=0;p<data.length;p+=4) if(data[p]>150 && data[p+1]<95 && data[p+2]<95) count++;return count})()");
         if(red>80){await shot(id+"-alert");seen=true;}
       }
       if(obs?.loops>=2 && (seen || obs.loops>=5)) break;
     }
     console.log("LIVE",id,obs);
     assert.ok(seen && obs.loops>=2);
     await click('#btn-source-stop');
     await sleep(1500);
   }
   for(let j=0;j<100;j++){
     const rows=(await api("incidents")).items;
     if(rows.length && rows.every(r=>!["pending","processing"].includes(r.state)))break;
     await sleep(500);
   }
   const rows=(await api("incidents?review=ai_detected")).items;
   assert.equal(rows.length,dataset.files.length);
   assert.deepEqual(rows.map(r=>r.source).sort(),dataset.files.sort());
   for(const row of rows){
     assert.equal(row.state,"available");
     assert.equal(row.scope,"demo");
     assert.equal(row.review,"ai_detected");
     assert.equal(row.meta.profile,"academic_demo");
     assert.equal((await api("incidents/"+row.id)).decisions.length,0);
   }
   assert.equal((await api("status")).counts.total,0);
   await js("location.hash='violations';true");
   await until("q('#violations').classList.contains('active') && qa('#demo-history button').length==="+rows.length);
   await shot("history");
   await click("#demo-history button");
   await until("q('#inc-detail').open && q('#inc-detail').offsetWidth && q('#inc-screen img')?.naturalWidth");
   assert.ok(!await js("!!q('#inc-detail [data-decision]')"));
   await click("#inc-close");
   await init();
 } else assert.equal(dataset.files.length,mode==="advanced" ? 14 : mode==="independent" ? 11 : 6);
 if(mode==="missing"){
   assert.equal(dataset.items[0].state,"missing");
   await until("q('.inc-card')?.textContent.includes('No readable snapshot')");
   await click(".inc-card");
   await until("q('#inc-content')?.textContent.includes('No viewable evidence')");
   console.log("PASS missing");
   return;
 }
 if(mode==="workers"){
   for(const id of dataset.files) await api("cameras/"+id+"/stop",{});
   for(const id of dataset.files){
     if(process.argv.length>7 && !process.argv.slice(7).includes(id))continue;
     const zones=await api("zones?camera_id="+id);
     assert.equal(zones.zones.length,1);
     const start=await api("cameras/"+id+"/start",{mode:"ai_active"});
     assert.ok(start.ok && start.active_ai_ids.includes(id),JSON.stringify(start.error));
     let observed;
     for(let i=0;i<210;i++){
       await sleep(650);
       observed=(await api("stage2-progress"))[id];
       if(observed?.loops)break;
     }
     console.log("MONITOR",id,zones.zones[0].type,observed);
     assert.ok((await api("cameras/"+id+"/stop",{})).ok);
     assert.ok(observed?.loops);
   }
   for(let i=0;i<100;i++){
     if((await api("incidents")).items.every(r=>!["pending","processing"].includes(r.state)))break;
     await sleep(500);
   }
 }
 const all=await api("incidents");
 console.log("INDEX",all.total, all.asset_count);
 if(mode!=="workers" && mode!=="slots")assert.ok(all.total);
 const items=[...all.items];
 for(let p=2;items.length<all.total;p++){
   const more=await api("incidents?page="+p);
   assert.ok(more.items.length);
   items.push(...more.items);
 }
 const expected=items.map(r=>r.id);
 assert.equal(new Set(expected).size,all.total);
 const checkPage=async index=>{
   const ids=expected.slice(index,index+all.limit);
   await until("q('#inc-page').textContent.startsWith('Page "+(1+index/all.limit)+" of ') && qa('.inc-card').length==="+ids.length+" && !q('#inc-message').textContent.includes('Loading') && qa('.inc-poster img').every(i=>i.naturalWidth)");
   assert.deepEqual(await js("qa('.inc-card').map(c=>c.dataset.id)"),ids);
 };
 await click("#inc-refresh");
 await checkPage(0);
 assert.equal(await js("q('#inc-count').textContent"), all.total+" incidents · "+all.asset_count+" indexed assets");
 await shot("dossier");
 await js("q('#theme-select').value='light';q('#theme-select').dispatchEvent(new Event('change'));true");
 await shot("light");
 await js("q('#theme-select').value='dark';q('#theme-select').dispatchEvent(new Event('change'));true");
 const plays=[];
 for(const [index,row] of items.entries()){
   if(index && index%all.limit===0){
     await click("#inc-next");
     await checkPage(index);
   }
   const selector='.inc-card[data-id="'+row.id+'"]';
   await click(selector);
   await until("q('#inc-detail').open && q('#inc-content .inc-facts')");
   assert.ok(await js("q('#inc-title').textContent.includes("+JSON.stringify(row.stamp)+")"));
   assert.equal(await js("q("+JSON.stringify(selector)+").dataset.category"),row.category);
   if(row.meta?.score_type==="persistent_pixel_fraction"){
     assert.ok(await js("q('.inc-facts').textContent.includes('Persistent pixels')"));
   }
   await until("q('#inc-screen img')?.naturalWidth");
   await shot(row.source);
   await click('[data-role="original"]');
   await until("q('#inc-screen img')?.naturalWidth");
   await click('[data-role="clip"]');
   await until("q('#inc-screen video')?.readyState>=2");
   if(row.category==="garbage")await shot("action");
   await js("q('#inc-screen video').playbackRate=5");
   await until("q('#inc-screen video')?.ended");
   const media=await js("(()=>{const v=q('#inc-screen video');return {duration:v.duration,width:v.videoWidth,height:v.videoHeight,decoded:v.getVideoPlaybackQuality().totalVideoFrames}})()");
   assert.ok(media.decoded>0);
   plays.push({source:row.source,category:row.category,...media});
   console.log("PLAY",row.source,media);
   await click("#inc-close");
 }
 for(const category of ["garbage","trespassing","noparking",""]){
   await click('[data-incident-category="'+category+'"]');
   const count=Math.min(all.limit,items.filter(r=>!category||r.category===category).length);
   await until("qa('.inc-card').length==="+count+" && !q('#inc-message').textContent.includes('Loading')");
   assert.ok(await js("qa('.inc-card').every(c=>!"+JSON.stringify(category)+"||c.dataset.category==="+JSON.stringify(category)+")"));
 }
 if(all.total){
   const first=all.items.find(r=>r.category!=="garbage");
   if(first && mode!=="restart"){
     await click('.inc-card[data-id="'+first.id+'"]');
     await until("q('[data-decision=investigate]')");
     await click("[data-decision=investigate]");
     await until("q('.inc-facts')?.textContent.includes('Review · Investigate')");
     await click("#inc-close");
   }
   await cmd("Page.reload",{ignoreCache:true});
   await sleep(1200);
   await init();
   await checkPage(0);
   if(first)assert.equal((await api("incidents/"+first.id)).review,"investigate");
 }
 fs.writeFileSync(path.join(out,mode+".json"),JSON.stringify({plays,expected,assets:all.asset_count},null,2));
 console.log("PASS",mode);
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
 if(ws && ws.readyState===1) await Promise.race([cmd('Browser.close'),sleep(500)]).catch(()=>{});
 if(ws)ws.close();browser.kill();
});
