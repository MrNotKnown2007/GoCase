# GoCase — Workspace Editor API

## Подключение к feature/workspace-editor

Пакет основан на предыдущей версии `feature/auth-integration`. Он не меняет JWT, схемы пользователей, зависимости, `.env`, Flutter или Docker.

1. Остановить backend. Сохранить резервную копию `BackEnd/test.db` (если есть).
2. Скопировать три новых модуля `editor_models.py`, `editor_schemas.py`, `editor_api.py` и тест `smoke_editor.py` в `BackEnd/`.
3. Если `main.py` и `db.py` совпадают с версией из auth-integration, заменить их версиями из архива. Если есть изменения коллег, перенести только следующие правки вручную:
   - `main.py`: импорт `from editor_api import router as editor_router` на верхнем уровне до запуска приложения и `app.include_router(editor_router)` после создания `app`. Импорт регистрирует новые модели до `Base.metadata.create_all()`.
   - `db.py`: импорт `from sqlalchemy import event` и обработчик `enable_sqlite_foreign_keys` из приложенного файла сразу после создания engine. Для SQLite это обязательно для каскадного удаления. Для PostgreSQL обработчик не применяется.
4. Не удалять действующий `.env`, старый README, `users.py`, `schemas.py`, `requirements.txt`.
5. В `BackEnd` активировать прежнее Python-окружение, при необходимости `python -m pip install -r requirements.txt`, затем `python -m uvicorn main:app --reload --port 8000`.
6. Открыть http://127.0.0.1:8000/docs. Нажать Authorize, ввести email как username и пароль. Необязательные client_id/client_secret оставить пустыми.
7. В другом терминале `BackEnd` выполнить `python smoke_editor.py`. Тест использует реальный backend и JWT, создаёт два тестовых аккаунта и рабочее пространство, удаляет пространство после проверок. Аккаунты остаются в БД. Запускать только локально.

Новые таблицы создаются при запуске существующим `create_all()`. Старую таблицу `user` не меняем; если она уже содержит `full_name`, пересоздание базы не требуется. Этот способ не заменяет миграции Alembic. Переход на PostgreSQL согласовать с разработчиком БД.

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

UUID задаются на сервере. Удаление пространства, страницы, таблицы или строки/столбца каскадно удаляет зависимые записи. Это физическое удаление: Flutter должен запрашивать подтверждение. Корзины в этой версии нет.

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

## Границы реализации

- Только backend. UI Flutter и вызовы Dio для новых API не подключены. Дерево и гиперссылку на вложенную страницу, подтверждения удаления, интерфейс приглашений, автосохранение через API реализует клиент.
- Один владелец пространства; роли editor/reader действуют на всё пространство. Индивидуальные права страницы, публичные ссылки, передача владения и приглашения по email как уведомления не реализованы. Приглашения доступны в API.
- Поддержано перемещение внутри одного пространства; межпространственный перенос, история версий, дублирование, поиск, корзина, загрузка/выдача файлов, CSV/Markdown и совместное/офлайн-редактирование — отдельные задачи. Блоки image/file хранят только JSON, не принимают бинарные файлы.
- Формат блоков не валидируется по отдельным типам. Изменение типа столбца, настройка внешнего вида таблиц и расширенный редактор — не включены.
- MVP рассчитан на последовательные запросы: конкурентное изменение порядка, иерархии, членства или ячеек требует блокировок/транзакционной стратегии и дополнительных тестов. Нет пагинации и ограничений на общий объём данных.
- Локально проверены Python-синтаксис и маршруты на настоящей SQLite через синхронный адаптер с подменённой аутентификацией (CRUD, доступ, типы ячеек, порядок, каскады). Полный запуск с FastAPI Users и aiosqlite в этой среде недоступен. Для реального JWT и async-сессий используй `smoke_editor.py` после установки зависимостей.
