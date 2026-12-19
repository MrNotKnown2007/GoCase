"""Prepare plan setups inside the dedicated attestation container, never the main API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError
from uuid import uuid4

BASE="http://127.0.0.1:8000"
PASSWORD="TestPass123!"
DATA=Path(__file__).with_name("plan_data")


def req(method,path,expected,token=None,body=None,form=None,upload=None):
    headers={"Authorization":"Bearer "+token} if token else {}
    raw=None
    if body is not None:
        raw=json.dumps(body).encode(); headers["Content-Type"]="application/json"
    elif form is not None:
        raw=urlencode(form).encode(); headers["Content-Type"]="application/x-www-form-urlencoded"
    elif upload:
        name,content=upload; boundary=uuid4().hex
        raw=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+content+f'\r\n--{boundary}--\r\n'.encode())
        headers["Content-Type"]=f"multipart/form-data; boundary={boundary}"
    try:
        with urlopen(Request(BASE+path,data=raw,headers=headers,method=method),timeout=30) as r:
            status=r.status; data=r.read()
    except HTTPError as e:
        status=e.code; data=e.read()
    if status!=expected:
        raise RuntimeError(f"{method} {path}: expected {expected}, got {status}: {data[:300]!r}. Reset only the attestation stack and rerun.")
    return json.loads(data) if data else None


def seed(setups):
    if os.getenv("GOCASE_ATTESTATION")!="1":
        raise RuntimeError("Run only inside the compose.attestation.yaml api service")
    need=set(setups)
    dep={"C03":["C02"],"C04":["C03"],"C05":["C04"],"C06":["C05"],"C07":["C06"],"C08":["C06"],"C09":["C06"],"C10":["C09"],"C11":["C06"],"C12":["C06"],"C13":["C06"]}
    def expand(s):
        for d in dep.get(s,[]):
            need.add(d); expand(d)
    for s in list(need): expand(s)
    if "C02" not in need: return {}
    users={}; tokens={}; output={}
    for role,local,display in [("O","owner","Owner"),("E","editor","Editor"),("R","reader","Reader"),("X","outsider","Outsider"),("P","pending","Pending")]:
        email=local+"@example.com"
        users[role]=req("POST","/auth/register",201,body={"email":email,"password":PASSWORD,"full_name":display+" Test"})
        tokens[role]=req("POST","/auth/jwt/login",200,form={"username":email,"password":PASSWORD})["access_token"]
    def action(method,path,expected,role="O",body=None):
        return req(method,path,expected,token=tokens[role],body=body)
    def create_page(w,title,role="O",parent=None):
        return action("POST",f"/workspaces/{w}/pages",201,role,{"title":title,"parent_id":parent})["id"]
    def block(p,typ,content,role="O"):
        return action("POST",f"/pages/{p}/blocks",201,role,{"type":typ,"content":content})["id"]
    if "C04" in need:
        w1=action("POST","/workspaces",201,body={"name":"Учебный проект","description":"Документация"})["id"]
        w2=action("POST","/workspaces",201,"X",{"name":"Закрытое пространство"})["id"]
        for role,level in (("E","editor"),("R","reader"),("P","reader")):
            action("POST",f"/workspaces/{w1}/invitations",201,body={"email":users[role]["email"],"role":level})
            if role!="P": action("POST",f"/invitations/{w1}/accept",200,role)
        output.update(W1=w1,W2=w2)
    if "C05" in need:
        p1=create_page(w1,"План проекта"); p11=create_page(w1,"План этапа",parent=p1)
        p2=create_page(w1,"Отчёт"); q1=create_page(w2,"План секретный","X")
        output.update(P1=p1,P11=p11,P2=p2,Q1=q1)
    if "C06" in need:
        b1=block(p1,"text",{"text":"Смета альфа"}); b2=block(p1,"heading",{"text":"Раздел"}); b3=block(p1,"quote",{"text":"Контрольная цитата"})
        output.update(B1=b1,B2=b2,B3=b3,other_block=block(p11,"text",{"text":"Этап"}))
        block(q1,"text",{"text":"тайныймаркер"},"X")
    if "C07" in need:
        t=action("POST",f"/pages/{p1}/tables",201,body={"name":"Задачи","row_count":2,"columns":[{"name":"Название","type":"text"},{"name":"Оценка","type":"number"},{"name":"Дата","type":"date"},{"name":"Статус","type":"select","options":["Новая","В работе","Готово"]}]})
        for i,vals in enumerate([["Задача 1",10,"2026-12-15","Новая"],["Задача 2",20,"2026-12-16","В работе"]]):
            for j,value in enumerate(vals):
                action("PUT",f"/tables/{t['id']}/rows/{t['rows'][i]['id']}/cells/{t['columns'][j]['id']}",200,body={"value":value})
        t2=action("POST",f"/pages/{p2}/tables",201,body={"name":"Контрольная","columns":[{"name":"Текст"}]})
        output.update(T1=t,T2=t2)
    if "C08" in need:
        for i in (1,2):
            action("PATCH",f"/blocks/{b1}",200,body={"content":{"text":f"Версия {i}"}})
            output[f"V{i}"]=action("GET",f"/pages/{p1}/versions",200)[0]
    if "C10" in need:
        action("PUT",f"/pages/{p1}/favorite",204)
        action("GET",f"/pages/{p11}",200)
        action("PATCH",f"/pages/{p2}/privacy",200,body={"is_private":True})
        qs=create_page(w2,"Общий документ","X")
        action("PUT",f"/pages/{qs}/shares",200,"X",{"email":users["O"]["email"],"role":"reader"})
        d1=create_page(w1,"Черновик альфа"); d2=create_page(w2,"Закрытый черновик","X")
        action("DELETE",f"/pages/{d1}",204); action("DELETE",f"/pages/{d2}",204,"X")
        output.update(QS=qs,D1=d1,D2=d2)
    if "C11" in need:
        for name in ("image.png","document.pdf"):
            content=(DATA/name).read_bytes()
            info=req("POST",f"/pages/{p1}/files",201,tokens["O"],upload=(name,content))
            info["sha256"]=hashlib.sha256(content).hexdigest()
            output[name]=info
    if "C13" in need:
        block(p1,"list",{"items":["Первый","Второй"]})
        block(p1,"code",{"code":'print("test")'})
    # Browser testers start with no active sessions from setup.
    for role in tokens:
        action("POST","/auth/jwt/logout",204,role)
    print(json.dumps({"setups":sorted(need),"users":{k:v["email"] for k,v in users.items()},"ids":output},ensure_ascii=False,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup",nargs="+",required=True,choices=[f"C{i:02}" for i in range(1,14)])
    seed(parser.parse_args().setup)
