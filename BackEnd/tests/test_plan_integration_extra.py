"""Additional И scenarios: PostgreSQL rows, authorization and independent API processes.

Fixtures are shared with test_plan_integration, IDs stay aligned with the test plan.
No UI simulation is counted as a Flutter check.
"""
import json
import os
import subprocess
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, update

from db import AuthSession, async_session_maker
from editor_models import Block, Favorite, Membership, Page, PageVersion, StoredFile, now
from test_api import call, login, refresh, register
from test_search import documents, ids, search
from test_files import auth, upload
from plan_helpers import sample, checksum
# Import pytest fixtures explicitly (including their dependency chain).
from test_plan_integration import actors, spaces, tree, blocks, tables, collections, attachments, db_get


def db_query(c, stmt):
    async def read():
        async with async_session_maker() as db:
            return (await db.scalars(stmt)).all()
    return c.portal.call(read)


def db_update(c, stmt):
    async def write():
        async with async_session_maker() as db:
            await db.execute(stmt)
            await db.commit()
    c.portal.call(write)


def uid(value):
    return UUID(value)


def test_I_01_N_cross_process_session_persistence(client):
    """Restart app in fresh OS processes, with the same DB and secrets.
    The child uses TestClient, so no HTTP socket, production server or container restart is required.
    """
    email, user_id = register(client)
    sessions = select(AuthSession).where(AuthSession.user_id == uid(user_id))
    assert db_query(client,sessions)==[]
    for name in (email,f"unknown-{uuid4().hex}@example.com"):
        call(client,"POST","/auth/jwt/login",400,form={"username":name,"password":"wrong"})
    assert db_query(client,sessions)==[]
    a,b=login(client,email),login(client,email)
    assert len(db_query(client,sessions))==2
    roots=Path(__file__).resolve().parents[1]
    code=r"""
import json, os, sys
from main import app
from fastapi.testclient import TestClient
args=json.load(sys.stdin)
def check(response, status):
    if response.status_code != status:
        raise AssertionError(f"Expected {status}, got {response.status_code}")
with TestClient(app) as c:
    for pair, access, refresh in args:
        check(c.get('/users/me',headers={'Authorization':'Bearer '+pair['access_token']}),access)
        if refresh is not None:
            check(c.post('/auth/jwt/refresh',json={'refresh_token':pair['refresh_token']}),refresh)
print(json.dumps({'pid':os.getpid()}))
"""
    def process(checks):
        proc=subprocess.run([sys.executable,"-c",code],cwd=roots,input=json.dumps(checks),
                            text=True,capture_output=True,timeout=60,env=dict(os.environ))
        assert proc.returncode==0, proc.stderr
        return json.loads(proc.stdout.strip().splitlines()[-1])["pid"]
    # Successful access in the first fresh process is a positive control
    # (otherwise a wrong secret or inaccessible DB could yield spurious 401s).
    first=process([[a,200,None],[b,200,None]])
    updated=refresh(client,a)
    refresh(client,a,401)
    call(client,"POST","/auth/jwt/logout",204,updated["access_token"])
    assert len(db_query(client,sessions))==1
    second=process([[a,401,401],[updated,401,401],[b,200,None]])
    assert first!=second and first!=os.getpid() and second!=os.getpid()


def test_I_04_P_membership_database_state(spaces):
    d=spaces; c,o,x,wp=[d[k] for k in ("c","o","x","wp")]
    key=(uid(d["w1"]),uid(d["actors"]["X"][1]))
    assert db_get(c,Membership,key) is None
    call(c,"POST",wp+"/invitations",201,o,{"email":d["actors"]["X"][0],"role":"reader"})
    pending=db_get(c,Membership,key)
    assert pending is not None and pending.accepted is False and pending.role=="reader"
    call(c,"GET",wp,404,x)
    call(c,"POST",f"/invitations/{d['w1']}/accept",200,x)
    accepted=db_get(c,Membership,key)
    assert accepted.accepted is True and accepted.role=="reader"
    assert d["w1"] in {v["id"] for v in call(c,"GET","/workspaces",200,x)}
    assert not any(v["workspace_id"]==d["w1"] for v in call(c,"GET","/invitations",200,x))
    assert len(db_query(c,select(Membership).where(Membership.workspace_id==key[0],
                                                    Membership.user_id==key[1])))==1


def test_I_05_P_tree_database_and_hidden_parent(tree):
    d=tree; c,o,wp=[d[k] for k in ("c","o","wp")]
    original=db_get(c,Page,uid(d["p11"]))
    call(c,"PATCH",f"/pages/{d['p11']}/move",200,o,{"parent_id":d["p2"]})
    expected={d["p1"]:None,d["p2"]:None,d["p11"]:d["p2"]}
    pages=call(c,"GET",wp+"/pages",200,o)
    assert len(pages)==3 and {p["id"]:p["parent_id"] for p in pages}==expected
    rows=db_query(c,select(Page).where(Page.workspace_id==uid(d["w1"]),Page.deleted_at.is_(None)))
    assert {str(p.id):str(p.parent_id) if p.parent_id else None for p in rows}==expected
    saved=db_get(c,Page,uid(d["p11"]))
    assert saved.id==original.id and saved.content==original.content
    # Grant to a child alone: backend must hide inaccessible parent IDs.
    call(c,"PUT",f"/pages/{d['p11']}/shares",200,o,{"email":d["actors"]["X"][0],"role":"reader"})
    visible=call(c,"GET",wp+"/pages",200,d["x"])
    assert len(visible)==1 and visible[0]["id"]==d["p11"] and visible[0]["parent_id"] is None
    call(c,"GET",f"/pages/{d['p2']}",404,d["x"])


def test_I_06_P_database_edits_favorites_and_copy(tables):
    d=tables; c,o,pp=[d[k] for k in ("c","o","pp")]
    actor_id=uid(d["actors"]["O"][1])
    ids_before={uid(x) for x in d["b"]}
    call(c,"PATCH",pp,200,o,{"title":"Updated","content":"Page text"})
    call(c,"PATCH",f"/blocks/{d['b'][0]}",200,o,{"content":{"text":"New"}})
    p=db_get(c,Page,uid(d["p1"]))
    b=db_get(c,Block,uid(d["b"][0]))
    assert (p.title,p.content,b.content)==("Updated","Page text",{"text":"New"})
    key=(p.id,actor_id)
    call(c,"PUT",pp+"/favorite",204,o)
    assert db_get(c,Favorite,key) is not None
    call(c,"DELETE",pp+"/favorite",204,o)
    assert db_get(c,Favorite,key) is None
    copied=call(c,"POST",pp+"/duplicate",201,o,{"title":"Copy"})
    copy_id=uid(copied["id"])
    assert copy_id!=p.id
    rows=db_query(c,select(Block).where(Block.page_id==copy_id).order_by(Block.position))
    assert rows and not ids_before.intersection(x.id for x in rows)
    call(c,"PATCH",f"/blocks/{rows[0].id}",200,o,{"content":{"text":"Changed copy"}})
    assert db_get(c,Block,b.id).content=={"text":"New"}
    call(c,"DELETE",f"/pages/{copy_id}",204,o)
    assert db_get(c,Page,copy_id).deleted_at is not None
    assert db_get(c,Page,p.id).deleted_at is None
    call(c,"GET",pp,200,o)


def test_I_06_N_denied_leaves_db_unchanged(tree):
    d=tree; c,o,pp=[d[k] for k in ("c","o","pp")]
    before=db_query(c,select(Page).where(Page.workspace_id==uid(d["w1"])))
    snapshot=lambda rows:{p.id:(p.title,p.content,p.parent_id,p.deleted_at) for p in rows}
    call(c,"PATCH",pp,403,d["r"],{"title":"No"})
    call(c,"DELETE",pp,403,d["r"])
    call(c,"POST",pp+"/duplicate",403,d["r"])
    call(c,"PUT",pp+"/favorite",404,d["x"])
    assert db_get(c,Favorite,(uid(d["p1"]),uid(d["actors"]["X"][1]))) is None
    assert snapshot(db_query(c,select(Page).where(Page.workspace_id==uid(d["w1"]))))==snapshot(before)
    assert db_get(c,Page,uid(d["p11"])).deleted_at is None


def test_I_09_P_database_style_position_and_text(blocks):
    d=blocks; c,o,pp,b=[d[k] for k in ("c","o","pp","b")]
    bp=f"/blocks/{b[0]}"
    call(c,"PATCH",bp,200,o,{"style":{"text_color":"#FF0000","background_color":"#FFFF00"}})
    call(c,"PUT",pp+"/blocks/order",200,o,{"block_ids":[b[2],b[0],b[1]]})
    call(c,"PATCH",pp,200,o,{"title":"Final"})
    call(c,"PATCH",bp,200,o,{"content":{"text":"Intermediate"}})
    call(c,"PATCH",bp,200,o,{"content":{"text":"Final text"}})
    p=db_get(c,Page,uid(d["p1"]))
    rows=db_query(c,select(Block).where(Block.page_id==p.id).order_by(Block.position))
    assert p.title=="Final"
    assert [str(x.id) for x in rows]==[b[2],b[0],b[1]]
    assert [x.position for x in rows]==[0,1,2]
    assert rows[1].content=={"text":"Final text","style":{"text_color":"#FF0000","background_color":"#FFFF00"}}
    assert "style" not in rows[0].content and "style" not in rows[2].content


def test_I_09_N_write_failure_rollback_then_retry(blocks,monkeypatch):
    """Inject a server-side failed write after mutation/flush, then retry.
    This proves DB rollback and manual API retry, NOT the Flutter network queue.
    """
    import editor_api
    import page_history
    d=blocks; c,o,pp,b=[d[k] for k in ("c","o","pp","b")]
    bp=f"/blocks/{b[0]}"
    before=deepcopy(db_get(c,Block,uid(b[0])).content)
    version_stmt=select(PageVersion).where(PageVersion.page_id==uid(d["p1"])).order_by(PageVersion.number)
    before_versions=[v.id for v in db_query(c,version_stmt)]
    original=editor_api.save_content
    async def fail_after_flush(db,page,user):
        # Record changes in the transaction, then fail before commit.
        await page_history.record_version(db,page,user.id,"edit")
        await db.flush()
        from fastapi import HTTPException
        raise HTTPException(503,"Injected transactional failure")
    with monkeypatch.context() as m:
        m.setattr(editor_api,"save_content",fail_after_flush)
        call(c,"PATCH",bp,503,o,{"content":{"text":"To retry"}})
    assert db_get(c,Block,uid(b[0])).content==before
    assert [v.id for v in db_query(c,version_stmt)]==before_versions
    assert editor_api.save_content is original
    call(c,"PATCH",bp,200,o,{"content":{"text":"To retry"}})
    assert db_get(c,Block,uid(b[0])).content=={"text":"To retry"}


def test_I_13_N_expired_trash_and_foreign_marks(collections):
    d=collections; c,o,r,pp=[d[k] for k in ("c","o","r","pp")]
    # Reader has access but not the owner's private marks.
    owner_id=uid(d["actors"]["O"][1]); reader_id=uid(d["actors"]["R"][1])
    assert db_get(c,Favorite,(uid(d["p1"]),owner_id)) is not None
    assert db_get(c,Favorite,(uid(d["p1"]),reader_id)) is None
    assert d["p1"] not in ids(documents(c,r,"favorites"))
    assert d["p11"] not in ids(documents(c,r,"recent"))
    # Simulate passage of time without changing production retention settings.
    import search_api
    assert d["d1"] in ids(documents(c,o,"deleted"))
    db_update(c,update(Page).where(Page.id==uid(d["d1"])).values(
        deleted_at=now()-timedelta(days=search_api.TRASH_DAYS+1)))
    assert d["d1"] not in ids(documents(c,o,"deleted"))
    assert d["d1"] not in ids(search(c,o,q="Черновик альфа"))
    assert d["d2"] not in ids(documents(c,o,"deleted"))


def test_I_18_P_export_does_not_mutate_database(attachments):
    d=attachments; c,o,pp=[d[k] for k in ("c","o","pp")]
    pid=uid(d["p1"])
    def state():
        p=db_get(c,Page,pid)
        rows=db_query(c,select(Block).where(Block.page_id==pid).order_by(Block.position))
        from editor_models import PageVersion
        versions=db_query(c,select(PageVersion).where(PageVersion.page_id==pid).order_by(PageVersion.number))
        return (p.title,p.content,p.updated_at,[(b.id,deepcopy(b.content),b.position) for b in rows],
                [(v.id,v.number,deepcopy(v.snapshot)) for v in versions])
    before=state()
    png=c.get(d["png"]["url"],headers=auth(d["r"]))
    pdf=c.get(d["pdf"]["url"]+"?download=true",headers=auth(d["r"]))
    assert png.status_code==pdf.status_code==200
    assert png.headers["content-type"].startswith("image/png")
    assert png.headers["content-disposition"].startswith("inline")
    assert pdf.headers["content-disposition"].startswith("attachment")
    assert checksum(png.content)==checksum(sample("image.png"))
    assert checksum(pdf.content)==checksum(sample("document.pdf"))
    response=c.get(pp+"/export",headers=auth(o))
    assert response.status_code==200 and "План проекта" in response.text and "Смета альфа" in response.text
    assert state()==before
    call(c,"DELETE","/files/"+d["pdf"]["id"],204,d["e"])
    assert db_get(c,StoredFile,uid(d["pdf"]["id"])) is None
    remaining=db_get(c,StoredFile,uid(d["png"]["id"]))
    assert remaining is not None and remaining.original_name=="image.png"
