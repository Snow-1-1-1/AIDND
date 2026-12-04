"use strict";
function selectedBackgroundSkills(model,base) {
  const b=model.customBackground;
  if(!b)return base?.skills||[];
  const swaps=new Map((b.swaps||"").split("、").map(pair=>pair.split("换成")));
  return (bookData.background.find(row=>row.name===b.skillBase)?.skills||[]).map(n=>swaps.get(n)||n);
}
function usesStartingWealth(model) {
  return model.customBackground ? model.customBackground.equipment==="职业起始财富" : !!model.startingWealth;
}
function backgroundPairs(model) {
  const b=model.customBackground;
  if(!b) {
    const gaming=bookData.background.find(row=>row.name===model.background)?.gaming_choices?.includes(model.gamingSet)
      ? [["赌具熟练",[model.gamingSet]]] : [];
    if(model.startingWealth){
      const pairs=[["起装方式",["职业起始财富"]]];
      if(model.background==="公会商人" && model.merchantTraining)pairs.push(["公会商人熟练项",[model.merchantTraining]]);
      return [...pairs,...gaming];
    }
    if(model.background==="骗子")return [["行骗道具",[model.scamProp||"作弊骰子"]]];
    const pairs=model.artisanKit ? [[({"侍僧":"祈祷用品","士兵":"游戏用具"}[model.background] || "背景起始工具"),[model.artisanKit]]] : [];
    if(model.background==="士兵" && model.soldierTrophy)pairs.push(["士兵战利品",[model.soldierTrophy]]);
    if(["艺人","角斗士"].includes(model.background) && model.admirerToken)pairs.push(["倾慕者信物",[model.admirerToken]]);
    if(["水手","海盗"].includes(model.background) && model.sailorCharm)pairs.push(["水手护身符",[model.sailorCharm]]);
    if(model.background==="公会商人" && model.merchantTraining)pairs.push(["公会商人熟练项",[model.merchantTraining]]);
    return [...pairs,...gaming];
  }
  return [["自定义背景名",[b.name]],["背景技能范例",[b.skillBase]],["背景特性范例",[b.feature]],
    ["背景装备方式",[b.equipment]],["背景工具或语言",b.training],["重复熟练替换",b.swaps?.split("、")],
    ["人物特点",b.traits],["人物理想",[b.ideal]],["人物牵绊",[b.bond]],["人物缺点",[b.flaw]]]
    .map(([key,values])=>[key,(values||[]).filter(Boolean).map(v=>key.startsWith("人物")?"「"+v+"」":v)]);
}
function validCustomBackground(model,unavailableLanguages) {
  const b=model.customBackground;
  if(!b)return true;
  return /^[\p{L}\p{N}_· -]{1,40}$/u.test(b.name||"") && !/待定|未定|没想好/.test(b.name) &&
    b.skillBase && b.feature && b.equipment && b.training.filter(Boolean).length===2 &&
    b.training[0]!==b.training[1] && !b.training.some(n=>unavailableLanguages.has(n));
}
function customBackgroundControls(block,model,refresh,unavailableLanguages) {
  const b=model.customBackground;
  block.append(element("p","small","以已选背景为装备范例，另选技能范例、背景特性，以及合计两项工具或语言。"),
    ruleAction("自定义背景","phb:p125-s8:1"));
  if(!b) {
    block.append(actionButton("自定义这个背景",()=>{model.customBackground={training:["",""],traits:["",""]};saveDraft(model);renderSheet();}));
    return;
  }
  function free(parent,label,value,write) {
    const row=element("label","small",label), input=element("input","wide-field");
    input.setAttribute("aria-label",label);input.value=value||"";input.maxLength=160;
    input.oninput=()=>{write(input.value.trim());saveDraft(model);refresh();};
    row.append(input);parent.append(row);
  }
  function select(label,value,options,write,parent=block,placeholder="待选择") {
    const row=element("label","small",label), box=element("select","wide-field");
    box.setAttribute("aria-label",label);box.append(new Option(placeholder,""));
    for(const [key,title] of options)box.append(new Option(title,key));
    box.value=value||"";box.onchange=()=>{write(box.value);saveDraft(model);renderSheet();};
    row.append(box);parent.append(row);
  }
  free(block,"自定义背景名",b.name,v=>b.name=v);
  function pruneSwaps() {
    const granted=new Set([...(bookData.background.find(row=>row.name===b.skillBase)?.skills||[]),...b.training]);
    b.swaps=(b.swaps||"").split("、").filter(pair=>{
      const [old,replacement]=pair.split("换成");
      return granted.has(old)&&replacement&&!granted.has(replacement);
    }).join("、");
  }
  select("技能范例",b.skillBase,bookData.background.filter(s=>s.is_base).map(s=>[s.name,s.name+" · "+s.skills.join("、")]),v=>{b.skillBase=v;pruneSwaps();});
  select("背景特性",b.feature,bookData.background.map(s=>[s.name,s.feature+" · "+s.name]),v=>b.feature=v);
  select("装备方式",b.equipment,[["范例装备包","采用"+model.background+"的装备包"],["职业起始财富","掷职业起始财富，自行购买装备"]],v=>b.equipment=v);
  const training=[...bookData.feat_tools.map(o=>o.name),...bookData.language.filter(o=>o.standard&&!unavailableLanguages.has(o.name)).map(o=>o.name)];
  for(let i=0;i<2;i++)select("工具或语言 "+(i+1),b.training[i],training.filter(n=>n!==b.training[1-i]).map(n=>[n,n]),v=>{b.training[i]=v;pruneSwaps();});
  const extra=element("details","spell-row");extra.append(element("summary","","重复熟练与人物设定"));block.append(extra);
  const skills=bookData.background.find(row=>row.name===b.skillBase)?.skills||[];
  const tools=b.training.filter(n=>bookData.feat_tools.some(row=>row.name===n));
  const swaps=new Map((b.swaps||"").split("、").filter(Boolean).map(pair=>pair.split("换成")));
  extra.open=swaps.size>0;
  extra.append(element("p","small","若种族、职业或专长也给予同一项熟练，可选一项同类熟练替换。"));
  for(const old of new Set([...skills,...tools,...swaps.keys()])) {
    const group=skills.includes(old)?bookData.skill:bookData.feat_tools;
    const choices=group.map(row=>row.name).filter(n=>!skills.includes(n)&&!tools.includes(n)&&
      (n===swaps.get(old)||![...swaps.values()].includes(n)));
    select(old+"的重复熟练替换",swaps.get(old),choices.map(n=>[n,n]),value=>{
      if(value)swaps.set(old,value);else swaps.delete(old);
      b.swaps=[...swaps].map(([from,to])=>from+"换成"+to).join("、");
    },extra,"保留"+old);
  }
  for(let i=0;i<2;i++)free(extra,"人物特点 "+(i+1),b.traits[i],v=>b.traits[i]=v);
  for(const [key,label] of [["ideal","人物理想"],["bond","人物牵绊"],["flaw","人物缺点"]])free(extra,label,b[key],v=>b[key]=v);
  block.append(actionButton("采用范例背景",()=>{delete model.customBackground;saveDraft(model);renderSheet();}));
}
