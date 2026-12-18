"""Run only on local GoCase. One test account remains."""
from urllib.request import Request, urlopen
from uuid import uuid4

from smoke_editor import BASE, account, call


def send(path, token, name=None, payload=None):
    headers = {'Authorization': 'Bearer ' + token}
    body = None
    if name:
        boundary = uuid4().hex
        headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode()
        body += payload + f'\r\n--{boundary}--\r\n'.encode()
    with urlopen(Request(BASE + path, data=body, headers=headers), timeout=30) as r:
        assert r.status == (201 if name else 200)
        return r.read()


def main():
    import json
    call('GET', '/health')
    token = account('files')[2]
    w = call('POST', '/workspaces', 201, token, {'name':'Smoke files'})['id']
    try:
        p = '/pages/' + call('POST', f'/workspaces/{w}/pages', 201, token, {'title':'План'})['id']
        raw = 'Проверка'.encode()
        f = json.loads(send(p+'/files', token, 'demo.txt', raw))
        assert send(f['url'], token) == raw
        call('DELETE', p, 204, token)
        call('GET', f['url'], 404, token)
        call('POST', p+'/restore', 200, token)
        assert send(f['url'], token) == raw
        t = json.loads(send(p+'/tables/import', token, 'demo.csv', b'A,B\n12,34'))
        assert b'12,34' in send('/tables/'+t['id']+'/export', token)
        md = send(p+'/export', token).decode()
        assert 'План' in md and 'demo.txt' in md and '12 | 34' in md
        call('DELETE', '/files/'+f['id'], 204, token)
        call('GET', f['url'], 404, token)
    finally:
        call('DELETE', '/workspaces/'+w, 204, token)
    print('PASS files, trash/restore, Markdown and CSV. One test account remains.')


if __name__ == '__main__':
    main()
