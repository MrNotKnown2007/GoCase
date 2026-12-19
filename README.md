# GoCase

Веб-приложение для заметок, документов и таблиц в рабочих пространствах. Пользователи могут работать с вложенными страницами, выдавать доступ, искать документы и файлы, восстанавливать страницы из корзины и экспортировать данные.

[Проектирование, 8 разделов](docs/GoCase_0008.mediawiki) · [Архитектура](docs/GoCaseArchitecture.svg) · [Схема базы данных](docs/GoCaseBD.svg) · [Клиент](FrontEnd/README.md) · [Сервер](BackEnd/README.md)

## Запуск в Windows

Потребуются Git, Docker Desktop с Linux-контейнерами и Flutter с Dart 3.14. Проверенная версия Flutter — 3.50.3. Команды PowerShell выполняются из корня репозитория. При обновлении существующей установки сначала сохраните базу и вложения по инструкции из раздела 7 документа проектирования.

```powershell
if (-not (Test-Path BackEnd/.env)) {
    $access = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $refresh = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    @("JWT_SECRET=$access", "JWT_REFRESH_SECRET=$refresh") | Set-Content BackEnd/.env -Encoding ascii
}
docker compose up --build -d --wait
docker compose ps
docker compose exec api alembic current
docker compose exec api alembic check
Invoke-RestMethod http://127.0.0.1:8000/health
```

Контейнер API применяет миграции перед запуском. Ожидается ревизия `0008 (head)` без новых операций Alembic. [Swagger UI](http://127.0.0.1:8000/docs) доступен локально.

```powershell
cd FrontEnd
flutter pub get
flutter run -d edge --web-port=3000 --dart-define=API_BASE_URL=http://127.0.0.1:8000
```

Для Chrome замените `edge` на `chrome`. Чтобы остановить клиент, нажмите Ctrl+C. Из корня проекта выполните `docker compose down`. Флаг `-v` удаляет тома базы и вложений. Не используйте его для штатной остановки.

## Данные и ограничения

PostgreSQL 17 хранит 17 прикладных таблиц и служебную таблицу Alembic. Содержимое вложений находится в томе `files_data`. Для резервной копии нужны и файлы, и база из `postgres_data`.

История версий доступна через API. В Flutter можно дублировать страницу и восстанавливать удалённые документы из корзины. Интерфейс истории, совместное редактирование в реальном времени, разрешение конфликтов и офлайн-синхронизация отложены. Загрузка SVG, HTML, JSON, ZIP, RAR, FLAC и MOV не поддерживается.

<a id="tests"></a>
## Проверки

Отдельное окружение использует временную PostgreSQL `gocase_test`. Выполните команды из корня репозитория. Для второй группы с файлами до 500 МиБ потребуется от 3 ГиБ свободного места.

```powershell
docker compose -f compose.testing.yaml -p gocase-testing build tests
docker compose -f compose.testing.yaml -p gocase-testing up -d --wait test-db
docker compose -f compose.testing.yaml -p gocase-testing run --rm tests
docker compose -f compose.testing.yaml -p gocase-testing run --rm tests python -m pytest -ra tests/plan_real_limits.py --junitxml=/reports/limits.xml
docker compose -f compose.testing.yaml -p gocase-testing down
```

[План проверок](testing/PLAN_EXECUTION.md) · [Контрольный прогон 19.12.2026](testing/RESULTS_2026-12-19.md) · [Тесты Flutter](FrontEnd/README.md#tests)
