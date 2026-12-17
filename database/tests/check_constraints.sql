-- Run only against the isolated PostgreSQL test database.
-- Fixtures and helper function are rolled back, including on failure.
\set ON_ERROR_STOP on
BEGIN;

CREATE FUNCTION pg_temp.expect_check(statement text, expected text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    actual text;
BEGIN
    BEGIN
        EXECUTE statement;
        RAISE EXCEPTION 'FAIL: % accepted invalid data', expected;
    EXCEPTION WHEN check_violation THEN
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
    owner_uuid uuid := gen_random_uuid();
    member_uuid uuid := gen_random_uuid();
    workspace_uuid uuid := gen_random_uuid();
    page_uuid uuid := gen_random_uuid();
    block_uuid uuid := gen_random_uuid();
    table_uuid uuid := gen_random_uuid();
    column_uuid uuid := gen_random_uuid();
    row_uuid uuid := gen_random_uuid();
BEGIN
    INSERT INTO "user" (id, email, hashed_password, is_active, is_superuser, is_verified)
    VALUES
        (owner_uuid, owner_uuid::text || '@example.invalid', 'test-only', false, false, false),
        (member_uuid, member_uuid::text || '@example.invalid', 'test-only', false, false, false);

    INSERT INTO workspaces (id, owner_id, name, description, created_at)
    VALUES (workspace_uuid, owner_uuid, 'CHECK test', '', now());

    INSERT INTO workspace_memberships (workspace_id, user_id, role, accepted)
    VALUES (workspace_uuid, member_uuid, 'editor', true);

    INSERT INTO pages (id, workspace_id, title, content, created_at, updated_at)
    VALUES (page_uuid, workspace_uuid, 'CHECK test', '', now(), now());

    INSERT INTO page_blocks (id, page_id, type, content, position)
    VALUES (block_uuid, page_uuid, 'table', '{}'::json, 0);

    INSERT INTO page_tables (id, block_id, name)
    VALUES (table_uuid, block_uuid, 'CHECK test');

    INSERT INTO table_columns (id, table_id, name, type, options, position)
    VALUES (column_uuid, table_uuid, 'Name', 'text', '[]'::json, 0);

    INSERT INTO table_rows (id, table_id, position)
    VALUES (row_uuid, table_uuid, 0);

    -- Every invalid update targets an existing, valid fixture.
    PERFORM pg_temp.expect_check(
        format('UPDATE workspace_memberships SET role = %L WHERE workspace_id = %L AND user_id = %L',
               'admin', workspace_uuid, member_uuid),
        'ck_workspace_memberships_role');

    PERFORM pg_temp.expect_check(
        format('UPDATE pages SET parent_id = id WHERE id = %L', page_uuid),
        'ck_pages_not_self_parent');

    PERFORM pg_temp.expect_check(
        format('UPDATE page_blocks SET type = %L WHERE id = %L', 'invalid', block_uuid),
        'ck_page_blocks_type');

    PERFORM pg_temp.expect_check(
        format('UPDATE page_blocks SET position = -1 WHERE id = %L', block_uuid),
        'ck_page_blocks_position');

    PERFORM pg_temp.expect_check(
        format('UPDATE table_columns SET type = %L WHERE id = %L', 'invalid', column_uuid),
        'ck_table_columns_type');

    PERFORM pg_temp.expect_check(
        format('UPDATE table_columns SET position = -1 WHERE id = %L', column_uuid),
        'ck_table_columns_position');

    PERFORM pg_temp.expect_check(
        format('UPDATE table_rows SET position = -1 WHERE id = %L', row_uuid),
        'ck_table_rows_position');

    RAISE NOTICE 'All 7 CHECK constraint tests passed.';
END;
$$;

ROLLBACK;
