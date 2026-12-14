"""Search API regression and isolated helper tests for FT 6.1–6.5, 2.5."""
from datetime import timedelta
from uuid import UUID, uuid4
from urllib.parse import urlencode

import pytest
from sqlalchemy import update

from db import async_session_maker
from editor_models import Page, StoredFile, now
from search_core import find_matches, text_values, words
from search_api import TRASH_DAYS
from test_api import account, call, login


def ws(c, token, name='Рабочее пространство'):
    return call(c, 'POST', '/workspaces', 201, token, {'name': name})['id']


def page(c, token, wid, title, **extra):
    return call(c, 'POST', f'/workspaces/{wid}/pages', 201, token, {'title': title, **extra})['id']


def invite(c, owner, member, email, wid, role='reader'):
    call(c, 'POST', f'/workspaces/{wid}/invitations', 201, owner, {'email': email, 'role': role})
    call(c, 'POST', f'/invitations/{wid}/accept', 200, member)


def search(c, token, status=200, **params):
    return call(c, 'GET', '/search?' + urlencode(params), status, token)


def documents(c, token, category, status=200, **params):
    return call(c, 'GET', '/documents?' + urlencode({'category': category, **params}), status, token)


def ids(result, kind=None):
    return {i['id'] for i in result['items'] if kind is None or i['kind'] == kind}


def test_search_helpers_literal_unicode_and_lines():
    assert words('  ПЛАН план  АЛЬФА ') == ('план', 'альфа')
    fields = [('title', 'План', {}), ('block', 'АЛЬФА\nальфа вторая\nнет', {'block_id': 'b'})]
    result = find_matches(fields, words('план альфа'))
    assert [r['text'] for r in result] == ['План', 'АЛЬФА', 'альфа вторая']
    assert find_matches(fields, words('план бета')) == []
    assert find_matches(fields, words('%')) == []
    assert list(text_values({'text': 'Русский', 'nested': ['строка', 12, None, False]})) == ['Русский', 'строка', '12']


def test_search_scope_content_navigation_pagination(client):
    c = client
    _, _, owner = account(c)
    _, _, outsider = account(c)
    w = ws(c, owner, 'План отдела')
    w2 = ws(c, owner, 'Другое')
    foreign = ws(c, outsider, 'План секретный')
    p = page(c, owner, w, 'План А', content='текст\nАЛЬФА первая\nальфа вторая')
    p2 = page(c, owner, w, 'План Б')
    p3 = page(c, owner, w2, 'План В')
    page(c, outsider, foreign, 'План чужой', content='альфа')
    block = call(c, 'POST', f'/pages/{p2}/blocks', 201, owner, {'type': 'text', 'content': {'text': 'Гамма'}})['id']
    t = call(c, 'POST', f'/pages/{p2}/tables', 201, owner, {'name': 'Задачи', 'columns': [{'name': 'Тема'}]})
    call(c, 'PUT', f"/tables/{t['id']}/rows/{t['rows'][0]['id']}/cells/{t['columns'][0]['id']}", 200, owner, {'value': 'дельта'})
    assert ids(search(c, owner, q='ПЛАН', scope='title'), 'page') == {p,p2,p3}
    assert ids(search(c, owner, q='план', workspace_id=w), 'page') == {p,p2}
    assert w in ids(search(c, owner, q='план'), 'workspace')
    r = search(c, owner, q='альфа', scope='content')
    assert ids(r) == {p}
    assert [m['text'] for m in r['items'][0]['matches']] == ['АЛЬФА первая', 'альфа вторая']
    assert call(c, 'GET', f"/pages/{r['items'][0]['page_id']}", 200, owner)['id'] == p
    assert search(c, owner, q='гамма')['items'][0]['matches'][0]['block_id'] == block
    assert ids(search(c, owner, q='гамма дельта')) == {p2}
    assert search(c, owner, q='дельта')['items'][0]['matches'][0]['field'] == 'cell'
    assert search(c, owner, q='план', scope='title', limit=1, offset=0)['total'] == 4
    assert ids(search(c, owner, q='план', scope='title', limit=1, offset=0)).isdisjoint(ids(search(c, owner, q='план', scope='title', limit=1, offset=1)))
    assert search(c, owner, q='несовпадение')['items'] == []
    assert search(c, owner, q='%')['items'] == []
    search(c, owner, 404, q='план', workspace_id=foreign)
    search(c, owner, 422, q='   ')
    search(c, owner, 422, q='x', limit=101)
    search(c, None, 401, q='план')
    call(c, 'PATCH', f'/blocks/{block}', 200, owner, {'content': {'text': 'обновлено'}})
    assert search(c, owner, q='гамма')['items'] == []
    assert ids(search(c, owner, q='ОБНОВЛЕНО')) == {p2}


def test_private_shared_personal_lists_and_revocation(client):
    c = client
    email, uid, owner = account(c)
    re, rid, reader = account(c)
    _, _, other = account(c)
    w = ws(c, owner, 'Общее')
    invite(c, owner, reader, re, w)
    p = page(c, owner, w, 'Открытый')
    private = page(c, owner, w, 'Секретный')
    child = page(c, owner, w, 'Секретный потомок', parent_id=private)
    b = call(c, 'POST', f'/pages/{private}/blocks', 201, owner, {'type': 'text', 'content': {'text': 'личныймаркер'}})['id']
    t = call(c, 'POST', f'/pages/{private}/tables', 201, owner, {'name': 'Секретная таблица'})
    call(c, 'PATCH', f'/pages/{private}/privacy', 200, owner, {'is_private': True})
    assert ids(documents(c, owner, 'private')) == {private, child}
    assert search(c, reader, q='секретный')['items'] == []
    assert search(c, reader, q='личныймаркер')['items'] == []
    assert {x['id'] for x in call(c, 'GET', f'/workspaces/{w}/pages', 200, reader)} == {p}
    call(c, 'GET', f'/pages/{private}', 404, reader)
    call(c, 'PATCH', f'/blocks/{b}', 404, reader, {'content': {'text': 'denied'}})
    call(c, 'GET', f"/tables/{t['id']}", 404, reader)
    call(c, 'GET', f'/pages/{child}', 404, reader)
    call(c, 'GET', f'/pages/{p}/blocks', 200, owner)
    call(c, 'PUT', f'/pages/{p}/favorite', 204, owner)
    assert ids(documents(c, owner, 'recent')) == {p}
    assert ids(documents(c, owner, 'favorites')) == {p}
    assert documents(c, reader, 'favorites')['items'] == []
    # The next token represents another login; personal state is persistent.
    new_token = login(c, email)['access_token']
    assert ids(documents(c, new_token, 'recent')) == {p}
    w2 = ws(c, other, 'Закрытое пространство')
    qs = page(c, other, w2, 'Общий документ')
    secret = page(c, other, w2, 'Закрытый документ')
    call(c, 'PUT', f'/pages/{qs}/shares', 200, other, {'email': email, 'role': 'reader'})
    assert ids(documents(c, owner, 'shared')) == {qs}
    assert ids(search(c, owner, q='документ', workspace_id=w2)) == {qs}
    assert secret not in ids(search(c, owner, q='документ'))
    call(c, 'GET', f'/workspaces/{w2}', 404, owner)
    call(c, 'GET', f'/pages/{qs}', 200, owner)
    call(c, 'PATCH', f'/pages/{qs}', 403, owner, {'title': 'No'})
    call(c, 'PUT', f'/pages/{qs}/favorite', 204, owner)
    call(c, 'DELETE', f'/pages/{qs}/shares/{uid}', 204, other)
    assert documents(c, owner, 'shared')['items'] == []
    assert qs not in ids(documents(c, owner, 'favorites'))
    assert qs not in ids(documents(c, owner, 'recent'))
    assert search(c, owner, q='общий документ')['items'] == []
    call(c, 'GET', f'/pages/{qs}', 404, owner)


def test_trash_subtree_restore_and_access(client):
    c = client
    _, _, owner = account(c)
    re, _, reader = account(c)
    _, _, outsider = account(c)
    w = ws(c, owner)
    invite(c, owner, reader, re, w)
    p = page(c, owner, w, 'Черновик альфа')
    ch = page(c, owner, w, 'Вложенный черновик', parent_id=p)
    old = page(c, owner, w, 'Ранее удалён', parent_id=p)
    b = call(c, 'POST', f'/pages/{ch}/blocks', 201, owner, {'type': 'text', 'content': {'text': 'содержимое'}})['id']
    t = call(c, 'POST', f'/pages/{ch}/tables', 201, owner, {'name': 'Таблица черновика'})['id']
    call(c, 'DELETE', f'/pages/{old}', 204, owner)
    call(c, 'PUT', f'/pages/{p}/favorite', 204, owner)
    call(c, 'GET', f'/pages/{ch}', 200, owner)
    call(c, 'DELETE', f'/pages/{p}', 204, owner)
    assert call(c, 'GET', f'/workspaces/{w}/pages', 200, owner) == []
    assert search(c, owner, q='черновик')['items'] == []
    assert documents(c, owner, 'recent')['items'] == []
    assert call(c, 'GET', '/favorites', 200, owner) == []
    assert ids(documents(c, owner, 'deleted', q='черновик')) == {p,ch}
    assert documents(c, reader, 'deleted')['items'] == []
    assert documents(c, outsider, 'deleted')['items'] == []
    call(c, 'GET', f'/pages/{ch}/blocks', 404, owner)
    call(c, 'PATCH', f'/blocks/{b}', 404, owner, {'content': {'text': 'no'}})
    call(c, 'GET', f'/tables/{t}', 404, owner)
    call(c, 'POST', f'/pages/{p}/restore', 403, reader)
    call(c, 'POST', f'/pages/{p}/restore', 404, outsider)
    call(c, 'POST', f'/pages/{old}/restore', 409, owner)
    result = call(c, 'POST', f'/pages/{ch}/restore', 200, owner)
    assert set(result['restored_page_ids']) == {p,ch}
    assert call(c, 'GET', f'/pages/{ch}/blocks', 200, owner)[0]['id'] == b
    call(c, 'GET', f'/tables/{t}', 200, owner)
    assert ids(documents(c, owner, 'deleted')) == {old}
    call(c, 'POST', f'/pages/{old}/restore', 200, owner)
    assert ids(documents(c, owner, 'favorites')) == {p}


def test_trash_expiry_and_private_subtree_guard(client):
    c = client
    _, _, owner = account(c)
    email, _, editor = account(c)
    w = ws(c, owner)
    invite(c, owner, editor, email, w, 'editor')
    p = page(c, owner, w, 'Родитель')
    ch = page(c, owner, w, 'Личное', parent_id=p)
    call(c, 'PATCH', f'/pages/{ch}/privacy', 200, owner, {'is_private': True})
    call(c, 'DELETE', f'/pages/{p}', 403, editor)
    call(c, 'PATCH', f'/pages/{p}/move', 403, editor, {'parent_id': None})
    expired = page(c, owner, w, 'Старый удалённый')
    call(c, 'DELETE', f'/pages/{expired}', 204, owner)
    async def expire():
        async with async_session_maker() as db:
            await db.execute(update(Page).where(Page.id == UUID(expired)).values(deleted_at=now()-timedelta(days=TRASH_DAYS+1)))
            await db.commit()
    c.portal.call(expire)
    assert expired not in ids(documents(c, owner, 'deleted'))
    call(c, 'POST', f'/pages/{expired}/restore', 404, owner)
    call(c, 'GET', f'/pages/{expired}', 404, owner)


def test_file_metadata_personal_lists_and_trash(client):
    c = client
    _, uid, owner = account(c)
    _, _, outsider = account(c)
    w = ws(c, owner)
    p = page(c, owner, w, 'Документ')
    b = call(c, 'POST', f'/pages/{p}/blocks', 201, owner, {'type': 'file'})['id']
    fid = uuid4()
    async def insert_file():
        async with async_session_maker() as db:
            db.add(StoredFile(id=fid, block_id=UUID(b), uploaded_by=UUID(uid), original_name='Отчёт.pdf', storage_key=f'{fid}.pdf', mime_type='application/pdf', size_bytes=123))
            await db.commit()
    c.portal.call(insert_file)
    f = str(fid)
    assert f in ids(search(c, owner, q='отчёт'), 'file')
    assert f not in ids(search(c, outsider, q='отчёт'))
    call(c, 'POST', f'/files/{f}/visit', 204, owner)
    call(c, 'PUT', f'/files/{f}/favorite', 204, owner)
    assert f in ids(documents(c, owner, 'recent'), 'file')
    assert f in ids(documents(c, owner, 'favorites'), 'file')
    call(c, 'DELETE', f'/files/{f}/favorite', 204, owner)
    assert f not in ids(documents(c, owner, 'favorites'))
    assert f in ids(documents(c, owner, 'recent'))
    call(c, 'PUT', f'/files/{f}/favorite', 404, outsider)
    call(c, 'DELETE', f'/pages/{p}', 204, owner)
    assert search(c, owner, q='отчёт')['items'] == []
    assert f in ids(documents(c, owner, 'deleted', q='отчёт'), 'file')
    call(c, 'POST', f'/files/{f}/visit', 404, owner)
    call(c, 'POST', f'/pages/{p}/restore', 200, owner)
    assert f in ids(search(c, owner, q='отчёт'), 'file')


def test_pending_invite_no_search_until_accepted(client):
    c = client
    _, _, owner = account(c)
    email, _, member = account(c)
    w = ws(c, owner, 'Приглашение')
    p = page(c, owner, w, 'Приглашение документ')
    call(c, 'POST', f'/workspaces/{w}/invitations', 201, owner, {'email': email, 'role': 'reader'})
    assert search(c, member, q='приглашение')['items'] == []
    assert any(i['workspace_id'] == w for i in call(c, 'GET', '/invitations', 200, member))
    call(c, 'POST', f'/invitations/{w}/accept', 200, member)
    assert ids(search(c, member, q='приглашение'), 'page') == {p}
