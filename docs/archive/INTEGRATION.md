# Gocase — локальная интеграция Flutter + FastAPI

Это комплект заменяемых файлов, а не весь репозиторий. Распакуйте его в отдельную папку, затем скопируйте файлы по соответствующим путям в feature/auth-integration. Существующие frontend/assets, frontend/web, frontend/pubspec.lock и остальные файлы оставьте. Если .gitignore уже есть, дополните его, а не удаляйте существующие правила.

## Backend (рекомендуется Python 3.11 или 3.12)

Из корня проекта:

```bash
cd backend
python -m venv .venv
```

Активируйте окружение: PowerShell — `.\.venv\Scripts\Activate.ps1`; macOS/Linux — `source .venv/bin/activate`. Можно также использовать напрямую `.venv\Scripts\python.exe` или `.venv/bin/python`, если активация недоступна.

```bash
python -m pip install -r requirements.txt
python -c "from pathlib import Path; import secrets; Path('.env').open('x', encoding='utf-8').write('JWT_SECRET='+secrets.token_hex(32)+'\nJWT_REFRESH_SECRET='+secrets.token_hex(32)+'\n')"
python -m uvicorn main:app --reload --port 8000
```

Команда создаёт .env только при его отсутствии. Если .env уже есть, не перезаписывайте его: добавьте две разные случайные строки длиной не менее 32 символов. В Git храните только .env.example. Старые JWT после смены секрета перестанут работать. Локальная база backend/test.db сохраняется; create_all не выполняет миграции существующей схемы.

Проверьте http://127.0.0.1:8000/health и http://127.0.0.1:8000/docs.

## Frontend

Во втором терминале из корня проекта:

```bash
cd frontend
flutter pub get
flutter run -d chrome --web-port=3000
```

Существующие ограничения Flutter/Dart SDK и material_ui оставлены как в присланном архиве. `flutter pub get` обновит pubspec.lock; добавьте его в Git после успешной установки. Для другого API-адреса используйте `--dart-define=API_BASE_URL=http://127.0.0.1:8000`. Для другого origin дополните allow_origins в backend/main.py.

## Проверка

1. Нажмите «Проверить соединение с сервером» на экране входа.
2. Зарегистрируйте тестовый аккаунт с валидным email и паролем от 8 символов; приложение автоматически выполнит вход и загрузит профиль.
3. Проверьте имя и email в боковом меню и настройках.
4. Выйдите, затем попробуйте неверный пароль: вход должен быть запрещён.
5. Войдите с верным паролем. Перезапуск backend не удаляет аккаунт из SQLite.
6. Остановите backend и убедитесь, что форма сообщает о недоступности сервера.

## Контракт API

- GET /health — проверка связи.
- POST /auth/register — JSON {email, password, full_name}.
- POST /auth/jwt/login — application/x-www-form-urlencoded: username (email), password; ответ access_token, refresh_token, token_type.
- GET /users/me — Authorization: Bearer <access_token>.
- POST /auth/jwt/logout — тот же заголовок, ответ 204.
- POST /auth/jwt/refresh — JSON {refresh_token}; не подключён к Flutter на этом этапе (изменение по сравнению со старым query-параметром).

## Ограничения MVP

Токены не сохраняются в браузере; при перезагрузке нужно входить заново. Срок жизни access-токена — час. Logout отзывает access-токен в памяти процесса, поэтому отзыв теряется после перезапуска и не работает между разными worker-процессами. Refresh-токены на стороне Flutter не сохраняются, не используются и на сервере при logout не отзываются. Рабочие пространства, страницы, редактирование профиля, восстановление пароля по email и остальные настройки не интегрированы. API использует HTTP и локальный origin только для разработки; для production нужны HTTPS, полноценные серверные сессии/отзыв refresh, управление секретами и тестирование.

Python-файлы проверены компиляцией, YAML разобран. Полный запуск не проверен: Flutter SDK отсутствует, fastapi-users/aiosqlite отсутствуют и установка зависимостей в среде не удалась.
