# GoCase — выполнение плана тестирования

Пакет рассчитан на архив dir.zip со всеми миграциями до 0008. Код приложения, миграции и прежние 35 pytest-проверок не меняются. Неподдерживаемые форматы и совместное/офлайн-редактирование не реализуются этим изменением.

## 1. Установить файлы

Распаковать архив в корень репозитория GoCase (где находятся BackEnd, FrontEnd, database и compose.yaml). Разрешить заменить только BackEnd/tests/conftest.py. Остальные файлы пакета новые. Не удалять существующие test_api.py, test_files.py, test_search.py, test_versions.py.

- BackEnd/tests/conftest.py — изолированная БД, временное хранилище, тестовые секреты; миграции и проверка схемы PostgreSQL.
- BackEnd/tests/test_plan_unit.py — проверки Б-01–Б-18 с P/N, в том числе mock/stub, схемы, токены, права, редактор, поиск и файлы.
- BackEnd/tests/test_plan_integration.py — проверки И-01–И-18 с P/N через FastAPI TestClient и БД, включая интеграцию файлового хранилища и историю версий.
- BackEnd/tests/plan_helpers.py, plan_data/ — общие утилиты и 23 безопасных образца.
- compose.testing.yaml, docker/testing.Dockerfile — отдельный автоматизированный стенд PostgreSQL 17.
- compose.attestation.yaml, testing/seed_attestation.py — отдельный стенд Flutter/API (порт 8001) и воспроизводимые сетапы C01–C13.
- testing/PLAN_EXECUTION.md — все 108 согласованных сценариев текстом, ID, сетапы, действия, ожидаемый результат и остаток проверки.
- testing/REGRESSION_MAPPING.md — какие сценарии затрагивают прежние тесты.
- testing/file_fixtures.tsv — состав СФ, MIME-типы, размеры и SHA-256 образцов.
- testing/case_index.json, testing/junit_to_mediawiki.py — генерация результатов MediaWiki по файлу JUnit.
- testing/RESULTS_PostgreSQL16_MediaWiki.txt — пример фактического результата проведённого серверного прогона.
- testing/results/postgresql16_reference.xml — JUnit-отчёт этого прогона.

## 2. Запустить весь автоматизированный набор через Docker (рекомендуется)

Открыть Docker Desktop, дождаться запуска Linux engine. В PowerShell из корня GoCase:

```powershell
docker compose -f compose.testing.yaml -p gocase-testing up --build --abort-on-container-exit --exit-code-from tests
```

Команда создаёт собственную PostgreSQL 17, применяет Alembic upgrade head и alembic check, запускает все тесты. Она не читает BackEnd/.env и не использует БД/тома основного compose.yaml. Внешние порты не публикуются, запуск основного API не требуется.

Код возврата 0 при отсутствии FAIL/ERROR (даже при известных XFAIL/SKIP). Код возврата 1 означает обычную ошибку теста. Проверить вывод, не игнорировать новые FAIL.

Результат записывается в testing/results/postgresql.xml. Затем остановить **только тестовый** стек:

```powershell
docker compose -f compose.testing.yaml -p gocase-testing down -v
```

Не выполнять down -v для основного compose.yaml. Для повторного прогона выполнить up заново.

По одному разделу через Docker:

```powershell
docker compose -f compose.testing.yaml -p gocase-testing run --rm tests python -m pytest -ra tests/test_plan_unit.py --junitxml=/reports/unit.xml
docker compose -f compose.testing.yaml -p gocase-testing run --rm tests python -m pytest -ra tests/test_plan_integration.py --junitxml=/reports/integration.xml
docker compose -f compose.testing.yaml -p gocase-testing down -v
```

Эти команды являются альтернативой полному прогону. Можно дополнительно указать -k I_07 или -k B_17 для отдельных сценариев.

## 3. Быстрый локальный прогон на SQLite (без Docker)

Из каталога BackEnd, в существующем виртуальном окружении:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -ra tests --junitxml=../testing/results/sqlite.xml
```

При наличии установленной переменной GOCASE_TEST_DATABASE_URL для локального PostgreSQL перед SQLite-прогоном убрать её:
`Remove-Item Env:GOCASE_TEST_DATABASE_URL -ErrorAction SilentlyContinue`.

Только блочные:
```powershell
python -m pytest -ra tests/test_plan_unit.py
```
Только интеграционные:
```powershell
python -m pytest -ra tests/test_plan_integration.py
```
Один сценарий:
```powershell
python -m pytest -ra tests/test_plan_integration.py -k I_07
```

SQLite — быстрый дополнительный прогон, не замена PostgreSQL. Не нужны отдельно запущенный Uvicorn, production .env и собственные секреты.

## 4. Аттестационное тестирование Flutter Web

Аттестационные тесты — ручные сценарии пользователя, НЕ успешные API-тесты. Прогонять их нужно в браузере.

Из корня GoCase запустить отдельный стенд:

```powershell
docker compose -f compose.attestation.yaml -p gocase-attestation up -d --build --wait
```

Перед каждым независимым сценарным тестом создать требуемый сетап из testing/PLAN_EXECUTION.md. Например, А-01-П/Н требует C02:

```powershell
docker compose -f compose.attestation.yaml -p gocase-attestation exec api python /app/testing/seed_attestation.py --setup C02
```

А-11-П/Н требует C07:

```powershell
docker compose -f compose.attestation.yaml -p gocase-attestation exec api python /app/testing/seed_attestation.py --setup C07
```

Для А-18-П/Н нужно два сетапа сразу:

```powershell
docker compose -f compose.attestation.yaml -p gocase-attestation exec api python /app/testing/seed_attestation.py --setup C11 C13
```

Латинская C используется только в аргументе скрипта. Зависимости сетапов создаются автоматически. Для СФ использовать файлы BackEnd/tests/plan_data. С02 содержит 5 тестовых пользователей owner@example.com, editor@example.com, reader@example.com, outsider@example.com, pending@example.com; пароль у всех TestPass123!. С11 включает PNG/PDF; С13 — список и код для Markdown. Скрипт выводит ID тестовых объектов, а не токены.

В отдельном терминале из FrontEnd:

```powershell
flutter pub get
flutter run -d chrome --web-port=3001 --dart-define=API_BASE_URL=http://127.0.0.1:8001
```

Войти нужным пользователем, выполнить действия из плана, зафиксировать ожидаемый и наблюдаемый результаты, скриншот или Network. Для негативной проверки подтвердить отсутствие изменения исходных данных. Для нескольких независимых пользователей открывать независимые браузерные контексты или разные профили браузера. С12 требует три отдельные сессии.

Перед следующим сценарным тестом очистить **только аттестационный** стек, чтобы сетап был независимым:

```powershell
docker compose -f compose.attestation.yaml -p gocase-attestation down -v
docker compose -f compose.attestation.yaml -p gocase-attestation up -d --wait
```

Потом заново вызвать seed_attestation.py с нужным сетапом. Для теста восстановления сети не выполнять down -v: данные должны сохраниться. Закончить вход и сбросить браузерное состояние перед следующим тестом.

Если соответствующая кнопка/функция не реализована, не подменять аттестацию Swagger. Прописать наблюдение и «Не реализовано / заблокировано» для полного сценария. При необходимости отдельно подтвердить доступную часть через API и указать, что она серверная.

## 5. Как зафиксировать результаты в MediaWiki

После запуска на своей PostgreSQL 17 из корня GoCase:

```powershell
python testing/junit_to_mediawiki.py testing/results/postgresql.xml --label "PostgreSQL 17 / Docker; FastAPI TestClient" --out testing/results/RESULTS_MediaWiki.txt
```

Готовый код из RESULTS_MediaWiki.txt вставить в отдельный раздел результатов тестирования, не в план. В столбцах показаны результаты автоматизированных проверок по ID плана и отдельно регрессия. В аттестационной части отредактировать фактические результаты после ручного выполнения. Сценарий с несколькими действиями считается полностью пройденным только когда выполнены все действия, включая необходимые шаги во Flutter.

Статусы:
- PASS — конкретная автоматизированная проверка успешно выполнена.
- FAIL/ERROR — фактический результат не совпал с ожидаемым или произошла ошибка тестовой среды.
- XFAIL — известное расхождение обнаружено; не считается PASS.
- SKIP — проверка не запущена/отсутствует согласованный компонент; не считается PASS.
- Для ручных тестов: «Пройден», «Не пройден», «Не реализовано / заблокирован», «Не выполнен».

## 6. Результат контрольного прогона и ограничения

На исходном архиве и новых тестах полный запуск проведён на изолированной локальной **PostgreSQL 16.2**: 160 pytest-элементов, 141 PASS, 15 XFAIL (7 форматов в блочной и интеграционной проверках, 1 отсутствие выявления конфликта), 4 SKIP, 0 FAIL/ERROR. Alembic upgrade head и alembic check выполнены. 35 существующих регрессионных проверок прошли, 106 новых прошли. Проверки отдельных форматов параметризованы. Это не означает, что пройден 141 из 108 сценариев.

Docker/PostgreSQL 17 и Flutter в среде подготовки архива не были доступны для прогона, поэтому их выполнить на компьютере команды. Скрипт настройки аттестации отдельно проверен на локальном API. Аттестационные тесты и клиентские части Б/И не отмечены успешно выполненными.

- SVG, JSON, HTML, ZIP, RAR, FLAC и MOV — ожидаемые XFAIL. Если сервер начнёт их принимать, тест проверит MIME, размер и контрольную сумму вместо XFAIL.
- Совместное редактирование: конкурентные правки разных блоков и серверные запреты проверяются; конфликт несовместимых правок — XFAIL, realtime-события и offline-очередь — отсутствуют. Недостающие сценарии сохранены текстом.
- Проверены численные значения лимитов и сравнение на границе/лимит+1 при уменьшенных тестовых лимитах. Реальные файлы 50/100/500 МиБ отдельно не прогонялись; если надо проверить полные границы СФ, подготовить валидные файлы нужных размеров и повторить загрузку в изолированном стенде (не production).
- Реальный останов/перезапуск Docker API, визуальные проверки и сеть Flutter должны выполняться на отдельном стенде. Проверка нового lifecycle FastAPI в TestClient уже есть.
- В результирующем отчёте существующие серверные функции не исправлялись: новые тесты специально фиксируют наблюдаемое поведение.

## 7. Что отправлять в Git

Если изменения stages 2/3 уже в develop:
```powershell
git switch develop
git pull
git switch -c feature/testing
```
Если нет — создавать feature/testing от ветки, содержащей именно архив dir.zip, либо сначала согласовать её слияние. Не терять текущие незакоммиченные изменения.

После распаковки и запуска:
```powershell
git status
git add BackEnd/tests/conftest.py BackEnd/tests/plan_helpers.py BackEnd/tests/test_plan_unit.py BackEnd/tests/test_plan_integration.py BackEnd/tests/plan_data
git add compose.testing.yaml compose.attestation.yaml docker/testing.Dockerfile APPLY_TESTING.md testing
git diff --cached --stat
git commit -m "test: cover GoCase functional test plan"
git push -u origin feature/testing
```

Не коммитить .env, базы, токены, содержимое production uploads или временные результаты. testing/results/.gitignore исключает локальные отчёты, кроме reference-прогона. Если требуется отчёт преподавателю, сохраните его на MediaWiki или отдельно.
