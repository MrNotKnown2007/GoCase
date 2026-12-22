"""Old local databases must retain cell data when the application is updated."""
import pytest
from sqlalchemy import create_engine, inspect

from db import upgrade_legacy_sqlite_cells


def legacy_database(path, column_table='table-a', row_id='row-a'):
    engine = create_engine(f'sqlite:///{path}')
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE table_rows (id TEXT PRIMARY KEY, table_id TEXT)')
        conn.exec_driver_sql('CREATE TABLE table_columns (id TEXT PRIMARY KEY, table_id TEXT)')
        conn.exec_driver_sql('CREATE TABLE table_cells (row_id TEXT, column_id TEXT, value JSON, PRIMARY KEY (row_id, column_id))')
        conn.exec_driver_sql("INSERT INTO table_rows VALUES ('row-a', 'table-a')")
        conn.exec_driver_sql("INSERT INTO table_columns VALUES ('column-a', ?)", (column_table,))
        conn.exec_driver_sql('INSERT INTO table_cells VALUES (?, ?, ?)', (row_id, 'column-a', '"Сохранённое значение"'))
    return engine


def test_legacy_cells_backfilled_without_losing_values(tmp_path):
    engine = legacy_database(tmp_path / 'old.db')
    try:
        with engine.begin() as conn:
            upgrade_legacy_sqlite_cells(conn)
            upgrade_legacy_sqlite_cells(conn)  # Restart is safe.
            assert conn.exec_driver_sql('SELECT row_id, column_id, value, table_id FROM table_cells').all() == [
                ('row-a', 'column-a', '"Сохранённое значение"', 'table-a')
            ]
            assert conn.exec_driver_sql('SELECT COUNT(*) FROM table_rows').scalar_one() == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize('column_table,row_id', [('table-b', 'row-a'), ('table-a', 'missing')])
def test_invalid_legacy_cells_are_not_silently_modified(tmp_path, column_table, row_id):
    engine = legacy_database(tmp_path / 'invalid.db', column_table, row_id)
    try:
        with engine.begin() as conn:
            with pytest.raises(RuntimeError, match='orphaned or cross-table'):
                upgrade_legacy_sqlite_cells(conn)
            assert 'table_id' not in {c['name'] for c in inspect(conn).get_columns('table_cells')}
            assert conn.exec_driver_sql('SELECT COUNT(*) FROM table_cells').scalar_one() == 1
    finally:
        engine.dispose()
