const {spawn}=require("node:child_process");
const fs=require("node:fs");
const pass=fs.readFileSync(0,"utf8");
const [port,dir,out]=process.argv.slice(2);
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
 for(let i=0;i<85;i++){
   if(await js(expression).catch(()=>false))return;
   await sleep(150);
 }
 console.log('DETAIL',await js("[location.pathname,document.querySelector('#zone-editor-status')?.textContent,document.querySelector('#ze-placeholder')?.textContent,document.querySelector('#zone-camera-select')?.value]"));throw Error('Timed out '+expression);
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
 await js("document.querySelector('#login-username').value='trial_operator';document.querySelector('#login-password').value="+JSON.stringify(pass)+";document.querySelector('#login-form').requestSubmit();true");
 await until("document.querySelector('#demo-video-select')");
 const assert=require('node:assert/strict');
 const init=()=>js(`window.by=id=>document.getElementById(id);window.zone=id=>by('zone-'+id);
 window.tiles=[...document.querySelectorAll('[data-action=zones]')];window.prompts=[];
 window.answer=true;window.confirm=s=>{prompts.push(s);return answer};true`);
 await init();
 const click=id=>js("zone('"+id+"').click();true");
 const set=(id,value,ev="change")=>js("zone('"+id+"').value="+JSON.stringify(value)+";zone('"+id+"').dispatchEvent(new Event('"+ev+"'));true");
 const shot=async name=>{
   await sleep(230);
   const {data}=await cmd("Page.captureScreenshot",{format:"png"});
   fs.writeFileSync(path.join(out,name+".png"),Buffer.from(data,"base64"));
 };
 const ready=async i=>{
   await js("tiles["+i+"].click();true");
   await until("by('zone-dialog').open && zone('camera-select').value===tiles["+i+"].closest('article').dataset.cameraId && !zone('new').disabled");
 };
 const alignment=async()=>{
   await sleep(200);
   const aligned=await js(`(()=>{const c=zone('canvas'),r=c.getBoundingClientRect(),v=by('ze-video'),s=v.getBoundingClientRect();
    return r.width>0 && Math.abs(r.width/r.height-v.videoWidth/v.videoHeight)<.005 &&
      ['left','top','width','height'].every(k=>Math.abs(r[k]-s[k])<.5) && Math.abs(r.width*devicePixelRatio-c.width)<1;})()`);
   assert.equal(aligned,true,"alignment");
 };
 const mouse=async (x,y,type="click")=>{
   const pt=await js("(()=>{let b=zone('canvas').getBoundingClientRect();return {x:b.left+b.width*"+x+",y:b.top+b.height*"+y+"}})()");
   for(const t of type==="click"?["mousePressed","mouseReleased"]:[type])
     await cmd("Input.dispatchMouseEvent",{...pt,type:t,button:"left",buttons:t==="mouseReleased"?0:1,clickCount:1});
 };
 const polygon=async (name,type,points)=>{
   await click("new");
   await set("type",type);
   await set("name",name,"input");
   for(const [x,y] of points)await mouse(x,y);
   await click("finish");
   assert.equal(await js("zone('finish').hidden"),true);
 };
 const save=async()=>{
   await click("save");
   await until("zone('editor-status').dataset.success==='true' && zone('dirty-badge').hidden");
 };
 const fetchDoc=()=>js("CivicGuard.csrfFetch('/api/zones?camera_id='+zone('camera-select').value).then(r=>r.json())");
 assert.equal(await js("tiles.length"),6);
 for(let i=0;i<6;i++){
   await ready(i);await alignment();
   const doc=await fetchDoc();
   assert.equal(doc.zones.length,1);
   console.log("OPEN",doc.camera_id,doc.zones[0].type,await js("by('ze-video').videoWidth"));
   await click('close');
 }
 await ready(5);
 const beforeRepair = await fetchDoc();
 assert.equal(await js("zone('repair').hidden"),false);
 await click("repair");
 assert.equal(await js("zone('repair').hidden"),true);
 assert.deepEqual(await fetchDoc(),beforeRepair);
 await click("undo");
 assert.equal(await js("zone('repair').hidden"),false);
 await click("repair");
 await shot("repair-preview");
 await save();
 const repaired = (await fetchDoc()).zones[0].points;
 assert.deepEqual(repaired.slice(-3),beforeRepair.zones[0].points.slice(-3).reverse());
 await click("close");
 console.log("PASS preview, undo and explicit save of Wirosaban fixture");
 await ready(2);
 await click("play");await until("by('ze-video').currentTime>.2");await click("play");
 await set("seek","5.5","input");
 await until("by('ze-video').paused && !by('ze-video').seeking");
 const original=(await fetchDoc()).zones[0];
 await polygon("Loading bay","trespassing",[[.59,.37],[.88,.4],[.91,.68],[.63,.65]]);
 await save();
 await polygon("Keep clear","no_parking",[[.08,.52],[.2,.47],[.26,.64],[.12,.68]]);
 await set("dwell","8.5");
 await polygon("Disposal review","monitored_zones",[[.52,.72],[.71,.73],[.74,.91],[.48,.92]]);
 await polygon("Bin","authorized_bin_zones",[[.55,.77],[.61,.77],[.61,.83],[.55,.83]]);
 await save();
 const saved=await fetchDoc();
 assert.equal(saved.zones.length,5);
 assert.equal(saved.zones[2].dwell_seconds,8.5);
 assert.deepEqual(original,saved.zones[0]);
 assert.equal(await js("zone('full-view').hidden"),true);
 await js("zone('list').children[3].click();true");
 await click("full-view");
 assert.deepEqual(await fetchDoc(),saved);
 assert.ok(await js("zone('coverage').textContent.includes('stays off')"));
 await shot("full-view-preview");
 await click("undo");
 assert.equal(await js("zone('dirty-badge').hidden"),true);
 await click("redo");await save();
 const expanded=await fetchDoc();
 assert.deepEqual(expanded.zones[3].points,[[0,0],[1,0],[1,1],[0,1]]);
 assert.deepEqual(expanded.zones[4],saved.zones[4]);
 await js("zone('list').children[4].click();true");
 console.log("PASS full-frame preview, undo, explicit save, allowed bin retained");
 await shot("editor");
 await cmd("Emulation.setDeviceMetricsOverride",{width:1150,height:800,deviceScaleFactor:1.5,mobile:false});
 await alignment();
 const expand=async()=>{
   const pos=await js("(()=>{let r=zone('expand').getBoundingClientRect();return {x:r.left+5,y:r.top+5}})()");
   for(const type of ["mousePressed","mouseReleased"])await cmd("Input.dispatchMouseEvent",{...pos,type,button:"left",clickCount:1});
   await sleep(300);
 };
 await cmd("Emulation.clearDeviceMetricsOverride");await sleep(200);
 await cmd("Page.bringToFront");await cmd("Emulation.setFocusEmulationEnabled",{enabled:true});
 await expand();
 console.log("fullscreen",await js("[document.fullscreenEnabled,document.fullscreenElement?.id,zone('editor-status').textContent]"));
 await alignment();
 assert.ok(await js("document.fullscreenElement===zone('editor') || (zone('editor').classList.contains('ze-expanded') && zone('editor').offsetWidth>=innerWidth-20)"));
 await shot("fullscreen");
 await expand();await until("!document.fullscreenElement && !zone('editor').classList.contains('ze-expanded')");
 await cmd("Emulation.setDeviceMetricsOverride",{width:1500,height:930,deviceScaleFactor:1,mobile:false});
 await alignment();
 console.log("PASS video, multiple zones, resize and DPR");
 await click("close");
 await until("tiles[2].textContent.trim()==='5'");
 await js("document.querySelector('.nav-item[data-section=zones]').click();CivicGuard.selectZoneCamera('"+saved.camera_id+"');true");
 await until("zone('count').textContent==='5' && !zone('new').disabled");
 await shot("page");
 await js("zone('list').children[1].click();true");
 await set("name","Loading bay east","input");
 await click('enabled'); await click("visible");
 await save();
 const edited=await fetchDoc();
 assert.equal(edited.zones[1].enabled,false);assert.equal(edited.zones[1].visible,false);
 assert.equal(edited.zones[1].name,"Loading bay east");
 assert.deepEqual(edited.zones.slice(2),expanded.zones.slice(2));
 await cmd('Page.reload',{ignoreCache:true});
 await sleep(550);await until("document.querySelector('#zones.active')");
 await init();
 await set("camera-select",saved.camera_id);
 await until("zone('count').textContent==='5' && !zone('new').disabled");
 assert.deepEqual((await fetchDoc()).zones,edited.zones);
 await js("zone('list').children[1].click();true");
 assert.equal(await js("zone('enabled').checked"),false);
 await click("delete"); await save();
 assert.equal((await fetchDoc()).zones.length,4);
 await click("clear");await click("undo");await click("redo");await save();
 assert.equal((await fetchDoc()).zones.length,0);
 console.log("PASS grid to page, edit, disabled, reload, delete and clear");
 await polygon("Test area","trespassing",[[.15,.15],[.4,.15],[.4,.4],[.15,.4]]);
 await save();
 await mouse(.15,.15,"mousePressed");await mouse(.1,.1,"mouseMoved");await mouse(.1,.1,"mouseReleased");
 await mouse(.27,.28,"mousePressed");await mouse(.34,.33,"mouseMoved");await mouse(.34,.33,"mouseReleased");
 await mouse(.47,.32);
 assert.match(await js("zone('list').innerText"),/5 pts/);
 await click("remove");await save();
 const moved=(await fetchDoc()).zones[0];
 assert.ok(Math.abs(moved.points[0][0]-.17)<.01);
 assert.ok(Math.abs(moved.points[0][1]-.15)<.01);
 await click("new");
 for (const [x,y] of [[.1,.1],[.5,.5],[.5,.1],[.1,.5]])await mouse(x,y);
 await click("finish");
 assert.equal(await js("zone('editor-status').dataset.error"),"true");
 await click('cancel-draw');
 await js("window.realFetch=CivicGuard.csrfFetch;CivicGuard.csrfFetch=(url,opts)=>opts?.method==='POST'&&url==='/api/zones'?Promise.resolve(new Response(JSON.stringify({ok:false,error:'simulated write error'}),{status:500})):realFetch(url,opts);true");
 await set("name","Retain after failure","input");await click("save");
 await until("zone('editor-status').textContent.includes('simulated write error')");
 assert.equal(await js("zone('name').value"),"Retain after failure");
 await js("window.answer=false;document.querySelector('.nav-item[data-section=dashboard]').click();true");
 assert.equal(await js("by('zones').classList.contains('active') && prompts.length>0"),true);
 await js("window.answer=true;CivicGuard.csrfFetch=realFetch;true");
 await click("cancel");
 assert.equal(await js("zone('name').value"),"Test area");
 await js("document.querySelector('.nav-item[data-section=dashboard]').click();true");
 await ready(2);
 assert.equal(await js("zone('name').value"),"Test area");
 await set("name","Do not discard","input");
 await js("window.answer=false;true");await click("close");
 assert.equal(await js("zone('dialog').open"),true);
 await js("window.answer=true;true");await click("close");
 console.log("PASS drag, whole move, vertex insertion and removal, invalid crossing, save failure, unsaved warnings");
 await js("document.body.classList.add('theme-light');true");
 await ready(3);
 await shot("corridor");
 // Exercise the live snapshot transport using a local camera worker.
 await js("by('ze-video').onerror();true");
 await until("by('ze-image').naturalWidth>0 && zone('time').textContent==='Live preview'");
 await click("play");
 const url=await js("by('ze-image').src");
 await sleep(600);
 assert.equal(await js("by('ze-image').src"),url);
 await click("play");
 await until("by('ze-image').src!=='"+url+"'");
 console.log("PASS paused and resumed snapshot transport");
 await click('close');
 await js("document.body.classList.remove('theme-light');true");
 await shot('wall');
 const camera=await js("tiles[4].closest('article').dataset.cameraId");
 const result=await js("CivicGuard.csrfFetch('/api/cameras/"+camera+"/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode:'ai_active'})}).then(r=>r.json())");
 assert.equal(result.ok,true);
 await ready(4);
 await click('enabled');await save();
 await until("CivicGuard.getCamera('"+camera+"').zone_revision===1 && CivicGuard.getCamera('"+camera+"').is_ai && !CivicGuard.getCamera('"+camera+"').zones_configured");
 await click('enabled');await save();
 await until("CivicGuard.getCamera('"+camera+"').zone_revision===2 && CivicGuard.getCamera('"+camera+"').zones_configured && CivicGuard.getCamera('"+camera+"').is_ai");
 await click('close');
 await js("CivicGuard.csrfFetch('/api/cameras/"+camera+"/stop',{method:'POST'}).then(r=>r.ok)");
 console.log("PASS active AI configuration updates");
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
 if(ws && ws.readyState===1) await Promise.race([cmd('Browser.close'),sleep(500)]).catch(()=>{});
 if(ws)ws.close();browser.kill();
});
