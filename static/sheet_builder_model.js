"use strict";

/* Character creation draft state & rule validation helpers (split from sheet.js). */
function buildDraft() {
  const mem=builders[selectedActor];
  if(!mem._loaded) {
    try { Object.assign(mem,JSON.parse(storageGet("builder."+selectedActor)||"{}")); } catch {}
    if(selectedActor==="hero" && !mem.name?.trim() && game.unfinished_hero_name)mem.name=game.unfinished_hero_name;
    mem._loaded=true;
  }
  if(selectedActor==="hero" && bookData && !mem._recoveredChoices && game.unfinished_hero_choices) {
    const recovered=game.unfinished_hero_choices;
    const allocation=game.unfinished_ability_allocation;
    if(allocation && !game.ability_drafts?.hero && !mem.abilityMethod && !mem.ability) {
      mem.abilityMethod=allocation.method==="point_buy"?"27点购点":"标准数组";
      mem.ability=Object.entries(allocation.base).map(([key,v])=>attrNames[key]+v).join("，");
    }
    for(const key of ["race","class","background"]) {
      const value=recovered[key];
      if(!mem[key] && bookData[key]?.some(entry=>entry.name===value))mem[key]=value;
    }
    if(mem.background==="骗子" && !mem.scamProp && game.unfinished_scam_prop)mem.scamProp=game.unfinished_scam_prop;
    if(mem.class==="战士" && !mem.style && recovered.style)mem.style=recovered.style;
    if(mem.background===recovered.background && !mem.artisanKit && game.unfinished_background_kit)
      mem.artisanKit=game.unfinished_background_kit;
    if(mem.race===recovered.race && !Array.isArray(mem.raceAbility) && game.unfinished_race_abilities?.length)
      mem.raceAbility=game.unfinished_race_abilities.map(key=>attrNames[key]);
    if(mem.race===recovered.race && !Array.isArray(mem.raceSkill) && game.unfinished_race_skills?.length)
      mem.raceSkill=[...game.unfinished_race_skills];
    if(mem.class===recovered.class && mem.race===recovered.race && mem.background===recovered.background && !Array.isArray(mem.skill) && game.unfinished_class_skills?.length)
      mem.skill=[...game.unfinished_class_skills];
    if(mem.race===recovered.race && mem.background===recovered.background && !Array.isArray(mem.language) && game.unfinished_extra_languages?.length)
      mem.language=[...game.unfinished_extra_languages];
    if(mem.race===recovered.race && !mem.racialSpell && game.unfinished_racial_cantrip)
      mem.racialSpell=game.unfinished_racial_cantrip;
    if(mem.race===recovered.race && !mem.dwarfTool && game.unfinished_dwarf_tool)
      mem.dwarfTool=game.unfinished_dwarf_tool;
    const first=game.unfinished_first_feat;
    if(mem.race==="变体人类" && !mem.feat && first) {
      const feat=bookData.feat?.find(row=>row.name===first.name);
      if(feat) {
        mem.feat=feat.name;
        mem.featParams={};
        const data=first.choices, spells=Array.isArray(data.spells)?data.spells:[];
        for(const [key,count] of Object.entries(feat.parameters)) {
          let value=data[key];
          if(key==="ability")value=attrNames[value];
          if(key==="cantrips" || key==="rituals")value=spells.slice(0,count);
          if(key==="spell")value=spells[2];
          const values=Array.isArray(value)?value:[value];
          if(values.length===count && values.every(v=>typeof v==="string" && v))mem.featParams[key]=values;
        }
      }
    }
    if(!mem.subclass && mem.class===recovered.class &&
       bookData.subclass?.some(entry=>entry.level===1 && entry.owner===mem.class && entry.name===recovered.subclass)) {
      mem.subclass=recovered.subclass;
    }
    const ancestors=game.unfinished_ancestors;
    const magic=game.unfinished_class_spells;
    if(mem.class===recovered.class && magic?.spell) {
      const skipDaily=mem.noDailySpells && ["牧师","德鲁伊"].includes(mem.class);
      const local=mem.spell||[];
      const ranks=new Map(bookData.spell.map(row=>[row.name,row.rank]));
      const localRanks=new Set(local.map(name=>ranks.get(name)));
      let recoverable=magic.spell;
      if(mem.class==="牧师" && mem.subclass!==recovered.subclass) {
        const automatic=bookData.class.find(job=>job.name==="牧师")?.magic?.domain[mem.subclass]||[];
        recoverable=recoverable.filter(name=>!automatic.includes(name));
        if(!localRanks.has(1) && magic.spell.some(n=>automatic.includes(n)) && !recoverable.some(n=>ranks.get(n)===1))
          mem.noDailySpells=true;
      }
      if(mem.class==="邪术师" && mem.subclass!==recovered.subclass) {
        const expanded=bookData.class.find(job=>job.name===mem.class)?.magic?.expanded[mem.subclass]||[];
        recoverable=recoverable.filter(name=>expanded.includes(name) ||
          bookData.spell.some(row=>row.name===name && row.owners.includes(mem.class)));
      }
      mem.spell=[...local,...recoverable.filter(name=>!localRanks.has(ranks.get(name)) && !(skipDaily && ranks.get(name)>0))];
      if(magic.noDailySpells && !localRanks.has(1))mem.noDailySpells=true;
      if(Array.isArray(magic.prepared) && !mem.prepared?.length && !mem.noDailySpells) {
        mem.prepared=magic.prepared.filter(name=>mem.spell.includes(name));
        mem.noDailySpells=mem.prepared.length===0;
      }
    }
    if(mem.class==="牧师" && mem.subclass==="知识领域") {
      for(const key of ["blessingSkills","blessingLanguages"]) {
        const picks=game.unfinished_knowledge_blessing?.[key];
        if(!mem[key]?.length && picks?.length)mem[key]=[...picks];
      }
    }
    if(mem.race==="龙裔" && !mem.ancestry && ancestors?.ancestry)mem.ancestry=ancestors.ancestry;
    if(mem.class==="术士" && mem.subclass==="龙族血脉" && !mem.dragonAncestor && ancestors?.dragonAncestor)
      mem.dragonAncestor=ancestors.dragonAncestor;
    Object.defineProperty(mem,"_recoveredChoices",{value:true,configurable:true});
  }
  if(game.ability_drafts?.[selectedActor] && !mem.abilityMethod && !mem.ability)mem.abilityMethod="掷骰";
  return mem;
}
function saveDraft(model) { storageSet("builder."+selectedActor,JSON.stringify(model)); }
function raceFields(model) {
  return [["种族加值",model.raceAbility],["种族技能",model.raceSkill],["种族戏法",model.racialSpell?[model.racialSpell]:[]],
    ["巨龙先祖",model.subclass==="龙族血脉"&&model.dragonAncestor?[model.dragonAncestor]:[]],
    ["矮人工艺",model.dwarfTool?[model.dwarfTool]:[]],["龙族先祖",model.ancestry?[model.ancestry]:[]],
    ["首级专长",model.feat?[model.feat]:[]],...Object.entries(model.featParams||{}).map(([key,v])=>[featLabels[key],v.filter(Boolean)])];
}
function blessingFields(model) {
  return model.class==="牧师"&&model.subclass==="知识领域"?
    [["知识祝福技能",model.blessingSkills],["知识祝福语言",model.blessingLanguages]]:[];
}
function builderText(model,job) {
  const draft=game.ability_drafts?.[selectedActor];
  const scores=model.abilityMethod==="掷骰"&&draft?
    Object.entries(rolledAssignments(model,draft)).map(([key,value])=>attrNames[key]+value).join("、"):model.ability;
  const pairs = [["名字",model.name],["种族",model.race],["职业",model.class],["背景",model.background],
                 ["属性（种族加值前）",scores],["生成属性方式",model.abilityMethod],["额外语言",model.language],["职业技能",model.skill],["起始装备",usesStartingWealth(model)?"":Object.entries(model.gear||{}).map(([i,v])=>"第"+(+i+1)+"组 "+v).join("、")],
                 ...buildSpellFields(model,job),["子职",model.subclass],["战斗风格",model.style],["建卡饰品",model.rollTrinket?"按饰品表掷骰":""],["职业工具",model.classTools],...blessingFields(model),...raceFields(model),...backgroundPairs(model)];
  return "我想为"+actorText()+"建卡。"+pairs.filter(([,v])=>v?.length)
    .map(([k,v])=>k+"选"+(Array.isArray(v)?v.join("、"):v)+"。").join("")+"请保留这些选择，按手册带我完成剩余步骤。"+bodyDraft(model);
}
function bodyDraft(model) {
  if(model.bodyMethod==="roll")return "身高与体重按手册掷骰。";
  if(model.bodyMethod==="manual"&&model.heightCm&&model.weightKg)return "身高"+model.heightCm+"厘米，体重"+model.weightKg+"公斤。";
  return "";
}
function spellSelections(model) {
  const spellRows=bookData.spell;
  return [0,1].map(rank=>(model.spell||[]).filter(name=>spellRows.some(s=>s.name===name&&s.rank===rank)));
}
function wizardBook(leveled,magic) {
  if(leveled.length)return leveled;
  return (magic?.recommended||[]).filter(name=>bookData.spell.some(s=>s.name===name&&s.rank===1));
}
function buildSpellFields(model,job) {
  const [cantrips,leveled]=spellSelections(model);
  const mode=job?.magic?.mode;
  const label=mode==="book"?"法术书一环法术":mode==="prepared"?"今日准备":"已知一环法术";
  const daily=mode==="prepared"?leveled:model.prepared;
  const preparation=daily?.length?daily:model.noDailySpells?["无"]:[];
  return [["职业戏法",cantrips],[label,mode==="prepared"?preparation:leveled],
          ["今日准备",mode==="book"?preparation:[]]];
}
function abilitySelection(model) {
  if(model.abilityMethod==="掷骰") {
    const draft=game.ability_drafts?.[selectedActor];
    if(!draft)return null;
    const assigned=rolledAssignments(model,draft);
    const sorted=nums=>[...nums].sort((a,b)=>a-b).join(",");
    return Object.keys(assigned).length===6 && sorted(Object.values(assigned))===sorted(draft.pool)?assigned:null;
  }
  const result=fixedAssignments(model);
  if(!result||Object.keys(result).length!==6)return null;
  const values=Object.values(result);
  const legal=model.abilityMethod==="27点购点"?values.reduce((sum,v)=>sum+pointCosts[v-8],0)<=27:
    values.sort((a,b)=>a-b).join(",")==="8,10,12,13,14,15";
  return legal?result:null;
}
const pointCosts=[0,1,2,3,4,5,7,9];
function fixedAssignments(model) {
  if(!model.ability)return {};
  const names=Object.entries(attrNames);
  const fields=model.ability.trim().split(/[、，,\s]+/);
  const result={};
  for(const field of fields) {
    const entry=names.find(([,name])=>field.startsWith(name));
    if(!entry||entry[0] in result)return null;
    const number=field.slice(entry[1].length);
    if(!/^(?:[89]|1[0-5])$/.test(number))return null;
    result[entry[0]]=Number(number);
  }
  return result;
}
function fixedControls(block,model) {
  const pointBuy=model.abilityMethod==="27点购点";
  const choices=fixedAssignments(model)||{};
  const spent=Object.values(choices).reduce((sum,v)=>sum+pointCosts[v-8],0);
  block.append(element("p","small",pointBuy?"剩余 "+(27-spent)+" / 27 点":"标准数组每个数值可分配一次"));
  const group=element("div","roll-distribution");
  for(const [key,name] of Object.entries(attrNames)) {
    const label=element("label","",name),input=element("select","wide-field");
    input.setAttribute("aria-label","基础"+name);
    const empty=element("option","","待分配");empty.value="";input.append(empty);
    for(const v of pointBuy?[8,9,10,11,12,13,14,15]:[15,14,13,12,10,8]) {
      const option=element("option","",String(v));option.value=String(v);
      option.disabled=pointBuy?spent-(pointCosts[choices[key]-8]||0)+pointCosts[v-8]>27:
        Object.entries(choices).some(([other,value])=>other!==key && value===v);
      input.append(option);
    }
    input.value=choices[key]??"";
    input.onchange=()=>{
      if(input.value)choices[key]=Number(input.value);else delete choices[key];
      model.ability=Object.entries(choices).map(([k,v])=>attrNames[k]+v).join("，");
      saveDraft(model);renderSheet();
    };
    label.append(input);group.append(label);
  }
  block.append(group);
}
function rolledAssignments(model,draft) {
  return model.rollPool===JSON.stringify([draft.pool,draft.assigned])?{...model.rollChoices}:{...draft.assigned};
}
function rolledControls(block,model) {
  const draft=game.ability_drafts?.[selectedActor];
  if(!draft) {
    block.append(chatAction("掷六组初始属性","为"+actorText()+"掷六组初始属性。","action-btn"));
    return;
  }
  const choices=rolledAssignments(model,draft);
  block.append(element("p","small","实际骰值 "+draft.pool.join("、")));
  const group=element("div","roll-distribution");
  for(const [key,name] of Object.entries(attrNames)) {
    const label=element("label","",name), input=element("select","wide-field");
    input.setAttribute("aria-label","掷骰分配"+name);
    const empty=element("option","","待分配");empty.value="";input.append(empty);
    for(const n of [...new Set(draft.pool)].sort((a,b)=>b-a)) {
      const available=draft.pool.filter(v=>v===n).length-Object.entries(choices).filter(([k,v])=>k!==key&&v===n).length;
      const opt=element("option","",String(n));opt.value=String(n);opt.disabled=available<=0;
      input.append(opt);
      if(available<=0 && choices[key]!=null && choices[key]!==n) {
        for(const [other,value] of Object.entries(choices)) {
          if(value!==n)continue;
          const swap=element("option","",n+"（与"+attrNames[other]+"对调）");
          swap.value="swap:"+other;input.append(swap);
        }
      }
    }
    input.value=choices[key]??"";
    input.onchange=()=>{
      if(input.value.startsWith("swap:")) {
        const other=input.value.slice(5);
        [choices[key],choices[other]]=[choices[other],choices[key]];
      } else if(input.value)choices[key]=Number(input.value);
      else delete choices[key];
      model.rollPool=JSON.stringify([draft.pool,draft.assigned]);model.rollChoices=choices;
      saveDraft(model);renderSheet();
    };
    label.append(input);group.append(label);
  }
  block.append(group);
}
const gearCategories=["军用","军用近战","简易","简易近战","乐器"];
const prettyGear=s=>s.replaceAll("*"," × ").replaceAll("+"," 和 ");
const rawGear=s=>s.replaceAll(/\s/g,"").replaceAll("×","*").replaceAll("和","+");
function gearSections(model,job) {
  if((usesStartingWealth(model))||!Object.keys(model.gear||{}).length)return [];
  return job.gear.map((group,i)=>{
    if(model.gear[i])return rawGear(model.gear[i]);
    return !group.includes("|")&&!group.split("+").some(v=>gearCategories.includes(v))?group:"";
  });
}
function missingGearChoices(model,job) {
  const missing=[];
  gearSections(model,job).forEach((value,i)=>{
    const group=job.gear[i];
    const pending=(value || group).split("+").filter(part=>gearCategories.includes(part));
    if(value && !pending.length)return;
    const label=part=>part==="乐器" ? part : part+"武器";
    const choice=(!value && group.includes("|"))
      ? group.split("|").map(prettyGear).join(" 或 ")
      : pending.map(label).join("、");
    missing.push("第 "+(i+1)+" 组（"+choice+"）");
  });
  return missing;
}
function quickBuildText(model,job) {
  const scores=abilitySelection(model);
  const pairs=[["职业技能",model.skill],["战斗风格",model.style?[model.style]:[]],...buildSpellFields(model,job),
    ["子职",model.subclass?[model.subclass]:[]],["职业工具",model.classTools],...blessingFields(model),
    [(model.abilityMethod||"标准数组")+"属性",scores?Object.entries(scores).map(([k,v])=>attrNames[k]+v):[]],
    ["起始装备",gearSections(model,job).map(s=>prettyGear(s).replaceAll(" ",""))],["建卡饰品",model.rollTrinket?["按饰品表掷骰"]:[]],["额外语言",model.language],...raceFields(model),...backgroundPairs(model)];
  const fields=pairs.filter(([,v])=>v?.length).map(([k,v])=>k+"选"+v.join("、")+"。").join("");
  const [cantrips,leveled]=spellSelections(model);
  const partial=(cantrips.length>0 && cantrips.length<job.magic?.cantrips) ||
    (leveled.length>0 && job.magic?.mode!=="prepared" && leveled.length<job.magic?.known);
  return "请为"+actorText()+"「"+model.name+"」建卡：种族为"+model.race+"，职业为"+model.class+"，背景为"+model.background+"。"+fields+(fields&&!partial?"保留以上自选，":"")+"其余按手册快速建卡。"+bodyDraft(model);
}
function chooseBuild(key,row) {
  const model=buildDraft();
  if(["spell","prepared","skill","language","raceAbility","raceSkill","blessingSkills","blessingLanguages"].includes(key)) {
    const values=model[key]||[];
    model[key]=values.includes(row.name)?values.filter(v=>v!==row.name):[...values,row.name];
    if(key==="prepared" || key==="spell" && ["牧师","德鲁伊"].includes(model.class) && bookData.spell.some(s=>s.name===row.name&&s.rank===1))delete model.noDailySpells;
    if(key==="spell" && values.includes(row.name))model.prepared=(model.prepared||[]).filter(s=>s!==row.name);
  } else {
    if(key==="class"||key==="subclass"){delete model.blessingSkills;delete model.blessingLanguages;delete model.dragonAncestor;}
    if(key==="class"){delete model.style;delete model.noDailySpells;}
    if(key==="class" && model.class!==row.name) {
      delete model.classTools;
      if(model.skill)model.skill=model.skill.filter(name=>row.skills?.includes(name));
      delete model.spell;delete model.prepared;delete model.gear;delete model.gearTypes;delete model.subclass;
    }
    if(key==="background" && model.background!==row.name) {
      const granted=selectedBackgroundSkills(model,row);
      if(model.skill)model.skill=model.skill.filter(name=>!granted.includes(name));
      if(model.raceSkill)model.raceSkill=model.raceSkill.filter(name=>!granted.includes(name));
      if(!row.kit_options?.includes(model.artisanKit))delete model.artisanKit;
    }
    if(key==="race"&&model.race!==row.name) {
      for(const k of ["raceAbility","raceSkill","racialSpell","dwarfTool","feat","featParams","ancestry","language"])delete model[k];
      if(model.skill && row.skills?.length)model.skill=model.skill.filter(name=>!row.skills.includes(name));
    }
    if(key==="feat")delete model.featParams;
    model[key]=model[key]===row.name?null:row.name;
    if(key==="subclass" && model.class==="牧师" && model.subclass && model.spell?.length) {
      const automatic=bookData.class.find(job=>job.name==="牧师").magic.domain[model.subclass]||[];
      if(model.spell.some(name=>automatic.includes(name))) {
        model.spell=model.spell.filter(name=>!automatic.includes(name));
        model.noDailySpells=!spellSelections(model)[1].length;
      }
    }
  }
  saveDraft(model);renderSheet();
}
function handbookChoices(key) {
  return [...(bookData[key]||[]),...(bookData["dmg_"+key]||[])];
}
function featControls(root,model,feat,unavailableLanguages) {
  const names=rows=>rows.map(r=>r.name);
  const caster=model.featParams?.spell_class?.[0]||"法师";
  const spells=bookData.spell.filter(s=>s.owners.includes(caster));
  const featSpells=feat.spell_choices?.[caster]||[];
  const options={strike:feat.strikes,ability:feat.casting_attributes||feat.attributes,element:["强酸","冷冻","火焰","闪电","雷鸣"],spell_class:feat.spell_classes,
    cantrips:featSpells,rituals:featSpells,spell:names(spells.filter(s=>s.rank===1)),languages:names(bookData.language),
    proficiencies:names([...bookData.skill,...bookData.feat_tools]),weapons:names(bookData.weapon),maneuvers:names(bookData.maneuver)};
  for(const [key,count] of Object.entries(feat.parameters)) {
    const label=featLabels[key];
    root.append(element("p","small",label+(count>1?" · "+count+" 项":"")));
    const chosen=model.featParams?.[key]||[];
    for(let i=0;i<count;i++) {
      const field=element("select","wide-field");field.setAttribute("aria-label",label+" "+(i+1));
      const empty=element("option","","待选择");empty.value="";field.append(empty);
      for(const n of options[key]) {
        const item=element("option","",n);item.value=n;
        item.disabled=(chosen.includes(n)&&chosen[i]!==n)||(key==="languages" && unavailableLanguages.has(n));
        field.append(item);
      }
      field.value=chosen[i]||"";
      field.onchange=()=>{
        model.featParams??={};
        const values=Array.from({length:count},(_,j)=>j===i?field.value:chosen[j]||"");
        if(values.some(Boolean))model.featParams[key]=values;else delete model.featParams[key];
        if(key==="spell_class") {
          const nextClass=field.value;
          const nextFeatSpells=feat.spell_choices?.[nextClass]||[];
          const firstLevel=names(bookData.spell.filter(s=>s.rank===1&&s.owners.includes(nextClass)));
          for(const dependent of ["cantrips","spell","rituals"]) {
            const previous=model.featParams[dependent];
            if(!previous)continue;
            const allowed=dependent==="spell"?firstLevel:nextFeatSpells;
            const retained=previous.map(name=>allowed.includes(name)?name:"");
            model.featParams[dependent]=retained;
          }
        }
        saveDraft(model);renderSheet();
      };
      root.append(field);
    }
  }
}
