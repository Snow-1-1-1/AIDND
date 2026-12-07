(() => {
  const dialog = document.querySelector("#atlas");
  const pane = dialog.querySelector(".atlas-window");
  const paper = dialog.querySelector(".atlas-paper");
  const empty = dialog.querySelector(".atlas-empty");
  const places = dialog.querySelector("select");
  const button = key => dialog.querySelector('[data-atlas-action="' + key + '"]');
  let data, table, tab, selected, map, image, scale = 1, x = 0, y = 0, drag;
  const locals = () => data?.unlocked_locals || [];

  function transform() {
    paper.style.transform = "translate("+x+"px,"+y+"px) scale("+scale+")";
    dialog.querySelector("output").value = Math.round(100*scale) + "%";
  }
  function center(pin = {x:0.5, y:0.5}) {
    x = pane.clientWidth/2 - pin.x * paper.offsetWidth * scale;
    y = pane.clientHeight/2 - pin.y * paper.offsetHeight * scale;
    transform();
  }
  function fit() {
    if (!dialog.open || !image?.naturalWidth) return;
    const ratio = Math.min(pane.clientWidth/image.naturalWidth, pane.clientHeight/image.naturalHeight);
    paper.style.width = image.naturalWidth*ratio+"px";
    paper.style.height = image.naturalHeight*ratio+"px";
    scale = 1;
    center();
  }
  function zoom(factor, px=pane.clientWidth/2, py=pane.clientHeight/2) {
    if (!image?.naturalWidth) return;
    const next = Math.max(0.6, Math.min(4,scale*factor));
    x = px - (px-x)*next/scale;
    y = py - (py-y)*next/scale;
    scale = next;
    transform();
  }
  function marker(p, current) {
    const tag = document.createElement("span");
    tag.className = current ? "atlas-pin current" : "atlas-pin";
    tag.style.left = p.x*100+"%";
    tag.style.top = p.y*100+"%";
    const label = document.createElement("span");
    label.textContent = [p.label,p.detail].filter(Boolean).join(" · ");
    tag.append(label);
    paper.append(tag);
  }
  function render() {
    button("world").setAttribute("aria-pressed",tab==="world");
    button("local").setAttribute("aria-pressed",tab==="local");
    places.hidden = tab!=="local" || !locals().length;
    places.replaceChildren(...locals().map(m=>new Option(m.title,m.id)));
    places.value = selected || "";
    map = tab==="world" ? data?.world_map : locals().find(m=>m.id===selected);
    paper.replaceChildren();
    image = null;
    empty.hidden = false;
    empty.textContent = !map ? [tab==="world" ? "本战役暂无区域大地图。" : "尚无已到访的局部地图。", data?.missing_hint].filter(Boolean).join(" ") : data.missing_hint || "暂无玩家版地图。";
    for (const key of ["minus","plus","reset","locate"]) button(key).disabled = !map?.url || (key==="locate" && !map.pin);
    if (!map?.url) return;
    image = new Image();
    image.alt = map.title;
    const pending = image;
    image.onload = () => { if (pending===image) { empty.hidden=true; paper.hidden=false; fit(); } };
    image.onerror = () => {
      if (pending!==image) return;
      paper.hidden=true;
      empty.hidden=false;
      empty.textContent="玩家版地图暂时无法读取，请检查本地图片。";
    };
    empty.textContent = "正在展开地图…";
    paper.hidden = true;
    paper.append(image);
    for (const p of map.markers || []) {
      if (!map.pin || map.pin.x!==p.x || map.pin.y!==p.y) marker(p,false);
    }
    if (map.pin) marker(map.pin,true);
    image.src = map.url;
  }
  function defaults() {
    tab = data?.default_tab || "world";
    selected = data?.local_map?.id || locals()[0]?.id;
  }
  window.travelAtlas = {update(next, id) {
    const reset = table!==id || data?.local_map?.id!==next?.local_map?.id;
    table=id; data=next;
    if (reset) defaults();
    if (dialog.open) render();
  }};
  for (const open of document.querySelectorAll("[data-atlas-open]")) {
    open.addEventListener("click",()=>{ defaults(); dialog.showModal(); render(); });
  }
  button("close").onclick = () => dialog.close();
  for (const kind of ["world","local"]) button(kind).onclick = () => {tab=kind;render();};
  places.onchange = () => {selected=places.value;render();};
  button("plus").onclick = () => zoom(1.25);
  button("minus").onclick = () => zoom(0.8);
  button("reset").onclick = fit;
  button("locate").onclick = () => { if (map?.pin) center(map.pin); };
  pane.addEventListener("wheel",event=>{
    event.preventDefault();
    const rect = pane.getBoundingClientRect();
    zoom(Math.exp(-Math.sign(event.deltaY)*0.16),event.clientX-rect.left,event.clientY-rect.top);
  },{passive:false});
  pane.onpointerdown = e => {
    if (!e.isPrimary || e.button!==0 || !image?.naturalWidth) return;
    drag={id:e.pointerId,x:e.clientX-x,y:e.clientY-y};
    pane.setPointerCapture(e.pointerId);
  };
  pane.onpointermove = e => {
    if (drag?.id!==e.pointerId) return;
    x=e.clientX-drag.x; y=e.clientY-drag.y; transform();
  };
  pane.onlostpointercapture = () => {drag=null;};
  pane.onkeydown = e => {
    const delta={ArrowLeft:[32,0],ArrowRight:[-32,0],ArrowUp:[0,32],ArrowDown:[0,-32]}[e.key];
    if (delta) { e.preventDefault(); x+=delta[0]; y+=delta[1]; transform(); }
  };
  new ResizeObserver(fit).observe(pane);
})();
