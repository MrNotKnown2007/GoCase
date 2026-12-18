import io
import wave

import pytest
from PIL import Image

import file_storage
from test_api import account, call
from test_search import ws, page, invite, ids, documents, search


def auth(token):
    return {'Authorization': f'Bearer {token}'}


@pytest.fixture
def setup(client, tmp_path, monkeypatch):
    monkeypatch.setenv('FILE_STORAGE_DIR', str(tmp_path))
    owner = account(client)[2]
    wid = ws(client, owner)
    pid = page(client, owner, wid, 'План')
    return owner, wid, f'/pages/{pid}'


def upload(c, path, token, name='Отчёт.txt', raw=b'hello', status=201):
    r = c.post(path + '/files', headers=auth(token), files={'file': (name, raw)})
    assert r.status_code == status, r.text
    return r.json()


def test_attachment_lifecycle(client, setup, tmp_path):
    c = client
    o, w, p = setup
    email, _, reader = account(c)
    call(c, 'GET', p+'/files', 401)
    f = upload(c, p, o)
    url = f['url']
    path = '/files/' + f['id']
    assert 'storage_key' not in f
    assert f['block']['content']['file_id'] == f['id']
    assert f['id'] in ids(search(c, o, q='отчёт'), 'file')
    call(c, 'GET', url, 404, reader)
    call(c, 'GET', p+'/export', 404, reader)
    invite(c, o, reader, email, w)
    upload(c, p, reader, status=403)
    call(c, 'DELETE', path, 403, reader)
    assert call(c, 'GET', path, 200, reader)['size_bytes'] == 5
    response = c.get(url, headers=auth(reader))
    assert response.content == b'hello'
    assert 'attachment' in response.headers['content-disposition']
    assert f['id'] in ids(documents(c, reader, 'recent'), 'file')
    call(c, 'PATCH', p+'/privacy', 200, o, {'is_private': True})
    call(c, 'GET', url, 404, reader)
    call(c, 'DELETE', p, 204, o)
    call(c, 'GET', url, 404, o)
    call(c, 'POST', p+'/restore', 200, o)
    assert c.get(url, headers=auth(o)).content == b'hello'
    call(c, 'DELETE', path, 204, o)
    call(c, 'GET', url, 404, o)
    assert len(list(tmp_path.iterdir())) == 1  # retained by version history
    assert call(c, 'GET', p+'/blocks', 200, o) == []
    call(c, 'DELETE', '/workspaces/'+w, 204, o)
    assert not list(tmp_path.iterdir())


def test_media_and_cleanup(client, setup, tmp_path):
    o, w, p = setup
    buf = io.BytesIO()
    Image.new('RGB', (2, 2)).save(buf, format='PNG')
    f = upload(client, p, o, 'x.png', buf.getvalue())
    assert f['block']['type'] == 'image'
    r = client.get(f['url'], headers={**auth(o), 'Range': 'bytes=0-3'})
    assert r.status_code == 206 and r.content == buf.getvalue()[:4]
    assert 'inline' in r.headers['content-disposition']
    assert 'attachment' in client.get(f['url']+'?download=true', headers=auth(o)).headers['content-disposition']
    call(client, 'DELETE', '/blocks/'+f['block_id'], 204, o)
    assert len(list(tmp_path.iterdir())) == 1  # retained by version history
    audio = io.BytesIO()
    with wave.open(audio, 'wb') as a:
        a.setparams((1, 1, 8000, 0, 'NONE', 'NONE'))
        a.writeframes(bytes(80))
    assert upload(client, p, o, 'x.wav', audio.getvalue())['block']['type'] == 'audio'
    assert len(call(client, 'GET', p+'/files', 200, o)) == 1
    call(client, 'DELETE', '/workspaces/'+w, 204, o)
    assert not list(tmp_path.iterdir())


def test_validation(client, setup, tmp_path, monkeypatch):
    o, _, p = setup
    for name, raw, status in [('a.exe', b'x', 415), ('a.jpg', b'bad', 415),
                              ('x.txt', b'', 422), ('x.txt', b'\x00', 415),
                              ('../a.txt', b'x', 422), ('x.mp4', b'bad', 415)]:
        upload(client, p, o, name, raw, status)
    monkeypatch.setitem(file_storage.LIMITS, 'file', 2)
    upload(client, p, o, status=413)
    assert not list(tmp_path.iterdir())
    assert call(client, 'GET', p+'/blocks', 200, o) == []


def test_export_and_csv(client, setup):
    o, _, p = setup
    h = auth(o)
    call(client, 'POST', p+'/blocks', 201, o, {'type':'heading','content':{'text':'Задачи'}})
    url = p+'/tables/import'
    assert client.post(url, headers=h, files={'file':('x.csv', b'x,y\n1')}).status_code == 422
    raw = 'Имя,Значение\r\n"а,б",=1+2\r\nв,\r\n'.encode()
    r = client.post(url, headers=h, files={'file': ('x.csv', raw)})
    assert r.status_code == 201, r.text
    t = r.json()
    assert len(t['rows']) == 2
    csv_url = '/tables/'+t['id']+'/export'
    assert client.get(csv_url, headers=h).content.decode('utf-8-sig') == raw.decode().replace('=1', "'=1")
    md = client.get(p+'/export', headers=h)
    assert '# План' in md.text and '## Задачи' in md.text and '| а,б | =1+2 |' in md.text
    call(client, 'GET', csv_url, 404, account(client)[2])


def test_editor_permissions_and_rollback(client, setup, tmp_path, monkeypatch):
    import files_api
    from page_history import record_version
    from sqlalchemy.exc import IntegrityError
    o, w, p = setup
    email, _, editor = account(client)
    invite(client, o, editor, email, w, 'editor')
    f = upload(client, p, editor)
    b = call(client, 'PATCH', '/blocks/'+f['block_id'], 200, editor, {'content': {'column': 2}})
    assert b['content']['url'] == f['url']
    call(client, 'DELETE', '/files/'+f['id'], 204, editor)
    before = set(tmp_path.iterdir())
    versions = call(client, 'GET', p+'/versions', 200, o)

    async def fail_attachment(db, page, user, action):
        # Fail after both the attachment and snapshot have been flushed.
        await record_version(db, page, user.id, action)
        raise IntegrityError('file', {}, ValueError())

    monkeypatch.setattr(files_api, 'save_content', fail_attachment)
    upload(client, p, editor, status=409)
    assert set(tmp_path.iterdir()) == before
    assert call(client, 'GET', p+'/blocks', 200, o) == []
    assert call(client, 'GET', p+'/versions', 200, o) == versions



def test_markdown_and_csv_validation():
    from types import SimpleNamespace
    from export_api import markdown_block, parse_csv
    from fastapi import HTTPException
    def render(kind, **content):
        return markdown_block(SimpleNamespace(type=kind, content=content))
    assert render('list', text='A\nB') == '- A\n- B'
    assert render('quote', text='A') == '> A'
    assert render('code', code='```').startswith('````\n')
    assert render('divider') == '---'
    assert render('image', name='pic', url='/files/a/content') == '![pic](/files/a/content)'
    for bad in [b'', b'\xff', b',\n', b'x\n1,2', b'x\n' + b'y\n'*201]:
        with pytest.raises(HTTPException) as exc:
            parse_csv(bad)
        assert exc.value.status_code == 422
