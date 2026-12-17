# GoCase — Backend

## PostgreSQL и Docker Compose

Конфигурация Alembic и ревизии находятся в database/. Compose использует docker/backend.Dockerfile.

Запускайте команды из корня репозитория. Если `BackEnd/.env` уже настроен, используйте его. Для первого запуска в PowerShell:

```powershell
if (-not (Test-Path BackEnd/.env)) {
    $access = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $refresh = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    @("JWT_SECRET=$access", "JWT_REFRESH_SECRET=$refresh") | Set-Content BackEnd/.env -Encoding ascii
}
docker compose up --build -d --wait
```

Swagger доступен по адресу http://127.0.0.1:8000/docs. Проверка API и редактора:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
docker compose exec api python smoke_editor.py
```

Smoke-тест создаёт два тестовых аккаунта в локальной базе. Для просмотра таблиц выполните `docker compose exec db psql -U gocase -d gocase -c '\dt'`. Для диагностики доступны `docker compose ps` и `docker compose logs api db`.

PostgreSQL доступен API по имени `db` внутри сети Compose. Порт БД доступен внутри этой сети. Данные хранятся в томе `postgres_data` и сохраняются после `docker compose down`. Учётные данные PostgreSQL в `compose.yaml` предназначены для локальной разработки.

При запуске контейнер API выполняет `alembic upgrade head` перед запуском Uvicorn. Начальная ревизия `0001` создаёт 10 таблиц приложения в пустой базе; ревизия `0002` добавляет `auth_sessions`, `0003–0006` — ограничения, индексы и метаданные файлов, `0007` — приватность страниц, персональные списки и корзину. Аккаунты и страницы из SQLite потребуется перенести отдельно, если они нужны. При запуске Python без `DATABASE_URL` приложение продолжает использовать `create_all()` и `BackEnd/test.db`. Для PostgreSQL вне Compose выполните `python -m alembic -c database/alembic.ini upgrade head` до запуска API.

### Подключение Alembic к уже существующей PostgreSQL

Если PostgreSQL уже запускалась в GoCase до добавления Alembic, выполните эту процедуру один раз из корня репозитория. Сначала скопируйте резервную копию на свой компьютер:

```powershell
docker compose up -d --wait db
docker compose exec db pg_dump -U gocase -d gocase -Fc -f /tmp/gocase-before-alembic.dump
$backup = Join-Path $env:TEMP ("gocase-before-alembic-{0}.dump" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
docker compose cp db:/tmp/gocase-before-alembic.dump $backup
Get-Item $backup
```

После успешного копирования соберите новый образ и зарегистрируйте ревизию:

```powershell
docker compose build api
docker compose run --rm api alembic -x verify_baseline=true stamp 0001
docker compose up -d --wait
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec api python smoke_editor.py
```

Флаг `verify_baseline` сравнивает существующую схему с моделью ревизии `0001` (без `auth_sessions`). При обнаружении расхождений команда прерывается. Если проверка прошла, `stamp` записывает номер ревизии в `alembic_version` без повторного создания таблиц. Если возникла ошибка, остановитесь на этой команде и разберите её вывод. Для новой пустой базы достаточно обычного `docker compose up --build -d --wait`. Файл резервной копии храните локально. Откат `0001` удаляет таблицы приложения вместе с данными.


Серверная часть GoCase — веб-приложения для организации рабочих пространств, страниц, документов и таблиц.

На текущем этапе реализованы интеграция Flutter с FastAPI через Dio для авторизации и серверное API рабочих пространств, страниц, блоков и таблиц. Редактор подключён к Flutter; новые маршруты поиска и персональных списков требуют подключения на клиенте.

## Технологии

- Python (рекомендуется 3.11 или 3.12)
- FastAPI, Uvicorn
- FastAPI Users
- SQLAlchemy 2.0, asyncpg, PostgreSQL, Alembic; aiosqlite и SQLite
- Pydantic, python-dotenv
- JWT (access и refresh токены)
- Flutter + Dio — клиент API

## Реализованный функционал

- Проверка доступности API.
- Регистрация с email, паролем и необязательным именем пользователя.
- Валидация email и длины пароля (8–32 символа).
- Хеширование паролей перед сохранением в БД.
- Авторизация по email и паролю, выдача access и refresh токенов.
- Получение профиля авторизованного пользователя.
- Выход из аккаунта с отзывом всей сессии (access и refresh) в базе данных.
- API обновления access-токена, изменения профиля и пароля.
- CORS для локального Flutter Web.
- Интеграция регистрации, входа, получения профиля и выхода с Flutter через Dio.

- CRUD рабочих пространств и страниц, вложенность, избранное.
- Приглашения, роли владельца, редактора и читателя, проверка доступа на сервере.
- CRUD блоков и изменение порядка; таблицы со строками, столбцами и типизированными ячейками.

## Архитектура

```text
Flutter (Dart + Dio)
        | HTTP / REST API / JWT
        v
FastAPI + FastAPI Users
        | SQLAlchemy (async) + aiosqlite
        v
PostgreSQL / SQLite (test.db)
```

## Структура Backend

```text
BackEnd/
├── main.py           # FastAPI, маршруты, CORS, жизненный цикл
├── db.py             # Модели User и AuthSession, подключение и сессии БД
├── schemas.py        # Pydantic-схемы запросов и ответов
├── users.py          # Менеджер пользователей и JWT-авторизация
├── editor_models.py  # Модели рабочих пространств и редактора
├── editor_schemas.py # Схемы и валидация редактора
├── editor_api.py     # Маршруты и бизнес-логика редактора
├── smoke_editor.py   # Интеграционный smoke-тест
├── tests/            # Автоматические API-тесты
├── requirements-dev.txt # Зависимости тестов
├── README_EDITOR.md  # Подробный контракт API (если добавлен)
├── requirements.txt  # Зависимости Python
├── .env.example      # Шаблон переменных окружения
├── .env              # Локальные секреты (не добавляется в Git)
├── test.db           # Локальная БД (создаётся автоматически)
└── README.md
```

## Локальный запуск

### 1. Установка зависимостей

Из корня репозитория в PowerShell:

```powershell
cd BackEnd
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Если активация окружения заблокирована, используйте напрямую `.\.venv\Scripts\python.exe` вместо `python` в командах установки и запуска.

### 2. Настройка окружения

Создайте файл `.env` в папке `BackEnd` на основе `.env.example`. Необходимо задать две разные случайные строки длиной не менее 32 символов:

```dotenv
JWT_SECRET=
JWT_REFRESH_SECRET=
```

Для автоматического создания нового `.env` выполните:

```powershell
python -c "from pathlib import Path; import secrets; Path('.env').open('x', encoding='utf-8').write('JWT_SECRET='+secrets.token_hex(32)+'\nJWT_REFRESH_SECRET='+secrets.token_hex(32)+'\n')"
```

Если `.env` уже существует, команда не перезапишет его. Не публикуйте секреты в Git. При изменении ключей ранее выданные токены перестанут работать.

### 3. Запуск сервера

```powershell
python -m uvicorn main:app --reload --port 8000
```

- API: http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Проверка доступности: http://127.0.0.1:8000/health

Ответ `/health`:

```json
{"status": "ok", "service": "Gocase API"}
```

### 4. Запуск Flutter Web

Во втором терминале из корня репозитория:

```powershell
cd FrontEnd
flutter pub get
flutter run -d chrome --web-port=3000
```

Backend разрешает HTTP(S)-запросы с localhost и 127.0.0.1, включая порт 3000. Адрес API по умолчанию — `http://127.0.0.1:8000`. При необходимости его можно изменить через `--dart-define=API_BASE_URL=...`.

## API

| Метод | Эндпоинт | Назначение | Успешный статус |
| --- | --- | --- | --- |
| GET | `/health` | Проверка доступности API | 200 |
| POST | `/auth/register` | Регистрация | 201 |
| POST | `/auth/jwt/login` | Вход и выдача JWT | 200 |
| POST | `/auth/jwt/logout` | Выход | 204 |
| POST | `/auth/jwt/refresh` | Ротация access и refresh токенов | 200 |
| POST | `/auth/jwt/revoke` | Отзыв сессии по refresh-токену | 204 |
| GET | `/users/me` | Получение профиля | 200 |
| PATCH | `/users/me` | Изменение профиля | 200 |
| POST | `/users/change-password` | Изменение пароля | 200 |
| GET | `/authenticated-route` | Проверка защищённого маршрута | 200 |

Полный список маршрутов и схем доступен в Swagger UI.

### Регистрация

`POST /auth/register` — `application/json`:

```json
{
  "email": "test@example.com",
  "password": "TestPassword123",
  "full_name": "Test User"
}
```

### Авторизация

`POST /auth/jwt/login` — `application/x-www-form-urlencoded`:

```text
username=test@example.com&password=TestPassword123
```

Поле `username` содержит email пользователя. Пример ответа:

```json
{
  "access_token": "<access_token>",
  "refresh_token": "<refresh_token>",
  "token_type": "bearer"
}
```

Access-токен действует до 1 часа, refresh-токен — до окончания 30-дневной сессии. Для них используются разные секреты и JWT audience. Каждый вход создаёт независимую сессию. В `auth_sessions` хранятся UUID сессии, UUID пользователя, SHA-256 текущего refresh-токена, маркер хеша пароля и время окончания сессии. Сами токены не сохраняются в БД.

### Защищённые запросы

Для получения профиля, изменения данных, смены пароля и выхода передаётся заголовок:

```http
Authorization: Bearer <access_token>
```

### Обновление токена

`POST /auth/jwt/refresh` — `application/json`:

```json
{"refresh_token": "<refresh_token>"}
```

Возвращает новый access-токен, новый refresh-токен и тип `bearer`. Клиент заменяет оба токена. Предыдущий refresh-токен становится недействительным; повторный или просроченный refresh возвращает 401. Срок сессии не продлевается при ротации.

`POST /auth/jwt/logout` с Bearer access-токеном удаляет сессию и аннулирует все её access- и refresh-токены. Если access уже истёк, используйте `POST /auth/jwt/revoke` с JSON `{"refresh_token": "<refresh_token>"}`. Другие входы того же пользователя остаются активными. Изменение пароля прекращает все сессии пользователя. После применения ревизии `0002` необходимо заново войти в аккаунт: токены, выпущенные до внедрения серверных сессий, недействительны.

### Изменение пароля

`POST /users/change-password` — `application/json` и заголовок Authorization:

```json
{
  "current_password": "TestPassword123",
  "new_password": "NewPassword123"
}
```

## База данных

При запуске через Docker Compose используется PostgreSQL. При запуске Python без `DATABASE_URL` используется SQLite: файл `BackEnd/test.db` создаётся автоматически. Данные пользователей сохраняются между перезапусками.

Таблица `user` содержит поля `id` (UUID), `email`, `hashed_password`, `full_name`, `is_active`, `is_superuser`, `is_verified`.

SQLAlchemy `create_all()` не изменяет существующие таблицы. Если старая тестовая БД не содержит `full_name` и регистрация возвращает ошибку `no such column: user.full_name`, остановите сервер и, только если допустимо начать с пустой БД, переименуйте файл:

```powershell
Rename-Item test.db test.db.bak
```

После запуска будет создана новая база. Старые аккаунты останутся в резервной копии, но не будут доступны в новой базе. Для сохранения действующих данных нужна миграция схемы.

## Модель данных

- `workspaces`: название, описание, владелец, дата создания.
- `workspace_memberships`: участник, роль reader/editor, принятие приглашения. Роль owner определяется владельцем пространства.
- `pages`: пространство, родительская страница или null, заголовок, текст, даты.
- `page_favorites`: персональные отметки страниц.
- `page_blocks`: тип блока, JSON-содержимое, позиция в странице.
- `page_tables`: таблица, связанная с одним блоком типа table.
- `table_columns`: название, тип, варианты для select, позиция.
- `table_rows`: строки и позиции.
- `table_cells`: значение для пары идентификаторов строки и столбца. Отсутствие записи означает пустую ячейку.

UUID задаются на сервере. Удаление страницы помещает её и активных потомков в корзину, сохраняя блоки и таблицы. Удаление рабочего пространства, блока, таблицы или строки/столбца остаётся физическим. Flutter должен запрашивать подтверждение удаления.

## API

Все пути ниже требуют `Authorization: Bearer <access_token>`. 401 — без авторизации; 404 — ресурс отсутствует или пространство недоступно; 403 — участнику не хватает роли; 422 — ошибка входных данных. POST создания возвращает 201, DELETE обычно 204.

| Метод | Путь | Тело / назначение |
|---|---|---|
| POST | /workspaces | `{"name":"Team","description":"Notes"}` |
| GET | /workspaces | Мои и доступные пространства, поле role |
| GET/PATCH/DELETE | /workspaces/{workspace_id} | PATCH name/description; изменение и удаление только владельцу |
| POST | /workspaces/{workspace_id}/invitations | `{"email":"member@example.com","role":"reader"}` |
| GET | /invitations | Входящие приглашения |
| POST | /invitations/{workspace_id}/accept | Принять |
| DELETE | /invitations/{workspace_id} | Отклонить непринятое |
| GET | /workspaces/{workspace_id}/members | Участники |
| PATCH/DELETE | /workspaces/{workspace_id}/members/{user_id} | PATCH `{"role":"editor"}`; только владелец |
| POST | /workspaces/{workspace_id}/pages | `{"title":"New page","parent_id":null,"content":""}` |
| GET | /workspaces/{workspace_id}/pages | Плоский список; Flutter строит дерево по parent_id |
| GET/PATCH/DELETE | /pages/{page_id} | PATCH title/content |
| PATCH | /pages/{page_id}/move | `{"parent_id":null}` или UUID родителя в том же пространстве |
| PUT/DELETE | /pages/{page_id}/favorite | Добавить / убрать |
| GET | /favorites | Мои доступные избранные страницы |
| GET/POST | /pages/{page_id}/blocks | POST `{"type":"text","content":{"text":"Hello"}}` |
| PATCH/DELETE | /blocks/{block_id} | PATCH `{"content":{"text":"Edited"}}` (замена JSON целиком) |
| PUT | /pages/{page_id}/blocks/order | `{"block_ids":["uuid1","uuid2"]}` — все ID страницы в новом порядке |
| POST | /pages/{page_id}/tables | Создаёт таблицу и блок table; см. пример ниже |
| GET/PATCH/DELETE | /tables/{table_id} | GET структура и значения; PATCH `{"name":"Tasks"}` |
| POST | /tables/{table_id}/columns | `{"name":"Title","type":"text"}` |
| PATCH/DELETE | /tables/{table_id}/columns/{column_id} | PATCH `{"name":"New title"}` |
| POST | /tables/{table_id}/rows | Создаёт пустую строку |
| DELETE | /tables/{table_id}/rows/{row_id} | Удаляет строку |
| PUT | /tables/{table_id}/rows/{row_id}/cells/{column_id} | `{"value":42}`; null очищает |

Пример POST `/pages/{page_id}/tables`:

```json
{
  "name": "Задачи",
  "row_count": 2,
  "columns": [
    {"name": "Название", "type": "text"},
    {"name": "Оценка", "type": "number"},
    {"name": "Срок", "type": "date"},
    {"name": "Статус", "type": "select", "options": ["Новая", "Готово"]}
  ]
}
```

GET таблицы возвращает `id`, `block_id`, `name`, `columns` (массив объектов с id/name/type/options/position), `rows` (массив объектов с id/position/cells). `cells` — словарь, ключи UUID столбцов, значения JSON. `date` принимает строку YYYY-MM-DD, `number` — JSON число (не строку и не boolean), `select` — ровно один из вариантов, `text` — строку. GET блоков возвращает `table_id` для table. Для остальных блоков `table_id: null`.

Типы блоков: text, heading, list, subpage, quote, divider, link, image, video, audio, code, file, bookmark, table (последний создаётся через /tables). `content` — свободный JSON-объект. Например цвет хранить как `{"text":"Пример","color":"#333333","background_color":"#ffffff"}`. Формат JSON конкретных типов нужно согласовать с frontend. Страница также имеет независимое поле `content` для простого текстового редактора; Flutter должен выбрать один источник отображения или определить правила их совместного использования.

## Проверка интеграции

Вручную проверены запуск клиента и сервера, соединение через Dio, регистрация, автоматический вход, получение профиля, выход, повторный вход, негативные сценарии и сохранение аккаунта после перезапуска.

Ожидаемая последовательность запросов при регистрации через Flutter:

```text
POST /auth/register   201 Created
POST /auth/jwt/login  200 OK
GET /users/me         200 OK
```

При некорректных данных ожидаются ответы 4xx или клиентская ошибка валидации, а не 500.

### Проверка нового API

При запущенном backend в отдельном терминале PowerShell из `BackEnd`:

```powershell
.\.venv\Scripts\Activate.ps1
python smoke_editor.py
```

Скрипт создаёт два тестовых аккаунта, проверяет JWT, приглашения, роли, страницы, блоки, таблицы и негативные сценарии. В конце удаляет тестовое пространство, но оставляет аккаунты. Запускать только на локальной тестовой БД.

Ожидаемый итог:

```text
All checks passed. Two test accounts remain in the local database.
```

Smoke-тест проверяет API редактора и жизненный цикл токенов. Ответы 400, 401, 403, 404 и 422 в строках PASS ожидаемы. Сохранение новых объектов после перезапуска и интеграция редактора с Flutter требуют отдельных проверок.

### Рекомендации фронтендеру

В Swagger нажмите Authorize и введите email в username и пароль. В Dio используйте `ApiService.authorizedRequest` для защищённых запросов редактора: он передаёт Bearer access-токен и обновляет пару токенов при 401. После входа загрузите GET /workspaces, затем GET /workspaces/{workspace_id}/pages. Постройте дерево по parent_id; для выбранной страницы загрузите блоки и при необходимости таблицы по table_id. Используйте UUID из ответов сервера. После изменения роли или удаления участника обновляйте список доступных ресурсов. Обрабатывайте 401, 403, 404 и 422; не считайте скрытие кнопок заменой серверной проверки доступа.

## Ограничения текущей версии

- Для локальной разработки доступны PostgreSQL через Docker Compose и SQLite при запуске Python. Схемой PostgreSQL управляет Alembic.
- Токены хранятся в памяти Flutter. `ApiService.authorizedRequest` автоматически обновляет оба токена при 401 и повторяет запрос не более одного раза. После перезагрузки страницы требуется вход.
- Состояние сессий хранится в БД и сохраняется при перезапуске API. При отсутствии сети клиент очищает токены локально, но серверный отзыв не может быть подтверждён.
- API изменения профиля и пароля есть, но соответствующие формы Flutter пока не интегрированы.
- Маршруты восстановления пароля и подтверждения email подключены, но отправка писем не настроена.
- API редактора подключён к Flutter; новые функции поиска, корзины и персональных списков необходимо подключить на клиенте. Подтверждение удаления, построение дерева, гиперссылки на вложенные страницы и автосохранение реализуются клиентом.
- Один владелец пространства; индивидуальные права страниц, публичные ссылки, передача владения и email-уведомления не реализованы.
- Нет истории версий, дублирования страниц, загрузки бинарных файлов, CSV/Markdown и совместного/офлайн-редактирования. Поиск по содержимому, списки документов и корзина реализованы на backend. Блоки файлов содержат только JSON.
- Нет межпространственного переноса, изменения типа столбца, пагинации и полной защиты от конфликтов параллельных запросов.
- HTTP и локальная конфигурация CORS предназначены для разработки, не для production.

## Правила работы с Git

Не добавляйте в репозиторий `.env`, `.venv/`, `__pycache__/`, `*.pyc`, `*.db`, `*.db.bak`, `*.db.*.bak` и служебные файлы SQLite (`*.db-wal`, `*.db-shm`, `*.db-journal`). Шаблон `.env.example` и `requirements.txt` должны храниться в Git.

## Следующие этапы

- Подключение рабочих пространств, страниц, блоков и таблиц к Flutter через Dio и совместное тестирование.
- Добавлять миграции Alembic при изменении схемы PostgreSQL с сохранением контракта API.
- Дальнейшие функции реализуются по спецификации требований GoCase.


## Автоматические API-тесты

Из `BackEnd` в активном Python-окружении:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Тесты запускают реальное FastAPI-приложение с временной SQLite и собственными ключами, не используют рабочую БД и не требуют запущенного Uvicorn. Проверяются login/logout, ротация и срок действия токенов, независимые сессии, смена пароля, повторный запуск приложения, одновременный refresh, CRUD, приглашения, роли, изоляция чужих ресурсов и HTTP-коды 400/401/403/404/409/422.

Для проверки запущенного API с PostgreSQL выполните `docker compose exec api python smoke_editor.py` из корня проекта. Smoke-тест проверяет также ротацию и отзыв токенов; два тестовых аккаунта остаются в БД.

## Поиск и списки документов (ФТ-6.1–6.5)

Все маршруты требуют Bearer access token. Поиск фильтрует доступ на уровне страниц перед чтением их содержимого. Непринятое приглашение не предоставляет доступ. Результаты содержат UUID для открытия страницы, рабочего пространства или вложения.

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/search?q=план&scope=title` | Поиск по названиям доступных страниц, пространств и имён вложений |
| GET | `/search?q=альфа&scope=content&workspace_id=<UUID>` | Поиск по содержимому в заданном пространстве |
| GET | `/search?q=план&scope=all` | Поиск по названиям и содержимому (all по умолчанию) |
| GET | `/documents?category=recent` | Недавно открытые документы |
| GET | `/documents?category=favorites` | Избранные страницы и метаданные вложений |
| GET | `/documents?category=private` | Документы, доступные только владельцу |
| GET | `/documents?category=shared` | Страницы, доступные через участие или индивидуальное разрешение |
| GET | `/documents?category=deleted&q=черновик` | Поиск среди недавно удалённых документов |
| POST | `/pages/{page_id}/restore` | Восстановление группы удалённых страниц |
| PATCH | `/pages/{page_id}/privacy` | `{"is_private":true}`; владелец рабочего пространства |
| PUT | `/pages/{page_id}/shares` | `{"email":"member@example.com","role":"reader"}`; назначить/изменить доступ к одной странице |
| GET | `/pages/{page_id}/shares` | Перечень прямых разрешений; владелец |
| DELETE | `/pages/{page_id}/shares/{user_id}` | Отозвать прямое разрешение; владелец |
| POST | `/files/{file_id}/visit` | Записать факт открытия существующего вложения |
| PUT/DELETE | `/files/{file_id}/favorite` | Добавить/убрать вложение из избранного |

`/search` и `/documents` поддерживают `workspace_id` (необязательно), `limit` (1–100, по умолчанию 30), `offset` (0 и выше). В `/documents` можно передать необязательный `q`. В `/search` непустой запрос обязателен, максимум 200 символов. Слова запроса должны присутствовать в документе; регистр не учитывается (в том числе кириллица). Символы `%` и `_` ищутся буквально. Внутри страницы поиск охватывает `pages.content`, JSON-значения блоков, названия таблиц/столбцов, значения ячеек и имена вложений. Возвращаются совпавшие строки и идентификаторы источников. Поиск по содержимому пространства также учитывает его описание. Пустая выдача — HTTP 200 и `items: []`.

Формат выдачи (UUID ниже условные):

```json
{
  "items": [
    {
      "kind": "page",
      "id": "<page_id>",
      "page_id": "<page_id>",
      "workspace_id": "<workspace_id>",
      "workspace_name": "Проект",
      "parent_id": null,
      "title": "План",
      "role": "editor",
      "is_private": false,
      "updated_at": "2026-12-14T12:00:00Z",
      "deleted_at": null,
      "matches": [
        {"field": "block", "line": 1, "text": "План проекта", "block_id": "<block_id>"}
      ]
    }
  ],
  "total": 1,
  "limit": 30,
  "offset": 0
}
```

`kind=workspace`: открыть по `workspace_id`. `kind=page`: открыть по `page_id` (`GET /pages/{page_id}` и `GET /pages/{page_id}/blocks`). `kind=file`: содержит `file_id`, `page_id`, `block_id`, имя, MIME и размер; сейчас можно перейти к блоку/странице, а скачивание подключается файловой подсистемой позже. `matches` присутствует при поиске с запросом. Для `recent` дополнительно возвращается `opened_at`. `total` — число результатов до пагинации.

### Приватность, прямой доступ и списки

- Владелец пространства остаётся владельцем страниц. Участник с принятой ролью имеет доступ к обычным страницам пространства.
- `is_private=true` скрывает страницу и её потомков от обычных участников. Прямое разрешение `page_grants` даёт доступ только к указанной странице, не к другим страницам, даже если получатель не участник пространства. Прямое разрешение может предоставлять роль reader/editor; для обычной страницы действует более широкая из доступных ролей. Владелец управляет приватностью и прямыми разрешениями. Изменение и перемещение иерархии не должны раскрывать приватную ветку; операции над поддеревом требуют необходимых прав на все его активные страницы.
- `GET /workspaces/{id}` по-прежнему требует участия/владения. При прямом доступе можно открыть страницу по её ID; `GET /workspaces/{id}/pages` выдаёт только доступные страницы. Недоступные родительские ID не показываются в списках. Владелец страницы в этой модели — владелец её пространства, отдельного автора-владельца нет.
- `private` — страницы владельца, недоступные другим участникам (приватные ветки или личное пространство без принятых участников и без прямого разрешения на соответствующую страницу). `shared` — доступные страницы, принадлежащие другим владельцам. При отзыве прямого доступа или исключении участника поисковая выдача и списки пересчитываются по актуальным правам; индивидуальные разрешения независимы от участия в пространстве.
- Недавнее открытие страницы автоматически записывается при `GET /pages/{id}` и `GET /pages/{id}/blocks` (текущий Flutter использует второй маршрут). Избранное страницы уже поддерживается `PUT/DELETE /pages/{id}/favorite`. Списки персональные и сохраняются в БД между сессиями. Для вложения факт открытия можно записать через `/files/{id}/visit`.

### Корзина и миграция 0007

`DELETE /pages/{id}` теперь логический: устанавливаются `deleted_at` и `deletion_batch_id` для страницы и активных потомков. Блоки, таблицы и метаданные файлов сохраняются. Удалённые документы не видны в обычном поиске, дереве, списках и маршрутах редактора. Корзина доступна владельцам и редакторам только в пределах актуальных прав, не читателям. Восстановление любой страницы группы восстанавливает всю группу; отдельно удалённые ранее поддеревья остаются в корзине. При необходимости сначала восстанавливается родительская страница.

`TRASH_RETENTION_DAYS=30` — выбранный срок отображения/восстановления из корзины; его можно поменять в `.env` на положительное целое число. Старые записи остаются в БД, автоматическая физическая очистка не входит в эту реализацию. Страницы, физически удалённые до миграции, восстановить нельзя. Удаление рабочего пространства остаётся физическим и уничтожает также его корзину. Отдельное удаление/восстановление бинарных вложений должно быть согласовано с файловой подсистемой; вложения удалённой страницы уже отображаются в корзине по метаданным.

Миграция `0007_search_and_trash.py` добавляет поля `pages.is_private`, `pages.deleted_at`, `pages.deletion_batch_id`, таблицы `page_grants`, `page_visits`, `file_activity` и индексы. Существующие страницы остаются обычными и активными, старые данные сохраняются. SQLite в режиме локальной разработки добавляет эти поля при старте; миграции PostgreSQL не заменяются `create_all()`.

Поиск использует актуальные данные без задержки индексации. В этой версии поиск выполняет буквальное сопоставление строк в доступных документах; отдельного полнотекстового индекса PostgreSQL/морфологии/поиска внутри PDF и бинарных файлов нет. При росте объёма данных следует добавить полноценную индексацию с сохранением фильтрации ACL и проверок совпадения. Индексы миграции ускоряют выборку прав, активности и корзины, но не являются полнотекстовым индексом.

### Проверка поиска

```powershell
cd BackEnd
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd ..
docker compose up --build -d --wait
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec api python smoke_editor.py
docker compose exec api python smoke_search.py
```

`tests/test_search.py` содержит блочную проверку сопоставления текста и интеграционные проверки поиска, списков, приглашений, приватности, восстановления и метаданных файлов. `smoke_search.py` предназначен для локального работающего API: создаёт три тестовые учётные записи и удаляет свои тестовые пространства в конце. Не запускать на рабочей/боевой базе.
