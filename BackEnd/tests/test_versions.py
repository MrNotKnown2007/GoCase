"""Regression and focused integration tests for FT 3.7–3.10, 4.4, 4.7, 5.3."""
from uuid import uuid4

import pytest

from test_api import account, call
from test_search import ws, page, invite
from test_files import auth, upload, setup


def versions(c, p, o):
    return call(c, 'GET', p+'/versions', 200, o)


def detail(c, p, o, version):
    return call(c, 'GET', p+'/versions/'+version['id'], 200, o)['snapshot']


def block(c, p, o, content=None, kind='text'):
    return call(c, 'POST', p+'/blocks', 201, o, {'type': kind, 'content': content or {}})


def table(c, p, o):
    return call(c, 'POST', p+'/tables', 201, o, {'name':'Задачи',
        'columns':[{'name':'Имя'}, {'name':'Статус','type':'select','options':['Готово','План']}],
        'row_count':2, 'appearance':{'density':'compact','striped':True}})


def test_versions_autosave_and_style(client, setup):
    c=client
    o,w,p=setup
    assert [v['number'] for v in versions(c,p,o)]==[1]
    b=block(c,p,o,{'text':'Версия 1','style':{'text_color':'#ff0000','background_color':'#ffff00'}})
    bpath='/blocks/'+b['id']
    v1=versions(c,p,o)[0]
    call(c,'PATCH',bpath,200,o,{'content':{'text':'Версия 2'}})
    current=call(c,'GET',p+'/blocks',200,o)[0]
    assert current['content']=={'text':'Версия 2','style':{'text_color':'#ff0000','background_color':'#ffff00'}}
    call(c,'PATCH',bpath,200,o,{'style':{'text_color':'#00ff00'}})
    assert call(c,'GET',p+'/blocks',200,o)[0]['content']['style']['background_color']=='#ffff00'
    before=versions(c,p,o)
    call(c,'PATCH',bpath,200,o,{'style':{'text_color':'#00ff00'}})
    assert versions(c,p,o)==before  # no new snapshot for unchanged content
    call(c,'PATCH',bpath,422,o,{'style':{'text_color':'red'}})
    call(c,'PATCH',bpath,422,o,{'content':{'style':{'invalid':True}}})
    call(c,'PATCH',p,200,o,{'title':'Новый заголовок'})
    assert detail(c,p,o,v1)['title']=='План'
    assert detail(c,p,o,v1)['blocks'][0]['content']['text']=='Версия 1'
    count=len(versions(c,p,o))
    restored=call(c,'POST',p+'/versions/'+v1['id']+'/restore',200,o)
    assert restored['page']['title']=='План'
    assert restored['version']['number']==count+1
    assert call(c,'GET',p+'/blocks',200,o)[0]['content']==b['content']
    assert len(versions(c,p,o))==count+1
    assert len(call(c,'GET',p+'/versions?limit=2&offset=1',200,o))==2
    assert detail(c,p,o,v1)['blocks'][0]['content']==b['content']


def test_duplicate_deep_and_restore_files(client, setup, tmp_path):
    c=client
    o,w,p=setup
    b=block(c,p,o,{'text':'Оригинал'})
    t=table(c,p,o)
    tpath='/tables/'+t['id']
    row,col=t['rows'][0]['id'],t['columns'][1]['id']
    call(c,'PUT',f'{tpath}/rows/{row}/cells/{col}',200,o,{'value':'Готово'})
    f=upload(c,p,o,raw=b'original bytes')
    saved=versions(c,p,o)[0]
    new=call(c,'POST',p+'/duplicate',201,o,{'title':'Копия'})
    newp='/pages/'+new['id']
    assert new['id']!=p.split('/')[-1]
    orig=call(c,'GET',p+'/blocks',200,o)
    copied=call(c,'GET',newp+'/blocks',200,o)
    assert [x['type'] for x in orig]==[x['type'] for x in copied]
    assert all(x['id']!=y['id'] for x,y in zip(orig,copied))
    ct=call(c,'GET','/tables/'+copied[1]['table_id'],200,o)
    assert ct['id']!=t['id'] and ct['appearance']==t['appearance']
    assert all(a['id']!=b['id'] for a,b in zip(ct['columns'],t['columns']))
    assert all(a['id']!=b['id'] for a,b in zip(ct['rows'],t['rows']))
    assert ct['rows'][0]['cells'][ct['columns'][1]['id']]=='Готово'
    nf=call(c,'GET',newp+'/files',200,o)[0]
    assert nf['id']!=f['id'] and c.get(nf['url'],headers=auth(o)).content==b'original bytes'
    call(c,'PATCH','/blocks/'+copied[0]['id'],200,o,{'content':{'text':'Другая копия'}})
    assert call(c,'GET',p+'/blocks',200,o)[0]['content']['text']=='Оригинал'
    call(c,'DELETE','/files/'+f['id'],204,o)
    call(c,'GET',f['url'],404,o)
    hist=detail(c,p,o,saved)
    hf=hist['blocks'][2]['file']
    assert 'storage_key' not in hf
    assert c.get(hf['url'],headers=auth(o)).content==b'original bytes'
    call(c,'DELETE',tpath,204,o)
    call(c,'POST',p+'/versions/'+saved['id']+'/restore',200,o)
    rf=call(c,'GET',p+'/files',200,o)[0]
    assert rf['id']!=f['id'] and c.get(rf['url'],headers=auth(o)).content==b'original bytes'
    rb=call(c,'GET',p+'/blocks',200,o)
    rt=call(c,'GET','/tables/'+rb[1]['table_id'],200,o)
    assert rt['rows'][0]['cells'][rt['columns'][1]['id']]=='Готово'
    assert rt['appearance']==t['appearance']
    assert len(versions(c,newp,o))==2
    call(c,'DELETE','/workspaces/'+w,204,o)
    assert not list(tmp_path.iterdir())


def test_permissions_and_cross_page_version(client, setup):
    c=client
    o,w,p=setup
    re,_,r=account(c)
    ee,_,e=account(c)
    _,_,x=account(c)
    invite(c,o,r,re,w,'reader')
    invite(c,o,e,ee,w,'editor')
    b=block(c,p,o,{'text':'original'})
    t=table(c,p,o)
    original=versions(c,p,o)
    v=original[0]
    call(c,'GET',p+'/versions',401)
    call(c,'GET',p+'/versions',404,x)
    call(c,'GET',p+'/versions/'+v['id'],404,x)
    call(c,'GET',p+'/versions/'+v['id'],200,r)
    call(c,'POST',p+'/duplicate',403,r)
    call(c,'POST',p+'/versions/'+v['id']+'/restore',403,r)
    call(c,'PATCH','/blocks/'+b['id'],403,r,{'style':{}})
    call(c,'PATCH','/tables/'+t['id'],403,r,{'appearance':{}})
    other='/pages/'+page(c,o,w,'Другой')
    wrong=versions(c,other,o)[0]['id']
    for vid in [wrong,str(uuid4())]:
        call(c,'GET',p+'/versions/'+vid,404,o)
        call(c,'POST',p+'/versions/'+vid+'/restore',404,o)
    assert original==versions(c,p,o)
    call(c,'POST',p+'/duplicate',201,e)
    call(c,'PATCH',p+'/privacy',200,o,{'is_private':True})
    call(c,'GET',p+'/versions',404,r)
    call(c,'PUT',p+'/shares',200,o,{'email':ee,'role':'editor'})
    call(c,'POST',p+'/duplicate',403,e)
    clone=call(c,'POST',p+'/duplicate',201,o)
    assert clone['is_private']
    call(c,'GET','/pages/'+clone['id'],404,e)


def test_every_table_mutation_versions_and_validation(client, setup):
    c=client
    o,w,p=setup
    t=table(c,p,o); tp='/tables/'+t['id']
    v=versions(c,p,o)[0]['number']
    col=call(c,'POST',tp+'/columns',201,o,{'name':'Num','type':'number'})
    row=call(c,'POST',tp+'/rows',201,o)
    cp=f"{tp}/rows/{row['id']}/cells/{col['id']}"
    call(c,'PUT',cp,200,o,{'value':42})
    call(c,'PATCH',tp+'/columns/'+col['id'],200,o,{'name':'Amount'})
    call(c,'PATCH',tp,200,o,{'name':'Новая','appearance':{'density':'comfortable','show_borders':False,'header_background_color':'#F0F0F0'}})
    after=versions(c,p,o)
    assert after[0]['number']==v+5
    current=call(c,'GET',tp,200,o)
    assert current['rows'][-1]['cells'][col['id']]==42
    assert current['appearance']['striped'] is True
    for bad in [{'density':'huge'},{'striped':'yes'},{'border_color':'#fff'},{'unknown':1}]:
        call(c,'PATCH',tp,422,o,{'appearance':bad})
    assert call(c,'GET',tp,200,o)==current and versions(c,p,o)==after
    call(c,'DELETE',tp+'/columns/'+col['id'],204,o)
    call(c,'DELETE',tp+'/rows/'+row['id'],204,o)
    assert versions(c,p,o)[0]['number']==v+7
    call(c,'DELETE',tp,204,o)
    assert versions(c,p,o)[0]['number']==v+8
    call(c,'POST',p+'/versions/'+after[0]['id']+'/restore',200,o)
    blocks=call(c,'GET',p+'/blocks',200,o)
    rt=call(c,'GET','/tables/'+blocks[0]['table_id'],200,o)
    assert rt['appearance']==current['appearance']
    assert rt['rows'][-1]['cells'][rt['columns'][-1]['id']]==42


def test_lazy_baseline_and_missing_blob_atomicity(client, setup, tmp_path):
    from sqlalchemy import delete
    from db import async_session_maker
    from editor_models import PageVersion
    from uuid import UUID
    c=client
    o,w,p=setup
    b=block(c,p,o,{'text':'before migration'})
    async def purge():
        async with async_session_maker() as db:
            await db.execute(delete(PageVersion).where(PageVersion.page_id==UUID(p.split('/')[-1])))
            await db.commit()
    c.portal.call(purge)
    call(c,'PATCH','/blocks/'+b['id'],200,o,{'content':{'text':'after migration'}})
    vs=versions(c,p,o)
    assert [v['action'] for v in vs]==['edit','baseline']
    assert detail(c,p,o,vs[-1])['blocks'][0]['content']['text']=='before migration'
    upload(c,p,o,name='first.txt')
    upload(c,p,o,name='second.txt',raw=b'missing')
    for path in tmp_path.iterdir():
        if path.read_bytes()==b'missing': path.unlink()
    before=versions(c,p,o)
    original=call(c,'GET',p+'/blocks',200,o)
    keys=set(tmp_path.iterdir())
    call(c,'POST',p+'/duplicate',409,o)
    call(c,'POST',p+'/versions/'+before[0]['id']+'/restore',409,o)
    assert keys==set(tmp_path.iterdir())
    assert original==call(c,'GET',p+'/blocks',200,o)
    assert before==versions(c,p,o)
    assert len(call(c,'GET','/workspaces/'+w+'/pages',200,o))==1

def test_style_schema_and_resets(client, setup):
    from editor_schemas import BlockCreate, TableAppearance
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        BlockCreate(type='text', content={'style': {'background_color': 'url(x)'}})
    with pytest.raises(ValidationError):
        TableAppearance(density='wide')
    o,w,p=setup
    b=block(client,p,o,{'text':'T','style':{'text_color':'#ffffff','background_color':'#000000'}})
    path='/blocks/'+b['id']
    updated=call(client,'PATCH',path,200,o,{'style':{'background_color':None}})
    assert updated['content']['style']=={'text_color':'#ffffff'}
    updated=call(client,'PATCH',path,200,o,{'style':{}})
    assert updated['content']['style']=={}
    t=table(client,p,o)
    path='/tables/'+t['id']
    call(client,'PATCH',path,200,o,{'appearance':{'background_color':'#ff0000'}})
    assert call(client,'PATCH',path,200,o,{'appearance':{'background_color':None}})['appearance'].get('background_color') is None
    assert call(client,'PATCH',path,200,o,{'appearance':{}})['appearance']=={}
