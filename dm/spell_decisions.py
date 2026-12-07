import re
from books.handbook import exact_clause


class Unavailable(ValueError):
    def __init__(self,reason,source):
        super().__init__(reason)
        self.source=source

def declined_text(name,source,status,issue,ref,question):
    quote=re.sub(r"\s+","",source["quote"])
    if status=="choose":
        questions=re.findall(r"[^。！？?\n]+[?？]",issue)
        question=questions[-1].strip() if questions else "你想选择哪个目标或改用什么做法？"
        return f"{name}的条文写道：「{quote}」\n\n{question}"
    detail=""
    if re.search("施法距离|超出.{0,3}距离|距离不够",source["quote"]+issue):
        line=next((s for s in ref["text"].splitlines() if s.startswith("施法距离")),"")
        if line:detail=f"{name}的施法距离是{re.split('[:：]',line,maxsplit=1)[-1].strip()}。"
    if re.search("永久|永远",question) and re.search(r"下列.{0,12}(?:效果|效应).{0,5}(?:一种|之一)","".join(ref["text"].split())):
        detail+="你要求的永久改变超出了条文列出的可选效果。"
    return f"{detail}这次尝试停在行动前。{name}的适用条文是「{quote}」"
