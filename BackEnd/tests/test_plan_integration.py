"""И-01–И-18: real API, authorization, DB and storage; UI portions are manual."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from db import User, AuthSession, async_session_maker
from editor_models import Page, TableCell, now
from main import app
from test_api import account, register, login, refresh, call, PASSWORD
from test_search import ws, page, invite, search, documents, ids
from test_files import auth, upload
from test_versions import block, versions, detail
from plan_helpers import SAMPLES, DEFERRED, MIMES, sample, checksum


def db_get(c, model, key):
    async def read():
        async with async_session_maker() as db:
            return await db.get(model, key)
    return c.portal.call(read)


@pytest.fixture
def actors(client):
    return {role: account(client) for role in "OERXP"}


@pytest.fixture
def spaces(client, actors):
    c = client
    o,e,r,x,p = [actors[k][2] for k in "OERXP"]
    w1 = call(c,"POST","/workspaces",201,o,{"name":"Учебный проект","description":"Документация"})["id"]
    w2 = ws(c,x,"Закрытое пространство")
    for role,level in (("E","editor"),("R","reader")):
        invite(c,o,actors[role][2],actors[role][0],w1,level)
    call(c,"POST",f"/workspaces/{w1}/invitations",201,o,{"email":actors["P"][0],"role":"reader"})
    return dict(c=c,o=o,e=e,r=r,x=x,p=p,w1=w1,w2=w2,actors=actors,wp=f"/workspaces/{w1}")


@pytest.fixture
def tree(spaces):
    d=spaces; c,o,x,w1,w2=[d[k] for k in ("c","o","x","w1","w2")]
    p1=page(c,o,w1,"План проекта")
    p11=page(c,o,w1,"План этапа",parent_id=p1)
    p2=page(c,o,w1,"Отчёт")
    q1=page(c,x,w2,"План секретный")
    d.update(p1=p1,p11=p11,p2=p2,q1=q1,pp=f"/pages/{p1}")
    return d


@pytest.fixture
def blocks(tree):
    d=tree; c,o,x,pp=[d[k] for k in ("c","o","x","pp")]
    b=[block(c,pp,o,{"text":v},kind=k)["id"] for k,v in [
        ("text","Смета альфа"),("heading","Раздел"),("quote","Контрольная цитата")]]
    other=block(c,f"/pages/{d['p11']}",o,{"text":"Этап"})["id"]
    block(c,f"/pages/{d['q1']}",x,{"text":"тайныймаркер"})
    d.update(b=b,other=other)
    return d


def table_snapshot(c,t,o):
    return call(c,"GET",f"/tables/{t['id']}",200,o)


def cell_path(t,row,col):
    return f"/tables/{t['id']}/rows/{t['rows'][row]['id']}/cells/{t['columns'][col]['id']}"


@pytest.fixture
def tables(blocks):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    t=call(c,"POST",pp+"/tables",201,o,{"name":"Задачи","row_count":2,"columns":[
        {"name":"Название","type":"text"},{"name":"Оценка","type":"number"},{"name":"Дата","type":"date"},
        {"name":"Статус","type":"select","options":["Новая","В работе","Готово"]}]})
    for i,vals in enumerate([["Задача 1",10,"2026-12-15","Новая"],["Задача 2",20,"2026-12-16","В работе"]]):
        for j,value in enumerate(vals):
            call(c,"PUT",cell_path(t,i,j),200,o,{"value":value})
    t=table_snapshot(c,t,o)
    t2=call(c,"POST",f"/pages/{d['p2']}/tables",201,o,{"name":"Контрольная","columns":[{"name":"Текст"}]})
    d.update(t=t,t2=t2,tp=f"/tables/{t['id']}")
    return d


@pytest.fixture
def history(blocks):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    for n in (1,2):
        call(c,"PATCH",f"/blocks/{d['b'][0]}",200,o,{"content":{"text":f"Версия {n}"}})
        d[f"v{n}"]=versions(c,pp,o)[0]
    return d


@pytest.fixture
def collections(blocks):
    d=blocks; c,o,x,pp=[d[k] for k in ("c","o","x","pp")]
    call(c,"PUT",pp+"/favorite",204,o)
    call(c,"GET",f"/pages/{d['p11']}",200,o)
    call(c,"PATCH",f"/pages/{d['p2']}/privacy",200,o,{"is_private":True})
    qs=page(c,x,d["w2"],"Общий документ")
    call(c,"PUT",f"/pages/{qs}/shares",200,x,{"email":d["actors"]["O"][0],"role":"reader"})
    d1=page(c,o,d["w1"],"Черновик альфа")
    d2=page(c,x,d["w2"],"Закрытый черновик")
    call(c,"DELETE",f"/pages/{d1}",204,o)
    call(c,"DELETE",f"/pages/{d2}",204,x)
    d.update(qs=qs,d1=d1,d2=d2)
    return d


@pytest.fixture
def attachments(blocks):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    d["png"]=upload(c,pp,o,"image.png",sample("image.png"))
    d["pdf"]=upload(c,pp,o,"document.pdf",sample("document.pdf"))
    block(c,pp,o,{"items":["Первый","Второй"]},kind="list")
    block(c,pp,o,{"code":'print("test")'},kind="code")
    return d


def test_I_01_P_session(client):
    c=client; email,uid=register(c)
    a=login(c,email); b=login(c,email)
    assert call(c,"GET","/users/me",200,a["access_token"])["id"]==uid
    new=refresh(c,a)
    assert new["refresh_token"]!=a["refresh_token"]
    call(c,"POST","/auth/jwt/logout",204,new["access_token"])
    call(c,"GET","/users/me",401,a["access_token"])
    refresh(c,new,401)
    call(c,"GET","/users/me",200,b["access_token"])


def test_I_01_N_refresh_restart():
    with TestClient(app) as c:
        email,_=register(c)
        call(c,"POST","/auth/jwt/login",400,form={"username":email,"password":"wrong"})
        call(c,"GET","/users/me",401)
        a=login(c,email)
        def run(_):
            return c.post("/auth/jwt/refresh",json={"refresh_token":a["refresh_token"]})
        with ThreadPoolExecutor(max_workers=2) as pool:
            rs=list(pool.map(run,range(2)))
        assert sorted(r.status_code for r in rs)==[200,401]
        b=next(r.json() for r in rs if r.status_code==200)
        call(c,"POST","/auth/jwt/logout",204,b["access_token"])
        refresh(c,b,401)
    with TestClient(app) as c:
        call(c,"GET","/users/me",401,b["access_token"])
        refresh(c,b,401)


def test_I_02_P_profile_password(client):
    c=client; email,uid=register(c); a=login(c,email); b=login(c,email)
    token=a["access_token"]
    old=db_get(c,User,UUID(uid)).hashed_password
    assert "hashed_password" not in call(c,"GET","/users/me",200,token)
    call(c,"PATCH","/users/me",200,token,{"full_name":"Owner Updated"})
    assert db_get(c,User,UUID(uid)).full_name=="Owner Updated"
    call(c,"POST","/users/change-password",200,token,{"current_password":PASSWORD,"new_password":"NewPass456!"})
    assert db_get(c,User,UUID(uid)).hashed_password!=old
    login(c,email,"NewPass456!")
    for pair in (a,b):
        call(c,"GET","/users/me",401,pair["access_token"])
        refresh(c,pair,401)


def test_I_02_N_invalid_profile_password(client):
    c=client; email,uid=register(c); pair=login(c,email); t=pair["access_token"]
    old=db_get(c,User,UUID(uid)).hashed_password
    call(c,"PATCH","/users/me",422,t,{"email":"invalid-email"})
    call(c,"POST","/users/change-password",400,t,{"current_password":"wrong","new_password":"NewPass456!"})
    call(c,"POST","/users/change-password",422,t,{"current_password":PASSWORD,"new_password":"1234567"})
    assert db_get(c,User,UUID(uid)).hashed_password==old
    assert call(c,"GET","/users/me",200,t)["email"]==email
    call(c,"POST","/users/change-password",200,t,{"current_password":PASSWORD,"new_password":"NewPass456!"})
    call(c,"POST","/auth/jwt/login",400,form={"username":email,"password":PASSWORD})
    call(c,"GET","/users/me",401,t); refresh(c,pair,401)


def test_I_03_P_workspace_cascade(tree):
    d=tree; c,o,wp,x=[d[k] for k in ("c","o","wp","x")]
    new=ws(c,o,"Личный проект")
    call(c,"PATCH",f"/workspaces/{new}",200,o,{"name":"Новый","description":"Описание"})
    assert any(v["id"]==new and v["description"]=="Описание" for v in call(c,"GET","/workspaces",200,o))
    call(c,"DELETE",wp,204,o)
    for k in ("p1","p11","p2"):
        call(c,"GET",f"/pages/{d[k]}",404,o)
        assert db_get(c,Page,UUID(d[k])) is None
    call(c,"GET",f"/workspaces/{d['w2']}",200,x)


def test_I_03_N_workspace(spaces):
    d=spaces; c,o,wp=[d[k] for k in ("c","o","wp")]
    before=call(c,"GET","/workspaces",200,o)
    call(c,"POST","/workspaces",401,body={"name":"No"})
    call(c,"POST","/workspaces",422,o,{"name":"   "})
    for t in (d["e"],d["r"]):
        call(c,"PATCH",wp,403,t,{"name":"No"})
        call(c,"DELETE",wp,403,t)
    assert call(c,"GET","/workspaces",200,o)==before


def test_I_04_P_invitation(tree):
    d=tree; c,o,x,wp=[d[k] for k in ("c","o","x","wp")]
    call(c,"POST",wp+"/invitations",201,o,{"email":d["actors"]["X"][0],"role":"reader"})
    assert any(v["workspace_id"]==d["w1"] for v in call(c,"GET","/invitations",200,x))
    assert call(c,"POST",f"/invitations/{d['w1']}/accept",200,x)["accepted"]
    assert d["w1"] in {v["id"] for v in call(c,"GET","/workspaces",200,x)}
    assert {v["id"] for v in call(c,"GET",wp+"/pages",200,x)}=={d["p1"],d["p2"],d["p11"]}


def test_I_04_N_invitation(tree):
    d=tree; c,o,wp=[d[k] for k in ("c","o","wp")]
    for t in (d["x"],d["p"]):
        call(c,"GET",wp,404,t); call(c,"GET",wp+"/pages",404,t)
    call(c,"POST",wp+"/invitations",404,o,{"email":"nobody@example.com","role":"reader"})
    call(c,"POST",wp+"/invitations",409,o,{"email":d["actors"]["E"][0],"role":"reader"})
    call(c,"POST",wp+"/invitations",403,d["e"],{"email":d["actors"]["X"][0],"role":"reader"})
    call(c,"GET",f"/workspaces/{d['w2']}",404,d["e"])


def test_I_05_P_hierarchy(tree):
    d=tree; c,o,wp=[d[k] for k in ("c","o","wp")]
    root=page(c,o,d["w1"],"Новая")
    child=page(c,o,d["w1"],"Вложенная",parent_id=d["p11"])
    p11=f"/pages/{d['p11']}"
    old=call(c,"GET",p11,200,o)
    call(c,"PATCH",p11+"/move",200,o,{"parent_id":d["p2"]})
    data={v["id"]:v for v in call(c,"GET",wp+"/pages",200,o)}
    assert data[root]["parent_id"] is None and data[child]["parent_id"]==d["p11"]
    assert data[d["p11"]]["parent_id"]==d["p2"]
    assert db_get(c,Page,UUID(d["p11"])).parent_id==UUID(d["p2"])
    assert call(c,"GET",p11,200,o)["content"]==old["content"]


def test_I_05_N_hierarchy(tree):
    d=tree; c,o,wp,pp=[d[k] for k in ("c","o","wp","pp")]
    old=call(c,"GET",wp+"/pages",200,o)
    call(c,"POST",wp+"/pages",403,d["r"],{"title":"No"})
    call(c,"POST",wp+"/pages",422,o,{"title":""})
    for parent in (d["p11"],d["q1"],d["p1"]):
        call(c,"PATCH",pp+"/move",400,o,{"parent_id":parent})
    call(c,"GET",f"/pages/{d['q1']}",404,d["e"])
    assert call(c,"GET",wp+"/pages",200,o)==old


def test_I_06_P_duplicate_and_favorites(tables):
    d=tables; c,e,pp=[d[k] for k in ("c","e","pp")]
    call(c,"PATCH",pp,200,e,{"title":"Новое название"})
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,e,{"content":{"text":"Новый текст"}})
    call(c,"PUT",pp+"/favorite",204,e)
    assert d["p1"] in {v["id"] for v in call(c,"GET","/favorites",200,e)}
    call(c,"DELETE",pp+"/favorite",204,e)
    assert not call(c,"GET","/favorites",200,e)
    orig=call(c,"GET",pp+"/blocks",200,e)
    new=call(c,"POST",pp+"/duplicate",201,e,{"title":"Копия"})
    cp=f"/pages/{new['id']}"
    copied=call(c,"GET",cp+"/blocks",200,e)
    assert [b["type"] for b in orig]==[b["type"] for b in copied]
    assert set(b["id"] for b in orig).isdisjoint(b["id"] for b in copied)
    ct=call(c,"GET",f"/tables/{copied[-1]['table_id']}",200,e)
    t=d["t"]
    assert ct["id"]!=t["id"]
    assert {col["id"] for col in ct["columns"]}.isdisjoint(col["id"] for col in t["columns"])
    assert {r["id"] for r in ct["rows"]}.isdisjoint(r["id"] for r in t["rows"])
    assert ct["rows"][0]["cells"][ct["columns"][1]["id"]]==10
    call(c,"PATCH",f"/blocks/{copied[0]['id']}",200,e,{"content":{"text":"Копия"}})
    call(c,"DELETE",cp,204,e); call(c,"GET",cp,404,e)
    assert call(c,"GET",pp+"/blocks",200,e)==orig


def test_I_06_N_duplicate_and_favorites(blocks):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    original=call(c,"GET",pp+"/blocks",200,o)
    call(c,"PATCH",pp,403,d["r"],{"title":"No"})
    call(c,"DELETE",pp,403,d["r"])
    call(c,"POST",pp+"/duplicate",403,d["r"])
    call(c,"PUT",pp+"/favorite",404,d["x"])
    call(c,"GET",f"/pages/{d['q1']}",404,d["e"])
    assert call(c,"GET",pp+"/blocks",200,o)==original


def test_I_07_P_history(history):
    d=history; c,o,pp=[d[k] for k in ("c","o","pp")]
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,o,{"content":{"text":"Версия 3"}})
    vs=versions(c,pp,o)
    assert [v["number"] for v in vs]==sorted([v["number"] for v in vs],reverse=True)
    assert detail(c,pp,o,d["v1"])["blocks"][0]["content"]["text"]=="Версия 1"
    assert detail(c,pp,o,d["v2"])["blocks"][0]["content"]["text"]=="Версия 2"
    assert call(c,"GET",pp+"/blocks",200,o)[0]["content"]["text"]=="Версия 3"
    call(c,"POST",pp+"/versions/"+d["v1"]["id"]+"/restore",200,o)
    assert call(c,"GET",pp+"/blocks",200,d["e"])[0]["content"]["text"]=="Версия 1"
    assert len(versions(c,pp,o))==len(vs)+1


def test_I_07_N_history(history):
    d=history; c,o,pp=[d[k] for k in ("c","o","pp")]
    v=d["v1"]["id"]; original=versions(c,pp,o)
    call(c,"GET",pp+"/versions",404,d["x"])
    call(c,"POST",pp+"/versions/"+v+"/restore",403,d["r"])
    wrong=versions(c,f"/pages/{d['p2']}",o)[0]["id"]
    for vid in (wrong,str(uuid4())):
        call(c,"GET",pp+"/versions/"+vid,404,o)
        call(c,"POST",pp+"/versions/"+vid+"/restore",404,o)
    assert versions(c,pp,o)==original


BLOCK_TYPES=["text","heading","list","subpage","quote","divider","link","image","video","audio","code","file","bookmark"]
def test_I_08_P_types(blocks):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    added=[]
    for typ in BLOCK_TYPES:
        content={"text":"Контроль "+typ}
        if typ=="subpage": content={"page_id":d["p11"],"title":"План этапа"}
        if typ in {"image","video","audio","file","link","bookmark"}: content={"url":"https://example.com/resource"}
        if typ=="list": content={"items":["Первый","Второй"]}
        if typ=="code": content={"code":'print("test")'}
        if typ=="divider": content={}
        added.append(block(c,pp,o,content,kind=typ))
    t=call(c,"POST",pp+"/tables",201,o,{"name":"Таблица","columns":[{"name":"Название"}]})
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,o,{"content":{"text":"Изменено"}})
    call(c,"DELETE",f"/blocks/{d['b'][1]}",204,o)
    got=call(c,"GET",pp+"/blocks",200,o)
    byid={b["id"]:b for b in got}
    assert d["b"][1] not in byid and byid[d["b"][0]]["content"]["text"]=="Изменено"
    assert all(byid[b["id"]]["content"]==b["content"] for b in added)
    assert any(b["table_id"]==t["id"] for b in got)
    assert len({b["type"] for b in added})==13


def test_I_08_N_types(blocks):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    bp=f"/blocks/{d['b'][0]}"; old=call(c,"GET",pp+"/blocks",200,o)
    for t,status in [(d["r"],403),(d["x"],404)]:
        call(c,"POST",pp+"/blocks",status,t,{"type":"text"})
        call(c,"PATCH",bp,status,t,{"content":{"text":"No"}})
        call(c,"DELETE",bp,status,t)
    call(c,"POST",pp+"/blocks",422,o,{"type":"unknown"})
    call(c,"POST",pp+"/blocks",422,o,raw='{"type":"text","content":[')
    assert call(c,"GET",pp+"/blocks",200,o)==old


def test_I_09_P_style_order_backend(blocks):
    d=blocks; c,o,pp,b=[d[k] for k in ("c","o","pp","b")]
    call(c,"PATCH",f"/blocks/{b[0]}",200,o,{"style":{"text_color":"#FF0000","background_color":"#FFFF00"}})
    call(c,"PUT",pp+"/blocks/order",200,o,{"block_ids":[b[2],b[0],b[1]]})
    call(c,"PATCH",pp,200,o,{"title":"Новый"})
    call(c,"PATCH",f"/blocks/{b[0]}",200,o,{"content":{"text":"Новый текст"}})
    got=call(c,"GET",pp+"/blocks",200,d["e"])
    assert [v["id"] for v in got]==[b[2],b[0],b[1]]
    assert got[1]["content"]=={"text":"Новый текст","style":{"text_color":"#FF0000","background_color":"#FFFF00"}}
    assert call(c,"GET",pp,200,d["e"])["title"]=="Новый"


def test_I_09_N_style_order_backend(blocks):
    d=blocks; c,o,pp,b=[d[k] for k in ("c","o","pp","b")]
    before=call(c,"GET",pp+"/blocks",200,o)
    for order in ([b[0],b[0],b[2]],[b[0],b[1]],[b[0],b[1],d["other"]]):
        call(c,"PUT",pp+"/blocks/order",400,o,{"block_ids":order})
    call(c,"PATCH",f"/blocks/{b[0]}",422,o,{"style":{"text_color":"red"}})
    assert call(c,"GET",pp+"/blocks",200,o)==before


def test_I_10_P_table_appearance(tables):
    d=tables; c,o,pp,t,tp=[d[k] for k in ("c","o","pp","t","tp")]
    new=call(c,"POST",pp+"/tables",201,o,{"name":"Новая"})
    assert any(b["table_id"]==new["id"] for b in call(c,"GET",pp+"/blocks",200,o))
    col=call(c,"POST",tp+"/columns",201,o,{"name":"Приоритет"})
    cp=f"{tp}/rows/{t['rows'][0]['id']}/cells/{col['id']}"
    call(c,"PUT",cp,200,o,{"value":"Высокий"})
    call(c,"PATCH",tp+"/columns/"+col["id"],200,o,{"name":"Важность"})
    call(c,"DELETE",tp+"/columns/"+col["id"],204,o)
    call(c,"PATCH",tp,200,o,{"appearance":{"density":"compact","striped":True}})
    current=call(c,"GET",tp,200,d["e"])
    assert current["rows"]==t["rows"] and current["columns"]==t["columns"]
    assert current["appearance"]["density"]=="compact"
    assert current["appearance"]["striped"] is True


def test_I_10_N_table_appearance(tables):
    d=tables; c,o,pp,t,tp,t2=[d[k] for k in ("c","o","pp","t","tp","t2")]
    before=call(c,"GET",pp+"/blocks",200,o)
    call(c,"POST",pp+"/tables",403,d["r"],{"name":"No"})
    call(c,"POST",pp+"/tables",422,o,{"name":"Bad","columns":[{"name":"X","type":"bad"}]})
    foreign=tp+"/columns/"+t2["columns"][0]["id"]
    call(c,"PATCH",foreign,404,o,{"name":"No"}); call(c,"DELETE",foreign,404,o)
    call(c,"POST",tp+"/columns",422,o,{"name":" "})
    call(c,"PATCH",tp,422,o,{"appearance":{"density":"huge"}})
    assert call(c,"GET",pp+"/blocks",200,o)==before
    assert table_snapshot(c,t,o)==t and table_snapshot(c,t2,o)==t2


def test_I_11_P_cells(tables):
    d=tables; c,o,t=[d[k] for k in ("c","o","t")]
    for i,v in enumerate(["Задача новая",25,"2026-12-20","Готово"]):
        call(c,"PUT",cell_path(t,0,i),200,o,{"value":v})
    before=table_snapshot(c,t,o)
    assert before["rows"][0]["cells"][t["columns"][1]["id"]]==25
    assert type(before["rows"][0]["cells"][t["columns"][1]["id"]]) is int
    call(c,"PUT",cell_path(t,0,1),200,o,{"value":None})
    after=table_snapshot(c,t,o)
    key=(UUID(t["rows"][0]["id"]),UUID(t["columns"][1]["id"]))
    assert db_get(c,TableCell,key) is None
    assert t["columns"][1]["id"] not in after["rows"][0]["cells"]
    assert after["rows"][1]==t["rows"][1]


def test_I_11_N_cells(tables):
    d=tables; c,o,t,t2,tp=[d[k] for k in ("c","o","t","t2","tp")]
    for i,v in [(1,"abc"),(2,"2026-02-30"),(3,"Неизвестно"),(1,True)]:
        call(c,"PUT",cell_path(t,0,i),422,o,{"value":v})
    call(c,"PUT",f"{tp}/rows/{t2['rows'][0]['id']}/cells/{t['columns'][0]['id']}",404,o,{"value":"No"})
    call(c,"PUT",f"{tp}/rows/{t['rows'][0]['id']}/cells/{t2['columns'][0]['id']}",404,o,{"value":"No"})
    call(c,"PUT",cell_path(t,0,0),403,d["r"],{"value":"No"})
    assert table_snapshot(c,t,o)==t and table_snapshot(c,t2,o)==t2


def test_I_12_P_search(blocks):
    d=blocks; c,e,w=[d[k] for k in ("c","e","w1")]
    assert ids(search(c,e,q="План",workspace_id=w),"page")=={d["p1"],d["p11"]}
    call(c,"GET",f"/pages/{d['p11']}",200,e)
    assert ids(search(c,e,q="альфа",workspace_id=w),"page")=={d["p1"]}
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,e,{"content":{"text":"Новый маркер бета"}})
    assert ids(search(c,e,q="бета",workspace_id=w),"page")=={d["p1"]}
    assert not search(c,e,q="альфа",workspace_id=w)["items"]


def test_I_12_N_search(blocks):
    d=blocks; c,e,o,wp=[d[k] for k in ("c","e","o","wp")]
    search(c,e,404,q="План",workspace_id=d["w2"])
    assert not search(c,e,q="тайныймаркер",workspace_id=d["w1"])["items"]
    assert d["p1"] in ids(search(c,e,q="План",workspace_id=d["w1"]))
    call(c,"DELETE",wp+"/members/"+d["actors"]["E"][1],204,o)
    call(c,"GET",d["pp"],404,e)


def test_I_13_P_lists(collections):
    d=collections; c,o=[d[k] for k in ("c","o")]
    t=login(c,d["actors"]["O"][0])["access_token"]
    for category,k in [("recent","p11"),("favorites","p1"),("private","p2"),("shared","qs")]:
        assert d[k] in ids(documents(c,t,category))
    assert d["d1"] in ids(documents(c,t,"deleted",q="Черновик альфа"))
    assert d["d1"] not in ids(search(c,t,q="Черновик альфа"))


def test_I_13_N_lists(collections):
    d=collections; c,o,r,x=[d[k] for k in ("c","o","r","x")]
    call(c,"DELETE",f"/pages/{d['qs']}/shares/{d['actors']['O'][1]}",204,x)
    assert d["qs"] not in ids(documents(c,o,"shared"))
    assert d["p1"] not in ids(documents(c,r,"favorites"))
    assert d["p2"] not in ids(documents(c,r,"private"))
    assert d["d2"] not in ids(documents(c,o,"deleted"))
    documents(c,o,"deleted",404,workspace_id=d["w2"])
    assert d["d1"] not in ids(search(c,o,q="Черновик альфа"))


def test_I_14_P_page_roles(blocks):
    d=blocks; c,o,x,pp,wp=[d[k] for k in ("c","o","x","pp","wp")]
    call(c,"PUT",pp+"/shares",200,o,{"email":d["actors"]["X"][0],"role":"reader"})
    call(c,"GET",pp,200,x); call(c,"GET",f"/pages/{d['p2']}",404,x)
    call(c,"GET",wp,404,x); call(c,"GET",pp,200,d["r"])
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,d["e"],{"content":{"text":"Edited"}})
    call(c,"PATCH",wp,200,o,{"name":"Новое"})
    call(c,"PATCH",wp+"/members/"+d["actors"]["R"][1],200,o,{"role":"editor"})
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,d["r"],{"content":{"text":"New editor"}})


def test_I_14_N_page_roles(tables):
    d=tables; c,o,pp,wp,tp=[d[k] for k in ("c","o","pp","wp","tp")]
    call(c,"GET",wp,401)
    for t in (d["x"],d["p"]):
        for path in (wp,pp,tp):
            call(c,"GET",path,404,t)
    call(c,"PATCH",f"/blocks/{d['b'][0]}",403,d["r"],{"content":{"text":"No"}})
    call(c,"PUT",cell_path(d["t"],0,0),403,d["r"],{"value":"No"})
    call(c,"PUT",pp+"/shares",403,d["e"],{"email":d["actors"]["X"][0],"role":"reader"})
    call(c,"DELETE",wp+"/members/"+d["actors"]["E"][1],204,o)
    call(c,"GET",pp,404,d["e"])


def test_I_15_P_independent_writes(blocks):
    """Existing server behavior only: concurrent editing of different blocks."""
    d=blocks; c,pp=d["c"],d["pp"]
    # Two independent HTTP requests; no load or WebSocket assumptions.
    inputs=[(d["o"],d["b"][0],"Owner edit"),(d["e"],d["b"][1],"Editor edit")]
    def run(args):
        token,bid,value=args
        return c.patch(f"/blocks/{bid}",headers=auth(token),json={"content":{"text":value}})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(run,inputs))
    assert [r.status_code for r in results]==[200,200]
    got={b["id"]:b["content"]["text"] for b in call(c,"GET",pp+"/blocks",200,d["o"])}
    assert got[d["b"][0]]=="Owner edit" and got[d["b"][1]]=="Editor edit"


@pytest.mark.xfail(strict=True, reason="ФТ-7.6: текущий PATCH не обнаруживает устаревшие правки")
def test_I_15_P_conflict_probe(blocks):
    d=blocks; c,o,e,pp=[d[k] for k in ("c","o","e","pp")]
    old=call(c,"GET",pp+"/blocks",200,e)[0]["content"]["text"]
    bp=f"/blocks/{d['b'][0]}"
    call(c,"PATCH",bp,200,o,{"content":{"text":"Fresh"}})
    # No version field is specified by the current contract; probe last-write-wins.
    response=c.patch(bp,headers=auth(e),json={"content":{"text":old+" stale"}})
    assert response.status_code in (409,412)
    assert call(c,"GET",pp+"/blocks",200,o)[0]["content"]["text"]=="Fresh"


def test_I_15_N_reader_revocation(blocks):
    d=blocks; c,o,r,e,wp,pp=[d[k] for k in ("c","o","r","e","wp","pp")]
    bp=f"/blocks/{d['b'][0]}"
    call(c,"PATCH",bp,200,o,{"content":{"text":"Owner accepted"}})
    call(c,"PATCH",bp,403,r,{"content":{"text":"Reader denied"}})
    call(c,"DELETE",wp+"/members/"+d["actors"]["E"][1],204,o)
    call(c,"PATCH",bp,200,o,{"content":{"text":"Private after revocation"}})
    call(c,"GET",pp+"/blocks",404,e)


@pytest.mark.skip(reason="ФТ-7.7: клиентская offline-очередь и контракт повтора не реализованы; сценарий И-16-П в ручном чек-листе")
def test_I_16_P_offline_sync():
    """Disconnect, queue edit/create, reconnect, interrupt one request, retry exactly once."""


def test_I_16_N_revoked_queued_write(blocks):
    # Server part of an offline replay: simulate a previously prepared request.
    d=blocks; c,o,e,wp,pp=[d[k] for k in ("c","o","e","wp","pp")]
    before=call(c,"GET",pp+"/blocks",200,o)
    queued={"content":{"text":"Offline pending"}}
    call(c,"DELETE",wp+"/members/"+d["actors"]["E"][1],204,o)
    call(c,"PATCH",f"/blocks/{d['b'][0]}",404,e,queued)
    assert call(c,"GET",pp+"/blocks",200,o)==before


@pytest.mark.parametrize("name",SAMPLES)
def test_I_17_P_format_roundtrip(blocks,name):
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    raw=sample(name)
    response=c.post(pp+"/files",headers=auth(o),files={"file":(name,raw)})
    if Path(name).suffix[1:] in DEFERRED and response.status_code==415:
        pytest.xfail("ФТ-8.5: сейчас формат не поддерживается")
    assert response.status_code==201, response.text
    f=response.json()
    assert f["original_name"]==name and f["size_bytes"]==len(raw)
    assert f["mime_type"]==MIMES[Path(name).suffix[1:]]
    assert f["id"] in {v["id"] for v in call(c,"GET",pp+"/files",200,o)}
    dl=c.get(f["url"],headers=auth(o))
    assert dl.status_code==200 and checksum(dl.content)==checksum(raw)


@pytest.mark.parametrize("name,kind",[("text.txt","file"),("image.png","image"),("audio.wav","audio"),("video.mp4","video")])
def test_I_17_P_size_boundary(blocks,monkeypatch,name,kind):
    """Functional boundary with a scaled limit; real 50/100/500 MiB runs are manual."""
    import file_storage
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    raw=sample(name)
    monkeypatch.setitem(file_storage.LIMITS,kind,len(raw))
    good=upload(c,pp,o,name,raw,201)
    upload(c,pp,o,name,raw+b"X",413)
    assert checksum(c.get(good["url"],headers=auth(o)).content)==checksum(raw)
    assert [f["id"] for f in call(c,"GET",pp+"/files",200,o)]==[good["id"]]


def test_I_17_N_invalid_upload(blocks,monkeypatch):
    import file_storage,files_api
    d=blocks; c,o,pp=[d[k] for k in ("c","o","pp")]
    before=call(c,"GET",pp+"/blocks",200,o)
    upload(c,pp,o,"unsupported.exe",b"unsafe-extension",415)
    upload(c,pp,o,"fake.png",b"fake",415)
    upload(c,pp,d["r"],"document.pdf",sample("document.pdf"),403)
    monkeypatch.setitem(file_storage.LIMITS,"file",4)
    upload(c,pp,o,"large.txt",b"12345",413)
    def failed(*args): raise OSError("test storage failure")
    monkeypatch.setattr(files_api,"save",failed)
    upload(c,pp,o,"text.txt",b"123",507)
    assert call(c,"GET",pp+"/files",200,o)==[]
    assert call(c,"GET",pp+"/blocks",200,o)==before


def test_I_18_P_file_export_delete(attachments):
    d=attachments; c,o,e,r,pp=[d[k] for k in ("c","o","e","r","pp")]
    for k,name in [("png","image.png"),("pdf","document.pdf")]:
        res=c.get(d[k]["url"],headers=auth(r))
        assert res.status_code==200 and checksum(res.content)==checksum(sample(name))
    md=c.get(pp+"/export",headers=auth(o))
    assert md.status_code==200
    parts=["План проекта","Смета альфа","Раздел","Контрольная цитата","Первый","Второй",'print("test")']
    positions=[md.text.index(p) for p in parts]
    assert positions==sorted(positions)
    call(c,"DELETE","/files/"+d["pdf"]["id"],204,e)
    call(c,"GET",d["pdf"]["url"],404,e)
    assert [f["id"] for f in call(c,"GET",pp+"/files",200,o)]==[d["png"]["id"]]


def test_I_18_N_file_export(attachments):
    d=attachments; c,o,r,x,pp=[d[k] for k in ("c","o","r","x","pp")]
    for path in (d["pdf"]["url"],d["png"]["url"],pp+"/export"):
        call(c,"GET",path,404,x)
    call(c,"DELETE","/files/"+d["pdf"]["id"],403,r)
    call(c,"DELETE","/files/"+d["pdf"]["id"],404,x)
    call(c,"GET",f"/files/{uuid4()}/content",404,o)
    call(c,"GET",f"/pages/{uuid4()}/export",404,o)
    assert checksum(c.get(d["pdf"]["url"],headers=auth(o)).content)==checksum(sample("document.pdf"))
