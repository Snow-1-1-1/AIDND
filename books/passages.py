from books import library

def focus(hit, query, cap=2000):
    """Present relevant windows of long sections; keep coordinates in the original."""
    body = hit["text"]
    if len(body)<=cap:
        return hit
    words = set(library._terms(query))
    chunks = [(i,body[i:i+650]) for i in range(0,len(body),550)]
    ranked = sorted(chunks,key=lambda c:sum(k in c[1].casefold() for k in words),reverse=True)
    pieces = sorted(dict([chunks[0],*ranked[:max(1,cap//650-1)]]).items())
    return {**hit,"text":"\n[…]\n".join(v for _,v in pieces)}

def render_passages(question,hits,selected,notice=""):
    refs=[]
    snippets=[]
    for h in hits:
        window=focus(h,question,1100)["text"]
        lines=[line for line in window.splitlines() if line.strip() and not line.startswith(("〔PDF p","[…]"))]
        if not lines:continue
        body="\n".join(lines)[:350].strip()
        if not body:continue
        # Keep the exact displayed passage so an excerpt can be opened and
        # checked even while the provider is unavailable.
        quote=next((line for line in lines if len(line.strip())>=8),lines[0])
        if selected and len(lines)>1:
            real=h["text"]
            start=real.find(lines[1],real.find(lines[0])+len(lines[0]))
            if start>=0:
                end=real.find("。",start)
                quote=real[start:min(start+180,end+1 if end>=start else start+140)].strip()
        refs.append({"id":h["id"],"title":h["title"],"quote":quote})
        snippets.append(f"{h['title']} [{len(refs)}]\n{body}")
    heading=notice+"\n\n" if notice else ""
    return heading+("本地检索到以下原书片段。\n\n"+"\n\n".join(snippets) if snippets else "请输入更具体的书名、页码或条目名称来定位原文。"),refs
