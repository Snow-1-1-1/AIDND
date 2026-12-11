"use strict";

/* Character creation builder UI & level-up growth options (split from sheet.js). */
function drawBuilder(root) {
  const model=buildDraft();
  const ruling=game.linguist_ruling;
  const approvedLanguage=name=>selectedActor==="hero" && ruling?.languages?.includes(name) &&
    ["name","race","class","background"].every(key=>model[key]===ruling.identity[key]);
  root.append(actionButton("查法术目录",()=>openSpellCatalog(model.class),"ref-action"));
  let quick;
  const gearHint=element("p","small");
  gearHint.setAttribute("aria-live","polite");
  const acceptableName=()=>model.name && /^[\p{L}\p{N}_·•．. '’\-]{1,60}$/u.test(model.name) && /\p{L}/u.test(model.name)
    && !/待定|未定|未命名|没想好|还没想好|随便起|你来取|由你决定|暂不确定/.test(model.name);
  function updateQuick() {
    if(!quick)return;
    const scores=abilitySelection(model);
    const guided=(model.ability||model.abilityMethod)&&!scores;
    const missingGear=missingGearChoices(model,job);
    const gearComplete=!missingGear.length;
    gearHint.hidden=gearComplete;
    gearHint.textContent=gearComplete?"":"请在「装备」里补选："+missingGear.join("、")+"。";
    const languagesValid=!model.language?.length||model.language.length===languages&&model.language.every(n=>
      bookData.language.some(l=>l.name===n&&l.standard)&&!unavailableExtraLanguages.has(n));
    const [cantrips,leveled]=spellSelections(model);
    const skills=selectedBackgroundSkills(model,base);
    const allowedSkills=job.skills.filter(n=>!skills.includes(n)&&!race.skills.includes(n)&&!model.raceSkill?.includes(n));
    const complete=(items,limit)=>!items?.length||items.length===limit;
    const raceComplete=(complete(model.raceAbility,2)||(race.size_choices?.length&&model.raceAbility?.length===3))&&(model.raceAbility||[]).every(n=>race.ability_choices?.includes(n))
      &&complete(model.raceSkill,race.skill_count)&&(model.raceSkill||[]).every(n=>!skills.includes(n)&&!model.skill?.includes(n))
      &&Object.entries(model.featParams||{}).every(([key,list])=>list.length===feat?.parameters[key]&&list.every(Boolean)&&new Set(list).size===list.length)
      &&!(model.featParams?.languages||[]).some(n=>unavailableFeatLanguages.has(n)||(!bookData.language.find(l=>l.name===n)?.standard && !approvedLanguage(n)));
    const canUse=names=>names.every(n=>eligibleSpell.some(s=>s.name===n));
    const subAllowed=!model.subclass||bookData.subclass.some(s=>s.owner===model.class&&s.level===1&&s.name===model.subclass);
    const book=wizardBook(leveled,magic);
    const cap=preparedLimit;
    const withinCap=(values,limit)=>!values?.length || limit!=null&&values.length<=limit;
    const spellsComplete=withinCap(cantrips,magic?.cantrips)&&withinCap(leveled,magic?.mode==="prepared"?cap:magic?.known)
      && canUse([...cantrips,...leveled]) && cantrips.length+leveled.length===(model.spell||[]).length
      && !(model.prepared||[]).some(s=>magic?.mode!=="book"||!book.includes(s))
      && withinCap(model.prepared,cap);
    quick.hidden=guided||!subAllowed;
    const blessingReady=blessingFields(model).every(([,items])=>complete(items,2))
      &&(model.blessingLanguages||[]).every(n=>blessingLanguages.some(l=>l.name===n&&l.standard));
    quick.disabled=quick.hidden||busy||!!readPending()||!acceptableName()||model.bodyMethod==="manual"&&!bodyDraft(model)||!gearComplete||!languagesValid||!raceComplete||!blessingReady||!validCustomBackground(model,unavailableBackgroundLanguages)||!complete(model.skill,job.skill_count)
      ||!(model.skill||[]).every(n=>allowedSkills.includes(n))||!spellsComplete;
    quick.title=!acceptableName()?"先填写角色姓名":quick.disabled?"已开始自选的组需选够数量；也可以带入聊天和 DM 讨论。":"按已选选项创建角色，其余采用手册推荐";
  }
  const head=element("div","builder-head"), heading=element("div");
  heading.append(element("small","card-overline","角色创建"),element("h3","character-name","创建你的冒险者"));
  const name=element("input","name-field");name.placeholder="角色姓名";name.setAttribute("aria-label","角色姓名");name.maxLength=60;
  name.value=model.name||"";name.oninput=()=>{model.name=name.value.trim();saveDraft(model);updateQuick();};head.append(heading,name);root.append(head);
  const appearance=element("details","racial-trait"), caption=element("summary");caption.textContent="身高与体重（可选）";appearance.append(caption);
  const method=element("select","wide-field");method.setAttribute("aria-label","身高体重方式");
  for(const [value,label] of [["","暂不登记"],["roll","按玩家手册掷骰"],["manual","手动登记"]]){
    const opt=element("option","",label);opt.value=value;method.append(opt);
  }
  method.value=model.bodyMethod||"";appearance.append(method);
  const measures=element("div","physique-measures");appearance.append(measures);
  for(const [key,label] of [["heightCm","身高（厘米）"],["weightKg","体重（公斤）"]]){
    const field=element("input","wide-field");field.type="number";field.min="0.01";field.step="any";field.placeholder=label;
    field.setAttribute("aria-label",label);field.value=model[key]||"";
    field.oninput=()=>{model[key]=field.validity.valid?field.value:"";saveDraft(model);updateQuick();};measures.append(field);
  }
  measures.hidden=model.bodyMethod!=="manual";
  method.onchange=()=>{model.bodyMethod=method.value;measures.hidden=method.value!=="manual";saveDraft(model);updateQuick();};
  appearance.append(ruleAction("查看身高体重表","phb:r121-1534"));root.append(appearance);
  if(!bookData) {
    root.append(element("p","empty-note",bookError||"正在从本地手册载入选项……"));
    if(bookError)root.append(actionButton("重新载入",()=>{bookError="";loadBook();renderSheet();}));else loadBook();
    root.append(chatAction("用聊天建卡","请一步步帮我建立"+actorText()+"的角色卡。"));
    return;
  }
  const job=(bookData.class||[]).find(c=>c.name===model.class), base=bookData.background.find(b=>b.name===model.background), custom=model.customBackground;
  const bg=custom&&base?{...base,extra_languages:0,skills:selectedBackgroundSkills(model,base)}:base;
  const magic=job?.magic, subclass=model.subclass||magic?.default_subclass;
  const domain=magic?.domain[subclass]||[], expanded=magic?.expanded[subclass]||[];
  const eligibleSpell=magic?bookData.spell.filter(s=>s.rank<=1 && (s.owners.includes(model.class)||expanded.includes(s.name)) && !domain.includes(s.name)):[];
  const feat=bookData.feat.find(f=>f.name===model.feat);
  const race=handbookChoices("race").find(r=>r.name===model.race);
  function preparationPreview() {
    const scores=abilitySelection(model), base=magic?.prepared_limits[model.race];
    if(!base || !scores&&(model.ability||model.abilityMethod==="掷骰"||model.abilityMethod==="27点购点"))return null;
    const attr=magic.casting_ability,label=attrNames[attr],bonus=magic.racial_bonus[model.race];
    const defaults=job.priority.filter(k=>model.race!=="半精灵"||k!=="cha").slice(0,2);
    const picks=model.raceAbility||[];
    let byRace=0;
    if(race?.size_choices?.length && [2,3].includes(picks.length)){
      byRace=Number(picks.includes(label))+Number(picks.length===2 && picks[0]===label)-bonus;
    }else if(picks.length===2){
      byRace=Number(picks.includes(label))-Number(defaults.includes(attr));
    }
    const featAttr=model.featParams?.ability?.[0]||feat?.attributes?.[0];
    const score=(scores?.[attr]??15)+bonus+byRace+Number(featAttr===label);
    const modifier=Math.floor((score-10)/2);
    return {label,score,modifier,limit:Math.max(1,(model.class==="奇械师"?0:1)+modifier)};
  }
  const preparation=preparationPreview(),preparedLimit=preparation?.limit;
  const leveledLimit=magic?.mode==="prepared"?preparedLimit:magic?.known;
  const blessing=bookData.subclass.find(s=>s.name===model.subclass&&s.owner===model.class&&s.blessing_skills);
  const sharedLanguages=[...(race?.native_languages||["通用语"]),...(model.featParams?.languages||[])];
  if(subclass==="龙族血脉")sharedLanguages.push("龙语");
  const backgroundTraining=model.customBackground?.training||[];
  const extraLanguages=model.language||[], blessingChoices=blessing?(model.blessingLanguages||[]):[];
  const unavailableFeatLanguages=new Set([...(race?.native_languages||["通用语"]),...extraLanguages,...backgroundTraining,...blessingChoices]);
  if(subclass==="龙族血脉")unavailableFeatLanguages.add("龙语");
  const unavailableExtraLanguages=new Set([...sharedLanguages,...backgroundTraining,...blessingChoices]);
  const unavailableBackgroundLanguages=new Set([...sharedLanguages,...extraLanguages,...blessingChoices]);
  const otherLanguages=new Set([...sharedLanguages,...extraLanguages,...backgroundTraining]);
  const blessingLanguages=bookData.language.filter(l=>!otherLanguages.has(l.name));
  const merchant=model.background==="公会商人" && !model.customBackground;
  const languages=(race?.extra_languages||0)+(bg?.extra_languages||0)+Number(merchant && model.merchantTraining==="额外语言");
  const choices=["race","class","background","ability"];
  if(base)choices.push("customBackground");
  if(race?.ability_choices?.length)choices.push("raceAbility");
  if(race?.skill_count)choices.push("raceSkill");
  if(race?.innate_class)choices.push("racialSpell");
  if(race?.tool_choices?.length)choices.push("dwarfTool");
  if(job)choices.push("skill","gear");
  if(model.class==="战士")choices.push("style");
  if(magic) {
    choices.push("cantrips",magic.mode==="prepared"?"prepared":"spell");
    if(magic.mode==="book")choices.push("prepared");
  }
  if(bookData.ancestry.some(row=>(row.owner||"龙裔")===model.race))choices.push("ancestry");
  if(model.subclass==="龙族血脉")choices.push("dragonAncestor");
  if(languages>0 || model.language?.length)choices.push("language");
  if(bookData.subclass?.some(s=>s.owner===model.class&&s.level===1))choices.push("subclass");
  if(blessing)choices.push("blessingSkills","blessingLanguages");
  if(model.race==="变体人类"){
    choices.push("feat");
    if(feat&&Object.keys(feat.parameters).length)choices.push("featChoices");
  }
  const tab=choices.includes(builderTabs[selectedActor])?builderTabs[selectedActor]:"race";
  const nav=element("div","builder-tabs");
  choices.forEach(key=>nav.append(toggleButton(categoryNames[key],key===tab,()=>{builderTabs[selectedActor]=key;renderSheet();})));
  root.append(nav);
  const block=section(root,categoryNames[tab]);
  const useWealth=usesStartingWealth(model);
  if(tab==="gear"){
    const field=element("label"),check=document.createElement("input");
    check.type="checkbox";check.checked=!!model.rollTrinket;
    check.onchange=()=>{model.rollTrinket=check.checked;saveDraft(model);updateQuick();};
    field.append(check,"按饰品表掷一件建卡饰品（d100）");block.append(field);
  }
  if(tab==="gear" && !custom && job?.starting_wealth){
    const field=element("label","","起装方式"),select=element("select","wide-field");
    for(const name of ["职业与背景装备包","职业起始财富"])select.append(new Option(name,name));
    select.selectedIndex=useWealth?1:0;
    select.onchange=()=>{model.startingWealth=select.selectedIndex===1;saveDraft(model);renderSheet();};
    field.append(select);block.append(field);
    const wealth=job.starting_wealth;
    if(wealth)block.append(element("p","small",job.name+"起始财富 "+wealth.formula+"，可得 "+wealth.min_gp+" 至 "+wealth.max_gp+" 金币。"),actionButton("查看职业起始财富表",()=>openReference({id:wealth.source}),"ref-action"));
  }
  if(tab==="background" && merchant) {
    const field=element("label","","公会商人熟练项"), select=element("select","wide-field");
    for(const name of ["工匠工具","领航工具","额外语言"])select.append(new Option(name,name));
    select.value=model.merchantTraining||"工匠工具";
    select.onchange=()=>{model.merchantTraining=select.value;saveDraft(model);renderSheet();};
    field.append(select);block.append(field);
  }
  if(tab==="background" && !custom && base?.gaming_choices?.length){
    const field=element("label","","赌具熟练"), select=element("select","wide-field");
    select.setAttribute("aria-label","赌具熟练");
    select.append(new Option("按手册补齐",""));
    for(const name of base.gaming_choices)select.append(new Option(name,name));
    select.value=model.gamingSet||"";
    select.onchange=()=>{model.gamingSet=select.value;saveDraft(model);updateQuick();};
    field.append(select);block.append(field);
  }
  const souvenir=model.background==="士兵"?["士兵战利品","soldierTrophy",["匕首","毁坏的武器","军旗碎片"]]:
    ["艺人","角斗士"].includes(model.background)?["倾慕者信物","admirerToken",["情书","一缕头发","饰品"]]:
    ["水手","海盗"].includes(model.background)?["水手护身符","sailorCharm",["兔脚","穿孔小石头","按饰品表掷骰"]]:null;
  if(tab==="background" && souvenir && !custom && !useWealth){
    const [label,key,options]=souvenir;
    const field=element("label","",label), select=element("select","wide-field");
    select.append(new Option("暂不指定",""));
    for(const name of options)select.append(new Option(name,name));
    select.value=model[key]||"";
    select.onchange=()=>{model[key]=select.value;saveDraft(model);updateQuick();};
    field.append(select);block.append(field);
  }
  if(tab==="background" && base?.kit_options?.length && !custom && !useWealth) {
    const field=element("label","","背景起始装备");
    const select=element("select","wide-field");
    select.setAttribute("aria-label","背景起始装备");
    for(const value of ["",...base.kit_options]) {
      const option=element("option","",value||"按手册推荐");option.value=value;select.append(option);
    }
    select.value=model.artisanKit||"";
    select.onchange=()=>{model.artisanKit=select.value;saveDraft(model);};
    field.append(select);block.append(field);
  }
  if(tab==="background" && model.background==="骗子" && !model.customBackground && !useWealth) {
    const field=element("label","", "起始行骗道具");
    const select=element("select","wide-field");
    for(const [value,label] of [["作弊骰子","作弊骰子（一套，默认）"],["彩色液体塞口瓶","彩色液体塞口瓶 × 10"],["暗号纸牌","暗号纸牌（一套）"],["伪造的公爵玺戒","伪造的公爵玺戒"]]) {
      const option=element("option","",label);option.value=value;select.append(option);
    }
    select.value=model.scamProp||"作弊骰子";
    select.onchange=()=>{model.scamProp=select.value;saveDraft(model);updateQuick();};
    field.append(select);block.append(field);
  }
  let rows=handbookChoices(tab);
  if(tab==="customBackground") {
    customBackgroundControls(block,model,updateQuick,unavailableBackgroundLanguages);
  } else if(tab==="featChoices") {
    featControls(block,model,feat,unavailableFeatLanguages);
  } else if(tab==="ability") {
    block.append(element("p","small","先分配六项基础属性，再加种族加值。"));
    const method=element("select","wide-field");method.setAttribute("aria-label","属性生成方式");
    for(const label of ["标准数组","27点购点","掷骰"]){const opt=element("option","",label);opt.value=label;method.append(opt);}
    method.value=model.abilityMethod||"标准数组";
    method.onchange=()=>{
      const previous=model.abilityMethod||"标准数组";
      model.fixedAbilityDrafts??={};
      if(previous!=="掷骰")model.fixedAbilityDrafts[previous]=model.ability||"";
      model.abilityMethod=method.value;
      model.ability=model.fixedAbilityDrafts[method.value]||"";
      saveDraft(model);renderSheet();
    };
    block.append(method);
    if(model.abilityMethod==="掷骰")rolledControls(block,model);
    else fixedControls(block,model);
    block.append(ruleAction("决定属性值",model.abilityMethod==="27点购点"?"phb:r13-1029":"phb:r12-1647"));
    if(model.ability||model.abilityMethod||model.rollChoices)block.append(actionButton("清除本地属性选择",()=>{
      delete model.ability;delete model.fixedAbilityDrafts;delete model.abilityMethod;delete model.rollChoices;delete model.rollPool;
      saveDraft(model);renderSheet();
    }));
  } else if(tab==="gear" && useWealth) {
    block.append(element("p","small","创建角色时按职业掷财富骰，结果计入钱包。"));
  } else if(tab==="gear") {
    block.append(element("p","small","每组选择一套装备。选择武器类别或乐器后，再指定具体物品。"));
    block.append(actionButton("载入职业起始装备",()=>{
      model.gear={};model.gearTypes={};
      job.gear_defaults.forEach((g,i)=>{model.gear[i]=prettyGear(g);model.gearTypes[i]=job.gear[i].split("|")[0];});
      saveDraft(model);renderSheet();
    }));
    if(Object.keys(model.gear||{}).length)block.append(actionButton("清除装备选择",()=>{delete model.gear;delete model.gearTypes;saveDraft(model);renderSheet();}));
    (job.gear||[]).forEach((group,i)=>{
      const select=element("select","wide-field");select.setAttribute("aria-label","起始装备第 "+(i+1)+" 组");
      const def=element("option","","第 "+(i+1)+" 组 · 由 DM 引导");def.value="";select.append(def);
      group.split("|").forEach(text=>{const opt=element("option","",prettyGear(text));opt.value=text;select.append(opt);});
      const existing=rawGear(model.gear?.[i]||"");
      const template=model.gearTypes?.[i]||(group.split("|").includes(existing)?existing:"");
      select.value=template;
      select.onchange=()=>{
        model.gear??={};model.gearTypes??={};
        if(select.value){model.gearTypes[i]=select.value;model.gear[i]=prettyGear(select.value);}
        else {delete model.gear[i];delete model.gearTypes[i];}
        saveDraft(model);renderSheet();
      };
      block.append(select);
      template.split("+").forEach((category,j)=>{
        if(!gearCategories.includes(category))return;
        const row=element("select","wide-field");row.setAttribute("aria-label","第 "+(i+1)+" 组第 "+(j+1)+" 件具体物品");
        const choices=category==="乐器"?bookData.instrument:bookData.weapon.filter(w=>w.category.startsWith(category));
        const placeholder=element("option","","选一件"+category);placeholder.value=category;row.append(placeholder);
        choices.forEach(v=>{const opt=element("option","",v.name);opt.value=v.name;row.append(opt);});
        row.value=existing.split("+")[j]||category;
        row.onchange=()=>{const parts=rawGear(model.gear[i]).split("+");parts[j]=row.value;model.gear[i]=prettyGear(parts.join("+"));saveDraft(model);updateQuick();};
        block.append(row);
      });
    });
    block.append(actionButton("查看"+job.name+"起始装备原文",()=>openReference({id:job.gear_source,query:job.name+"起始装备"}),"ref-action"));
  } else {
    if(tab==="blessingSkills")rows=bookData.skill.filter(s=>blessing.blessing_skills.includes(s.name));
    if(tab==="blessingLanguages")rows=bookData.language.filter(l=>blessingLanguages.includes(l)||model.blessingLanguages?.includes(l.name));
    if(tab==="blessingSkills"||tab==="blessingLanguages"){
      block.append(element("p","small",tab==="blessingSkills"?"任选两项，相关检定使用双倍熟练加值。":"另学两门语言。特种语言可带入聊天与 DM 商定。"),
        ruleAction("知识祝福",blessing.blessing_source));
    }
    if(tab==="raceAbility")rows=race.ability_choices.map(name=>({name,detail:race.size_choices?.length?"按所选次序加值":"+1",source:race.source}));
    if(tab==="raceSkill")rows=bookData.skill.filter(s=>model.raceSkill?.includes(s.name)||(!bg?.skills.includes(s.name)&&!model.skill?.includes(s.name)));
    if(tab==="racialSpell")rows=bookData.spell.filter(s=>s.rank===0&&s.owners.includes(race.innate_class));
    if(tab==="dwarfTool")rows=race.tool_choices.map(name=>({name,detail:name==="泥瓦匠工具"?"种族条文称石匠工具":"工匠工具熟练",source:"《玩家手册》· 第 20 页"}));
    if(tab==="skill") rows=rows.filter(s=>model.skill?.includes(s.name)||(job.skills.includes(s.name)&&!bg?.skills?.includes(s.name)&&!race?.skills?.includes(s.name)&&!model.raceSkill?.includes(s.name)));
    let selection=tab;
    const spellTab=["spell","cantrips","prepared"].includes(tab);
    if(spellTab) {
      const [cantrips,leveled]=spellSelections(model);
      const wizardPrep=tab==="prepared"&&magic.mode==="book";
      const inBook=wizardPrep?wizardBook(leveled,magic):[];
      selection=wizardPrep?"prepared":"spell";
      rows=eligibleSpell.filter(s=>s.rank===(tab==="cantrips"?0:1)&&(!wizardPrep||inBook.includes(s.name)));
      const count=tab==="cantrips"?magic.cantrips:tab==="prepared"?preparedLimit:leveledLimit;
      const picked=wizardPrep?(model.prepared||[]):tab==="cantrips"?cantrips:leveled;
      const kind=tab==="cantrips"?"职业戏法":tab==="prepared"?"今日准备":magic.mode==="book"?"法术书内的一环法术":"已知一环法术";
      block.append(element("p","small",kind+"已选 "+picked.length+(count?" / "+count:"")+"。"+
        (wizardPrep?"从法术书选择，可以少于上限。":magic.mode==="prepared"?(preparedLimit?"可按当天需要少选。":"准备数量按最终感知计算。"):"")));
      if(tab==="prepared"&&domain.length)block.append(element("p","small","领域常备："+domain.join("、")+"。"));
      if(tab==="prepared")block.append(element("p","small",preparation?
        preparation.label+" "+preparation.score+"（调整值 "+signed(preparation.modifier)+"），加上 1 个职业等级，每日最多自选 "+preparedLimit+" 个法术。":
        "确定种族和属性分配后，这里会显示每日准备上限。"));
      if(tab==="prepared")block.append(actionButton(model.noDailySpells?"改为按手册推荐准备":"今天先不自选准备法术",()=>{
        if(model.noDailySpells)delete model.noDailySpells;
        else {
          model.noDailySpells=true;
          if(wizardPrep)model.prepared=[];
          else model.spell=(model.spell||[]).filter(name=>!leveled.includes(name));
        }
        saveDraft(model);renderSheet();
      }));
      if(tab==="spell" && expanded.length)block.append(element("p","small",subclass+"的一环扩展选项："+expanded.join("、")+"。选中后占用一个已知法术名额。"),ruleAction(subclass+"扩展法术表",magic.expanded_sources?.[subclass]));
      if(!wizardPrep&&magic.recommended.length) {
        const suggested=rows.filter(s=>magic.recommended.includes(s.name)).map(s=>s.name);
        if(suggested.length)block.append(actionButton("采用手册推荐的"+(tab==="cantrips"?"戏法":"一环法术"),()=>{
          const rest=(model.spell||[]).filter(n=>!picked.includes(n));
          model.spell=[...rest,...magic.recommended.filter(n=>suggested.includes(n))];
          if(tab!=="cantrips")model.prepared=(model.prepared||[]).filter(n=>model.spell.includes(n));
          saveDraft(model);renderSheet();
        }));
      }
    }
    if(tab==="language") rows=rows.filter(r=>model.language?.includes(r.name)||!unavailableExtraLanguages.has(r.name));
    if(tab==="ancestry")rows=rows.filter(row=>(row.owner||"龙裔")===model.race);
    if(tab==="subclass") rows=rows.filter(s=>s.level===1&&s.owner===model.class);
    const search=element("input","wide-field");search.type="search";search.placeholder="搜索"+categoryNames[tab];search.setAttribute("aria-label",search.placeholder);
    if(rows.length>18)block.append(search);
    if(tab==="skill")block.append(element("p","small","可从职业技能中选择 "+job.skill_count+" 项。"),actionButton("查看"+job.name+"技能熟练原文",()=>openReference({id:job.skill_source}),"ref-action"));
    if(tab==="skill" && ["吟游诗人","武僧"].includes(model.class)){
      const limit=model.class==="吟游诗人"?3:1;
      const choices=bookData.instrument.map(row=>row.name);
      if(model.class==="武僧")choices.push(...bookData.artisan_tools);
      const picked=model.classTools||[];
      for(let i=0;i<limit;i++){
        const label="职业工具熟练 "+(i+1);
        const field=element("label","",label), select=element("select","wide-field");
        select.setAttribute("aria-label",label);
        select.append(new Option("按手册补齐",""));
        for(const name of choices)if(name===picked[i]||!picked.includes(name))select.append(new Option(name,name));
        select.value=picked[i]||"";
        select.onchange=()=>{
          const next=picked.slice();next[i]=select.value;
          model.classTools=next.filter(Boolean);saveDraft(model);renderSheet();
        };
        field.append(select);block.append(field);
      }
    }
    if(tab==="language"){
      const count=model.language?.length||0;
      const hint=count>languages?"当前已选 "+count+" 项，请点击已选语言移除 "+(count-languages)+" 项。":"";
      block.append(element("p","small","角色可从额外语言中选择 "+languages+" 项。"+hint));
    }
    if(tab==="raceSkill")block.append(element("p","small","从技能中选择 "+race.skill_count+" 项种族熟练。"));
    if(tab==="raceAbility")block.append(element("p","small",(race.size_choices?.length?"先后选两项加 2、1，或选三项各加 1。":"选择两个不同属性，各加 1。")+(model.race==="半精灵"?"魅力另加 2。":"")));
    const grid=element("div","book-grid");
    function show() {
      grid.replaceChildren();
      for(const row of rows.filter(r=>(r.name+r.detail).includes(search.value.trim()))) {
        const picked=Array.isArray(model[selection])?model[selection].includes(row.name):model[selection]===row.name;
        const tile=actionButton("",()=>chooseBuild(selection,row),"book-option");tile.setAttribute("aria-pressed",String(picked));
        if((tab==="blessingSkills"||tab==="blessingLanguages")&&!picked&&(model[tab]||[]).length>=2)tile.disabled=true;
        if(tab==="language"&&!picked && (model.language||[]).length>=languages)tile.disabled=true;
        if(tab==="skill"&&!picked && (model.skill||[]).length>=job.skill_count)tile.disabled=true;
        if(tab==="raceAbility"&&!picked&&(model.raceAbility||[]).length>=(race.size_choices?.length?3:2))tile.disabled=true;
        if(tab==="raceSkill"&&!picked&&(model.raceSkill||[]).length>=race.skill_count)tile.disabled=true;
        const conflict=picked&&((tab==="raceSkill"&&(bg?.skills?.includes(row.name)||model.skill?.includes(row.name)))||
          (tab==="skill"&&(bg?.skills?.includes(row.name)||race?.skills?.includes(row.name)||model.raceSkill?.includes(row.name))));
        tile.append(element("strong","",row.name+(picked?" ✓":"")),element("span","",conflict?"熟练项重复，点击取消。":row.detail),element("small","",row.source));
        if(tab==="race")tile.append(element("span","",row.size+" · 步行 "+row.speed+" 尺 · "+(row.darkvision?"黑暗视觉 "+row.darkvision+" 尺":"无天生黑暗视觉")));
        if(tab==="class") {
          const branch=bookData.subclass.find(s=>s.owner===row.name);
          if(branch)tile.append(element("span","",branch.level+" 级选择子职业"));
        }
        grid.append(tile);
      }
      if(!grid.childElementCount)grid.append(element("p","empty-note","没有匹配的选项。"));
    }
    search.oninput=show;show();block.append(grid);
    const picked=model[selection], last=Array.isArray(picked)?picked.filter(n=>rows.some(r=>r.name===n)).at(-1):picked;
    if(tab==="class" && last) {
      const branches=section(block,last+"的子职业");
      for(const branch of handbookChoices("subclass").filter(s=>s.owner===last)) {
        const label=branch.name+(branch.optional?"（城主指南可选）":"");
        branches.append(actionButton(label,()=>openReference({id:branch.source_id,query:branch.name}),"ref-action"));
      }
    }
    if(last)block.append(actionButton("查「"+last+"」的原文",()=>openReference({query:last,id:
      ["spell","cantrips","prepared","racialSpell"].includes(tab)?bookData.spell.find(s=>s.name===last)?.source_id:
      tab==="dragonAncestor"?"phb:r102-1563":tab==="ancestry"?(rows.find(r=>r.name===last)?.source_id||"phb:p34"):
      ["language","blessingLanguages"].includes(tab)?bookData.language.find(s=>s.name===last)?.source_id:rows.find(r=>r.name===last)?.source_id}),"ref-action"));
  }
  const chosen=element("div","builder-footer");
  if(choices.includes("featChoices")) {
    const exotic=(model.featParams?.languages||[]).filter(name=>!approvedLanguage(name) && bookData.language.some(row=>row.name===name && !row.standard));
    if(exotic.length) {
      const names=exotic.join("、");
      chosen.append(element("p","small",names+"属于特种语言。《玩家手册》第 123 页允许经 DM 准许选用。"),
        ruleAction("查看语言选择原文","phb:r123-0"),
        chatAction("与 DM 商定专长语言",()=>builderText(model,job)+"请依据本战役设定裁定是否允许我用语言学家专长选择"+names+"。"));
    }
    (model.featParams?.languages||[]).forEach((name,index)=>{
      if(unavailableFeatLanguages.has(name))chosen.append(actionButton(name+"已有其他来源，改选专长语言",()=>{
        builderTabs[selectedActor]="featChoices";renderSheet();
        document.querySelector('#sheet-body select[aria-label="专长语言 '+(index+1)+'"]')?.focus();
      }));
    });
    for(const [key,count] of Object.entries(feat.parameters)) {
      const values=model.featParams?.[key]||[];
      const duplicate=values.findIndex((value,i)=>value && values.indexOf(value)<i);
      if(duplicate>=0)chosen.append(actionButton(featLabels[key]+"重复："+values[duplicate]+"，改选第 "+(duplicate+1)+" 项",()=>{
        builderTabs[selectedActor]="featChoices";renderSheet();
        document.querySelector('#sheet-body select[aria-label="'+featLabels[key]+' '+(duplicate+1)+'"]')?.focus();
      }));
      const selected=values.filter(Boolean).length;
      if(selected>0 && selected<count)chosen.append(actionButton(featLabels[key]+"还需选择 "+(count-selected)+" 项",()=>{
        builderTabs[selectedActor]="featChoices";
        renderSheet();
        document.querySelector('#sheet-body select[aria-label^="'+featLabels[key]+' "]:has(option:checked[value=""])')?.focus();
      }));
    }
  }
  const countedChoices=[["skill","职业技能",job?.skill_count],["raceAbility","种族加值",race?.size_choices?.length&&model.raceAbility?.length===3?3:2],
    ["raceSkill","种族技能",race?.skill_count],["language","额外语言",languages],
    ["blessingSkills","知识祝福技能",2],["blessingLanguages","知识祝福语言",2]];
  for(const [key,title,limit] of countedChoices) {
    if(!choices.includes(key)||!model[key]?.length||limit==null)continue;
    const excess=model[key].length-limit;
    if(!excess)continue;
    const label=excess>0?title+"已超出名额，需取消 "+excess+" 项":title+"还需选择 "+(-excess)+" 项";
    chosen.append(actionButton(label,()=>{
      builderTabs[selectedActor]=key;
      renderSheet();
    }));
  }
  if(magic?.mode==="book" && model.prepared?.length) {
    const book=wizardBook(spellSelections(model)[1],magic);
    for(const spell of model.prepared.filter(name=>!book.includes(name))) {
      chosen.append(actionButton(spell+"（不在当前法术书，取消准备）",()=>chooseBuild("prepared",{name:spell})));
    }
  }
  const unavailable=(model.spell||[]).filter(name=>!eligibleSpell.some(row=>row.name===name));
  if(job && unavailable.length) {
    const correction=element("div","tags");
    for(const name of unavailable) {
      const reason=domain.includes(name)?"由领域自动准备":"当前职业或子职无法选取";
      correction.append(actionButton(name+"（"+reason+"，移出自选）",()=>chooseBuild("spell",{name})));
    }
    chosen.append(correction);
  }
  const step=choices.indexOf(tab);
  if(step>0)chosen.append(actionButton("上一步",()=>{builderTabs[selectedActor]=choices[step-1];renderSheet();}));
  if(step+1<choices.length)chosen.append(actionButton("下一步 · "+categoryNames[choices[step+1]],()=>{builderTabs[selectedActor]=choices[step+1];renderSheet();}));
  const labels=[model.race,model.class,model.background].filter(Boolean);
  chosen.append(element("span","small",labels.join(" · ")||"可先选一项，再与 DM 商量其余选择。"));
  if(job?.source_id)chosen.append(actionButton("查看"+job.name+"快速建卡原文",()=>openReference({id:job.source_id}),"ref-action"));
  const button=actionButton("与 DM 讨论（暂不建卡）",()=>toChat(builderText(model,job)),"action-btn");button.disabled=busy||!!readPending();chosen.append(button);
  if(job && bg && bookData.race.some(r=>r.name===model.race)) {
    quick=actionButton("创建角色（其余按手册推荐）",()=>{
      if(busy||readPending())return;
      const draft=$("#input").value;
      selectPanel("chat");
      submitTurn({id:crypto.randomUUID(),text:quickBuildText(model,job)});
      if(draft){$("#input").value=draft;storageSet("draft",draft);}
    },"action-btn");
    updateQuick();
    chosen.append(gearHint,quick);
  }
  root.append(chosen);
}
function growthOptions(root,card) {
  const area=section(root,"查看成长选项");
  if(!bookData) {
    area.append(actionButton(bookError?"重试读取手册":"打开手册选项",()=>{bookError="";loadBook();}));
    return;
  }
  const typeSelect=element("select","wide-field"), search=element("input","wide-field");
  search.type="search";search.placeholder="按名称筛选";search.setAttribute("aria-label","按名称筛选成长选项");typeSelect.setAttribute("aria-label","成长选项类型");
  for(const [key,label] of Object.entries({subclass:"子职",feat:"专长",class:"兼职职业",spell:"职业法术"})) {
    const opt=element("option","",label);opt.value=key;typeSelect.append(opt);
  }
  const list=element("div","growth-results");
  const eligible=card.advancement_choices||{};
  if(eligible.feat_jobs?.length) {
    const opt=element("option","","属性值提升");opt.value="ability";typeSelect.append(opt);
  }
  const health=element("select","wide-field");
  health.setAttribute("aria-label","升级生命值算法");
  for(const [value,label] of [["fixed","升级生命值 · 取职业固定值"],["rolled","升级生命值 · 掷职业生命骰"]]) {
    const opt=element("option","",label);opt.value=value;health.append(opt);
  }
  function populate() {
    list.replaceChildren();
    const key=typeSelect.value, levels=card.class_levels || {[card.class]:card.level};
    health.hidden=key==="spell" || !Object.keys(eligible).length;
    if(key==="ability") {
      search.hidden=true;
      const choices=element("select","wide-field");
      choices.setAttribute("aria-label","分配两点属性");
      const scores=Object.entries(attrNames);
      for(const [i,[a,left]] of scores.entries()) {
        for(const [b,right] of scores.slice(i)) {
          const same=a===b, x=card.abilities[a], y=card.abilities[b];
          if(x+(same?2:1)>20 || y+1>20)continue;
          const label=same?left+" "+x+" → "+(x+2):left+" "+x+" → "+(x+1)+"、"+right+" "+y+" → "+(y+1);
          const opt=element("option","",label);
          opt.value=same?left+"加2点":left+"和"+right+"各加1点";
          choices.append(opt);
        }
      }
      if(!choices.length){list.append(element("p","empty-note","当前属性均无法再分配两点。"));return;}
      list.append(choices);
      for(const job of eligible.feat_jobs) {
        const button=actionButton(job+"升级并分配属性",()=>toChat(querySubject(card)+"升到"+job+(levels[job]+1)+"级，"+choices.value+
          (health.value==="rolled"?"，生命值掷职业生命骰。":"，生命值取固定值。")));
        button.disabled=busy||!!readPending();list.append(button);
      }
      return;
    }
    if(key==="spell"){
      search.hidden=true;
      for(const job of Object.keys(levels))if(bookData.spell.some(s=>s.owners.includes(job)))
        list.append(actionButton("浏览"+job+"法术",()=>openSpellCatalog(job),"ref-action"));
      if(!list.childElementCount)list.append(actionButton("浏览全部法术",()=>openSpellCatalog(),"ref-action"));
      return;
    }
    search.hidden=false;
    const rows=handbookChoices(key).filter(r=>
      (key!=="subclass"||Object.hasOwn(levels,r.owner))
      && (key!=="class"||!Object.hasOwn(levels,r.name))
      && r.name.includes(search.value.trim()));
    for(const r of rows) {
      const item=element("div","grown-option"), desc=element("div");
      desc.append(element("strong","",r.name),element("small","",r.detail),element("small","",r.source));
      item.append(desc,ruleAction(r.name,r.source_id));
      const offer=(label,choice)=>{
        const method=health.value==="rolled"?"，这次生命值掷职业生命骰":"，这次生命值取固定值";
        const draft="我要为"+querySubject(card)+choice+method+"。若本级还有必须自选的项目，请列出选项让我决定。";
        item.append(chatAction(label,draft,"chip-btn"));
      };
      if(key==="subclass"&&eligible.subclasses?.[r.owner]?.includes(r.name))
        offer("选择此子职","提升"+r.owner+"到职业等级 "+(levels[r.owner]+1)+"，子职选择「"+r.name+"」");
      if(key==="feat"&&eligible.feats?.includes(r.name))
        for(const job of eligible.feat_jobs)offer(job+"升级选此专长","提升"+job+"到职业等级 "+(levels[job]+1)+"，用这次属性值提升机会选择专长「"+r.name+"」");
      if(key==="class"&&eligible.multiclass?.includes(r.name))
        offer("选择此兼职","升级并首次兼职「"+r.name+"」，取得该职业第 1 级");
      list.append(item);
    }
    if(!rows.length)list.append(element("p","empty-note","当前筛选没有匹配的选项。"));
  }
  typeSelect.onchange=populate;health.onchange=()=>{if(typeSelect.value!=="ability")populate();};search.oninput=populate;populate();area.append(typeSelect,health,search,list);
}
