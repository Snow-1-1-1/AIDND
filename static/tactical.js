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

function drawBattleMap() {
  if(!tacticalView||!tacticalDetails.open||!battleMap.clientWidth)return;
  const units=tacticalView.units.filter(u=>!u.out&&Number.isFinite(u.position));
  const marks=[...units,...tacticalView.sounds.map(position=>({position,name:"响动",sound:true}))];
  battleMap.replaceChildren();
  if(!marks.length)return;
  const points=marks.map(u=>u.position);
  const low=Math.floor(Math.min(...points)/5)*5, high=Math.max(low+5,Math.ceil(Math.max(...points)/5)*5);
  const span=high-low, pad=40, width=Math.max(battleMap.clientWidth,pad*2+span*2.8);
  const scale=(width-2*pad)/span;
  const svg=svgNode("svg",{width,role:"img","aria-label":"战线位置，每小格五尺"},battleMap);
  const defs=svgNode("defs",{},svg);
  const tick=svgNode("pattern",{id:"tactical-ticks",x:pad,width:5*scale,height:9,patternUnits:"userSpaceOnUse"},defs);
  svgNode("path",{d:"M0 0V9",stroke:"#71654e","stroke-width":2},tick);
  svgNode("rect",{x:pad-0.1,y:24,width:width-2*pad+1,height:8,fill:"url(#tactical-ticks)"},svg);
  svgNode("line",{x1:pad,y1:31,x2:width-pad,y2:31,stroke:"#71654e"},svg);
  const step=Math.max(1,Math.ceil(52/(5*scale)))*5;
  for(let n=low;n<=high;n+=step)svgNode("text",{x:pad+(n-low)*scale,y:17,"text-anchor":"middle"},svg,n+" 尺");
  const guides=svgNode("g",{stroke:"#897954",opacity:.4},svg);
  const lanes=[];
  for(const u of marks.sort((a,b)=>a.position-b.position)) {
    const x=pad+(u.position-low)*scale;
    const name=u.name.length>12?u.name.slice(0,11)+"…":u.name;
    const label=svgNode("text",{},svg,!u.sound&&!u.ally&&Number.isFinite(u.distance)?name+" · "+distanceLabel(u):name);
    const size=label.getComputedTextLength()+22;
    const left=Math.max(2,Math.min(x-size/2,width-size-2));
    let lane=lanes.findIndex(end=>end+8<left);
    if(lane<0)lane=lanes.length;
    lanes[lane]=left+size;
    const y=50+lane*29;
    const color=u.sound?"#71654e":u.ally?"#315a48":"#854636";
    svgNode("path",{d:"M"+x+" 32V"+(y-10)},guides);
    svgNode("rect",{x:left,y:y-11,width:size,height:22,rx:6,fill:"#f6efdc",stroke:u.slot&&u.slot===tacticalView.active_slot?"#b39564":color,"stroke-width":u.slot&&u.slot===tacticalView.active_slot?3:1},svg);
    label.setAttribute("x",left+11);label.setAttribute("y",y+4);label.setAttribute("fill",color);svg.append(label);
  }
  svg.setAttribute("height",38+lanes.length*29);
}

function renderTactics(view,table) {
  tacticalPanel.hidden=!view.round;
  tacticalView=view.round?view:null;
  if(!view.round){tacticalKey=null;return;}
  const key="aidm.tactics."+table+"."+view.encounter;
  if(key!==tacticalKey){
    tacticalKey=key;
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
let tacticalWidth=0;
new ResizeObserver(([entry])=>{
  if(entry.contentRect.width!==tacticalWidth){tacticalWidth=entry.contentRect.width;drawBattleMap();}
}).observe(battleMap);
