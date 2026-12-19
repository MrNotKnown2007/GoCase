"""Б-01–Б-18: isolated functions, Pydantic schemas and mocked I/O.
Client-only assertions remain in the written checklist; no HTTP server or DB here.
"""
import asyncio
import time
from datetime import timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi_users import exceptions
from fastapi_users.authentication import JWTStrategy
from pydantic import ValidationError

import editor_api as ed
import editor_schemas as s
import export_api as ex
import file_storage as fs
import files_api as fa
import main
import page_history as hist
import search_api as sa
import search_core as sc
import users as u
import versions_api as va
from db import User
from editor_models import Block, Membership, Page, PageTable, TableColumn, TableRow, TableCell, Workspace, now
from schemas import UserCreate, UserRead, UserUpdate, ChangePasswordRequest
from plan_helpers import SAMPLES, DEFERRED, MIMES, sample, upload_object, checksum


def run(coro):
    return asyncio.run(coro)


def fail_status(status, fn, *args, **kwargs):
    with pytest.raises(HTTPException) as e:
        fn(*args, **kwargs)
    assert e.value.status_code == status


def denied(status, coro):
    fail_status(status,run,coro)


def mock_db():
    return NS(get=AsyncMock(), scalar=AsyncMock(), scalars=AsyncMock(), execute=AsyncMock(),
              add=MagicMock(), flush=AsyncMock(), commit=AsyncMock(), rollback=AsyncMock(),
              refresh=AsyncMock(), delete=AsyncMock())


def actor():
    return NS(id=uuid4(),is_active=True,hashed_password="dummy-hash")


def patch_async(monkeypatch, module, name, value=None, **kw):
    mock=AsyncMock(return_value=value,**kw)
    monkeypatch.setattr(module,name,mock)
    return mock


def test_B_01_P_token_session_rotation(monkeypatch):
    user=actor(); db=mock_db(); sid=uuid4()
    pair=u.issue_pair(user.id,sid,int(time.time())+600)
    assert u.claims(pair.access_token)==(user.id,sid)
    assert u.claims(pair.refresh_token,refresh=True)==(user.id,sid)
    db.get.side_effect=[user,NS(user_id=user.id,expires_at=int(time.time())+600)]
    db.execute.return_value=NS(rowcount=1)
    new=run(u.rotate_refresh(db,pair.refresh_token))
    assert new.refresh_token!=pair.refresh_token
    db.commit.assert_awaited_once()
    statement=db.execute.await_args.args[0]
    params=statement.compile().params
    assert u.digest(pair.refresh_token) in params.values()
    assert u.digest(new.refresh_token) in params.values()
    db.scalar.return_value=sid
    patch_async(monkeypatch,JWTStrategy,"read_token",user)
    assert run(u.AccessJWTStrategy(db).read_token(new.access_token,None))==user
    run(u.AccessJWTStrategy(db).destroy_token(new.access_token,user))
    assert sid in db.execute.await_args.args[0].compile().params.values()


def test_B_01_N_bad_token_session(monkeypatch):
    user=actor(); sid=uuid4(); db=mock_db()
    pair=u.issue_pair(user.id,sid,int(time.time())+600)
    expired=u.issue_pair(user.id,sid,int(time.time())-1)
    assert u.claims(expired.access_token) is None
    assert u.claims("fake") is None
    assert u.claims(pair.refresh_token) is None
    assert u.claims(pair.access_token,refresh=True) is None
    patch_async(monkeypatch,JWTStrategy,"read_token",None)
    assert run(u.AccessJWTStrategy(db).read_token(pair.access_token,None)) is None
    patch_async(monkeypatch,JWTStrategy,"read_token",user)
    user.is_active=False
    assert run(u.AccessJWTStrategy(db).read_token(pair.access_token,None)) is None
    user.is_active=True; db.scalar.return_value=None
    assert run(u.AccessJWTStrategy(db).read_token(pair.access_token,None)) is None
    db.get.side_effect=[user,NS(user_id=user.id,expires_at=int(time.time())+600)]
    db.execute.return_value=NS(rowcount=0)
    denied(401,u.rotate_refresh(db,pair.refresh_token))
    db.rollback.assert_awaited_once(); db.commit.assert_not_awaited()


def test_B_02_P_profile_password_boundary():
    for password in ("x"*8,"x"*32):
        data=ChangePasswordRequest(current_password="old",new_password=password)
        manager=u.UserManager(MagicMock())
        run(manager.validate_password(password,None))
        hashed=manager.password_helper.hash(data.new_password)
        assert hashed!=password and manager.password_helper.verify_and_update(password,hashed)[0]
    uid=uuid4()
    public=UserRead(id=uid,email="owner@example.com",full_name="Owner",is_active=True,is_superuser=False,is_verified=False)
    assert "hashed_password" not in public.model_dump()
    assert UserUpdate(full_name=" Owner Updated ").full_name=="Owner Updated"


def test_B_02_N_profile_password(monkeypatch):
    for password in ("x"*7,"x"*33):
        with pytest.raises(ValidationError):
            ChangePasswordRequest(current_password="old",new_password=password)
        with pytest.raises(exceptions.InvalidPasswordException):
            run(u.UserManager(MagicMock()).validate_password(password,None))
    with pytest.raises(ValidationError): UserUpdate(email="invalid-email")
    assert "is_superuser" not in UserUpdate(is_superuser=True).create_update_dict()
    manager=NS(password_helper=NS(verify_and_update=MagicMock(return_value=(False,None))),update=AsyncMock())
    denied(400,main.change_password(ChangePasswordRequest(current_password="bad",new_password="NewPass456!"),actor(),manager))
    manager.update.assert_not_awaited()


def test_B_03_P_workspace(monkeypatch):
    user=actor(); db=mock_db(); w=Workspace(id=uuid4(),owner_id=user.id,name="Original",description="")
    async def store(db,obj):
        return {"owner_id":obj.owner_id,"name":obj.name,"description":obj.description}
    monkeypatch.setattr(ed,"store",store)
    result=run(ed.create_workspace(s.WorkspaceCreate(name=" Личный проект ",description="Документация"),db,user))
    assert result=={"owner_id":user.id,"name":"Личный проект","description":"Документация","role":"owner"}
    patch_async(monkeypatch,ed,"access",(w,"owner"))
    result=run(ed.update_workspace(w.id,s.WorkspaceUpdate(description="Новое"),db,user))
    assert result["name"]=="Original" and result["description"]=="Новое"
    patch_async(monkeypatch,ed,"lock_workspace")
    db.scalars.return_value=NS(all=lambda:[])
    remove=patch_async(monkeypatch,ed,"remove",NS(status_code=204))
    assert run(ed.delete_workspace(w.id,db,user)).status_code==204
    remove.assert_awaited_once_with(db,w)


def test_B_03_N_workspace():
    for name in ("","   ","x"*201):
        with pytest.raises(ValidationError): s.WorkspaceCreate(name=name)
    for role in ("editor","reader"):
        db=mock_db(); user=actor()
        db.get.side_effect=[NS(owner_id=uuid4()),NS(role=role,accepted=True)]
        denied(403,ed.update_workspace(uuid4(),s.WorkspaceUpdate(name="No"),db,user))
        db.commit.assert_not_awaited()


def test_B_04_P_invitation(monkeypatch):
    db=mock_db(); user=actor(); target=actor(); wid=uuid4()
    patch_async(monkeypatch,ed,"access",(NS(owner_id=user.id),"owner"))
    db.scalar.return_value=target
    db.get.return_value=None
    async def store(db,obj): return obj
    monkeypatch.setattr(ed,"store",store)
    m=run(ed.invite_member(wid,s.Invite(email="reader@example.com",role="reader"),db,user))
    assert m.workspace_id==wid and m.user_id==target.id and m.accepted is False
    db.get.return_value=m
    assert run(ed.accept_invitation(wid,db,target)).accepted is True
    w=Workspace(id=wid,owner_id=user.id,name="W",description="")
    db.scalars.side_effect=[NS(all=lambda:[m]),NS(all=lambda:[w])]
    listed=run(ed.list_workspaces(db,target))
    assert len(listed)==1 and listed[0]["role"]=="reader"


def test_B_04_N_invitation(monkeypatch):
    db=mock_db(); user=actor(); w=NS(owner_id=user.id); wid=uuid4()
    patch_async(monkeypatch,ed,"access",(w,"owner"))
    db.scalar.return_value=None
    denied(404,ed.invite_member(wid,s.Invite(email="unknown@example.com",role="reader"),db,user))
    db.scalar.return_value=actor(); db.get.return_value=NS(accepted=True)
    denied(409,ed.invite_member(wid,s.Invite(email="exists@example.com",role="reader"),db,user))
    patch_async(monkeypatch,ed,"access",side_effect=HTTPException(403))
    denied(403,ed.invite_member(wid,s.Invite(email="x@example.com",role="reader"),db,user))
    db.commit.assert_not_awaited()


def test_B_05_P_valid_parent():
    db=mock_db(); wid=uuid4(); p1,p11,p2=uuid4(),uuid4(),uuid4()
    nodes={p1:NS(workspace_id=wid,parent_id=None,deleted_at=None),
           p11:NS(workspace_id=wid,parent_id=p1,deleted_at=None),
           p2:NS(workspace_id=wid,parent_id=None,deleted_at=None)}
    db.get.side_effect=lambda model,key:nodes.get(key)
    run(ed.validate_parent(db,wid,None))
    db.get.assert_not_awaited()
    run(ed.validate_parent(db,wid,p11))
    run(ed.validate_parent(db,wid,p2,moving_id=p11))
    assert s.PageCreate(title="Child",parent_id=p11).parent_id==p11


def test_B_05_N_invalid_parent():
    db=mock_db(); wid=uuid4(); p1,p11,q1=uuid4(),uuid4(),uuid4()
    nodes={p11:NS(workspace_id=wid,parent_id=p1,deleted_at=None),
           q1:NS(workspace_id=uuid4(),parent_id=None,deleted_at=None)}
    db.get.side_effect=lambda model,key:nodes.get(key)
    denied(400,ed.validate_parent(db,wid,p1,moving_id=p1))
    denied(400,ed.validate_parent(db,wid,p11,moving_id=p1))
    denied(400,ed.validate_parent(db,wid,q1))
    denied(400,ed.validate_parent(db,wid,uuid4()))
    with pytest.raises(ValidationError): s.PageCreate(title=" ")


def test_B_06_P_copy_snapshot(monkeypatch):
    db=mock_db(); user=actor(); page=NS(id=uuid4())
    # Assign IDs just like an ORM flush; no storage/DB calls.
    def add(obj):
        if hasattr(obj,"id") and obj.id is None: obj.id=uuid4()
    db.add.side_effect=add
    old=str(uuid4())
    snap={"title":"Оригинал","content":"Text","blocks":[{"id":old,"type":"text","position":0,"content":{"text":"B1"}}]}
    run(hist.materialize_snapshot(db,page,snap,user.id,[]))
    created=db.add.call_args_list[0].args[0]
    assert isinstance(created,Block) and str(created.id)!=old and created.page_id==page.id
    created.content["text"]="Copy"
    assert snap["blocks"][0]["content"]["text"]=="B1"
    assert page.title=="Оригинал"


def test_B_06_N_denied_copy_and_favorite(monkeypatch):
    db=mock_db(); user=actor()
    patch_async(monkeypatch,va,"page_access",side_effect=HTTPException(403))
    denied(403,va.duplicate_page(uuid4(),db,user))
    patch_async(monkeypatch,ed,"page_access",side_effect=HTTPException(404))
    denied(404,ed.add_favorite(uuid4(),db,user))
    db.add.assert_not_called(); db.commit.assert_not_awaited()


def test_B_07_P_snapshot_and_version(monkeypatch):
    db=mock_db(); user=actor(); p=NS(id=uuid4(),title="P1",content="Text")
    orig=Block(id=uuid4(),page_id=p.id,type="text",content={"text":"Version 1"},position=0)
    patch_async(monkeypatch,hist,"ordered",[orig])
    db.scalars.return_value=NS(all=lambda:[])
    snap=run(hist.snapshot_page(db,p))
    orig.content["text"]="Version 2"
    assert snap["blocks"][0]["content"]["text"]=="Version 1"
    patch_async(monkeypatch,hist,"snapshot_page",snap)
    prev=NS(number=2,snapshot={"different":True})
    patch_async(monkeypatch,hist,"latest",prev)
    v=run(hist.record_version(db,p,user.id,"edit"))
    assert v.number==3 and v.snapshot==snap
    public=hist.public_snapshot(v); public["blocks"][0]["content"]["text"]="Changed"
    assert v.snapshot["blocks"][0]["content"]["text"]=="Version 1"


def test_B_07_N_snapshot_failure(monkeypatch):
    db=mock_db(); page=NS(id=uuid4()); user=actor()
    patch_async(monkeypatch,hist,"snapshot_page",side_effect=RuntimeError("test failure"))
    with pytest.raises(RuntimeError): run(hist.save_content(db,page,user))
    db.add.assert_not_called(); db.commit.assert_not_awaited()
    db.get.return_value=NS(page_id=uuid4())
    denied(404,va.get_version(db,page.id,uuid4()))
    db.get.return_value=None
    denied(404,va.get_version(db,page.id,uuid4()))
    patch_async(monkeypatch,va,"page_access",side_effect=HTTPException(403))
    denied(403,va.restore_version(page.id,uuid4(),db,user))


def test_B_08_P_types_and_json():
    kinds=["text","heading","list","subpage","quote","divider","link","image","video","audio","code","file","bookmark"]
    for typ in kinds:
        value={"text":"Текст","items":["A","B"]}
        assert s.BlockCreate(type=typ,content=value).content==value
    assert s.TableCreate(name="T").name=="T"
    assert s.BlockUpdate(content={"text":"Edited"}).model_dump(exclude_none=True)=={"content":{"text":"Edited"}}


def test_B_08_N_types_and_json(monkeypatch):
    for value in ({"type":"unknown"},{"type":"text","content":[]},{"type":"text","content":{"x":float("nan")}},{"type":"text","content":{"x":"\x00"}}):
        with pytest.raises(ValidationError): s.BlockCreate(**value)
    db=mock_db()
    patch_async(monkeypatch,ed,"page_access",side_effect=HTTPException(403))
    denied(403,ed.create_block(uuid4(),s.BlockCreate(type="text"),db,actor()))
    db.commit.assert_not_awaited()


def test_B_09_P_style_order(monkeypatch):
    style=s.BlockStyle(text_color="#FF0000",background_color="#FFFF00")
    assert style.model_dump()=={"text_color":"#FF0000","background_color":"#FFFF00"}
    db=mock_db(); user=actor(); page=NS(id=uuid4())
    blocks=[NS(id=uuid4(),position=i) for i in range(3)]
    patch_async(monkeypatch,ed,"page_access",page)
    patch_async(monkeypatch,ed,"ordered",blocks)
    patch_async(monkeypatch,ed,"ensure_baseline")
    save=patch_async(monkeypatch,ed,"save_content")
    order=[blocks[2].id,blocks[0].id,blocks[1].id]
    assert run(ed.reorder_blocks(page.id,s.BlockOrder(block_ids=order),db,user))["block_ids"]==order
    assert [b.position for b in blocks]==[1,2,0]
    save.assert_awaited_once_with(db,page,user)


def test_B_09_N_style_order(monkeypatch):
    with pytest.raises(ValidationError): s.BlockStyle(text_color="red")
    db=mock_db(); user=actor(); page=NS(id=uuid4())
    blocks=[NS(id=uuid4(),position=i) for i in range(3)]
    patch_async(monkeypatch,ed,"page_access",page)
    patch_async(monkeypatch,ed,"ordered",blocks)
    save=patch_async(monkeypatch,ed,"save_content")
    a,b,c=[v.id for v in blocks]
    for order in ([a,a,c],[a,b],[a,b,uuid4()]):
        denied(400,ed.reorder_blocks(page.id,s.BlockOrder(block_ids=order),db,user))
    assert [b.position for b in blocks]==[0,1,2]
    save.assert_not_awaited()


def test_B_10_P_table_appearance(monkeypatch):
    db=mock_db(); user=actor(); t=PageTable(id=uuid4(),block_id=uuid4(),name="T",appearance={"striped":True})
    page=NS(id=uuid4())
    patch_async(monkeypatch,ed,"table_access",(t,page))
    patch_async(monkeypatch,ed,"ensure_baseline")
    patch_async(monkeypatch,ed,"save_content")
    result=run(ed.rename_table(t.id,s.TableUpdate(appearance=s.TableAppearance(density="compact")),db,user))
    assert result["appearance"]["striped"] and result["appearance"]["density"]=="compact"
    c=TableColumn(id=uuid4(),table_id=t.id,name="Old",type="text",position=0,options=[])
    patch_async(monkeypatch,ed,"in_table",c)
    result=run(ed.rename_column(t.id,c.id,s.Rename(name="New"),db,user))
    assert result["name"]=="New"
    run(ed.delete_column(t.id,c.id,db,user))
    db.delete.assert_awaited_once_with(c)


def test_B_10_N_table_appearance():
    for kw in ({"name":" "},{"name":"X","type":"unknown"},{"name":"X","type":"select","options":["A","A"]}):
        with pytest.raises(ValidationError): s.ColumnCreate(**kw)
    for kw in ({"density":"wide"},{"striped":"yes"},{"border_color":"#fff"}):
        with pytest.raises(ValidationError): s.TableAppearance(**kw)
    db=mock_db(); db.get.return_value=NS(table_id=uuid4())
    denied(404,ed.in_table(db,TableColumn,uuid4(),uuid4()))
    db.commit.assert_not_awaited()


def test_B_11_P_cells(monkeypatch):
    for typ,v in [("text","Строка"),("number",25),("date","2026-12-20"),("select","Готово"),("number",None)]:
        ed.validate_cell(NS(type=typ,options=["Готово"]),v)
    db=mock_db(); user=actor(); t=NS(id=uuid4()); p=NS(id=uuid4())
    row,col=uuid4(),uuid4()
    patch_async(monkeypatch,ed,"table_access",(t,p))
    patch_async(monkeypatch,ed,"in_table",side_effect=[NS(id=row),NS(id=col,type="number",options=[])])
    patch_async(monkeypatch,ed,"ensure_baseline")
    patch_async(monkeypatch,ed,"save_content")
    db.get.return_value=None
    result=run(ed.update_cell(t.id,row,col,s.CellUpdate(value=25),db,user))
    added=db.add.call_args.args[0]
    assert isinstance(added,TableCell) and (added.row_id,added.column_id,added.value)==(row,col,25)
    assert result["value"]==25


def test_B_11_N_cells():
    for typ,v in (("number","abc"),("number",float("nan")),("number",float("inf")),("number",True),("date","2026-02-30"),("select","Неизвестно")):
        fail_status(422,ed.validate_cell,NS(type=typ,options=["Готово"]),v)
    db=mock_db(); db.get.return_value=NS(table_id=uuid4())
    denied(404,ed.in_table(db,TableRow,uuid4(),uuid4()))


def test_B_12_P_search():
    pid=uuid4()
    item={"id":pid,"title":"План этапа"}
    fields=[("title","План этапа",{}),("content","Смета АЛЬФА",{"block_id":"B1"})]
    hit=sa.apply_query(item,fields,sc.words("  ПЛАН альфа  "))
    assert hit["id"]==pid and [m["field"] for m in hit["matches"]]==["title","content"]
    assert list(sc.text_values({"title":"а","items":[1,True,"б"]}))==["а","1","б"]


def test_B_12_N_search():
    assert not sc.find_matches([("title","План",{})],sc.words("тайныймаркер"))
    assert sa.apply_query({"id":uuid4()},[],sc.words("Нет")) is None
    assert not sc.find_matches([("title","План",{})],sc.words("%"))
    fail_status(422,sa.query_terms,"   ",True)
    fail_status(422,sa.query_terms,"\x00")


def test_B_13_P_visit_query(monkeypatch):
    db=mock_db(); uid,pid=uuid4(),uuid4()
    upsert=patch_async(monkeypatch,sc,"upsert_activity")
    run(sc.record_page_visit(db,pid,uid))
    assert upsert.await_args.args[2]=={"user_id":uid,"page_id":pid}
    ts=upsert.await_args.args[3]["opened_at"]
    assert sc.utc(ts).tzinfo is not None
    p=NS(id=pid,workspace_id=uuid4(),parent_id=None,title="D1",updated_at=now(),deleted_at=now(),is_private=False)
    assert sa.apply_query({"id":p.id},[("title","Черновик альфа",{})],sc.words("альфа"))["id"]==pid


def test_B_13_N_trash_scope():
    db=mock_db(); owner,reader=uuid4(),uuid4()
    db.scalars.return_value=NS(all=lambda:[])
    db.execute.return_value=NS(all=lambda:[])
    run(sa.load_documents(db,{}, {owner:"owner",reader:"reader"},actor(),"deleted"))
    # Check actual SQL predicate input: only writable IDs, and retention cutoff.
    params=db.scalars.await_args.args[0].compile().params
    assert any(v==[owner] for v in params.values())
    cutoff=next(v for v in params.values() if hasattr(v,"tzinfo"))
    assert abs((sc.utc(cutoff)-(now()-timedelta(days=sa.TRASH_DAYS))).total_seconds())<5


def test_B_14_P_roles(monkeypatch):
    db=mock_db(); user=actor(); wid=uuid4()
    for role,level in (("owner","owner"),("editor","editor"),("reader","reader")):
        w=NS(owner_id=user.id if role=="owner" else uuid4())
        db.get.side_effect=[w,NS(accepted=True,role=role)] if role!="owner" else [w]
        assert run(ed.access(db,wid,user,level))[1]==role
    p=NS(id=uuid4(),workspace_id=wid,deleted_at=None)
    db.get.side_effect=None; db.get.return_value=p
    patch_async(monkeypatch,ed,"page_role","reader")
    assert run(ed.page_access(db,p.id,user)) is p


def test_B_14_N_roles(monkeypatch):
    db=mock_db(); user=actor()
    for membership,status,level in [(None,404,"reader"),(NS(accepted=False,role="reader"),404,"reader"),(NS(accepted=True,role="reader"),403,"editor"),(NS(accepted=True,role="editor"),403,"owner")]:
        db.get.side_effect=[NS(owner_id=uuid4()),membership]
        denied(status,ed.access(db,uuid4(),user,level))
    db.get.side_effect=None; db.get.return_value=NS(id=uuid4(),deleted_at=None,workspace_id=uuid4())
    patch_async(monkeypatch,ed,"page_role",None)
    denied(404,ed.page_access(db,uuid4(),user))
    db.commit.assert_not_awaited()


@pytest.mark.skip(reason="ФТ-7.4–7.6: нет согласованного модуля событий/версий конфликта; полный сценарий в ручном чек-листе")
def test_B_15_P_event_and_conflict():
    """Apply B1/B2, deliver event, resolve two edits of same baseline."""


def test_B_15_N_reader_denial(monkeypatch):
    """Existing isolated permission component; event ordering remains manual."""
    db=mock_db(); user=actor(); db.get.return_value=NS(id=uuid4(),deleted_at=None,workspace_id=uuid4())
    patch_async(monkeypatch,ed,"page_role","reader")
    denied(403,ed.page_access(db,uuid4(),user,"editor"))
    db.commit.assert_not_awaited()


@pytest.mark.skip(reason="ФТ-7.7: нет клиентской offline-очереди; сценарий Б-16-П описан в чек-листе")
def test_B_16_P_offline_queue():
    """Offline, coalesce two edits, reconnect, remove acknowledged operation once."""


@pytest.mark.skip(reason="ФТ-7.7: нет клиентской offline-очереди; сценарий Б-16-Н описан в чек-листе")
def test_B_16_N_offline_queue():
    """Interrupted transmission, duplicate acknowledgement and denied access."""


@pytest.mark.parametrize("name",SAMPLES)
def test_B_17_P_format(tmp_path,monkeypatch,name):
    monkeypatch.setenv("FILE_STORAGE_DIR",str(tmp_path))
    raw=sample(name)
    try:
        key,original,mime,kind,size=fs.save(upload_object(name,raw))
    except HTTPException as error:
        if Path(name).suffix[1:] in DEFERRED and error.status_code==415:
            pytest.xfail("ФТ-8.5: сейчас формат не поддерживается")
        raise
    assert original==name and size==len(raw)
    assert checksum(fs.location(key).read_bytes())==checksum(raw)
    assert mime==MIMES[Path(name).suffix[1:]] and kind in fs.LIMITS


@pytest.mark.parametrize("name,kind",[("text.txt","file"),("image.png","image"),("audio.wav","audio"),("video.mp4","video")])
def test_B_17_P_limit_boundary(tmp_path,monkeypatch,name,kind):
    monkeypatch.setenv("FILE_STORAGE_DIR",str(tmp_path))
    assert fs.LIMITS=={"image":50*fs.MIB,"file":100*fs.MIB,"audio":500*fs.MIB,"video":500*fs.MIB}
    raw=sample(name)
    # Test the exact comparison at a reduced limit to avoid allocating 500 MiB.
    monkeypatch.setitem(fs.LIMITS,kind,len(raw))
    key,*_=fs.save(upload_object(name,raw))
    assert fs.location(key).stat().st_size==len(raw)
    fs.discard(key)
    fail_status(413,fs.save,upload_object(name,raw+b"X"))
    assert not list(tmp_path.iterdir())


def test_B_17_N_invalid_file(tmp_path,monkeypatch):
    monkeypatch.setenv("FILE_STORAGE_DIR",str(tmp_path))
    for name,raw,status in (("unsupported.exe",b"x",415),("fake.png",b"fake",415),("text.txt",b"",422),("../text.txt",b"bad",422)):
        fail_status(status,fs.save,upload_object(name,raw))
    assert not list(tmp_path.iterdir())


def test_B_18_P_file_export(tmp_path,monkeypatch):
    monkeypatch.setenv("FILE_STORAGE_DIR",str(tmp_path))
    data=sample("document.pdf")
    key,name,mime,kind,size=fs.save(upload_object("document.pdf",data))
    other,*_=fs.save(upload_object("text.txt",b"Other"))
    f=NS(id=uuid4(),block_id=uuid4(),original_name=name,mime_type=mime,size_bytes=size,created_at=now(),storage_key=key)
    assert "storage_key" not in fa.metadata(f)
    assert fs.location(key).read_bytes()==data
    fs.discard(key)
    assert not fs.location(key).exists() and fs.location(other).exists()
    contents=[NS(type="heading",content={"text":"Title"}),NS(type="text",content={"text":"Text"}),NS(type="quote",content={"text":"Quote"}),NS(type="list",content={"items":["One","Two"]}),NS(type="code",content={"code":"print(1)"})]
    result="\n".join(ex.markdown_block(b) for b in contents)
    expected=["## Title","Text","> Quote","- One","- Two","print(1)"]
    offsets=[result.index(v) for v in expected]
    assert offsets==sorted(offsets)


def test_B_18_N_file_export(monkeypatch,tmp_path):
    db=mock_db(); user=actor()
    patch_async(monkeypatch,fa,"file_access",side_effect=HTTPException(404))
    denied(404,fa.content(uuid4(),db,user))
    patch_async(monkeypatch,ex,"page_access",side_effect=HTTPException(404))
    denied(404,ex.export_page(uuid4(),db,user))
    patch_async(monkeypatch,fa,"find",NS(block_id=uuid4()))
    patch_async(monkeypatch,fa,"delete_block",side_effect=HTTPException(403))
    denied(403,fa.delete_file(uuid4(),db,user))
    monkeypatch.setenv("FILE_STORAGE_DIR",str(tmp_path))
    patch_async(monkeypatch,fa,"file_access",NS(storage_key="a"*32+".blob"))
    denied(404,fa.content(uuid4(),db,user))
    db.commit.assert_not_awaited()
