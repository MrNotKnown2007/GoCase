# Notion Clone — Backend (Auth MVP)

Минимальный бэкенд на FastAPI с JWT-аутентификацией (access + refresh) на базе fastapi-users. Подходит как стартовая точка для мультиплатформенного продукта (веб + мобилка + десктоп).

## Стек

FastAPI, fastapi-users[sqlalchemy], SQLAlchemy 2.x (async), aiosqlite (SQLite для локальной разработки), JWT (access — 1 час, refresh — 30 дней).

## Структура проекта
.
├── requirements.txt
├── main.py # точка входа, подключение роутеров, /refresh
├── db.py # модель User, движок и сессии БД
├── schemas.py # Pydantic-схемы UserRead / UserCreate / UserUpdate
└── users.py # UserManager, JWT-стратегии, кастомный backend с refresh


## Что реализовано

**db.py** — модель User (наследует SQLAlchemyBaseUserTableUUID, то есть id/email/hashed_password/is_active/is_verified/is_superuser уже готовы), асинхронный движок create_async_engine, фабрика сессий async_sessionmaker с expire_on_commit=False, зависимость get_async_session, адаптер SQLAlchemyUserDatabase через get_user_db, функция create_db_and_tables для создания таблиц при старте.

**schemas.py** — Pydantic-контракты API: UserRead (что отдаём наружу, без пароля), UserCreate (email + password при регистрации), UserUpdate (что можно обновить). Параметризованы UUID, чтобы совпадать с типом ID модели.

**users.py** — SECRET-константа для подписи JWT; UserManager (наследует UUIDIDMixin + BaseUserManager, умеет хешировать/проверять пароли, генерировать токены сброса пароля и верификации email, имеет хук on_after_register); фабрика get_user_manager; две JWTStrategy — get_access_strategy (3600 секунд) и get_refresh_strategy (30 дней); Pydantic-схема BearerResponseWithRefresh (access_token + refresh_token + token_type); кастомный BearerTransportWithRefresh, переопределяющий get_login_response для возврата обоих токенов; кастомный AuthenticationBackendWithRefresh, переопределяющий login для генерации пары токенов при входе; сборка bearer_transport + auth_backend + объект FastAPIUsers; зависимость current_active_user для защиты маршрутов.

**main.py** — lifespan-контекст, вызывающий create_db_and_tables при старте; подключение роутеров fastapi-users: auth_router с префиксом /auth/jwt (login/logout), register_router с префиксом /auth (POST /auth/register), reset_password_router и verify_router с префиксом /auth, users_router с префиксом /users; кастомный эндпоинт POST /auth/jwt/refresh, принимающий refresh_token в query, проверяющий его через get_refresh_strategy().read_token() и возвращающий новый access_token (при невалидном токене — 401); защищённый эндпоинт GET /authenticated-route, требующий Bearer-токен через Depends(current_active_user) и возвращающий приветствие с email пользователя.

## Эндпоинты

Аутентификация: POST /auth/register (JSON: email, password) — регистрация; POST /auth/jwt/login (form-data: username=email, password) — логин, возвращает access_token + refresh_token; POST /auth/jwt/logout — логаут (no-op для JWT); POST /auth/jwt/refresh (query: refresh_token) — обновление access-токена.

Пользователи: GET /users/me — текущий пользователь; PATCH /users/me — обновить себя; GET /users/{id} — пользователь по ID; DELETE /users/{id} — удалить пользователя.

Пароль и верификация: POST /auth/forgot-password, POST /auth/reset-password, POST /auth/request-verify-token, POST /auth/verify. Эндпоинты существуют, но письма пока не отправляются — нужен SMTP/провайдер.

Защищённый пример: GET /authenticated-route — требует Authorization: Bearer <access_token>.

## Установка и запуск
python -m venv .venv
source .venv/bin/activate # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload

Swagger UI: http://127.0.0.1:8000/docs. Корневой / вернёт 404 — это ожидаемо, домашней страницы нет.

## Как проверить

1. Регистрация — POST /auth/register с JSON {"email": "test@example.com", "password": "password123"}.
2. Логин — POST /auth/jwt/login через form-data (username=email, password). В ответе должны быть оба токена: access_token и refresh_token. Наличие refresh_token — главный признак того, что кастомный AuthenticationBackendWithRefresh сработал.
3. Защищённый эндпоинт — нажать Authorize в Swagger UI, вставить access_token, вызвать GET /authenticated-route. Ожидается {"message": "Hello test@example.com!"}.
4. Обновление токена — curl -X POST "http://127.0.0.1:8000/auth/jwt/refresh?refresh_token=ВАШ_REFRESH_TOKEN". Ожидается новый access_token.
5. Негативные сценарии — /authenticated-route без токена → 401; /auth/jwt/refresh с испорченным токеном → 401; логин с неверным паролем → токен не выдаётся.

## Ограничения текущей версии (MVP)

SECRET захардкожен в users.py — для продакшена нужна переменная окружения (минимум 32 случайных байта). Access и Refresh подписаны одним секретом — технически access можно использовать как refresh; для продакшена нужны разные секреты или поле type в payload с проверкой. Refresh-токен не ротируется и не отзывается — для продакшена хранить refresh в БД с jti, ротировать при обновлении, инвалидировать при логауте. /refresh принимает токен в query — попадёт в логи; для продакшена тело JSON + HTTPS. SQLite только для локальной разработки — для продакшена PostgreSQL + Alembic. Нет rate limiting на /login — уязвимость к брутфорсу; нужен slowapi или reverse proxy. Нет CORS — при подключении веб-фронтенда добавить CORSMiddleware. Email не отправляется — сброс пароля и верификация работают вхолостую.
