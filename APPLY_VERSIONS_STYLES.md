# GoCase — установка этапов 2 и 3

Пакет подготовлен по project.zip. Этап 1 с файлами, Markdown и CSV уже присутствует, его переустанавливать не надо. Flutter, Dockerfile, compose.yaml, зависимости и секреты не изменены.

## Применение в текущей ветке

Работайте из корня GoCase (PowerShell). Убедитесь, что это та ветка, в которой уже находится первый этап.

```powershell
git branch --show-current
git status
```

Храните резервную копию БД и файлового тома перед миграцией, если в них есть ценные данные. Если файлы проекта изменены после project.zip, сравните их с пакетом перед заменой.

Скачайте архив GoCase_stage2_3.zip, распакуйте в корень проекта с заменой перечисленных файлов.

```powershell
Expand-Archive -LiteralPath "$HOME\Downloads\GoCase_stage2_3.zip" -DestinationPath . -Force
git status --short
git diff --stat
```

Новые файлы:

- BackEnd/page_history.py — снимки, создание версий, копирование состава страницы.
- BackEnd/versions_api.py — API дублирования и истории.
- BackEnd/smoke_versions.py — проверка запущенного сервера.
- BackEnd/tests/test_versions.py — новые тесты.
- database/migrations/versions/0008_page_versions_and_appearance.py — миграция.
- APPLY_VERSIONS_STYLES.md — эта инструкция.

Обновляются BackEnd/db.py, editor_models.py, editor_schemas.py, editor_api.py, files_api.py, export_api.py, main.py, tests/test_files.py, README.md, database/migrations/env.py. Тесты первого этапа учитывают, что исторические вложения сохраняются для восстановления; после физического удаления пространства байты удаляются.

## Проверка Docker

Запустите Docker Desktop. Из корня:

```powershell
docker compose up --build -d --wait
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec api python smoke_editor.py
docker compose exec api python smoke_search.py
docker compose exec api python smoke_files.py
docker compose exec api python smoke_versions.py
```

Ожидается 0008 (head), No new upgrade operations detected и успешное завершение четырёх smoke-тестов. При ошибке смотрите docker compose logs --tail=100 api db. Не используйте docker compose down -v: эта команда удалит тома. Прогоны smoke создают тестовые учётные записи, рабочие пространства удаляются в конце. Не запускайте на боевой БД.

Полный набор тестов локально из корня:

```powershell
cd BackEnd
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd ..
```

Используйте активное виртуальное окружение Backend. Ожидается 35 пройденных тестов в составе архива. Тестовая SQLite создаётся отдельно.

## Контракт для Frontend (Dio)

Все маршруты требуют Bearer access token. Используйте существующий ApiService.authorizedRequest и актуальные UUID.

### Копирование и история (ФТ-3.7–3.10)

- POST /pages/{page_id}/duplicate, тело {"title":"Копия"} или без тела. Ответ 201 — объект страницы; получите ID, перечитайте список и откройте отдельный редактор. Дочерние страницы, избранное и прямые разрешения не копируются. Оригинал и копия независимы.
- GET /pages/{page_id}/versions?limit=50&offset=0 — массив метаданных {id,page_id,number,author_id,created_at,action}, новые сначала.
- GET /pages/{page_id}/versions/{version_id} — те же метаданные и snapshot {title,content,blocks}. Элемент blocks содержит id,type,position,content; для таблицы дополнительно table {id,name,appearance,columns,rows}, для вложения — file {id,original_name,mime_type,size_bytes,url}.
- POST /pages/{page_id}/versions/{version_id}/restore без тела — ответ {page,version}. Перезагрузите страницу, блоки и таблицы, потому что ID содержимого меняются. Родитель, доступ и ID самой страницы остаются.
- GET /pages/{page_id}/versions/{version_id}/files/{file_id}/content — защищённое скачивание байтов из конкретной версии, также поддерживается download=true.

История создаётся автоматически на сервере после фактического изменения содержимого, включая загрузку и удаление вложений, изменение порядка и стилей, CRUD таблиц и CSV-импорт. Не нужно делать дополнительный HTTP-запрос для сохранения версии. Первая версия старой страницы создаётся до первой правки либо при первом открытии истории. Правки, сделанные до введения истории, неизвестны. Восстановление добавляет новую версию. История хранится без автоматического удаления; учитывайте место для резервных копий. Отображение нескольких панелей остаётся задачей интерфейса.

### Оформление блоков (ФТ-4.4)

POST /pages/{page_id}/blocks

```json
{"type":"text","content":{"text":"Текст","style":{"text_color":"#FF0000","background_color":"#FFFF00"}}}
```

PATCH /blocks/{block_id}

```json
{"style":{"text_color":"#112233"}}
```

При изменении отдельного цвета остальные остаются. null сбрасывает конкретный цвет, пустой style — весь стиль. При PATCH с content без style прежний стиль сохраняется, поэтому автосохранение текста совместимо с предыдущим клиентом. Если клиент отправляет content.style явно, передаётся полный стиль. При чтении GET /pages/{page_id}/blocks цвет хранится в content.style. Формат цвета #RRGGBB. Если цвета отсутствуют, используйте тему приложения.

### Оформление таблиц (ФТ-5.3)

PATCH /tables/{table_id}

```json
{"appearance":{"density":"compact","striped":true,"show_borders":true,"header_background_color":"#E5E7EB","background_color":"#FFFFFF","text_color":"#111827","border_color":"#CBD5E1"}}
```

density = compact | normal | comfortable. Цвета необязательны, null сбрасывает цвет. striped и show_borders — boolean. Пустое appearance сбрасывает оформление; неуказанные поля при непустом PATCH сохраняются. GET /tables/{table_id} возвращает appearance. PATCH с {"name":"Название"} продолжает работать. Передавать appearance можно и при создании таблицы.

Flutter должен преобразовать эти настройки в визуальные свойства. Автосохранение использует текущие HTTP-маршруты: отправляйте изменения после паузы во вводе, подтверждайте их сохранение после успешного ответа, сохраняйте введённый текст до подтверждения. Проверку поведения UI при сбое сети проводите отдельно.

### Права и ошибки

- 401 — без авторизации; 403 — роль запрещает изменение; 404 — ресурс или версия недоступны/не существуют.
- 422 — неверный формат данных, цвета или настройки.
- 409 — конфликт либо невозможно скопировать отсутствующий бинарный файл.
- 507 — ошибка места или записи в файловое хранилище.

Копирование приватной ветки разрешено только владельцу пространства. История подчиняется текущим правам на страницу. Восстановление содержимого не меняет права, иерархию или признак приватности. Исторический файл не раскрывает физический путь. Удаление активного файла оставляет байты для восстановления истории; после удаления пространства его версии и файлы удаляются.

## Коммит

После проверки, оставаясь в текущей ветке:

```powershell
git add BackEnd/ database/migrations/ APPLY_VERSIONS_STYLES.md
git diff --cached --stat
git commit -m "feat: add page versions duplication and editor appearance"
git push
```

Если ветка ещё не опубликована, используйте git push -u origin <имя-текущей-ветки>.

Открывается один Pull Request в develop после согласования команды. ФТ-7.4–7.7 (совместное редактирование, доставка изменений, конфликты, офлайн-синхронизация) остаются вне этого пакета.
