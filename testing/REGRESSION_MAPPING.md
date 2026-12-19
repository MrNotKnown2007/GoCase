# Соответствие существующих регрессионных тестов плану
Исходные 4 файла тестов не изменены. 35 собранных pytest-проверок (включая параметризованные) остаются дополнительной регрессией. Привязка ниже показывает смысловое пересечение, не равенство полным сценариям плана.

| Файл и функция | Идентификаторы плана, покрываемые полностью или частично |
|---|---|
| test_api.py / test_login_profile_logout_rotation | Б-01-П/Н, И-01-П/Н, И-02-П |
| test_api.py / test_refresh_after_restart_and_persistent_logout | И-01-Н |
| test_api.py / test_expired_access_and_refresh | Б-01-Н, И-01-Н |
| test_api.py / test_simultaneous_refresh | И-01-Н |
| test_api.py / test_password_change_invalidates_all_sessions | И-02-П/Н |
| test_api.py / test_workspace_crud_access_and_invitations | И-03-П/Н, И-04-П/Н, И-14-П/Н |
| test_api.py / test_pages_blocks_tables_and_cross_resource_access | И-05-П/Н, И-06-П/Н, И-08-П/Н, И-09-П/Н, И-10-П/Н, И-11-П/Н, И-14-П/Н |
| test_api.py / test_invalid_workspace | Б-03-Н, И-03-Н |
| test_api.py / test_validation_errors_and_statuses | И-02-Н, И-03-Н, И-08-Н, И-10-Н, И-11-Н |
| test_api.py / test_flutter_cors_and_logout_with_expired_access | И-01-Н (дополнительная проверка CORS) |
| test_files.py / test_attachment_lifecycle | И-17-Н, И-18-П/Н, И-13-П |
| test_files.py / test_media_and_cleanup | И-17-П, И-18-П |
| test_files.py / test_validation | И-17-Н |
| test_files.py / test_export_and_csv | И-18-П/Н; дополнительно CSV |
| test_files.py / test_editor_permissions_and_rollback | И-17-Н, И-18-П/Н |
| test_files.py / test_markdown_and_csv_validation | Б-18-П/Н |
| test_search.py / test_search_helpers_literal_unicode_and_lines | Б-12-П/Н |
| test_search.py / test_search_scope_content_navigation_pagination | И-12-П/Н |
| test_search.py / test_private_shared_personal_lists_and_revocation | И-13-П/Н, И-14-П/Н |
| test_search.py / test_trash_subtree_restore_and_access | И-13-П/Н |
| test_search.py / test_trash_expiry_and_private_subtree_guard | И-13-Н, И-14-Н |
| test_search.py / test_file_metadata_personal_lists_and_trash | И-13-П/Н |
| test_search.py / test_pending_invite_no_search_until_accepted | И-04-П/Н, И-12-Н |
| test_versions.py / test_versions_autosave_and_style | И-07-П, И-09-П/Н |
| test_versions.py / test_duplicate_deep_and_restore_files | И-06-П, И-07-П, И-18-П |
| test_versions.py / test_permissions_and_cross_page_version | И-06-Н, И-07-Н, И-09-Н, И-10-Н |
| test_versions.py / test_every_table_mutation_versions_and_validation | И-07-П, И-10-П/Н, И-11-П |
| test_versions.py / test_lazy_baseline_and_missing_blob_atomicity | И-06-Н, И-07-Н, И-17-Н |
| test_versions.py / test_style_schema_and_resets | Б-09-Н, И-09-П/Н, И-10-П/Н |

Новые test_plan_unit.py и test_plan_integration.py используют прямые идентификаторы B_XX_P/N и I_XX_P/N, что позволяет фильтровать pytest по сценарию и агрегировать результаты. Не складывайте число регрессий и количество плановых сценариев: у одного сценария бывает несколько проверок, а одна регрессия может пересекать несколько ФТ.
