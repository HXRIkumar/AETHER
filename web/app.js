const $ = id => document.getElementById(id);
const video = $("video");
const overlay = $("overlay");
const ctx = overlay.getContext("2d");
const colors = {measured:"#6ff3de", predicted:"#ffc181", fixed:"#9fc4ff", grid:"#a1f0ff"};
const labels = ["","Pedestrian","Group","Bicycle","Car","Van","Truck","Tricycle","Awning tricycle","Bus","Motorcycle"];
const names = {full:"Full frame", fixed:"Fixed tiles", rotating:"Rotating tiles", adaptive:"Adaptive tiles",
               replay:"Label replay", reference:"Reference labels", clean:"Clean video", compare:"Fixed / adaptive"};
const state = {scenes:[], scene:null, modes:{}, reports:{}, run:null, frame:0, track:null,
               mode:"replay", tile:0, layer:"adaptive", revision:0, tiles:false, heat:false,
               tracks:true, paths:true, lastPanel:"", miss:null};

const create = (tag, text, cls) => {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  return element;
};
function choices(select, values, selected) {
  select.replaceChildren(...values.map(([value,label]) => {
    const option = new Option(label,value);
    return option;
  }));
  if (selected !== undefined) select.value = selected;
}
function error(message) {
  $("error").hidden = !message;
  $("error").textContent = message;
}
async function getJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error("Could not read " + url + " (" + response.status + ")");
  return response.json();
}
function duration(seconds) {
  const total = Math.max(0,seconds);
  return Math.floor(total/60) + ":" + (total%60).toFixed(1).padStart(4,"0");
}
function setPlaybackIcon() {
  $("play").setAttribute("aria-label", video.paused ? "Play" : "Pause");
  $("play").textContent = video.paused ? "▶" : "Ⅱ";
}
function baseMode() {
  return state.mode==="compare" ? state.layer : state.mode;
}
function rows(mode, frame) {
  return state.modes[mode]?.frames[frame] ?? [];
}
function boxIou(a,b) {
  if (a[1]!==b[1]) return 0;
  const w = Math.min(a[2]+a[4],b[2]+b[4])-Math.max(a[2],b[2]);
  const h = Math.min(a[3]+a[5],b[3]+b[5])-Math.max(a[3],b[3]);
  if (w<=0||h<=0) return 0;
  return w*h/(a[4]*a[5]+b[4]*b[5]-w*h);
}
function counterpart(box, candidates) {
  let best = null;
  let threshold = .45;
  for (const candidate of candidates) {
    const similarity = boxIou(box,candidate);
    if (similarity>=threshold) {
      threshold = similarity;
      best = candidate;
    }
  }
  return best;
}
function canvasSize(canvas) {
  const w = Math.round(canvas.clientWidth*devicePixelRatio);
  const h = Math.round(canvas.clientHeight*devicePixelRatio);
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  return [w,h];
}
function videoLayout(w,h) {
  const sw = state.scene.width, sh = state.scene.height;
  const scale = Math.min(w/sw,h/sh);
  return {scale,left:(w-sw*scale)/2,top:(h-sh*scale)/2, width:sw*scale,height:sh*scale};
}
function path(mode, frame, id, scale) {
  let last;
  for (let k=frame; k>=Math.max(0,frame-27); k--) {
    const r=rows(mode,k).find(t=>t[0]===id);
    if (!r) break;
    const here=[r[2]+r[4]/2,r[3]+r[5]/2];
    if (last) {
      ctx.globalAlpha = .15+.8*(1-(frame-k)/28);
      ctx.setLineDash(r[7] ? [4/scale,3/scale] : []);
      ctx.beginPath();ctx.moveTo(...last);ctx.lineTo(...here);ctx.stroke();
    }
    last=here;
  }
  ctx.globalAlpha=1;ctx.setLineDash([]);
}
function tileAt(index) {
  const x=index%3,y=Math.floor(index/3);
  return [Math.round(x*state.scene.width/3), Math.round(y*state.scene.height/2),
    Math.round((x+1)*state.scene.width/3), Math.round((y+1)*state.scene.height/2)];
}
function paint(mode, layout, match) {
  const {scale,left,top}=layout;
  ctx.translate(left,top);
  ctx.scale(scale,scale);
  const report=state.modes[mode], frame=state.frame;
  const boxes=rows(mode,frame);
  if (state.heat) {
    for (const r of boxes) {
      const x=r[2]+r[4]/2,y=r[3]+r[5]/2,radius=Math.max(28,r[4]*1.3);
      const gradient=ctx.createRadialGradient(x,y,0,x,y,radius);
      gradient.addColorStop(0,"#ff95436b");
      gradient.addColorStop(1,"#ff954300");
      ctx.fillStyle=gradient;
      ctx.fillRect(x-radius,y-radius,2*radius,2*radius);
    }
  }
  const step=report?.steps?.[frame];
  if (state.tiles && step) {
    ctx.strokeStyle="#d4f8ffa0";ctx.lineWidth=1.2/scale;
    if (step.globalPass) ctx.strokeRect(2,2,state.scene.width-4,state.scene.height-4);
    if (mode!=="full") for (let i=0;i<6;i++) {
      const active=step.tiles.includes(i);
      const [x,y,x2,y2]=tileAt(i);
      ctx.fillStyle=active ? "#53f5e02a" : "#030f2024";
      ctx.strokeStyle=active ? colors.grid : "#a9bac99c";
      ctx.fillRect(x,y,x2-x,y2-y);ctx.strokeRect(x,y,x2-x,y2-y);
      ctx.fillStyle="#0f1c27de";ctx.fillRect(x+7/scale,y2-26/scale,48/scale,18/scale);
      ctx.font=11/scale+"px system-ui";ctx.fillStyle="#ffffff";
      ctx.fillText("R"+(i+1),x+13/scale,y2-13/scale);
    }
  }
  const selected=match ?? (state.track?.mode===mode ? boxes.find(r=>r[0]===state.track.id) : null);
  if (state.paths && state.tracks && mode!=="reference") {
    ctx.strokeStyle=mode==="fixed"?colors.fixed:colors.measured;
    ctx.lineWidth=.8/scale;
    const shortlist=selected ? [selected] : boxes.filter(r=>r[4]*scale>=9).slice(0,65);
    for (const r of shortlist) path(mode,frame,r[0],scale);
  }
  if (state.tracks) for (const r of boxes) {
    const focused=r===selected,predicted=Boolean(r[7]);
    ctx.strokeStyle=predicted?colors.predicted:mode==="fixed"?colors.fixed:colors.measured;
    ctx.globalAlpha = focused ? 1 : selected ? .27 : predicted ? .64 : .82;
    ctx.lineWidth=(focused?2.2:.85)/scale;
    ctx.setLineDash(predicted?[2.8/scale,2.2/scale]:[]);
    ctx.strokeRect(...r.slice(2,6));
  }
  ctx.globalAlpha=1;ctx.setLineDash([]);
  if (state.miss?.frame===frame && state.miss.mode===mode) {
    const box=state.miss.box;
    ctx.strokeStyle="#ffa6de";
    ctx.lineWidth=2.1/scale;
    ctx.setLineDash([4/scale,3/scale]);
    ctx.strokeRect(box[2]-3/scale,box[3]-3/scale,box[4]+6/scale,box[5]+6/scale);
    ctx.setLineDash([]);
  }
  if (selected && state.tracks) {
    const caption="#"+selected[0]+"  "+(labels[selected[1]]||"Object");
    const size=12/scale;
    ctx.font="600 "+size+"px system-ui";
    const width=ctx.measureText(caption).width+size;
    const x=Math.min(selected[2],state.scene.width-width-2);
    const y=Math.max(4,selected[3]-size*1.8);
    ctx.fillStyle="#07151aee";ctx.fillRect(x,y,width,size*1.6);
    ctx.fillStyle=selected[7]?colors.predicted:colors.measured;
    ctx.fillText(caption,x+size*.5,y+size*1.12);
  }
}
function draw() {
  if (!state.scene) return;
  const [w,h]=canvasSize(overlay);
  if (!w||!h) return;
  ctx.clearRect(0,0,w,h);
  const layout=videoLayout(w,h);
  if (state.mode==="compare") {
    const percent=Number($("divider").value);
    const split=w*percent/100;
    $("split").style.left=percent+"%";
    const r=state.track && rows(state.track.mode,state.frame).find(b=>b[0]===state.track.id);
    for (const [mode,x,width] of [["fixed",0,split],["adaptive",split,w-split]]) {
      ctx.save();
      ctx.beginPath();ctx.rect(x,0,width,h);ctx.clip();
      paint(mode,layout,r && mode!==state.track.mode ? counterpart(r,rows(mode,state.frame)) : null);
      ctx.restore();
    }
  } else {
    ctx.save();paint(state.mode,layout);ctx.restore();
  }
}
function drawTimeline() {
  const canvas=$("activity"), c=canvas.getContext("2d");
  const [w,h]=canvasSize(canvas);
  const values=state.modes[baseMode()]?.frames.map(f=>f.length) ?? [];
  c.clearRect(0,0,w,h);
  const max=Math.max(1,...values);
  const width=w/state.scene.frames;
  c.strokeStyle="#314351";c.beginPath();c.moveTo(0,h-3);c.lineTo(w,h-3);c.stroke();
  values.forEach((a,i)=>{
    c.fillStyle=i<=state.frame?"#63d9d5":"#375f68";
    const tall=a/max*(h-7);
    c.fillRect(i*width,h-tall-3,Math.max(1,width-.65*devicePixelRatio),tall);
  });
  c.fillStyle="#d1fff8";c.fillRect(Math.max(0,state.frame*width),0,2*devicePixelRatio,h);
}
function panel() {
  const mode=baseMode(), report=state.modes[mode], frame=state.frame;
  const cache=[mode,frame,state.track?.id,state.tile,state.revision].join("/");
  if (cache===state.lastPanel) return;
  state.lastPanel=cache;
  const tracks=rows(mode,frame), step=report?.steps?.[frame];
  const predicted=tracks.filter(t=>t[7]>0).length;
  $("inspected-view").textContent = names[mode]+(report?.kind==="inference" && frame>=report.frames.length ? " · outside measured range" : "");
  $("stat-track").textContent = tracks.length;
  $("stat-label").textContent = mode==="reference"?"Labeled objects":"Tracks";
  $("stat-seen").textContent = (mode==="reference"||mode==="clean")?"—":tracks.length-predicted;
  $("stat-pred").textContent = (mode==="reference"||mode==="clean")?"—":predicted;
  $("frame-id").textContent="Frame "+(frame+1)+" / "+state.scene.frames;
  const select=$("track-select");
  const selected=state.track?.mode===mode ? state.track.id : null;
  if (document.activeElement!==select) {
    choices(select,[["","Pick a track"],...tracks.map(r=>[r[0],"#"+r[0]+" · "+labels[r[1]]])],
            selected!==null&&tracks.some(t=>t[0]===selected)?String(selected):"");
  }
  const row=tracks.find(r=>r[0]===selected);
  const description=$("track-detail");
  if (state.miss?.frame===frame && state.miss.mode===mode) {
    description.replaceChildren(create("strong","Missed reference · "+labels[state.miss.box[1]]),
      create("p","Outlined in pink. No same-class track reached 0.50 IoU."));
  } else if (row) {
    const confidence=row[6]==null?"": " · last score "+Math.round(row[6]/10)+"%";
    const nearby=step?.nearby?.[row[0]] ?? step?.links?.filter(l=>l[0]===row[0]||l[1]===row[0]).length ?? 0;
    description.replaceChildren(create("strong","#"+row[0]+" · "+labels[row[1]]),
      create("p",(mode==="reference"?"Source label":row[7]?"Predicted · "+row[7]+" frames since observation":"Observed on this frame")+confidence),
      create("p",row[4]+" × "+row[5]+" px · "+nearby+" nearby tracks"));
    const other=state.mode==="compare" ? (mode==="adaptive"?"fixed":"adaptive") : null;
    const same=other && counterpart(row,rows(other,frame));
    if (same) description.append(create("p",names[other]+" match #"+same[0]+" · IoU "+boxIou(row,same).toFixed(2)));
  } else {
    description.replaceChildren(create("p",selected?"Track #"+selected+" is absent on this frame.":"Select a box to follow its track ID."));
  }
  $("scan").textContent = step ? (step.globalPass?"Full refresh · ":"")+(step.tiles.length+(step.globalPass?1:0))+
    (report.kind==="inference"?" calls":" regions") : "Unavailable";
  for (const [index,button] of [...$("tile-map").children].entries()) {
    const active=Boolean(step?.tiles.includes(index));
    button.classList.toggle("active",active);
    button.setAttribute("aria-pressed",String(index===state.tile));
    button.children[1].textContent=active?"Scanned":step?.ages?.length?step.ages[index]+"f since scan":"—";
  }
  const td=$("tile-detail");
  if (!step) td.textContent="Select a replay or inference result to inspect regions.";
  else if (mode==="full") td.textContent="This mode processes the entire frame on every step.";
  else {
    const i=state.tile;
    const active=step.tiles.includes(i);
    td.replaceChildren(create("strong","Region "+(i+1)+" · "+(active?(step.reasons?.[i]??"selected"):"skipped")));
    if (step.weights.length) {
      td.append(create("p","Priority "+step.weights[i].toFixed(3)));
      if (step.components?.[i]) td.append(create("p",step.components[i].map((v,j)=>
        ["Density","Motion","Uncertainty","Age"][j]+" "+v.toFixed(2)).join(" · ")));
    }
  }
}
function refresh(frame) {
  if (!state.scene) return;
  state.frame = Math.max(0,Math.min(state.scene.frames-1,frame));
  $("seek").value=state.frame;
  $("seek").setAttribute("aria-valuetext","Frame "+(state.frame+1));
  $("frame-live").textContent="F "+String(state.frame+1).padStart(3,"0");
  $("clock").textContent=duration(state.frame/state.scene.fps)+" / "+duration(state.scene.frames/state.scene.fps);
  draw();drawTimeline();panel();
}
function seek(frame) {
  if (!state.scene || !Number.isFinite(video.duration)) return;
  const target=Math.max(0,Math.min(state.scene.frames-1,frame));
  video.currentTime=Math.min(video.duration-.001,(target+.17)/state.scene.fps);
}
function watchVideo() {
  if ("requestVideoFrameCallback" in video) {
    video.requestVideoFrameCallback((_now,meta)=>{
      const frame=Math.floor(meta.mediaTime*state.scene.fps+.06);
      refresh(frame);watchVideo();
    });
  }
}
function setMode(mode) {
  state.mode=mode;state.layer="adaptive";state.track=null;state.miss=null;
  state.lastPanel="";
  $("mode").value=mode;
  $("view-left").textContent=mode==="compare"?names.fixed:names[mode];
  $("view-right").textContent=names.adaptive;
  for (const key of ["view-right","split","divider"]) $(key).hidden=mode!=="compare";
  $("miss").disabled=!state.modes.reference || ["reference","clean"].includes(mode);
  $("gap").disabled=["reference","clean"].includes(mode);
  $("peak").disabled=mode==="clean";
  refresh(state.frame);
}
function percent(x) {
  return Number.isFinite(x)?(x*100).toFixed(1)+"%":"—";
}
function amount(x,digits=1) {
  return Number.isFinite(x)?x.toFixed(digits):"—";
}
function signed(x) {
  return (x>=0?"+":"")+x.toFixed(1);
}
function reportRows() {
  const table=$("result-rows");
  table.replaceChildren();
  const hasRun=state.run && Object.keys(state.reports).length>0;
  $("evidence").hidden=true;
  $("reading").hidden=!hasRun;
  $("export").disabled=!hasRun;
  const scope=state.run?.label==="pilot"?"Pilot · ":"";
  $("device").textContent=hasRun?Object.values(state.reports)[0].hardware.device+" · YOLO11s, 640 px":"";
  if (!hasRun) {
    $("results-caption").textContent="Waiting for verified Colab results";
    $("takeaway").textContent="The label replay uses supplied boxes with original IDs withheld.";
    return;
  }
  $("measurement").replaceChildren(
    create("p","Processing starts at video decoding and includes scheduling, inference, association and graph work. Timing excludes GPU allocation, transfer, warm-up, scoring and display."),
    create("p","Track recall and IDF1 use same-class boxes at 0.50 IoU. Peak matched counts one-to-one matches on the busiest matched frame."),
    create("p","The metrics export includes detector precision and recall, p50 latency, host memory and raw match totals."),
  );
  $("results-caption").textContent=scope+state.run.frames+" frames · budget "+state.run.budget+
    " · track threshold "+state.run.threshold.toFixed(2)+
    " · single pass per mode · processing excludes setup and scoring";
  for (const mode of ["full","fixed","rotating","adaptive"]) {
    const item=state.reports[mode];
    if (!item) continue;
    const m=item.metrics;
    const tr=create("tr",undefined,mode);
    [names[mode],m.calls.toLocaleString(),amount(m.fps),amount(m.p95)+" ms",percent(m.idf1),
      percent(m.recall),String(m.peakMatched)].forEach(value=>tr.append(create("td",value)));
    table.append(tr);
  }
  const fixed=state.reports.fixed?.metrics, adaptive=state.reports.adaptive?.metrics;
  const rotating=state.reports.rotating?.metrics;
  $("evidence").hidden=!(fixed&&adaptive);
  if (fixed&&adaptive) {
    const deltas=[["Detector calls saved",amount(100*(1-adaptive.calls/fixed.calls))+"%"],
      ["Processing speed",amount(adaptive.fps/fixed.fps,2)+"×"],
      ["IDF1 change",signed(100*(adaptive.idf1-fixed.idf1))+" pp"]];
    $("evidence-list").replaceChildren(...deltas.flatMap(([name,value])=>
      [create("dt",name),create("dd",value)]));
  }
  $("takeaway").textContent=fixed&&adaptive
   ? amount(100*(1-adaptive.calls/fixed.calls))+"% fewer calls vs fixed · "+amount(adaptive.fps/fixed.fps,2)+
     "× processing speed · "+signed(100*(adaptive.idf1-fixed.idf1))+" pp IDF1"+
     (rotating?" · "+signed(100*(adaptive.idf1-rotating.idf1))+" pp IDF1 vs rotation":"")
   : "Comparison appears when both fixed and adaptive results are available.";
}
async function loadScene(key, runId) {
  const rev=++state.revision;
  const scene=state.scenes.find(s=>s.id===key);
  if (!scene) return;
  video.pause();
  error("");
  $("desk").hidden=true;
  $("status").textContent="Loading scene";
  choices($("run"),[["replay","Annotation replay"],...scene.runs.map(r=>[r.id,
          (r.label==="pilot"?"T4 pilot":r.id.includes("-")?"T4 repeat":"T4 benchmark")+
          " · "+r.frames+"f · "+r.threshold.toFixed(2)])],
          runId??scene.runs[0]?.id??"replay");
  const run=scene.runs.find(r=>r.id===$("run").value);
  try {
    const urls={reference:"/data/"+key+".json"};
    if (scene.replay) urls.replay="/data/"+key+".replay.json";
    Object.assign(urls,run?.modes);
    const data=await Promise.all(Object.entries(urls).map(async ([mode,url])=>[mode,await getJSON(url)]));
    if (rev!==state.revision) return;
    const modes=Object.fromEntries(data);
    if (modes.replay && modes.replay.sha256!==modes.reference.sha256) throw Error("Replay does not match this video.");
    state.scene=scene;state.run=run;state.modes=modes;state.frame=0;
    state.reports=Object.fromEntries(data.filter(([,report])=>report.kind==="inference"));
    $("scene-title").textContent=scene.name;
    $("scene-source").textContent=scene.dataset+" / "+scene.sequence;
    $("source-link").href=scene.source;
    $("provenance").textContent=scene.width+" × "+scene.height+" · "+scene.fps+" fps preview · "+scene.frames+" frames · "+scene.split;
    $("status").textContent=run?(run.label==="full"?"T4 inference":"T4 pilot"):"Annotation replay";
    $("status").dataset.kind=run?"inference":"replay";
    $("seek").max=scene.frames-1;
    $("ticks").replaceChildren(...Array.from({length:5},(_,i)=>create("span",duration(scene.frames*i/(4*scene.fps)))));
    const keys=["clean",...Object.keys(modes)];
    if (modes.fixed && modes.adaptive) keys.push("compare");
    choices($("mode"),keys.map(id=>[id,names[id]]));
    $("desk").hidden=false;
    $("benchmark").hidden=false;
    video.src="/data/"+key+".mp4";
    video.playbackRate=Number($("speed").value);
    setMode(modes.adaptive?"adaptive":modes.replay?"replay":modes.reference?"reference":"clean");
    reportRows();
  } catch (e) {
    if (rev===state.revision) {
      error(e.message+" Reopen the scene or select Annotation replay.");
      $("status").textContent="Scene unavailable";
    }
  }
}
function pickBookmark(kind) {
  const mode=baseMode(), series=state.modes[mode]?.frames;
  if (!series?.length) return;
  const id=state.track?.mode===mode?state.track.id:null;
  let chosen=0;
  state.miss=null;
  if (kind==="peak") chosen=series.reduce((best,f,i)=>f.length>series[best].length?i:best,0);
  if (kind==="gap") {
    chosen=series.findIndex((f,i)=>i>state.frame&&f.some(r=>r[7]>0&&(id===null||r[0]===id)));
    if (chosen<0) chosen=series.findIndex(f=>f.some(r=>r[7]>0&&(id===null||r[0]===id)));
  }
  if (kind==="miss") {
    const truth=state.modes.reference.frames;
    chosen=-1;
    const other=state.mode==="compare"?(mode==="adaptive"?"fixed":"adaptive"):null;
    for (let offset=1;offset<=series.length;offset++) {
      const i=(state.frame+offset)%series.length;
      const detail=other?rows(other,i):null;
      const missed=truth[i].filter(gt=>!series[i].some(track=>boxIou(gt,track)>=.5) &&
        (!detail || detail.some(track=>boxIou(gt,track)>=.5)))
        .sort((a,b)=>b[4]*b[5]-a[4]*a[5])[0];
      if (missed) {
        chosen=i;
        state.track=null;
        state.miss={frame:i,mode,box:missed};
        state.lastPanel="";
        break;
      }
    }
  }
  if (chosen<0) {
    error(kind==="miss" ? "No missed label was found for this view." : "No prediction is recorded for this selection.");
    return;
  }
  error("");
  video.pause();seek(chosen);
}
async function togglePlay() {
  if (video.paused) {
    if (video.ended) seek(0);
    try { await video.play(); } catch (e) { error("Playback could not start. "+e.message); }
  } else video.pause();
}
for (let index=0;index<6;index++) {
  const b=create("button");
  b.append(create("strong","R"+(index+1)),create("span","—"));
  b.addEventListener("click",()=>{state.tile=index;panel();});
  $("tile-map").append(b);
}
for (const key of ["tracks","paths","tiles","heat"]) $(key).addEventListener("click",()=>{
  state[key]=!state[key];
  $(key).setAttribute("aria-pressed",String(state[key]));draw();
});
$("scene").addEventListener("change",e=>loadScene(e.target.value));
$("run").addEventListener("change",e=>loadScene($("scene").value,e.target.value));
$("mode").addEventListener("change",e=>setMode(e.target.value));
$("divider").addEventListener("input",draw);
$("seek").addEventListener("input",e=>{video.pause();seek(Number(e.target.value));});
$("play").addEventListener("click",togglePlay);
$("prev").addEventListener("click",()=>{video.pause();seek(state.frame-1);});
$("next").addEventListener("click",()=>{video.pause();seek(state.frame+1);});
$("speed").addEventListener("change",e=>{video.playbackRate=Number(e.target.value);});
for (const kind of ["peak","gap","miss"]) $(kind).addEventListener("click",()=>pickBookmark(kind));
$("track-select").addEventListener("change",e=>{
  state.track=e.target.value?{mode:baseMode(),id:Number(e.target.value)}:null;panel();draw();
});
overlay.addEventListener("click",e=>{
  const rect=overlay.getBoundingClientRect(), layout=videoLayout(rect.width,rect.height);
  const localX=e.clientX-rect.left, x=(localX-layout.left)/layout.scale, y=(e.clientY-rect.top-layout.top)/layout.scale;
  const mode=state.mode==="compare"?(100*localX/rect.width<Number($("divider").value)?"fixed":"adaptive"):state.mode;
  state.layer=mode;
  state.miss=null;
  const hits=rows(mode,state.frame).filter(r=>x>=r[2]&&x<=r[2]+r[4]&&y>=r[3]&&y<=r[3]+r[5]);
  hits.sort((a,b)=>a[4]*a[5]-b[4]*b[5]);
  state.track=hits.length?{mode,id:hits[0][0]}:null;state.lastPanel="";
  panel();draw();drawTimeline();
});
$("export").addEventListener("click",()=>{
  const content=Object.entries(state.reports).map(([mode,r])=>({scene:r.scene,run:state.run.id,
    mode,hardware:r.hardware,frames:r.frames.length,metrics:r.metrics}));
  const url=URL.createObjectURL(new Blob([JSON.stringify(content,null,2)],{type:"application/json"}));
  const a=create("a");a.href=url;a.download="aether-"+state.scene.id+"-"+state.run.id+".json";a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});
for (const event of ["play","pause","ended"]) video.addEventListener(event,setPlaybackIcon);
video.addEventListener("loadedmetadata",()=>{refresh(0);video.playbackRate=Number($("speed").value);});
video.addEventListener("timeupdate",()=>{
  if (!("requestVideoFrameCallback" in video)) refresh(Math.floor(video.currentTime*state.scene.fps+.06));
});
video.addEventListener("error",()=>error("The video could not be loaded. Check the local media files."));
document.addEventListener("keydown",e=>{
  if (["BUTTON","SELECT","INPUT","A"].includes(e.target.tagName)||!state.scene) return;
  if (e.key===" "){e.preventDefault();togglePlay();}
  if (["ArrowLeft","ArrowRight"].includes(e.key)){
    e.preventDefault();video.pause();seek(state.frame+(e.key==="ArrowLeft"?-1:1));
  }
});
new ResizeObserver(()=>{if(state.scene){draw();drawTimeline();}}).observe($("stage"));
try {
  state.scenes=await getJSON("/scenes.json");
  if (!state.scenes.length) throw Error("No local clips found. Run python3 -m aether prepare and reload.");
  const link = new URLSearchParams(location.search);
  const scene = state.scenes.find(s=>s.id===link.get("scene")) ?? state.scenes[0];
  const run = scene.runs.some(r=>r.id===link.get("run")) ? link.get("run") : undefined;
  choices($("scene"),state.scenes.map(s=>[s.id,s.name]),scene.id);
  await loadScene(scene.id,run);
  const requestedView=link.get("view");
  if ([...$("mode").options].some(option=>option.value===requestedView)) setMode(requestedView);
  if (/^[1-9][0-9]*$/.test(link.get("frame")??"")) {
    const frame=Number(link.get("frame"))-1;
    if (video.readyState) seek(frame);
    else video.addEventListener("loadedmetadata",()=>seek(frame),{once:true});
  }
  watchVideo();
} catch(e) {
  error(e.message);$("status").textContent="Scene unavailable";
}
