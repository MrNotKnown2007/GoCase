from test_api import call
from test_files import setup


def test_change_column_type_converts_and_rejects_without_data_loss(client, setup):
    owner, _, page = setup
    t = call(client, 'POST', page+'/tables', 201, owner, {
        'name': 'Types', 'row_count': 2,
        'columns': [{'name': 'Value', 'type': 'text'}],
    })
    path = '/tables/'+t['id']
    col = t['columns'][0]['id']
    row = t['rows'][0]['id']
    cell = f'{path}/rows/{row}/cells/{col}'
    column = f'{path}/columns/{col}'
    call(client, 'PUT', cell, 200, owner, {'value': '3,5'})
    call(client, 'PATCH', column, 200, owner, {'type': 'number'})
    current = call(client, 'GET', path, 200, owner)
    assert current['columns'][0]['type'] == 'number'
    assert current['rows'][0]['cells'][col] == 3.5
    call(client, 'PATCH', column, 422, owner, {'type': 'date'})
    current = call(client, 'GET', path, 200, owner)
    assert current['columns'][0]['type'] == 'number'
    assert current['rows'][0]['cells'][col] == 3.5
    call(client, 'PATCH', column, 200, owner, {'type': 'text'})
    assert call(client, 'GET', path, 200, owner)['rows'][0]['cells'][col] == '3.5'
    call(client, 'PATCH', column, 422, owner, {'type': 'select', 'options': []})
    call(client, 'PATCH', column, 200, owner, {'type': 'select', 'options': ['3.5', 'Other']})
    call(client, 'PATCH', column, 422, owner, {'options': ['Other']})
    call(client, 'PUT', cell, 200, owner, {'value': None})
    call(client, 'PATCH', column, 200, owner, {'type': 'date'})
    call(client, 'PUT', cell, 200, owner, {'value': '2026-12-22'})
