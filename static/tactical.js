"use strict";

const tacticalPanel=document.querySelector("#tactics");
const tacticalDetails=tacticalPanel.querySelector("details");
const battleMap=tacticalPanel.querySelector(".battle-map");
let tacticalKey=null, tacticalView=null;

function distanceLabel(u) {
  return (u.distance<=5?"贴身 ":"距主角 ")+Number(u.distance.toFixed(1))+" 尺";
}

function svgNode(tag,attrs,parent,text) {
  const node=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
  if(text!=null)node.textContent=text;
  parent.append(node);
  return node;
}

const camera={top:false,zoom:1,dx:0,dy:0};
const template=tacticalPanel.querySelector("#map-template");
let drag=null, paintPointer=null;

function resetCamera(){Object.assign(camera,{zoom:1,dx:0,dy:0});}
function drawBattleMap(){
  if(!tacticalView||!tacticalDetails.open||!battleMap.clientWidth)return;
  const units=tacticalView.units.filter(u=>!u.out&&Number.isFinite(u.position));
  const hero=units.find(u=>u.role==="hero");
  const xyz=u=>u.coords||[u.position,0,u.height||0];
  const marks=[...(tacticalView.landmarks||[]).map(m=>({...m,terrain:true})),
    ...tacticalView.sounds.map(coords=>({coords:Array.isArray(coords)?coords:[coords,0,0],name:"响动",terrain:true})),...units];
  const width=battleMap.clientWidth,height=battleMap.clientHeight;
  const plane=([x,y,z])=>camera.top?[x,-y]:[(x-y)*.866,(x+y)*.5-z];
  const points=marks.flatMap(m=>[plane(xyz(m)),plane([...xyz(m).slice(0,2),0])]);
  points.push([0,0]);
  const bounds=[0,1].map(i=>[Math.min(...points.map(p=>p[i])),Math.max(...points.map(p=>p[i]))]);
  const scale=Math.max(.005,Math.min(6,(width-50)/(20+bounds[0][1]-bounds[0][0]),(height-50)/(20+bounds[1][1]-bounds[1][0])))*camera.zoom;
  const origin=bounds.map(([a,b],i)=>(i?height:width)/2-(a+b)*scale/2+(i?camera.dy:camera.dx));
  const project=p=>plane(p).map((v,i)=>origin[i]+v*scale);
  const ground=([px,py])=>{
    const x=(px-origin[0])/scale,y=(py-origin[1])/scale;
    return camera.top?[x,-y,0]:[x/1.732+y,y-x/1.732,0];
  };
  const corners=(x,y,rx,ry,z=0)=>[[-rx,-ry],[rx,-ry],[rx,ry],[-rx,ry]].map(([a,b])=>project([x+a,y+b,z])).join(" ");
  const svg=svgNode("svg",{width:"100%",height,viewBox:"0 0 "+width+" "+height,role:"group","aria-label":"战术方格，每格五尺"},document.createDocumentFragment());
  const pencil="#867658",green="#315a48",ink="#433f36";
  const defs=svgNode("defs",{},svg);
  // A transformed repeating tile keeps even a very long battlefield bounded in DOM size.
  const [vx,vy]=plane([5,0,0]),[wx,wy]=plane([0,5,0]);
  const grid=svgNode("pattern",{id:"map-grid",width:1,height:1,patternUnits:"userSpaceOnUse",
    patternTransform:"matrix("+[vx*scale,vy*scale,wx*scale,wy*scale,...origin].join(" ")+")"},defs);
  // The pattern matrix scales its strokes too. Use the projected spacing
  // perpendicular to each grid line to keep its screen width at one pixel.
  const spacing=scale*Math.abs(vx*wy-vy*wx)/Math.hypot(vx,vy);
  svgNode("rect",{x:0,y:0,width:1,height:1,fill:"none",stroke:pencil,
    "stroke-width":Math.min(.25,1/spacing),opacity:.32},grid);
  svgNode("rect",{width,height,fill:"url(#map-grid)"},svg);
  function disc(p,r,attrs,parent=svg){
    const [x,y]=project(p);
    return svgNode("ellipse",{cx:x,cy:y,rx:r*scale*(camera.top?1:Math.sqrt(1.5)),ry:r*scale*(camera.top?1:Math.SQRT1_2),...attrs},parent);
  }
  const line=(a,b,attrs,parent=svg)=>svgNode("line",{x1:a[0],y1:a[1],x2:b[0],y2:b[1],...attrs},parent);
  for(const z of tacticalView.zones||[]){
    const attrs={fill:"#769086",opacity:.32,stroke:green};
    if(z.shape==="box"){
      const [x,y,h]=z.coords;
      svgNode("polygon",{points:corners(x,y,z.length/2,z.width/2,h),...attrs},svg);
      if(!camera.top&&z.height){
        svgNode("polygon",{points:corners(x,y,z.length/2,z.width/2,h+z.height),...attrs},svg);
        for(const a of [-1,1])for(const b of [-1,1]){
          const p=[x+a*z.length/2,y+b*z.width/2,h];
          line(project(p),project([p[0],p[1],h+z.height]),{stroke:green,opacity:.4});
        }
      }
    }
    else if(z.end)line(project(z.coords),project(z.end),{stroke:green,opacity:.4,"stroke-width":4});
    else disc(z.coords,z.radius,attrs);
    const [x,y]=project(z.coords);svgNode("text",{x,y,fill:green},svg,z.name);
  }
  if(hero&&tacticalView.active_slot==="hero"&&tacticalView.budget)
    disc([...xyz(hero).slice(0,2),0],tacticalView.budget.feet,{fill:"none",stroke:green,"stroke-dasharray":"5 5"});
  const overlay=svgNode("g",{"pointer-events":"none"},svg);
  const pieces=[],labels=[];
  const guide=svgNode("g",{"pointer-events":"none"},svg);
  const detail=m=>{
    guide.replaceChildren();
    if(!hero||m.terrain)return;
    line(project(xyz(hero)),project(xyz(m)),{stroke:"#a77d38","stroke-dasharray":"4 3"},guide);
    const h=xyz(m)[2]-xyz(hero)[2],d=m.distance||0;
    svgNode("text",{x:8,y:height-8,class:"map-readout"},guide,m.name+" · "+Number(d.toFixed(1))+" 尺 · 高 "+(h>=0?"+":"")+h+" 尺 · "+[m.wound,...m.conditions].join(" "));
  };
  for(const m of marks.sort((a,b)=>project(xyz(a))[1]-project(xyz(b))[1])){
    const p=xyz(m),[x,y]=project(p),base=project([p[0],p[1],0]);
    const color=m.terrain?pencil:m.ally?green:"#854636";
    if(p[2]){
      svgNode("polygon",{points:corners(p[0],p[1],2,2),fill:pencil,opacity:.28},svg);
      line(base,[x,y],{stroke:pencil,"stroke-dasharray":"2 3"});
    }
    const g=svgNode("g",{tabindex:0,role:"img","aria-label":m.name+(m.terrain?"":" "+distanceLabel(m)+" "+m.wound)},svg);
    const piece=svgNode(m.terrain?"rect":"circle",m.terrain?{x:x-4,y:y-4,width:8,height:8,fill:color}:{cx:x,cy:y,r:6,fill:color,stroke:m.slot===tacticalView.active_slot?"#b39564":"#f6efdc","stroke-width":2.5},g);
    const title=m.name+(p[2]?" ↑"+p[2]+"尺":"");
    let ly=y-9,lx=Math.max(3,Math.min(width-title.length*12,x+5));
    while(labels.some(([left,right,by])=>Math.abs(ly-by)<14&&left<lx+title.length*12&&right>lx))ly+=15;
    labels.push([lx,lx+title.length*12,ly]);
    svgNode("text",{x:lx,y:ly,class:"map-label",fill:color},g,title);
    for(const event of ["pointerenter","focus"])g.addEventListener(event,()=>{
      detail(m);
      if(event==="focus")paintPointer?.(...project([p[0],p[1],0]));
    });
    for(const event of ["pointerleave","blur"])g.addEventListener(event,()=>guide.replaceChildren());
    pieces.push([m,piece]);
  }
  svg.append(guide);
  svgNode("text",{x:8,y:16,fill:ink},svg,"5 尺 / 格　前 +X　侧 +Y　高 +Z");
  const rulerY=height-20,ruler=Math.max(5,Math.round(60/scale/5)*5);
  line([8,rulerY],[8+ruler*scale,rulerY],{stroke:pencil});
  for(const n of [0,ruler]){
    line([8+n*scale,rulerY-3],[8+n*scale,rulerY+3],{stroke:pencil});
    svgNode("text",{x:8+n*scale,y:rulerY-5,fill:pencil},svg,n+"尺");
  }
  const axisOrigin=[width-44,28];
  for(const [v,t] of [[[1,0,0],"X"],[[0,1,0],"Y"],[[0,0,1],"Z"]]){
    const [dx,dy]=plane(v),b=[axisOrigin[0]+18*dx,axisOrigin[1]+18*dy];
    if(!dx&&!dy)continue;
    line(axisOrigin,b,{stroke:pencil});svgNode("text",{x:b[0],y:b[1],fill:pencil},svg,t);
  }
  paintPointer=(px,py)=>{
    overlay.replaceChildren();
    for(const [,el] of pieces)el.classList.remove("in-template");
    if(!template.value||!hero)return;
    const h=xyz(hero),pointer=ground([px,py]).map(n=>5*Math.round(n/5)),sphere=template.value==="sphere";
    const center=sphere?pointer:h,r=sphere?20:template.value==="range"?30:15;
    const aim=[pointer[0]-h[0],pointer[1]-h[1]],len=Math.hypot(...aim)||1;
    function includes(p){
      const [x,y,z]=p.map((v,i)=>v-center[i]),along=(x*aim[0]+y*aim[1])/len;
      return Math.hypot(x,y,z)<=r+.001&&(template.value!=="cone"||(along>0&&Math.hypot((x*aim[1]-y*aim[0])/len,z)<=along/2));
    }
    for(let x=Math.floor((center[0]-r)/5)*5;x<=center[0]+r;x+=5)
      for(let y=Math.floor((center[1]-r)/5)*5;y<=center[1]+r;y+=5)
        if(includes([x,y,0]))svgNode("polygon",{points:corners(x,y,2.5,2.5),fill:"#bc8b44",opacity:.32},overlay);
    for(const [m,el] of pieces)el.classList.toggle("in-template",!m.terrain&&includes(xyz(m)));
  };
  battleMap.replaceChildren(svg);
}
function zoomMap(factor){camera.zoom=Math.min(12,Math.max(.2,camera.zoom*factor));drawBattleMap();}
tacticalPanel.querySelector(".map-tools").addEventListener("click",event=>{
  const btn=event.target.closest("[data-map]");if(!btn)return;
  switch(btn.dataset.map){
    case "in":return zoomMap(1.3);
    case "out":return zoomMap(1/1.3);
    case "view":camera.top=!camera.top;btn.textContent=camera.top?"2.5D 立体":"俯视方格";btn.setAttribute("aria-pressed",String(camera.top));break;
    case "reset":resetCamera();break;
  }
  drawBattleMap();
});
template.addEventListener("change",drawBattleMap);
battleMap.addEventListener("wheel",e=>{e.preventDefault();zoomMap(e.deltaY<0?1.15:1/1.15);},{passive:false});
battleMap.addEventListener("pointerdown",e=>{if(e.button===0){drag=[e.clientX,e.clientY];battleMap.setPointerCapture(e.pointerId);}});
battleMap.addEventListener("pointermove",e=>{
  if(drag){camera.dx+=e.clientX-drag[0];camera.dy+=e.clientY-drag[1];drag=[e.clientX,e.clientY];drawBattleMap();return;}
  const r=battleMap.getBoundingClientRect();paintPointer?.(e.clientX-r.left,e.clientY-r.top);
});
battleMap.addEventListener("lostpointercapture",()=>{drag=null;});
battleMap.addEventListener("keydown",e=>{
  const step={ArrowLeft:[20,0],ArrowRight:[-20,0],ArrowUp:[0,20],ArrowDown:[0,-20]}[e.key];
  if(step){e.preventDefault();camera.dx+=step[0];camera.dy+=step[1];drawBattleMap();}
});

function renderTactics(view,table) {
  tacticalPanel.hidden=!view.round;
  tacticalView=view.round?view:null;
  if(!view.round){tacticalKey=null;return;}
  const key="aidm.tactics."+table+"."+view.encounter;
  if(key!==tacticalKey){
    tacticalKey=key;resetCamera();
    try{tacticalDetails.open=sessionStorage.getItem(key)!=="folded";}catch{tacticalDetails.open=true;}
  }
  const list=tacticalPanel.querySelector("ol");
  list.replaceChildren();
  for(const u of view.units){
    const badge=document.createElement("li");
    badge.className=u.ally?"ally":"foe";
    if(u.slot===view.active_slot)badge.setAttribute("aria-current","step");
    if(u.out)badge.classList.add("out");
    const name=document.createElement("strong");name.textContent=u.name;badge.append(name);
    const labels=[u.ally?"HP "+u.hp+"/"+u.max_hp+(u.temp_hp?" +"+u.temp_hp+" 临时":""):u.wound];
    if(!u.ally&&Number.isFinite(u.distance))labels.push(distanceLabel(u));
    if(u.ally&&u.out)labels.push(u.wound);
    if(u.height)labels.push("高度 "+u.height+" 尺");
    if(u.surprised)labels.push("受突袭");
    badge.append(document.createTextNode([...labels,...u.conditions].join(" · ")));list.append(badge);
  }
  const b=view.budget, budget=tacticalPanel.querySelector(".turn-budget");
  budget.hidden=!b;
  budget.textContent=b?"剩余　动作 "+b.action+"　附赠动作 "+b.bonus+"　反应 "+b.reaction+"　移动 "+b.feet+" 尺"+(b.haste?"　加速动作 "+b.haste:""):"";
  drawBattleMap();
}

tacticalDetails.addEventListener("toggle",()=>{
  if(tacticalKey){try{sessionStorage.setItem(tacticalKey,tacticalDetails.open?"open":"folded");}catch{}}
  drawBattleMap();
});
new ResizeObserver(drawBattleMap).observe(battleMap);
