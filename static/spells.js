"use strict";

const spellFilters = {job:"",rank:"",query:"",scope:"",page:0};
let spellReturn;
const spellPageSize=20;

function openSpellCatalog(job="") {
  spellReturn={panel:activePanel,tab:characterTab,who:selectedActor};
  Object.assign(spellFilters,{job:job||"",rank:"",query:"",scope:"",page:0});
  selectPanel("spells");
}

function spellChoice(label, options, value, update) {
  const field=element("label","spell-field");
  field.append(element("span","",label));
  const select=element("select","wide-field");
  for(const [key,text] of options) {
    const opt=element("option","",text);opt.value=key;select.append(opt);
  }
  select.value=value;
  select.onchange=()=>update(select.value);
  field.append(select);
  return field;
}

function drawSpellCatalog(root) {
  if (spellReturn) {
    const dest=spellReturn;
    root.append(actionButton(game.party?.[dest.who]?.name?"返回角色卡":"返回建卡选项",()=>{
      spellReturn=null;selectPanel(dest.panel);selectedActor=dest.who;characterTab=dest.tab;renderSheet();
    },"ref-action"));
  }
  if (!bookData) {
    root.append(element("p","empty-note",bookError||"正在读取本地法术目录……"));
    if(bookError)root.append(actionButton("重新载入",()=>{bookError="";loadBook();renderSheet();}));
    else loadBook();
    return;
  }
  const entries=bookData.spell;
  const cards=cardEntries().filter(x=>x.card?.name);
  const current=game.party?.[selectedActor];
  const records=new Map((current?.spellbook||[]).map(s=>[s.name,s]));
  if(cards.length) {
    const actorSelect=element("div","actor-switch");
    for(const {key,label,card} of cardEntries())actorSelect.append(toggleButton(label+(card?.name?" · "+card.name:" · 未建卡"),key===selectedActor,()=>{
      selectedActor=key;spellFilters.scope="";spellFilters.page=0;renderSheet();
    }));
    root.append(actorSelect);
  }
  const rankLabel=r=>r===0?"戏法":r+" 环";
  const form=element("div","spell-filters");
  const search=element("input","wide-field");
  search.type="search";search.placeholder="中文名、英文名或别名";search.value=spellFilters.query;
  const searchLabel=element("label","spell-field spell-search");
  searchLabel.append(element("span","","法术名称"),search);form.append(searchLabel);
  const update=(k,v)=>{spellFilters[k]=v;spellFilters.page=0;drawResults();};
  search.oninput=()=>update("query",search.value);
  const jobs=new Set(entries.flatMap(s=>s.owners));
  const origins=new Set([...records.values()].flatMap(record=>record.origins||[]));
  const sources=[...new Set([...jobs,...origins])].sort((a,b)=>a.localeCompare(b,"zh-CN"));
  if(!sources.includes(spellFilters.job))spellFilters.job="";
  form.append(spellChoice("职业或来源",[["","全部来源"],...sources.map(source=>[source,source])],spellFilters.job,v=>update("job",v)),
    spellChoice("环阶",[["","全部环阶"],...Array.from({length:10},(_,n)=>[String(n),rankLabel(n)])],spellFilters.rank,v=>update("rank",v)));
  if(current?.name)form.append(spellChoice("角色记录",[
    ["","所有法术"],["listed","角色卡有记录"],["known","已学或特性赋予"],["book","已收入法术书"],["prepared","已准备"],["available","当前可施放（含仪式）"]
  ],spellFilters.scope,v=>update("scope",v)));
  root.append(form);
  const count=element("p","small catalog-count");count.setAttribute("role","status");
  const list=element("div","spell-catalog-results"),pager=element("div","spell-pager");
  root.append(count,list,pager);
  function drawResults() {
    const query=spellFilters.query.trim().toLocaleLowerCase().normalize("NFKC");
    const filtered=entries.filter(s=>{
      if(spellFilters.rank!==""&&s.rank!==Number(spellFilters.rank))return false;
      if(query && ![s.name,...(s.aliases||[])].some(n=>n.toLocaleLowerCase().normalize("NFKC").includes(query)))return false;
      const owned=records.get(s.name);
      if(spellFilters.job) {
        if(current?.name && spellFilters.scope) {
          return owned?.scopes_by_origin?.[spellFilters.job]?.includes(spellFilters.scope);
        }
        if(!s.owners.includes(spellFilters.job)&&!owned?.origins?.includes(spellFilters.job))return false;
      }
      if(!current?.name||!spellFilters.scope)return true;
      if(spellFilters.scope==="listed")return !!owned;
      if(spellFilters.scope==="known")return owned?.labels?.some(t=>["法术书已收录","已习得","特性赋予","戏法","仪式书"].includes(t));
      if(spellFilters.scope==="book")return owned?.labels?.includes("法术书已收录");
      if(spellFilters.scope==="prepared")return owned?.labels?.some(t=>t==="已准备"||t==="始终准备");
      return owned?.available||owned?.ritual;
    });
    const pages=Math.ceil(filtered.length/spellPageSize);
    spellFilters.page=Math.min(spellFilters.page,Math.max(0,pages-1));
    const start=spellFilters.page*spellPageSize,visible=filtered.slice(start,start+spellPageSize);
    count.textContent="共 "+filtered.length+" 项"+(pages>1?" · 显示 "+(start+1)+"–"+(start+visible.length):"");
    list.replaceChildren();pager.replaceChildren();
    if(!visible.length)list.append(element("p","empty-note","没有符合当前筛选的法术。"));
    for(const s of visible) {
      const row=element("details","spell-row"),summary=element("summary"),title=element("div");
      const record=records.get(s.name);
      title.append(element("strong","",s.name),element("small","",rankLabel(s.rank)+" · "+s.owners.join("、")));
      summary.append(title);
      if(record) {
        const tags=spellFilters.job && record.labels_by_origin ? record.labels_by_origin[spellFilters.job]||[] : record.labels||[];
        const statusTags=tags.filter(tag=>["始终准备","已准备","尚未准备","法术书已收录","已习得","特性赋予","戏法","仪式书"].includes(tag));
        if(statusTags.length)summary.append(element("span","spell-note",statusTags.join(" · ")));
      }
      row.append(summary);
      if (s.summary) {
        const eff = element("div", "cf-spell-insp-effect spell-catalog-effect");
        eff.append(element("p", "", s.summary));
        row.append(eff);
      }
      const compTxt = s.components
        ? s.components.replace(/\bV\b/g, "言语(V)").replace(/\bS\b/g, "手势(S)").replace(/\bM\b/g, "材料(M)")
        : "";
      const status=record?[...new Set([...(record.labels||[]),record.readiness].filter(Boolean))].join(" · "):"未记入角色卡";
      facts(row,[["学派与环阶",s.detail],["施法时间",s.time],["距离",s.distance],["成分",compTxt],["持续时间",s.duration],
        ["职业法术表",s.owners.join("、")],...(current?.name?[[current.name,status]]:[]),
        ...(record?.origins?.length>1?Object.entries(record.labels_by_origin||{}).map(([owner,tags])=>{
          const modes=[];
          if(record.methods?.includes(owner))modes.push("可施放");
          if(record.scopes_by_origin?.[owner]?.includes("ritual"))modes.push("可用仪式");
          return [owner,[...tags,...(modes.length?modes:["当前不可施放"])].join(" · ")];
        }):[]),["出处",s.source]]);
      row.append(spellSourceActions(s.name,s.source_id,record?.grant_sources));list.append(row);
    }
    if(pages>1) {
      const jump=n=>{spellFilters.page+=n;drawResults();count.scrollIntoView({block:"nearest"});};
      const prev=actionButton("上一页",()=>jump(-1)),next=actionButton("下一页",()=>jump(1));
      prev.disabled=spellFilters.page===0;next.disabled=spellFilters.page===pages-1;
      pager.append(prev,element("span","small",(spellFilters.page+1)+" / "+pages),next);
    }
  }
  drawResults();
}
