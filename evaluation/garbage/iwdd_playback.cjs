const {spawn}=require("node:child_process");
const fs=require("node:fs");
const pass=fs.readFileSync(0,"utf8");
const [port,dir]=process.argv.slice(2);
const path=require("node:path");
const chrome=process.env.CHROME_PATH || (process.platform==="win32"
 ? path.join(process.env.ProgramFiles,"Google","Chrome","Application","chrome.exe")
 : "google-chrome");
const browser=spawn(chrome,[
 "--headless=new","--no-first-run","--disable-background-networking","--disable-sync","--disable-extensions",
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
 const r=await cmd('Runtime.evaluate',{expression,returnByValue:true});
 if(r.exceptionDetails) throw Error(r.exceptionDetails.text);
 return r.result.value;
}
async function until(expression) {
 for(let i=0;i<180;i++){
   if(await js(expression).catch(()=>false))return;
   await sleep(150);
 }
 throw Error('Timed out '+expression);
}
(async()=>{
 for(let i=0;i<100 && !fs.existsSync(dir+'/DevToolsActivePort');i++)await sleep(150);
 const dev=fs.readFileSync(dir+'/DevToolsActivePort','utf8').split(/\s/)[0];
 const pages=await (await fetch('http://127.0.0.1:'+dev+'/json/list')).json();
 ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
 await new Promise(r=>ws.onopen=r);
 ws.onmessage=e=>{
  const msg=JSON.parse(e.data);
  if(pending.has(msg.id)){
   const p=pending.get(msg.id);pending.delete(msg.id);
   if(msg.error)p.rej(msg.error);else p.res(msg.result);
  }
 };
 await cmd('Page.navigate',{url:'http://127.0.0.1:'+port+'/login?next=/admin/disposal'});
 await until("document.querySelector('#login-password')");
 await js("document.querySelector('#login-username').value='trial_operator';document.querySelector('#login-password').value="+JSON.stringify(pass)+";document.querySelector('#login-form').requestSubmit();true");
 await until("document.querySelector('#still')?.naturalWidth>0");
 await js("window.by=id=>document.getElementById(id);window.framesLoaded=[];by('still').onload=()=>framesLoaded.push(by('still').src);true");
 const count=await js("by('queue').length");
 for(let i=0;i<count;i++){
   await js("by('overlay').checked=false;by('queue').selectedIndex="+i+";by('queue').dispatchEvent(new Event('change'));true");
   await until("by('still').complete && by('still').naturalWidth>0");
   const uid=await js("by('still').src.split('/').at(-3)");
   await js("framesLoaded.length=0;by('before').click();true");
   await until("by('still').complete && by('still').naturalWidth>0 && by('still').src.endsWith('/0')");
   await js("framesLoaded=[by('still').src];by('play').click();true");
   await until("by('play').textContent==='Play' && by('seek').value===by('seek').max && by('still').complete");
   const info=await js("({frames:new Set(framesLoaded.map(url=>Number(url.split('/').at(-1)))).size,width:by('still').naturalWidth})");
   await js("by('overlay').click();by('release').click();true");
   await until("by('still').src.includes('annotate=1') && by('still').complete && by('still').naturalWidth>0 && by('stamp').textContent.includes(' s')");
   console.log(JSON.stringify({uid,...info,overlay:true}));
 }
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
 if(ws && ws.readyState===1) await Promise.race([cmd('Browser.close'),sleep(500)]).catch(()=>{});
 if(ws)ws.close();browser.kill();
});
