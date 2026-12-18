import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

PASSWORD = 'TestPass123!'


def call(c, method, path, status, token=None, body=None, form=None, raw=None):
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    kwargs = {}
    if raw is not None:
        headers['Content-Type'] = 'application/json'
        kwargs['content'] = raw
    elif body is not None:
        kwargs['json'] = body
    elif form is not None:
        kwargs['data'] = form
    r = c.request(method, path, headers=headers, **kwargs)
    assert r.status_code == status, (method, path, status, r.status_code, r.text)
    return r.json() if r.content else None


def register(c):
    email = f'test-{uuid4().hex}@example.com'
    user = call(c, 'POST', '/auth/register', 201, body={'email': email, 'password': PASSWORD, 'full_name': 'Test'})
    assert 'hashed_password' not in user
    return email, user['id']


def login(c, email, password=PASSWORD):
    return call(c, 'POST', '/auth/jwt/login', 200, form={'username': email, 'password': password})


def account(c):
    email, uid = register(c)
    return email, uid, login(c, email)['access_token']


def refresh(c, pair, expected=200):
    return call(c, 'POST', '/auth/jwt/refresh', expected, body={'refresh_token': pair['refresh_token']})


def test_login_profile_logout_rotation(client):
    c = client
    email, uid = register(c)
    call(c, 'POST', '/auth/jwt/login', 400, form={'username': email, 'password': 'wrong'})
    call(c, 'POST', '/auth/register', 400, body={'email': email, 'password': PASSWORD})
    call(c, 'GET', '/users/me', 401)
    a, b = login(c, email), login(c, email)
    assert a['access_token'] != b['access_token'] and a['refresh_token'] != b['refresh_token']
    assert call(c, 'GET', '/users/me', 200, a['access_token'])['id'] == uid
    call(c, 'GET', '/users/me', 401, a['refresh_token'])
    call(c, 'POST', '/auth/jwt/refresh', 401, body={'refresh_token': a['access_token']})
    updated = refresh(c, a)
    assert updated['refresh_token'] != a['refresh_token']
    assert updated['access_token'] != a['access_token']
    refresh(c, a, 401)
    call(c, 'PATCH', '/users/me', 200, updated['access_token'], {'full_name': 'Changed'})
    assert call(c, 'GET', '/users/me', 200, updated['access_token'])['full_name'] == 'Changed'
    call(c, 'POST', '/auth/jwt/logout', 204, a['access_token'])
    call(c, 'GET', '/users/me', 401, a['access_token'])
    call(c, 'GET', '/users/me', 401, updated['access_token'])
    refresh(c, updated, 401)
    call(c, 'GET', '/users/me', 200, b['access_token'])
    call(c, 'POST', '/auth/jwt/revoke', 204, body={'refresh_token': b['refresh_token']})
    call(c, 'GET', '/users/me', 401, b['access_token'])
    refresh(c, b, 401)


def test_refresh_after_restart_and_persistent_logout():
    from main import app
    with TestClient(app) as c:
        email, _ = register(c)
        pair = login(c, email)
    with TestClient(app) as c:
        call(c, 'GET', '/users/me', 200, pair['access_token'])
        updated = refresh(c, pair)
        call(c, 'POST', '/auth/jwt/logout', 204, updated['access_token'])
    with TestClient(app) as c:
        call(c, 'GET', '/users/me', 401, pair['access_token'])
        refresh(c, updated, 401)


def test_expired_access_and_refresh(client, monkeypatch):
    import users
    c = client
    email, _ = register(c)
    monkeypatch.setattr(users, 'ACCESS_TTL', -1)
    pair = login(c, email)
    call(c, 'GET', '/users/me', 401, pair['access_token'])
    call(c, 'POST', '/auth/jwt/logout', 401, pair['access_token'])
    monkeypatch.setattr(users, 'ACCESS_TTL', 3600)
    new = refresh(c, pair)
    call(c, 'GET', '/users/me', 200, new['access_token'])
    call(c, 'POST', '/auth/jwt/revoke', 204, body={'refresh_token': new['refresh_token']})
    refresh(c, new, 401)
    monkeypatch.setattr(users, 'SESSION_TTL', -1)
    expired = login(c, email)
    refresh(c, expired, 401)
    call(c, 'GET', '/users/me', 401, expired['access_token'])


def test_simultaneous_refresh(client):
    email, _ = register(client)
    pair = login(client, email)
    def run(_):
        return client.post('/auth/jwt/refresh', json={'refresh_token': pair['refresh_token']}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, range(2))) == [200, 401]


def test_password_change_invalidates_all_sessions(client):
    c = client
    email, _ = register(c)
    a, b = login(c, email), login(c, email)
    call(c, 'POST', '/users/change-password', 400, a['access_token'], {'current_password': 'bad', 'new_password': 'NewPass123!'})
    call(c, 'POST', '/users/change-password', 200, a['access_token'], {'current_password': PASSWORD, 'new_password': 'NewPass123!'})
    for pair in (a, b):
        call(c, 'GET', '/users/me', 401, pair['access_token'])
        refresh(c, pair, 401)
    call(c, 'POST', '/auth/jwt/login', 400, form={'username': email, 'password': PASSWORD})
    login(c, email, 'NewPass123!')


def test_workspace_crud_access_and_invitations(client):
    c = client
    _, _, owner = account(c)
    email, member_id, member = account(c)
    _, _, outsider = account(c)
    w = call(c, 'POST', '/workspaces', 201, owner, {'name': ' My workspace ', 'description': 'desc'})
    assert w['role'] == 'owner' and w['name'] == 'My workspace'
    wp = '/workspaces/' + w['id']
    assert call(c, 'GET', wp, 200, owner)['id'] == w['id']
    assert w['id'] in [x['id'] for x in call(c, 'GET', '/workspaces', 200, owner)]
    assert call(c, 'GET', '/workspaces', 200, outsider) == []
    for method, suffix, body in [('GET', '', None), ('PATCH', '', {'name': 'Intruder'}), ('DELETE', '', None), ('GET', '/pages', None), ('GET', '/members', None), ('POST', '/pages', {'title': 'Intruder'})]:
        call(c, method, wp+suffix, 404, outsider, body)
    assert call(c, 'PATCH', wp, 200, owner, {'name': 'Renamed'})['name'] == 'Renamed'
    call(c, 'POST', wp+'/invitations', 404, owner, {'email': 'notregistered@example.com', 'role': 'reader'})
    call(c, 'POST', wp+'/invitations', 201, owner, {'email': email, 'role': 'reader'})
    call(c, 'POST', wp+'/invitations', 409, owner, {'email': email, 'role': 'reader'})
    call(c, 'GET', wp, 404, member)
    call(c, 'POST', '/invitations/'+w['id']+'/accept', 404, outsider)
    assert call(c, 'GET', '/invitations', 200, member)[0]['workspace_id'] == w['id']
    call(c, 'DELETE', '/invitations/'+w['id'], 204, member)
    call(c, 'POST', wp+'/invitations', 201, owner, {'email': email, 'role': 'reader'})
    call(c, 'POST', '/invitations/'+w['id']+'/accept', 200, member)
    call(c, 'DELETE', '/invitations/'+w['id'], 409, member)
    assert call(c, 'GET', wp, 200, member)['role'] == 'reader'
    assert len(call(c, 'GET', wp+'/members', 200, member)) == 2
    for method, suffix, body in [('PATCH', '', {'name': 'No'}), ('DELETE', '', None), ('POST', '/pages', {'title': 'No'}), ('PATCH', '/members/'+member_id, {'role': 'editor'}), ('DELETE', '/members/'+member_id, None), ('POST', '/invitations', {'email': email, 'role': 'reader'})]:
        call(c, method, wp+suffix, 403, member, body)
    call(c, 'PATCH', wp+'/members/'+member_id, 200, owner, {'role': 'editor'})
    p = call(c, 'POST', wp+'/pages', 201, member, {'title': 'Editor page'})['id']
    call(c, 'PATCH', wp, 403, member, {'name': 'No'})
    call(c, 'PUT', '/pages/'+p+'/favorite', 204, member)
    call(c, 'DELETE', wp+'/members/'+member_id, 204, owner)
    call(c, 'GET', '/pages/'+p, 404, member)
    assert call(c, 'GET', '/favorites', 200, member) == []
    call(c, 'DELETE', wp, 204, owner)
    call(c, 'GET', wp, 404, owner)
    call(c, 'GET', '/pages/'+p, 404, owner)


def test_pages_blocks_tables_and_cross_resource_access(client):
    c = client
    _, _, owner = account(c)
    email, _, reader = account(c)
    _, _, outsider = account(c)
    w = call(c, 'POST', '/workspaces', 201, owner, {'name': 'W'})['id']
    other = call(c, 'POST', '/workspaces', 201, owner, {'name': 'Other'})['id']
    wp = '/workspaces/'+w
    call(c, 'POST', wp+'/invitations', 201, owner, {'email': email, 'role': 'reader'})
    call(c, 'POST', '/invitations/'+w+'/accept', 200, reader)
    p = call(c, 'POST', wp+'/pages', 201, owner, {'title': 'Parent'})['id']
    pp = '/pages/'+p
    child = call(c, 'POST', wp+'/pages', 201, owner, {'title': 'Child', 'parent_id': p})['id']
    foreign = call(c, 'POST', '/workspaces/'+other+'/pages', 201, owner, {'title': 'Foreign'})['id']
    assert len(call(c, 'GET', wp+'/pages', 200, owner)) == 2
    call(c, 'PATCH', pp+'/move', 400, owner, {'parent_id': child})
    call(c, 'PATCH', pp+'/move', 400, owner, {'parent_id': p})
    call(c, 'PATCH', pp+'/move', 400, owner, {'parent_id': foreign})
    call(c, 'PATCH', '/pages/'+child+'/move', 200, owner, {'parent_id': None})
    call(c, 'PATCH', pp, 200, owner, {'content': 'hello'})
    assert call(c, 'GET', pp, 200, reader)['content'] == 'hello'
    call(c, 'PUT', pp+'/favorite', 204, reader)
    call(c, 'PUT', pp+'/favorite', 204, reader)
    assert call(c, 'GET', '/favorites', 200, reader)[0]['id'] == p
    call(c, 'DELETE', pp+'/favorite', 204, reader)
    b = call(c, 'POST', pp+'/blocks', 201, owner, {'type': 'text', 'content': {'text': 'one'}})['id']
    b2 = call(c, 'POST', pp+'/blocks', 201, owner, {'type': 'heading'})['id']
    call(c, 'PUT', pp+'/blocks/order', 400, owner, {'block_ids': [b,b]})
    call(c, 'PUT', pp+'/blocks/order', 200, owner, {'block_ids': [b2,b]})
    assert call(c, 'GET', pp+'/blocks', 200, reader)[0]['id'] == b2
    call(c, 'PATCH', '/blocks/'+b, 200, owner, {'content': {'text': 'updated'}})
    call(c, 'DELETE', '/blocks/'+b2, 204, owner)
    t = call(c, 'POST', pp+'/tables', 201, owner, {'name':'Table', 'columns':[{'name':'Text','type':'text'}, {'name':'Number','type':'number'}, {'name':'Date','type':'date'}, {'name':'Choice','type':'select','options':['A','B']}], 'row_count':2})
    tp = '/tables/'+t['id']
    row = t['rows'][0]['id']
    cols = [col['id'] for col in t['columns']]
    cp = tp+'/rows/'+row+'/cells/'
    other_t = call(c, 'POST', '/pages/'+foreign+'/tables', 201, owner, {'name':'Foreign','columns':[{'name':'Text'}]})
    call(c, 'PUT', cp+other_t['columns'][0]['id'], 404, owner, {'value':'x'})
    call(c, 'PUT', tp+'/rows/'+other_t['rows'][0]['id']+'/cells/'+cols[0], 404, owner, {'value':'x'})
    for col, good, bad in zip(cols, ['x', 12.5, '2026-12-01', 'B'], [12, '12', '2026-02-30', 'C']):
        call(c, 'PUT', cp+col, 200, owner, {'value':good})
        call(c, 'PUT', cp+col, 422, owner, {'value':bad})
    call(c, 'PUT', cp+cols[0], 200, owner, {'value':None})
    assert cols[0] not in call(c, 'GET', tp, 200, reader)['rows'][0]['cells']
    call(c, 'PATCH', tp, 200, owner, {'name':'New table'})
    new_col = call(c, 'POST', tp+'/columns', 201, owner, {'name':'Extra'})['id']
    call(c, 'PATCH', tp+'/columns/'+new_col, 200, owner, {'name':'Renamed'})
    call(c, 'DELETE', tp+'/columns/'+new_col, 204, owner)
    new_row = call(c, 'POST', tp+'/rows', 201, owner)['id']
    call(c, 'DELETE', tp+'/rows/'+new_row, 204, owner)
    for method,path,body in [('GET',pp,None),('GET',pp+'/blocks',None),('PATCH',pp,{'title':'No'}),('DELETE',pp,None),('PATCH','/blocks/'+b,{'content':{}}),('DELETE','/blocks/'+b,None),('GET',tp,None),('PATCH',tp,{'name':'No'}),('DELETE',tp,None),('POST',tp+'/rows',None),('PUT',cp+cols[0],{'value':'No'}),('PUT',pp+'/favorite',None)]:
        call(c, method, path, 404, outsider, body)
        if method != 'GET' and path != pp+'/favorite':
            call(c, method, path, 403, reader, body)
    call(c, 'DELETE', tp, 204, owner)
    call(c, 'GET', tp, 404, owner)
    call(c, 'DELETE', wp, 204, owner)
    call(c, 'GET', pp, 404, owner)
    call(c, 'PATCH', '/blocks/'+b, 404, owner, {'content':{}})


@pytest.mark.parametrize('body', [{}, {'name':'   '}, {'name':'x'*201}, {'name':None}, {'name':'x','owner_id':str(uuid4())}, {'name':'x','description':None}, {'name':'x\x00y'}])
def test_invalid_workspace(client, body):
    _, _, token = account(client)
    call(client, 'POST', '/workspaces', 422, token, body)


def test_validation_errors_and_statuses(client):
    c = client
    _, _, token = account(c)
    call(c, 'POST', '/auth/register', 422, body={'email':'bad','password':PASSWORD})
    call(c, 'POST', '/auth/register', 422, body={'email':'other@example.com','password':'short'})
    error = call(c, 'POST', '/auth/register', 422, body={'email':'other@example.com','password':'sensitive' * 5})
    assert 'sensitive' not in json.dumps(error)
    call(c, 'GET', '/workspaces', 401, 'not-a-token')
    call(c, 'GET', '/workspaces/not-a-uuid', 422, token)
    call(c, 'GET', '/workspaces/'+str(uuid4()), 404, token)
    call(c, 'PATCH', '/users/me', 422, token, {'email':None})
    w = call(c, 'POST', '/workspaces', 201, token, {'name':'W'})['id']
    wp = '/workspaces/'+w
    for body in ({}, {'name':None}, {'description':None}):
        call(c, 'PATCH', wp, 422, token, body)
    p = call(c, 'POST', wp+'/pages', 201, token, {'title':'P'})['id']
    pp = '/pages/'+p
    call(c, 'POST', pp+'/blocks', 422, token, {'type':'unknown'})
    call(c, 'POST', pp+'/blocks', 422, token, raw='{"type":"text","content":{"x":NaN}}')
    call(c, 'POST', pp+'/tables', 422, token, {'name':'T','row_count':True})
    call(c, 'POST', pp+'/tables', 422, token, {'name':'T','columns':[{'name':'X','type':'select','options':['A','A']}]})
    t = call(c, 'POST', pp+'/tables', 201, token, {'name':'T','columns':[{'name':'X','type':'number'}]})
    cp = '/tables/'+t['id']+'/rows/'+t['rows'][0]['id']+'/cells/'+t['columns'][0]['id']
    call(c, 'PUT', cp, 422, token, raw='{"value":1e999}')
    call(c, 'PUT', cp, 422, token, {'value':True})
    call(c, 'GET', wp, 200, token)


def test_flutter_cors_and_logout_with_expired_access(client, monkeypatch):
    import users
    origin = 'http://localhost:3000'
    r = client.options('/auth/jwt/login', headers={
        'Origin': origin, 'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'content-type,authorization',
    })
    assert r.status_code == 200 and r.headers['access-control-allow-origin'] == origin
    email, _ = register(client)
    monkeypatch.setattr(users, 'ACCESS_TTL', -1)
    pair = login(client, email)
    call(client, 'POST', '/auth/jwt/logout', 401, pair['access_token'])
    call(client, 'POST', '/auth/jwt/revoke', 204, body={'refresh_token': pair['refresh_token']})
    refresh(client, pair, 401)
