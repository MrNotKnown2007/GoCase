"""Additional server-only assertions for the existing Б scenarios.

No new plan IDs. DB and external I/O are mocked; SQL predicates are inspected,
while real DB behavior is checked in test_plan_integration_extra.py.
"""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from fastapi_users import exceptions

import editor_api as ed
import editor_schemas as s
import files_api as fa
import file_storage as fs
import page_history as hist
import search_api as sa
import users as u
import versions_api as va
from editor_models import Block, Favorite, Membership, Page, PageTable, PageVersion, TableCell, TableColumn, TableRow, Workspace, now
from plan_helpers import sample, upload_object
from test_plan_unit import actor, denied, mock_db, patch_async, run


def result(*rows):
    return NS(all=lambda: list(rows), first=lambda: rows[0] if rows else None)


def params(stmt):
    return stmt.compile().params


def make_page(workspace_id, **kwargs):
    fields = dict(id=uuid4(), workspace_id=workspace_id, parent_id=None,
                  title="План", content="Смета альфа", is_private=False,
                  created_at=now(), updated_at=now(), deleted_at=None)
    fields.update(kwargs)
    return Page(**fields)


def make_workspace(user, **kwargs):
    fields = dict(id=uuid4(), owner_id=user.id, name="W1", description="", created_at=now())
    fields.update(kwargs)
    return Workspace(**fields)


def assign_ids(db):
    def add(obj):
        if hasattr(obj, "id") and obj.id is None:
            obj.id = uuid4()
    db.add.side_effect = add


def test_B_01_N_credentials_and_session_scope():
    user = actor()
    manager = u.UserManager(MagicMock())
    manager.get_by_email = AsyncMock(return_value=user)
    manager.password_helper = MagicMock()
    manager.password_helper.verify_and_update.return_value = (False, None)
    credentials = OAuth2PasswordRequestForm(username="owner@example.com", password="wrong")
    assert run(manager.authenticate(credentials)) is None
    manager.password_helper.verify_and_update.assert_called_once_with("wrong", user.hashed_password)
    manager.get_by_email.side_effect = exceptions.UserNotExists()
    assert run(manager.authenticate(credentials)) is None
    # Inactive user cannot refresh even with a valid token.
    import time
    sid = uuid4()
    pair = u.issue_pair(user.id, sid, int(time.time()) + 600)
    user.is_active = False
    db = mock_db()
    db.get.side_effect = [user, NS(user_id=user.id, expires_at=int(time.time()) + 600)]
    denied(401, u.rotate_refresh(db, pair.refresh_token))
    db.execute.assert_not_awaited()
    db.commit.assert_not_awaited()
    # Revocation must constrain both session and user; foreign user's token
    # cannot be revoked by this actor.
    user.is_active = True
    foreign = actor()
    run(u.AccessJWTStrategy(db).destroy_token(pair.access_token, foreign))
    db.execute.assert_not_awaited()
    run(u.AccessJWTStrategy(db).destroy_token(pair.access_token, user))
    statement = db.execute.await_args.args[0]
    assert set(params(statement).values()) == {sid, user.id}
    assert "auth_sessions.id =" in str(statement) and "auth_sessions.user_id =" in str(statement)


@pytest.mark.parametrize("role", ["editor", "reader"])
def test_B_03_N_workspace_delete_denied(monkeypatch, role):
    user, db, wid = actor(), mock_db(), uuid4()
    db.get.side_effect = [NS(owner_id=uuid4()), NS(role=role, accepted=True)]
    remove = patch_async(monkeypatch, ed, "remove")
    lock = patch_async(monkeypatch, ed, "lock_workspace")
    denied(403, ed.delete_workspace(wid, db, user))
    lock.assert_not_awaited()
    remove.assert_not_awaited()
    db.delete.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("membership", [None, NS(accepted=False, role="reader")], ids=["outsider", "pending"])
def test_B_04_N_membership_scope(membership):
    user, db, wid = actor(), mock_db(), uuid4()
    db.get.side_effect = [NS(owner_id=uuid4()), membership]
    denied(404, ed.access(db, wid, user))
    db.scalars.side_effect = [result(), result()]
    assert run(ed.list_workspaces(db, user)) == []
    membership_stmt, workspace_stmt = [c.args[0] for c in db.scalars.await_args_list]
    assert user.id in params(membership_stmt).values()
    assert "accepted IS true" in str(membership_stmt)
    assert user.id in params(workspace_stmt).values()
    assert [] in params(workspace_stmt).values()
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


def test_B_05_P_move_and_tree_payload(monkeypatch):
    user, db = actor(), mock_db()
    w = make_workspace(user)
    p1, p2 = make_page(w.id), make_page(w.id)
    p11 = make_page(w.id, parent_id=p1.id)
    nodes = {p.id:p for p in (p1,p11,p2)}
    db.get.side_effect = lambda model, key: nodes.get(key)
    patch_async(monkeypatch, ed, "page_access", p11)
    patch_async(monkeypatch, ed, "access", (w, "owner"))
    patch_async(monkeypatch, ed, "check_subtree_editor")
    store = patch_async(monkeypatch, ed, "store")
    patch_async(monkeypatch, ed, "visible_page_data", {"id":p11.id})
    run(ed.move_page(p11.id, s.PageMove(parent_id=p2.id), db, user))
    assert p11.parent_id == p2.id
    store.assert_awaited_once_with(db, p11)
    patch_async(monkeypatch, ed, "page_roles", ({k:"owner" for k in nodes}, {w.id}))
    db.scalars.return_value = result(*nodes.values())
    got = run(ed.list_pages(w.id,db,user))
    assert len(got)==3
    assert {v["id"]:v["parent_id"] for v in got} == {p1.id:None,p2.id:None,p11.id:p2.id}


def test_B_05_N_missing_node_backend():
    db, user = mock_db(), actor()
    db.get.return_value = None
    denied(404, ed.get_page(uuid4(), db, user))
    db.commit.assert_not_awaited()


def test_B_06_P_update_favorite_and_delete(monkeypatch):
    user, db, wid = actor(), mock_db(), uuid4()
    page = make_page(wid)
    control = make_page(wid, title="Control")
    control_before = ed.data(control)
    patch_async(monkeypatch, ed, "page_access", page)
    patch_async(monkeypatch, ed, "ensure_baseline")
    save = patch_async(monkeypatch, ed, "save_content")
    patch_async(monkeypatch, ed, "visible_page_data", {})
    run(ed.update_page(page.id,s.PageUpdate(title="Changed",content="New content"),db,user))
    assert (page.title,page.content)==("Changed","New content")
    save.assert_awaited_once_with(db,page,user)
    db.get.return_value=None
    assert run(ed.add_favorite(page.id,db,user)).status_code==204
    f=db.add.call_args.args[0]
    assert isinstance(f,Favorite) and (f.page_id,f.user_id)==(page.id,user.id)
    db.get.return_value=f
    remove=patch_async(monkeypatch,ed,"remove",NS(status_code=204))
    assert run(ed.delete_favorite(page.id,db,user)).status_code==204
    remove.assert_awaited_once_with(db,f)
    # Keep the actual subtree SQL predicate; its DB effect is tested in I-06.
    from sqlalchemy import select
    tree=select(Page.id).where(Page.id==page.id).cte("subtree")
    patch_async(monkeypatch,ed,"check_subtree_editor",tree)
    assert run(ed.delete_page(page.id,db,user)).status_code==204
    assert page.id in params(db.execute.await_args.args[0]).values()
    assert ed.data(control)==control_before


def test_B_06_N_denied_update_delete(monkeypatch):
    db,user=mock_db(),actor()
    patch_async(monkeypatch,ed,"page_access",side_effect=HTTPException(403))
    save=patch_async(monkeypatch,ed,"save_content")
    denied(403,ed.update_page(uuid4(),s.PageUpdate(title="No"),db,user))
    denied(403,ed.delete_page(uuid4(),db,user))
    save.assert_not_awaited()
    db.execute.assert_not_awaited()
    db.delete.assert_not_awaited()
    db.commit.assert_not_awaited()


def test_B_07_P_list_read_restore(monkeypatch):
    db,user=mock_db(),actor()
    p=make_page(uuid4())
    vs=[PageVersion(id=uuid4(),page_id=p.id,number=i,author_id=user.id,
                    created_at=now(),action="edit",
                    snapshot={"title":f"V{i}","content":f"Content {i}","blocks":[
                        {"id":str(uuid4()),"type":"text","position":0,"content":{"text":f"V{i}"}}]})
        for i in (1,2,3)]
    before=deepcopy(vs[0].snapshot)
    patch_async(monkeypatch,va,"page_access",p)
    patch_async(monkeypatch,va,"lock_workspace")
    patch_async(monkeypatch,va,"page_role","owner")
    patch_async(monkeypatch,va,"ensure_baseline")
    db.scalars.return_value=result(*reversed(vs))
    out=run(va.list_versions(p.id,db,user,limit=10,offset=0))
    assert [v["number"] for v in out]==[3,2,1]
    sql=db.scalars.await_args.args[0]
    assert "ORDER BY page_versions.number DESC" in str(sql)
    assert p.id in params(sql).values()
    db.get.return_value=vs[0]
    out=run(va.read_version(p.id,vs[0].id,db,user))
    out["snapshot"]["blocks"][0]["content"]["text"]="Changed externally"
    assert vs[0].snapshot==before
    assign_ids(db)
    calls=[]
    async def record(db_,p_,uid,action,**kw):
        calls.append((action,p_.title,kw))
        return vs[2]
    monkeypatch.setattr(va,"record_version",record)
    patch_async(monkeypatch,va,"visible_page_data",{})
    run(va.restore_version(p.id,vs[0].id,db,user))
    assert (p.title,p.content)==("V1","Content 1")
    assert calls[-1]==("restore","V1",{"force":True})
    new_block=db.add.call_args.args[0]
    assert new_block.content=={"text":"V1"} and str(new_block.id)!=before["blocks"][0]["id"]
    assert vs[0].snapshot==before
    assert p.id in params(db.execute.await_args.args[0]).values()


def test_B_08_P_targeted_block_operations(monkeypatch):
    db,user=mock_db(),actor()
    page=make_page(uuid4())
    assign_ids(db)
    patch_async(monkeypatch,ed,"page_access",page)
    patch_async(monkeypatch,ed,"ensure_baseline")
    patch_async(monkeypatch,ed,"next_position",0)
    save=patch_async(monkeypatch,ed,"save_content")
    out=run(ed.create_block(page.id,s.BlockCreate(type="text",content={"text":"Target"}),db,user))
    target=db.add.call_args.args[0]
    other=Block(id=uuid4(),page_id=page.id,type="quote",content={"text":"Keep"},position=1)
    assert out["id"]==target.id and target.page_id==page.id
    patch_async(monkeypatch,ed,"block_access",(target,page))
    db.scalar.return_value=None
    run(ed.update_block(target.id,s.BlockUpdate(content={"text":"Changed"}),db,user))
    assert target.content=={"text":"Changed"}
    assert other.content=={"text":"Keep"}
    assert run(ed.delete_block(target.id,db,user)).status_code==204
    db.delete.assert_awaited_once_with(target)
    assert save.await_count==3


def test_B_08_N_denied_block_edits(monkeypatch):
    db,user=mock_db(),actor()
    patch_async(monkeypatch,ed,"block_access",side_effect=HTTPException(403))
    save=patch_async(monkeypatch,ed,"save_content")
    denied(403,ed.update_block(uuid4(),s.BlockUpdate(content={"text":"No"}),db,user))
    denied(403,ed.delete_block(uuid4(),db,user))
    save.assert_not_awaited()
    db.delete.assert_not_awaited()


def test_B_09_P_target_style_preserved(monkeypatch):
    db,user=mock_db(),actor()
    p=make_page(uuid4())
    b=Block(id=uuid4(),page_id=p.id,type="text",content={"text":"Before"},position=0)
    other=Block(id=uuid4(),page_id=p.id,type="text",content={"text":"Other"},position=1)
    patch_async(monkeypatch,ed,"block_access",(b,p))
    patch_async(monkeypatch,ed,"ensure_baseline")
    save=patch_async(monkeypatch,ed,"save_content")
    db.scalar.return_value=None
    run(ed.update_block(b.id,s.BlockUpdate(style=s.BlockStyle(text_color="#FF0000",background_color="#FFFF00")),db,user))
    run(ed.update_block(b.id,s.BlockUpdate(content={"text":"Final"}),db,user))
    assert b.content=={"text":"Final","style":{"text_color":"#FF0000","background_color":"#FFFF00"}}
    assert other.content=={"text":"Other"}
    assert save.await_count==2


def test_B_10_P_table_creation_and_column(monkeypatch):
    db,user=mock_db(),actor()
    p=make_page(uuid4())
    assign_ids(db)
    patch_async(monkeypatch,ed,"page_access",p)
    patch_async(monkeypatch,ed,"ensure_baseline")
    patch_async(monkeypatch,ed,"next_position",4)
    patch_async(monkeypatch,ed,"save_content")
    # Keep table_data real; provide rows/columns/cells using ORM objects added by create_table.
    async def ordered(db_,model,*args):
        return [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0],model)]
    monkeypatch.setattr(ed,"ordered",ordered)
    db.scalars.return_value=result()
    actual=run(ed.create_table(p.id,s.TableCreate(name="T",row_count=2,columns=[
        s.ColumnCreate(name="Name"),s.ColumnCreate(name="Number",type="number")]),db,user))
    objects=[c.args[0] for c in db.add.call_args_list]
    b=next(o for o in objects if isinstance(o,Block))
    t=next(o for o in objects if isinstance(o,PageTable))
    assert (b.page_id,b.type,t.block_id)==(p.id,"table",b.id)
    assert [c["position"] for c in actual["columns"]]==[0,1]
    assert [r["position"] for r in actual["rows"]]==[0,1]
    assert all(r["cells"]=={} and r["table_id"]==t.id for r in actual["rows"])
    assert all(c["table_id"]==t.id for c in actual["columns"])
    patch_async(monkeypatch,ed,"table_access",(t,p))
    patch_async(monkeypatch,ed,"next_position",2)
    new=run(ed.create_column(t.id,s.ColumnCreate(name="Priority"),db,user))
    assert new["name"]=="Priority" and new["table_id"]==t.id and new["position"]==2
    # Actual appearance operation must not touch the original cell/other columns.
    row=next(o for o in objects if isinstance(o,TableRow))
    col=next(o for o in objects if isinstance(o,TableColumn))
    cell=TableCell(row_id=row.id,column_id=col.id,table_id=t.id,value="Keep")
    db.scalars.return_value=result(cell)
    before=run(ed.table_data(db,t))
    run(ed.rename_table(t.id,s.TableUpdate(appearance=s.TableAppearance(density="compact")),db,user))
    after=run(ed.table_data(db,t))
    assert after["rows"]==before["rows"] and after["columns"]==before["columns"]
    assert after["appearance"]["density"]=="compact"


def test_B_11_P_clear_existing_cell(monkeypatch):
    db,user=mock_db(),actor()
    t,p=NS(id=uuid4()),make_page(uuid4())
    row,col=uuid4(),uuid4()
    cell=TableCell(table_id=t.id,row_id=row,column_id=col,value=25)
    patch_async(monkeypatch,ed,"table_access",(t,p))
    patch_async(monkeypatch,ed,"in_table",side_effect=[NS(id=row),NS(id=col,type="number",options=[])])
    patch_async(monkeypatch,ed,"ensure_baseline")
    save=patch_async(monkeypatch,ed,"save_content")
    db.get.return_value=cell
    assert run(ed.update_cell(t.id,row,col,s.CellUpdate(value=None),db,user))["value"] is None
    db.get.assert_awaited_once_with(TableCell,(row,col))
    db.delete.assert_awaited_once_with(cell)
    db.add.assert_not_called()
    save.assert_awaited_once_with(db,p,user)


def test_B_12_P_search_allowed_and_stale(monkeypatch):
    """Server selection by ID, not a Flutter test."""
    user,db=actor(),mock_db()
    w=make_workspace(user)
    p1=make_page(w.id,title="План проекта")
    p11=make_page(w.id,title="План этапа",parent_id=p1.id,content="")
    roles={p1.id:"owner",p11.id:"owner"}
    patch_async(monkeypatch,sa,"workspace_scope",({w.id:w},{w.id:"owner"},roles))
    db.scalars.side_effect=[result(p1,p11),result()]
    db.execute.side_effect=[result(),result()]
    by_title=run(sa.search(db,user,"План",scope="title",limit=30,offset=0))
    assert {i["id"] for i in by_title["items"] if i["kind"]=="page"}==set(roles)
    db.scalars.side_effect=[result(p1,p11),result()]
    db.execute.side_effect=[result(),result()]
    by_content=run(sa.search(db,user,"альфа",scope="content",limit=30,offset=0))
    assert [i["id"] for i in by_content["items"]]==[p1.id]
    # The query passed to the DB is constrained to authorized IDs.
    stmt=db.scalars.await_args_list[0].args[0]
    assert any(isinstance(v,list) and set(v)==set(roles) for v in params(stmt).values())
    assert not any(i["id"] not in roles and i["kind"]=="page" for i in by_title["items"])
    db.get.side_effect=lambda model,key:{p1.id:p1,p11.id:p11}.get(key)
    patch_async(monkeypatch,ed,"page_role","owner")
    patch_async(monkeypatch,ed,"record_page_visit")
    visible=patch_async(monkeypatch,ed,"visible_page_data",{"id":p11.id})
    assert run(ed.get_page(p11.id,db,user))["id"]==p11.id
    visible.assert_awaited_once_with(db,p11,user)
    denied(404,ed.get_page(uuid4(),db,user))


def test_B_12_N_search_revoked_scope(monkeypatch):
    db,user=mock_db(),actor()
    wid=uuid4()
    db.scalars.return_value=result()
    db.execute.return_value=result()
    patch_async(monkeypatch,sa,"page_roles",({},set()))
    denied(404,sa.workspace_scope(db,user,wid))
    assert run(sa.search(db,user,"План",limit=30,offset=0))["items"]==[]


def test_B_13_P_document_categories(monkeypatch):
    user,db=actor(),mock_db()
    w=make_workspace(user)
    p=[make_page(w.id,title=f"P{i}") for i in range(5)]
    p[2].is_private=True
    p[4].deleted_at=now()
    roles={v.id:("reader" if i==3 else "owner") for i,v in enumerate(p)}
    patch_async(monkeypatch,sa,"workspace_scope",({w.id:w},{w.id:"owner"},roles))
    # Mock only DB result sets. Real documents() selects and serializes categories.
    for category,expected in [("recent",p[1]),("favorites",p[0]),("private",p[2]),("shared",p[3]),("deleted",p[4])]:
        if category=="private":
            db.scalars.side_effect=[result(expected.id),result(expected)]
            db.execute.side_effect=[result()]
        elif category=="recent":
            db.scalars.side_effect=[result(*p[:4])]
            db.execute.side_effect=[result(),result((expected.id,now()))]
        elif category=="favorites":
            db.scalars.side_effect=[result(*p[:4]),result(expected.id)]
            db.execute.side_effect=[result()]
        else:
            db.scalars.side_effect=[result(expected)]
            db.execute.side_effect=[result()]
        got=run(sa.documents(db,user,category,limit=30,offset=0))
        assert [i["id"] for i in got["items"]]==[expected.id]
        assert got["total"]==1


def test_B_13_N_personal_query_and_revoked(monkeypatch):
    user,db=actor(),mock_db()
    w=make_workspace(user)
    p=make_page(w.id)
    patch_async(monkeypatch,sa,"workspace_scope",({w.id:w},{w.id:"owner"},{p.id:"owner"}))
    for category in ("recent","favorites"):
        db.scalars.side_effect=[result(p),result()] if category=="favorites" else [result(p)]
        db.execute.side_effect=[result(),result()] if category=="recent" else [result()]
        assert run(sa.documents(db,user,category,limit=30,offset=0))["items"]==[]
        stmt=(db.execute if category=="recent" else db.scalars).await_args.args[0]
        assert user.id in params(stmt).values() and [p.id] in params(stmt).values()
        assert "user_id =" in str(stmt)
    # Revoked scope: storage is not queried, including trash.
    patch_async(monkeypatch,sa,"workspace_scope",({}, {}, {}))
    db.scalars.reset_mock(); db.execute.reset_mock()
    assert run(sa.documents(db,user,"deleted",limit=30,offset=0))["items"]==[]
    db.scalars.assert_not_awaited()
    db.execute.assert_not_awaited()


def test_B_14_P_page_grant_scope():
    db,user=mock_db(),actor()
    w=make_workspace(actor())
    p1,p2=make_page(w.id),make_page(w.id)
    db.get.side_effect=lambda model,key:{p1.id:p1,p2.id:p2,w.id:w}.get(key)
    db.execute.side_effect=[result(NS(role="reader")), result()]
    # Real ACL query generator, with distinct page UUIDs, not an always-allow mock.
    assert run(ed.page_access(db,p1.id,user)) is p1
    denied(404,ed.page_access(db,p2.id,user))
    calls=[c.args[0] for c in db.execute.await_args_list]
    for stmt,p in zip(calls,(p1,p2)):
        values=list(params(stmt).values())
        assert p.id in values and user.id in values and w.id in values
        assert "page_grants.page_id = pages.id" in str(stmt)
    denied(404,ed.access(db,w.id,user))


def test_B_17_N_no_write_on_reader_or_oversize(monkeypatch,tmp_path):
    db,user=mock_db(),actor()
    monkeypatch.setenv("FILE_STORAGE_DIR",str(tmp_path))
    save=MagicMock(wraps=fa.save)
    monkeypatch.setattr(fa,"save",save)
    patch_async(monkeypatch,fa,"page_access",side_effect=HTTPException(403))
    denied(403,fa.upload_file(uuid4(),upload_object("document.pdf",sample("document.pdf")),db,user))
    save.assert_not_called()
    db.add.assert_not_called()
    db.commit.assert_not_awaited()
    # Exercise actual storage's limit and cleanup, including unknown size stream.
    monkeypatch.setitem(fs.LIMITS,"file",4)
    f=upload_object("text.txt",b"12345"); f.size=None
    with pytest.raises(HTTPException) as e:
        fs.save(f)
    assert e.value.status_code==413
    assert not list(tmp_path.iterdir())
