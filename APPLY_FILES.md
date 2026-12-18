# GoCase • Этап 1. Вложения и экспорт

Пакет рассчитан на files.zip с миграцией 0007, модулями page_acl.py, search_api.py и таблицей files. Изменения касаются сервера. Flutter подключается отдельно.

## Установка на Windows

1. Открой PowerShell в корне GoCase рядом с compose.yaml. Запусти Docker Desktop. Проверь git status. Сохрани незакоммиченные правки перед заменой файлов.
2. Если базовая версия уже в develop, создай ветку из неё.

```powershell
git switch develop
git pull --ff-only
git switch -c feature/files-and-export
```

3. Распакуй архив прямо в GoCase с объединением папок. Команда для архива в «Загрузках» приведена ниже.

```powershell
Expand-Archive -LiteralPath "$HOME\Downloads\GoCase_stage1.zip" -DestinationPath . -Force
git status --short
git diff --stat
```

Замена затрагивает BackEnd/main.py, BackEnd/editor_api.py, BackEnd/requirements.txt, BackEnd/.gitignore, compose.yaml и docker/backend.Dockerfile. Если коллеги уже изменили их после files.zip, распакуй отдельно и перенеси отличия вручную. Новые файлы в BackEnd — files_api.py, file_storage.py, export_api.py, smoke_files.py, tests/test_files.py. Инструкция APPLY_FILES.md остаётся в корне.

Сохрани существующий BackEnd/.env. При первом запуске создай его по BackEnd/.env.example и укажи разные случайные JWT_SECRET и JWT_REFRESH_SECRET. Для каждого значения можно использовать python -c "import secrets; print(secrets.token_hex(32))". В Compose адрес БД уже указан. Миграции применяются автоматически. Для этапа 1 достаточно 0007.

```powershell
docker compose config --quiet
docker compose up --build -d --wait
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec api python -c "import os,tempfile; f=tempfile.TemporaryFile(dir=os.environ['FILE_STORAGE_DIR']); f.close(); print('Storage OK')"
docker compose exec api python smoke_files.py
```

Проверяй на локальной тестовой базе. Ожидается 0007 (head), Storage OK и PASS files. Smoke удалит созданное пространство и оставит одну тестовую учётную запись. Дополнительно можно выполнить smoke_editor.py и smoke_search.py, они создают ещё пять учётных записей. При сбое смотри docker compose logs --tail=100 api db. Swagger доступен по http://127.0.0.1:8000/docs.

Исходный Dockerfile не копирует каталог tests. Для pytest выполни из корня с локальным Python 3.12:

```powershell
cd BackEnd
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
cd ..
```

## Хранение

PostgreSQL хранит метаданные. Том files_data хранит байты в /home/app/uploads. При локальном запуске без Docker путь по умолчанию BackEnd/uploads, переопределяется FILE_STORAGE_DIR. При резервном копировании сохраняй вместе postgres_data и files_data. Команда docker compose down -v удаляет тома с данными, для обычной остановки используй docker compose stop.

Перенос страницы в корзину закрывает доступ, восстановление возвращает файлы. Удаление файла удаляет связанный блок. Удаление блока или пространства также удаляет вложения. При сбое файловой системы после фиксации удаления в БД смотри журналы API. Автоматической очистки бесхозных файлов после аварийного завершения процесса нет. Старые URL-блоки остаются ссылками.

## API для Flutter

Во всех запросах нужен Authorization: Bearer <access_token>. Владелец и редактор могут изменять данные. Читатель может просматривать и экспортировать доступные данные.

| Метод | Путь | Результат |
|---|---|---|
| POST | /pages/{page_id}/files | multipart/form-data с полем file. Ответ 201 с id файла, block_id, original_name, mime_type, size_bytes, created_at, url и объектом block |
| GET | /pages/{page_id}/files | Метаданные вложений в порядке блоков |
| GET | /files/{file_id} | Метаданные одного вложения |
| GET | /files/{file_id}/content | Байты, поддерживаются Range и параметр download=true. Просмотр добавляет файл в недавние |
| DELETE | /files/{file_id} | 204, удалены файл и блок |
| GET | /pages/{page_id}/export | Markdown одной страницы с таблицами и ссылками на вложения |
| GET | /tables/{table_id}/export | CSV с заголовками, UTF-8 BOM, запятая |
| POST | /pages/{page_id}/tables/import | multipart/form-data с полем file. Создаёт таблицу с текстовыми столбцами, ответ 201 |

Загрузка уже создаёт блок. Повторный POST /blocks не нужен. Для проверки через Swagger авторизуйся, выбери страницу, загрузи файл и используй id из ответа в GET /files/{file_id}/content. Для проверки постоянства перезапусти docker compose restart api и повтори GET после запуска.

Пример Dio для клиента с настроенными baseUrl и авторизацией:

```dart
final response = await dio.post('/pages/$pageId/files',
  data: FormData.fromMap({
    'file': MultipartFile.fromBytes(bytes, filename: fileName),
  }),
);
final fileId = response.data['id'];
final content = await dio.get<List<int>>('/files/$fileId/content',
  options: Options(responseType: ResponseType.bytes),
);
```

Для Flutter Web загружай защищённые байты через Dio, для изображения используй Image.memory. Обычная ссылка в браузере не добавит Bearer. Markdown содержит относительные ссылки API, сами вложения в .md не встраиваются. При экспорте CSV текстовые значения с первым значимым символом =, +, - или @ получают начальный апостроф для защиты от интерпретации как формулы. Импорт принимает CSV до 5 МиБ в UTF-8 с запятой и первой строкой названий, до 100 столбцов и 200 строк данных, до 131072 символов в поле при стандартных настройках Python.

## Форматы и принятые лимиты

- JPG, JPEG, PNG, GIF, WEBP до 50 МиБ и 50 млн пикселей.
- PDF, DOCX, XLSX, PPTX, TXT, MD, CSV до 100 МиБ. Текст в UTF-8.
- MP3, WAV, OGG, MP4, WEBM до 500 МиБ.

Проверяются расширение и признаки формата. Для аудио, видео и PDF проверка по сигнатуре не гарантирует воспроизведение или полную целостность. Антивирусной проверки нет. Коды ошибок — 401 без входа, 403 для запрещённой записи, 404 для скрытого или отсутствующего ресурса, 413 при превышении лимита, 415 для неподдерживаемого формата, 422 для пустого файла или неверного CSV, 507 при ошибке записи на диск.
