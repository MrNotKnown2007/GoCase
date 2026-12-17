"""Run against the LOCAL running FastAPI server: python smoke_editor.py.
Creates two test accounts (left in the DB) and one workspace (deleted in finally).
Uses only the Python standard library. Never run against production.
"""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode
from uuid import uuid4

BASE = 'http://127.0.0.1:8000'
PASSWORD = 'EditorTest123!'


def call(method, path, expected=200, token=None, body=None, form=False):
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    payload = None
    if body is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        payload = (urlencode(body) if form else json.dumps(body)).encode()
    try:
        with urlopen(Request(BASE + path, data=payload, headers=headers, method=method), timeout=15) as response:
            status, raw = response.status, response.read()
    except HTTPError as exc:
        status, raw = exc.code, exc.read()
    assert status == expected, f'{method} {path}: expected {expected}, got {status}: {raw.decode()}'
    print(f'PASS {method} {path} -> {status}')
    return json.loads(raw) if raw else None


def account(label):
    email = f'editor-{label}-{uuid4().hex[:12]}@example.com'
    user = call('POST', '/auth/register', 201, body={'email': email, 'password': PASSWORD, 'full_name': label})
    token = call('POST', '/auth/jwt/login', body={'username': email, 'password': PASSWORD}, form=True)['access_token']
    return email, user['id'], token


def main():
    call('GET', '/health')
    call('GET', '/workspaces', 401)
    owner_email, _, owner = account('owner')
    # Verify a full JWT lifecycle against the running server (SQLite or PostgreSQL).
    pair = call('POST', '/auth/jwt/login', body={'username': owner_email, 'password': PASSWORD}, form=True)
    fresh = call('POST', '/auth/jwt/refresh', body={'refresh_token': pair['refresh_token']})
    assert fresh['refresh_token'] != pair['refresh_token']
    call('POST', '/auth/jwt/refresh', 401, body={'refresh_token': pair['refresh_token']})
    call('GET', '/users/me', 200, fresh['access_token'])
    call('POST', '/auth/jwt/logout', 204, fresh['access_token'])
    call('GET', '/users/me', 401, pair['access_token'])
    call('GET', '/users/me', 401, fresh['access_token'])
    call('POST', '/auth/jwt/refresh', 401, body={'refresh_token': fresh['refresh_token']})
    call('GET', '/users/me', 200, owner)  # Independent login survives logout.
    email, member_id, reader = account('reader')
    w = call('POST', '/workspaces', 201, owner, {'name': 'Smoke test'})['id']
    wp = f'/workspaces/{w}'
    try:
        assert any(x['id'] == w for x in call('GET', '/workspaces', token=owner))
        call('PATCH', wp, 200, owner, {'name': 'Renamed'})
        call('GET', wp, 404, reader)
        call('POST', wp+'/invitations', 201, owner, {'email': email, 'role': 'reader'})
        call('GET', wp, 404, reader)
        assert any(x['workspace_id'] == w for x in call('GET', '/invitations', token=reader))
        call('POST', f'/invitations/{w}/accept', 200, reader)
        call('GET', wp, 200, reader)
        call('POST', wp+'/pages', 403, reader, {'title': 'Forbidden'})
        p = call('POST', wp+'/pages', 201, owner, {'title': 'Page'})['id']
        pp = f'/pages/{p}'
        child = call('POST', wp+'/pages', 201, owner, {'title': 'Child', 'parent_id': p})['id']
        call('PATCH', pp+'/move', 400, owner, {'parent_id': child})
        call('PATCH', f'/pages/{child}/move', 200, owner, {'parent_id': None})
        call('PATCH', pp, 200, owner, {'title': 'Updated', 'content': 'Hello'})
        assert call('GET', pp, token=owner)['content'] == 'Hello'
        call('PUT', pp+'/favorite', 204, reader)
        assert any(x['id'] == p for x in call('GET', '/favorites', token=reader))
        b1 = call('POST', pp+'/blocks', 201, owner, {'type': 'text', 'content': {'text': 'one'}})['id']
        b2 = call('POST', pp+'/blocks', 201, owner, {'type': 'heading', 'content': {'text': 'two'}})['id']
        call('PUT', pp+'/blocks/order', 200, owner, {'block_ids': [b2, b1]})
        assert call('GET', pp+'/blocks', token=owner)[0]['id'] == b2
        call('PATCH', f'/blocks/{b1}', 403, reader, {'content': {'text': 'Denied'}})
        call('PATCH', f'{wp}/members/{member_id}', 200, owner, {'role': 'editor'})
        call('PATCH', f'/blocks/{b1}', 200, reader, {'content': {'text': 'Allowed'}})
        call('DELETE', f'/blocks/{b2}', 204, owner)
        t = call('POST', pp+'/tables', 201, owner, {'name': 'Tasks', 'columns': [{'name': 'Count', 'type': 'number'}, {'name': 'Date', 'type': 'date'}, {'name': 'Status', 'type': 'select', 'options': ['New', 'Done']}], 'row_count': 2})
        tp = f"/tables/{t['id']}"
        row = t['rows'][0]['id']; number, day, status = [c['id'] for c in t['columns']]
        cp = f'{tp}/rows/{row}/cells/'
        call('PUT', cp+number, 200, owner, {'value': 12})
        call('PUT', cp+number, 422, owner, {'value': '12'})
        call('PUT', cp+number, 422, owner, {'value': True})
        call('PUT', cp+day, 200, owner, {'value': '2026-11-26'})
        call('PUT', cp+day, 422, owner, {'value': '2026-02-30'})
        call('PUT', cp+status, 200, owner, {'value': 'Done'})
        call('PUT', cp+status, 422, owner, {'value': 'Unknown'})
        assert call('GET', tp, token=owner)['rows'][0]['cells'][number] == 12
        call('PATCH', f'{tp}/columns/{number}', 200, owner, {'name': 'Total'})
        new = call('POST', tp+'/columns', 201, owner, {'name': 'Notes', 'type': 'text'})['id']
        call('PUT', cp+new, 200, owner, {'value': 'test'})
        call('DELETE', f'{tp}/columns/{number}', 204, owner)
        assert number not in call('GET', tp, token=owner)['rows'][0]['cells']
        r = call('POST', tp+'/rows', 201, owner)['id']
        call('DELETE', f'{tp}/rows/{r}', 204, owner)
        call('DELETE', f'{wp}/members/{member_id}', 204, owner)
        call('GET', pp, 404, reader)
        assert not any(x['id'] == p for x in call('GET', '/favorites', token=reader))
        call('GET', tp, 404, reader)
        call('DELETE', f'/pages/{child}', 204, owner)
    finally:
        call('DELETE', wp, 204, owner)
    call('GET', pp, 404, owner)
    call('GET', tp, 404, owner)
    call('POST', '/auth/jwt/logout', 204, owner)
    call('POST', '/auth/jwt/logout', 204, reader)
    print('All checks passed. Two test accounts remain in the local database.')


if __name__ == '__main__':
    main()
