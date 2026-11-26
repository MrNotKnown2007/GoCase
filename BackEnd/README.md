# GoCase — Backend

Серверная часть GoCase — веб-приложения для организации рабочих пространств, страниц, документов и таблиц.

На текущем этапе реализована интеграция клиентской части Flutter с сервером FastAPI через Dio и базовая система пользовательских аккаунтов.

## Технологии

- Python (рекомендуется 3.11 или 3.12)
- FastAPI, Uvicorn
- FastAPI Users
- SQLAlchemy 2.0, aiosqlite, SQLite
- Pydantic, python-dotenv
- JWT (access и refresh токены)
- Flutter + Dio — клиент API

## Реализованный функционал

- Проверка доступности API.
- Регистрация с email, паролем и необязательным именем пользователя.
- Валидация email и минимальной длины пароля (8 символов).
- Хеширование паролей перед сохранением в БД.
- Авторизация по email и паролю, выдача access и refresh токенов.
- Получение профиля авторизованного пользователя.
- Выход из аккаунта с отзывом access-токена в памяти сервера.
- API обновления access-токена, изменения профиля и пароля.
- CORS для локального Flutter Web.
- Интеграция регистрации, входа, получения профиля и выхода с Flutter через Dio.

## Архитектура

```text
Flutter (Dart + Dio)
        | HTTP / REST API / JWT
        v
FastAPI + FastAPI Users
        | SQLAlchemy (async) + aiosqlite
        v
SQLite (test.db)
```

## Структура Backend

```text
BackEnd/
├── main.py           # FastAPI, маршруты, CORS, жизненный цикл
├── db.py             # Модель User, подключение и сессии БД
├── schemas.py        # Pydantic-схемы запросов и ответов
├── users.py          # Менеджер пользователей и JWT-авторизация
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

Backend разрешает запросы с `http://localhost:3000` и `http://127.0.0.1:3000`. Адрес API по умолчанию — `http://127.0.0.1:8000`. При необходимости его можно изменить через `--dart-define=API_BASE_URL=...`.

## API

| Метод | Эндпоинт | Назначение | Успешный статус |
| --- | --- | --- | --- |
| GET | `/health` | Проверка доступности API | 200 |
| POST | `/auth/register` | Регистрация | 201 |
| POST | `/auth/jwt/login` | Вход и выдача JWT | 200 |
| POST | `/auth/jwt/logout` | Выход | 204 |
| POST | `/auth/jwt/refresh` | Обновление access-токена | 200 |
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

Access-токен действует 1 час, refresh-токен — 30 дней. Для них используются разные секреты и JWT audience.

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

Возвращает новый access-токен и тип `bearer`.

### Изменение пароля

`POST /users/change-password` — `application/json` и заголовок Authorization:

```json
{
  "current_password": "TestPassword123",
  "new_password": "NewPassword123"
}
```

## База данных

На текущем этапе используется SQLite. Файл `BackEnd/test.db` создаётся автоматически при запуске сервера. Данные пользователей сохраняются между перезапусками.

Таблица `user` содержит поля `id` (UUID), `email`, `hashed_password`, `full_name`, `is_active`, `is_superuser`, `is_verified`.

SQLAlchemy `create_all()` не изменяет существующие таблицы. Если старая тестовая БД не содержит `full_name` и регистрация возвращает ошибку `no such column: user.full_name`, остановите сервер и, только если допустимо начать с пустой БД, переименуйте файл:

```powershell
Rename-Item test.db test.db.bak
```

После запуска будет создана новая база. Старые аккаунты останутся в резервной копии, но не будут доступны в новой базе. Для сохранения действующих данных нужна миграция схемы.

## Проверка интеграции

Вручную проверены запуск клиента и сервера, соединение через Dio, регистрация, автоматический вход, получение профиля, выход, повторный вход, негативные сценарии и сохранение аккаунта после перезапуска.

Ожидаемая последовательность запросов при регистрации через Flutter:

```text
POST /auth/register   201 Created
POST /auth/jwt/login  200 OK
GET /users/me         200 OK
```

При некорректных данных ожидаются ответы 4xx или клиентская ошибка валидации, а не 500.

## Ограничения текущей версии

- SQLite используется для локальной разработки; PostgreSQL и Alembic ещё не подключены.
- Токены не сохраняются между перезагрузками Flutter Web; автоматическое обновление access-токена на клиенте не реализовано.
- Отзыв access-токенов хранится в памяти процесса и теряется после перезапуска. Refresh-токены при выходе не отзываются.
- API изменения профиля и пароля есть, но соответствующие формы Flutter пока не интегрированы.
- Маршруты восстановления пароля и подтверждения email подключены, но отправка писем не настроена.
- Верхняя граница длины пароля (32 символа по спецификации) пока не проверяется сервером.
- Рабочие пространства, страницы, таблицы, файлы и разграничение доступа к ним ещё не подключены к Backend.
- HTTP и локальная конфигурация CORS предназначены для разработки, не для production.

## Правила работы с Git

Не добавляйте в репозиторий `.env`, `.venv/`, `__pycache__/`, `*.pyc`, `*.db`, `*.db.bak` и служебные файлы SQLite (`*.db-wal`, `*.db-shm`, `*.db-journal`). Шаблон `.env.example` и `requirements.txt` должны храниться в Git.

## Следующий этап

Переход с SQLite на PostgreSQL в отдельной ветке `feature/database`. Планируется подключение асинхронного драйвера PostgreSQL, настройка Docker Compose и миграций Alembic с сохранением существующего контракта API.
