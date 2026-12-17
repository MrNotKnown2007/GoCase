"""Live local/PostgreSQL check. Creates a workspace and two test accounts."""
import json
from smoke_editor import account, call
from smoke_files import send


def main():
    call('GET', '/health')
    _, _, owner = account('versions-owner')
    email, _, reader = account('versions-reader')
    w = call('POST', '/workspaces', 201, owner, {'name':'Smoke versions'})['id']
    try:
        wp = '/workspaces/'+w
        p = '/pages/'+call('POST', wp+'/pages', 201, owner, {'title':'План'})['id']
        b = call('POST', p+'/blocks', 201, owner,
                 {'type':'text','content':{'text':'Версия 1','style':{'text_color':'#ff0000'}}})
        t = call('POST', p+'/tables', 201, owner, {'name':'Таблица','columns':[{'name':'Имя'}],
                 'appearance':{'density':'compact','striped':True}})
        tp = '/tables/'+t['id']
        call('PUT', f"{tp}/rows/{t['rows'][0]['id']}/cells/{t['columns'][0]['id']}", 200, owner,
             {'value':'ячейка'})
        f = json.loads(send(p+'/files',owner,'example.txt',b'attachment'))
        v = call('GET', p+'/versions',200,owner)[0]
        vp = p+'/versions/'+v['id']
        hist = call('GET',vp,200,owner)['snapshot']
        copy = call('POST',p+'/duplicate',201,owner,{'title':'Копия'})
        cp = '/pages/'+copy['id']
        blocks=call('GET',cp+'/blocks',200,owner)
        assert blocks[0]['id']!=b['id']
        ct=call('GET','/tables/'+blocks[1]['table_id'],200,owner)
        assert ct['id']!=t['id'] and ct['columns'][0]['id']!=t['columns'][0]['id']
        assert ct['rows'][0]['cells'][ct['columns'][0]['id']]=='ячейка'
        cf=call('GET',cp+'/files',200,owner)[0]
        assert cf['id']!=f['id'] and send(cf['url'],owner)==b'attachment'
        call('PATCH','/blocks/'+b['id'],200,owner,{'content':{'text':'Версия 2'}})
        call('PATCH','/blocks/'+b['id'],200,owner,{'style':{'text_color':'#00ff00'}})
        call('PATCH',tp,200,owner,{'appearance':{'density':'comfortable'}})
        call('PATCH',tp,422,owner,{'appearance':{'density':'invalid'}})
        call('DELETE','/files/'+f['id'],204,owner)
        assert send(hist['blocks'][2]['file']['url'],owner)==b'attachment'
        call('POST',vp+'/restore',200,owner)
        restored=call('GET',p+'/blocks',200,owner)
        assert restored[0]['content']['text']=='Версия 1'
        assert restored[0]['content']['style']['text_color']=='#ff0000'
        rt=call('GET','/tables/'+restored[1]['table_id'],200,owner)
        assert rt['appearance']['density']=='compact'
        assert rt['rows'][0]['cells'][rt['columns'][0]['id']]=='ячейка'
        assert send(call('GET',p+'/files',200,owner)[0]['url'],owner)==b'attachment'
        call('GET',p+'/versions',404,reader)
        call('POST',wp+'/invitations',201,owner,{'email':email,'role':'reader'})
        call('POST','/invitations/'+w+'/accept',200,reader)
        call('GET',vp,200,reader)
        call('POST',vp+'/restore',403,reader)
        call('POST',p+'/duplicate',403,reader)
        call('DELETE',cp,204,owner)
        assert call('GET',p,200,owner)['title']=='План'
    finally:
        call('DELETE','/workspaces/'+w,204,owner)
    print('PASS duplication, history, restoration, styles, authorization. Two test accounts remain.')


if __name__ == '__main__':
    main()
