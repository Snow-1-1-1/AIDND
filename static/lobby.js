const lobbyDialog = document.querySelector("#lobby");
const lobbyContent = document.querySelector("#lobby-content");
let listings;

function lobbyElement(tag,text,parent=lobbyContent) {
  const node=document.createElement(tag);
  node.textContent=text;
  parent.append(node);
  return node;
}
function lobbyButton(label,action,parent) {
  const button=lobbyElement("button",label,parent);
  button.type="button";
  button.onclick=async()=>{
    if(lobbyDialog.dataset.working)return;
    lobbyDialog.dataset.working="1";
    $("#lobby-error").textContent="";
    try {await action();}
    catch(e){$("#lobby-error").textContent=e.message;}
    finally {delete lobbyDialog.dataset.working;}
  };
}
function postBody(value) {
  return {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(value)};
}
function enterDesk(snapshot,book) {
  outstanding=null;error="";
  $("#campaign-title").textContent=book.title;
  document.title=book.title+" · 旅人手记";
  $("#input").value=storageGet("draft")||"";
  selectPanel("chat");accept(snapshot);controls();
  lobbyDialog.close();
}
async function enterTable(save,book) {
  if(activeTable!==save){
    selectedActor="hero"; characterTab="summary"; journalPlace=""; journalQuery="";
    bookData=null; bookTask=null; bookError="";
    for(const role of Object.keys(builders)){builders[role]={};builderTabs[role]="race";}
  }
  activeTable=save;
  const snapshot=await request("/api/game");
  if(snapshot.party.hero||snapshot.pending){enterDesk(snapshot,book);return;}
  $("#campaign-title").textContent=book.title;
  $("#lobby-title").textContent=book.title+" · 选择主角";
  lobbyContent.replaceChildren();
  lobbyButton("新建角色",()=>{enterDesk(snapshot,book);selectPanel("party");});
  for(const hero of listings.heroes){
    const row=lobbyElement("article","");
    lobbyElement("h3",hero.name,row);
    lobbyElement("p",hero.level+" 级 · "+hero.race+" "+hero.class+" · HP "+hero.hp+"/"+hero.max_hp+" · AC "+hero.ac+" · "+hero.copper/100+" 金币",row);
    const history=hero.visits.map(v=>(listings.books.find(b=>b.id===v.campaign_id)?.title||v.campaign_id)+" · "+v.place);
    lobbyElement("p",history.join("；"),row);
    if(book.low&&(hero.level<book.low||hero.level>book.high))lobbyElement("small","等级在本团推荐范围之外，仍可入场。",row);
    lobbyButton("选择 "+hero.name,async()=>enterDesk(await request("/api/tables/"+save+"/seat",postBody({hero_id:hero.id})),book),row);
  }
  lobbyButton("返回大厅",openLobby);
}
async function openLobby() {
  if(busy)return;
  if(!lobbyDialog.open)lobbyDialog.showModal();
  $("#lobby-title").textContent="战役大厅";
  lobbyContent.replaceChildren();
  try{
    listings=await request("/api/lobby");
    for(const book of listings.books){
      const row=lobbyElement("article","");
      lobbyElement("h2",book.title,row);
      lobbyElement("p",book.description,row);
      lobbyElement("small",book.low?"推荐 "+book.low+"–"+book.high+" 级":"推荐等级未标注",row);
      lobbyButton("新开一局",async()=>{
        const table=await request("/api/tables",postBody({campaign_id:book.id}));
        await enterTable(table.id,book);
      },row);
      for(const save of listings.saves.filter(s=>s.campaign_id===book.id))
        lobbyButton("继续 · "+(save.id==="legacy"?"原存档":save.created+" · "+save.id.slice(0,6)),()=>enterTable(save.id,book),row);
    }
  }catch(e){$("#lobby-error").textContent=e.message;lobbyButton("重新读取",openLobby);}
}
lobbyDialog.addEventListener("cancel",e=>e.preventDefault());
$("#switch-table").onclick=openLobby;
openLobby();
