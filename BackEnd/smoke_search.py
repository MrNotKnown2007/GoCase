"""Smoke check of a LOCAL running server, including PostgreSQL via Compose.
Creates three test accounts; test workspaces are removed in finally.
Run from the root with docker compose exec api python smoke_search.py.
"""
from urllib.parse import urlencode
from smoke_editor import account, call


def search(token, **params):
    return call('GET', '/search?' + urlencode(params), 200, token)


def docs(token, category, **params):
    return call('GET', '/documents?' + urlencode({'category': category, **params}), 200, token)


def ids(result, kind=None):
    return {i['id'] for i in result['items'] if kind is None or i['kind'] == kind}


def main():
    call('GET', '/health')
    email, uid, owner = account('search-owner')
    re, _, reader = account('search-reader')
    _, _, other = account('search-other')
    created = []
    try:
        w = call('POST', '/workspaces', 201, owner, {'name': 'Smoke search План'})['id']
        created.append((w, owner))
        w2 = call('POST', '/workspaces', 201, other, {'name': 'Закрытый тест'})['id']
        created.append((w2, other))
        wp = f'/workspaces/{w}'
        p = call('POST', wp+'/pages', 201, owner, {'title': 'План', 'content': 'АЛЬФА первая\nальфа вторая'})['id']
        pp = f'/pages/{p}'
        private = call('POST', wp+'/pages', 201, owner, {'title': 'Секретный'})['id']
        call('PATCH', f'/pages/{private}/privacy', 200, owner, {'is_private': True})
        ch = call('POST', wp+'/pages', 201, owner, {'title': 'Черновик', 'parent_id': p})['id']
        b = call('POST', f'/pages/{ch}/blocks', 201, owner, {'type': 'text', 'content': {'text': 'Гамма'}})['id']
        t = call('POST', pp+'/tables', 201, owner, {'name': 'Таблица', 'columns': [{'name': 'Текст'}]})
        call('PUT', f"/tables/{t['id']}/rows/{t['rows'][0]['id']}/cells/{t['columns'][0]['id']}", 200, owner, {'value': 'Дельта'})
        call('POST', wp+'/invitations', 201, owner, {'email': re, 'role': 'reader'})
        assert not search(reader, q='план')['items']
        call('POST', f'/invitations/{w}/accept', 200, reader)
        assert p in ids(search(reader, q='ПЛАН', scope='title'), 'page')
        assert not search(reader, q='секретный')['items']
        call('GET', f'/pages/{private}', 404, reader)
        assert private in ids(docs(owner, 'private'))
        result = search(owner, q='альфа', scope='content', workspace_id=w)
        assert ids(result) == {p}
        assert len(result['items'][0]['matches']) == 2
        assert p in ids(search(owner, q='дельта'))
        assert ch in ids(search(owner, q='гамма'))
        call('GET', pp+'/blocks', 200, owner)
        call('PUT', pp+'/favorite', 204, owner)
        assert p in ids(docs(owner, 'recent'))
        assert p in ids(docs(owner, 'favorites'))
        qs = call('POST', f'/workspaces/{w2}/pages', 201, other, {'title': 'Общий документ'})['id']
        call('PUT', f'/pages/{qs}/shares', 200, other, {'email': email, 'role': 'reader'})
        assert qs in ids(docs(owner, 'shared'))
        call('GET', f'/pages/{qs}', 200, owner)
        call('GET', f'/workspaces/{w2}', 404, owner)
        call('DELETE', f'/pages/{qs}/shares/{uid}', 204, other)
        assert qs not in ids(docs(owner, 'shared'))
        call('GET', f'/pages/{qs}', 404, owner)
        call('DELETE', pp, 204, owner)
        assert not search(owner, q='гамма')['items']
        assert {p,ch}.issubset(ids(docs(owner, 'deleted', workspace_id=w)))
        assert not docs(reader, 'deleted', workspace_id=w)['items']
        call('GET', f'/pages/{ch}/blocks', 404, owner)
        call('POST', pp+'/restore', 403, reader)
        restored = call('POST', pp+'/restore', 200, owner)
        assert set(restored['restored_page_ids']) == {p,ch}
        assert call('GET', f'/pages/{ch}/blocks', 200, owner)[0]['id'] == b
        call('GET', f"/tables/{t['id']}", 200, owner)
        print('Search / ACL / trash checks passed.')
    finally:
        for wid, token in reversed(created):
            call('DELETE', f'/workspaces/{wid}', 204, token)
        for token in (owner, reader, other):
            call('POST', '/auth/jwt/logout', 204, token)
    print('All checks passed. Three test accounts remain in the local database.')


if __name__ == '__main__':
    main()
