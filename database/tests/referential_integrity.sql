-- Execute on an isolated PostgreSQL database at revision 0004.
\set ON_ERROR_STOP on
BEGIN;
CREATE FUNCTION pg_temp.expect_fk(statement text, expected text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE actual text;
BEGIN
    BEGIN
        EXECUTE statement;
        RAISE EXCEPTION 'FAIL: % accepted invalid data', expected;
    EXCEPTION WHEN foreign_key_violation THEN
        GET STACKED DIAGNOSTICS actual = CONSTRAINT_NAME;
        IF actual IS DISTINCT FROM expected THEN
            RAISE EXCEPTION 'FAIL: expected %, got %', expected, actual;
        END IF;
        RAISE NOTICE 'PASS: %', expected;
    END;
END;
$$;

DO $$
DECLARE
    u uuid := gen_random_uuid();
    w1 uuid := gen_random_uuid();
    w2 uuid := gen_random_uuid();
    p1 uuid := gen_random_uuid();
    p2 uuid := gen_random_uuid();
    child uuid := gen_random_uuid();
    b1 uuid := gen_random_uuid();
    b2 uuid := gen_random_uuid();
    t1 uuid := gen_random_uuid();
    t2 uuid := gen_random_uuid();
    r1 uuid := gen_random_uuid();
    c1 uuid := gen_random_uuid();
    c2 uuid := gen_random_uuid();
BEGIN
    INSERT INTO "user" (id, email, hashed_password, is_active, is_superuser, is_verified)
    VALUES (u, u::text || '@example.invalid', 'test-only', false, false, false);
    INSERT INTO workspaces (id, owner_id, name, description, created_at)
    VALUES (w1, u, 'A', '', now()), (w2, u, 'B', '', now());
    INSERT INTO pages (id, workspace_id, parent_id, title, content, created_at, updated_at)
    VALUES (p1, w1, NULL, 'Parent A', '', now(), now()),
           (p2, w2, NULL, 'Parent B', '', now(), now());
    INSERT INTO pages (id, workspace_id, parent_id, title, content, created_at, updated_at)
    VALUES (child, w1, p1, 'Child A', '', now(), now());

    PERFORM pg_temp.expect_fk(
        format('UPDATE pages SET parent_id = %L WHERE id = %L', p2, child),
        'fk_pages_parent_workspace');

    INSERT INTO page_blocks (id, page_id, type, content, position)
    VALUES (b1, child, 'table', '{}'::json, 0), (b2, p2, 'table', '{}'::json, 0);
    INSERT INTO page_tables (id, block_id, name)
    VALUES (t1, b1, 'Table A'), (t2, b2, 'Table B');
    INSERT INTO table_rows (id, table_id, position) VALUES (r1, t1, 0);
    INSERT INTO table_columns (id, table_id, name, type, options, position)
    VALUES (c1, t1, 'Name', 'text', '[]'::json, 0),
           (c2, t2, 'Name', 'text', '[]'::json, 0);

    PERFORM pg_temp.expect_fk(
        format('INSERT INTO table_cells (row_id, column_id, table_id, value) VALUES (%L, %L, %L, %L::json)',
               r1, c2, t2, '"wrong row"'),
        'fk_table_cells_row_table');
    PERFORM pg_temp.expect_fk(
        format('INSERT INTO table_cells (row_id, column_id, table_id, value) VALUES (%L, %L, %L, %L::json)',
               r1, c2, t1, '"wrong column"'),
        'fk_table_cells_column_table');

    INSERT INTO table_cells (row_id, column_id, table_id, value)
    VALUES (r1, c1, t1, '"valid"'::json);
    RAISE NOTICE 'PASS: valid parent and cell accepted';

    DELETE FROM pages WHERE id = p1;
    IF EXISTS (SELECT 1 FROM pages WHERE id = child)
       OR EXISTS (SELECT 1 FROM page_tables WHERE id = t1)
       OR EXISTS (SELECT 1 FROM table_cells WHERE row_id = r1)
       OR EXISTS (SELECT 1 FROM table_columns WHERE id = c1)
       OR EXISTS (SELECT 1 FROM table_rows WHERE id = r1)
       OR EXISTS (SELECT 1 FROM page_blocks WHERE id = b1)
       OR NOT EXISTS (SELECT 1 FROM page_tables WHERE id = t2) THEN
        RAISE EXCEPTION 'FAIL: cascade integrity';
    END IF;
    RAISE NOTICE 'PASS: cascade deletion preserves unrelated table';
    RAISE NOTICE 'All 5 referential integrity tests passed.';
END;
$$;
ROLLBACK;
