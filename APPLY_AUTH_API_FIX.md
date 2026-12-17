# GoCase — исправление сессий и проверка API

Пакет подготовлен по архиву `zipp(1).zip`. В нём только изменённые/новые файлы. Сохранены существующие Compose, Dockerfile, начальная миграция `0001`, интерфейс Flutter, модели и маршруты редактора. Не заменяйте весь проект архивом. Если после исходного архива коллеги изменили те же файлы, объедините изменения по `git diff`.

## 1. Ветка

Из корня репозитория (PowerShell), при чистом `git status`:

```powershell
git status
git switch develop
git pull --ff-only origin develop
git switch -c feature/auth-api-stability
```

Распакуйте ZIP вне репозитория и перенесите его каталоги `BackEnd`, `database`, `FrontEnd` с сохранением путей и заменой только указанных файлов. `APPLY_AUTH_API_FIX.md` — инструкция, её переносить необязательно. Не удаляйте существующие `.env`, БД, тома Docker, `.venv` и остальные файлы проекта. `.env` не входит в пакет.

## 2. Проверки через pytest (без Docker)

Из корня проекта:

```powershell
cd BackEnd
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd ..
```

Если `.venv` нет, сначала выполните `python -m venv .venv` в BackEnd. Тесты используют собственную временную SQLite, тестовые ключи и реальные HTTP-обработчики FastAPI через TestClient. Рабочая БД и запущенный сервер не нужны. В проверенном пакете: **16 passed**.

## 3. Проверка с PostgreSQL / Docker

Существующий `BackEnd/.env` сохраните; два JWT-ключа должны различаться и иметь длину не менее 32 символов. При необходимости остановите отдельно запущенный локальный Uvicorn (порт 8000). Docker Desktop должен быть запущен. Для существующей ценной базы сначала создайте резервную копию по BackEnd/README.md. Не выполняйте `docker compose down -v`.

```powershell
docker compose up --build -d --wait
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec api python smoke_editor.py
```

Ожидается `0002 (head)`, отсутствие новых операций миграции и `All checks passed.`. Dockerfile сам выполняет `alembic upgrade head`. Ревизия `0002` добавляет `auth_sessions` и не удаляет существующие данные. Если PostgreSQL была создана до подключения Alembic и не имеет ревизии, используйте отдельную процедуру проверенного `stamp 0001` из README, а не произвольный `stamp head`. Smoke-тест оставляет два локальных тестовых аккаунта.

## 4. Проверка Flutter

Из отдельного терминала в корне:

```powershell
cd FrontEnd
flutter pub get
flutter run -d chrome --web-port=3000
```

Войти с существующей учётной записью, проверить имя/email, выйти и войти снова. Для защищённых запросов редактора использовать `ApiService.instance.authorizedRequest<T>(path, method: 'GET')` (или другой HTTP-метод и `data`). UI редактора не менялся. После установки обновления требуется заново войти: старые токены не содержат идентификатора серверной сессии. После смены пароля также требуется вход. Refresh возвращает оба новых токена; предыдущий refresh больше не работает. Access-токены той же активной сессии продолжают действовать до своего срока или отзыва всей сессии. Срок сессии — 30 дней от входа, не продлевается при refresh. Токены Flutter сохраняются только в памяти.

## 5. Git

```powershell
git status
git diff --stat
git diff
git add BackEnd/ database/migrations/ FrontEnd/lib/services/api_service.dart
git diff --cached --stat
git diff --cached
git commit -m "fix: secure JWT sessions and validate editor API"
git push -u origin feature/auth-api-stability
```

Убедитесь, что `.env`, `.venv`, `test.db`, резервные копии, кеши и тестовые БД не попали в staged files. Создайте PR в `develop` после проверки PostgreSQL и Flutter.

## Проверено при подготовке пакета

- 16 pytest-тестов на временной SQLite: все прошли, реальные FastAPI Users и JWT, включая параллельный refresh и CORS.
- 67 HTTP-проверок обновлённого `smoke_editor.py` против запущенного Uvicorn на SQLite: все прошли.
- Alembic: переход 0001 → 0002 на SQLite с сохранением существующей записи, `alembic check`, процедура проверки/регистрации базовой схемы 0001 и последующего обновления.
- PostgreSQL/Docker и браузерный Flutter не запускались в среде подготовки; требуется выполнить шаги 3–4. Нет изменений в бизнес-функциях редактора, кроме проверок входных данных и более строгой проверки ролей. Конкурентное редактирование страниц/блоков не входит в этот пакет.
