# GoCase — поисковая система (Backend)

Основа: предоставленный архив `actual.zip`, миграция 0006. Архив содержит только добавленные и изменённые файлы. Секреты, test.db, .venv и файлы Flutter не включены.

## 1. Ветка и копирование

Из корня своего Git-репозитория (PowerShell / VS Code):

```powershell
git status
git switch develop
git pull origin develop
git switch -c feature/search-backend
```

Если есть незакоммиченные правки, сначала сохраните их. Распакуйте архив в корень проекта с сохранением структуры каталогов `BackEnd/` и `database/`. Замените существующие файлы из архива, если они совпадают с версией actual.zip. Если в develop появились изменения после этого архива, сравните дифф и объедините изменения вручную, не затирая работу коллег.

### Новые файлы
- `BackEnd/page_acl.py` — единое определение прав страницы, включая приватные ветки и прямые разрешения.
- `BackEnd/search_core.py` — сопоставление слов, извлечение текста JSON и сохранение личной активности.
- `BackEnd/search_api.py` — поиск, списки, корзина, восстановление, приватность и выдача доступа.
- `BackEnd/tests/test_search.py` — новые тесты.
- `BackEnd/smoke_search.py` — проверка работающего API через HTTP.
- `database/migrations/versions/0007_search_and_trash.py` — миграция после 0006.

### Изменённые файлы
- `BackEnd/main.py` — подключение поискового маршрутизатора.
- `BackEnd/db.py` — безопасное дополнение локальной SQLite-схемы без удаления существующей БД.
- `BackEnd/editor_models.py` — новые поля страниц, модели прав и активности.
- `BackEnd/editor_schemas.py` — схема изменения приватности.
- `BackEnd/editor_api.py` — единая проверка доступа, логическое удаление, запись посещений, фильтрация дерева и избранного.
- `BackEnd/.env.example` — параметр срока корзины (не заменяет ваш `.env`).
- `BackEnd/README.md` — описание новых API и правил.
- `database/migrations/env.py` — проверка старой baseline-схемы учитывает появление новых таблиц/полей.

`users.py`, авторизация, `compose.yaml`, Dockerfile, Flutter и старые миграции не меняются. ФТ-2.5 уже реализовано в `editor_api.py`: отправка, просмотр, принятие и отклонение приглашений. Новый тест проверяет, что поиск не выдаёт содержимое пространства до принятия приглашения.

## 2. Проверка pytest

```powershell
cd BackEnd
# Активируйте существующее виртуальное окружение, если оно используется:
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd ..
```

Тесты работают с отдельной временной SQLite, не затрагивая вашу базу. В подготовленной среде 23 теста прошли (16 старых + 7 новых). PostgreSQL необходимо проверить у себя.

## 3. Проверка PostgreSQL / Docker

Резервная копия (рекомендуется, если в БД есть нужные данные):

```powershell
docker compose up -d --wait db
docker compose exec db pg_dump -U gocase -d gocase -Fc -f /tmp/gocase-before-0007.dump
docker compose cp db:/tmp/gocase-before-0007.dump ./gocase-before-0007.dump
```

Храните дамп локально и не добавляйте его в Git. Затем:

```powershell
docker compose up --build -d --wait
docker compose ps
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec api python smoke_editor.py
docker compose exec api python smoke_search.py
```

Ожидается ревизия `0007 (head)` и отсутствие новых операций миграции. Не выполняйте `docker compose down -v`, не удаляйте `test.db`, не применяйте `alembic stamp head` вместо миграции. При ошибке посмотрите `docker compose logs api`.

## 4. Контракт для Frontend

Swagger: http://127.0.0.1:8000/docs (раздел `search`). Все запросы требуют авторизации.

- `GET /search?q=план&scope=title` — названия; `scope=content` — содержимое; `scope=all` — оба.
- `GET /documents?category=recent|favorites|private|shared|deleted` — один из списков (передаётся одно значение category). Можно добавить `q`, `workspace_id`, `limit`, `offset`.
- `POST /pages/{page_id}/restore` — восстановить удалённую страницу/поддерево.
- `PATCH /pages/{page_id}/privacy` — `{"is_private":true}`.
- `PUT /pages/{page_id}/shares` — `{"email":"reader@example.com","role":"reader"}`.
- `GET /pages/{page_id}/shares`, `DELETE /pages/{page_id}/shares/{user_id}` — управление прямыми разрешениями.
- `POST /files/{file_id}/visit`, `PUT/DELETE /files/{file_id}/favorite` — персональная активность существующих вложений.
- `GET /pages/{id}` и `GET /pages/{id}/blocks` — открыть найденную страницу; автоматически записывают посещение. При прямом доступе к странице не требуется доступ ко всему её пространству.
- ФТ-2.5: `POST /workspaces/{id}/invitations`, `GET /invitations`, `POST /invitations/{id}/accept`, `DELETE /invitations/{id}` уже существуют; клиенту нужно подключить принятие и отклонение и выбор роли.

Ответ поиска/списков: `{"items":[...],"total":1,"limit":30,"offset":0}`. У каждого элемента есть `kind`, `id`, `title`, `workspace_id`, `role`; для страницы — `page_id`, для файла — `file_id`, `page_id`, `block_id`. При поиске `matches` содержит найденные строки. Подробный формат в BackEnd/README.md.

## 5. Решения и границы

- Срок корзины выбран 30 суток, настраивается `TRASH_RETENTION_DAYS`; автоматического удаления старых записей нет. Удаление страницы теперь логическое, пространства — физическое. Старые физически удалённые страницы вернуть нельзя.
- Приватность отдельной страницы и прямые разрешения добавлены, чтобы выполнить сетап С10 и ФТ-6.4, не ограничиваясь приглашением во всё пространство. Владелец страницы — владелец пространства. Приватность распространяется на потомков, прямое разрешение — только на указанную страницу. Это базовая реализация ФТ-7.1, не совместное редактирование.
- Поиск ищет актуальные названия и содержимое страниц, JSON блоков, таблицы и имена вложений. Нет отдельного полнотекстового индекса/морфологии; при большом объёме данных потребуется оптимизация. Поддерживаются личные списки метаданных файлов и поиск вложений страницы в корзине. Загрузка, скачивание, физическое/отдельное удаление вложений, экспорт, история версий и WebSocket не входят в этот пакет.
- Flutter пока не изменён; полные аттестационные тесты через интерфейс не выполнены. PostgreSQL/Docker не запускались в среде подготовки; проверены pytest на SQLite и компиляция новой миграции для PostgreSQL.

## 6. Коммит

```powershell
git status
git diff --stat
git add BackEnd/main.py BackEnd/db.py BackEnd/editor_models.py BackEnd/editor_schemas.py BackEnd/editor_api.py BackEnd/page_acl.py BackEnd/search_core.py BackEnd/search_api.py BackEnd/tests/test_search.py BackEnd/smoke_search.py BackEnd/.env.example BackEnd/README.md database/migrations/env.py database/migrations/versions/0007_search_and_trash.py
git diff --cached --stat
git commit -m "feat: search, document collections and recoverable trash"
git push -u origin feature/search-backend
```

Файл этой инструкции можно оставить вне Git. Создайте Merge Request в develop после проверки с PostgreSQL. Не добавляйте `.env`, `.venv`, test.db или резервный дамп.
