# MCP Dev Helper Server

Локальный MCP‑сервер, помогающий разработчикам и AI‑агентам в ежедневной работе.

**Публичный репозиторий**: исходный код размещён на GitHub; репозиторий публичный, не содержит секретов, токенов, ключей и паролей. См. раздел «Установка и запуск» и `DEMO.md` для воспроизведения.

- **`scan_tech_debt`**: поиск TODO/FIXME/BUG/HACK по репозиторию с приоритизацией техдолга;
- **`analyze_ci_log`**: анализ CI‑логов с извлечением корневых ошибок, упавших тестов и метрик.

Базовый сценарий полностью локален: без внешних API и платных ключей.

## Архитектура

Основные компоненты:

- `mcp_dev_helper.server` — MCP‑сервер с двумя tools;
- `mcp_dev_helper.tools.todo_scanner` — сканер техдолга по TODO/FIXME и похожим маркерам;
- `mcp_dev_helper.tools.ci_log_analyzer` — анализатор логов CI;
- Docker‑образ для единообразного запуска и проверки.

Логический поток:

```mermaid
flowchart TD
    client["MCP Client / IDE / Inspector"]
    server["mcp-dev-helper server"]
    todoTool["scan_tech_debt tool"]
    ciTool["analyze_ci_log tool"]
    fs["Project Filesystem"]
    ciLog["CI Log Text/File"]

    client --> server
    server --> todoTool
    server --> ciTool
    todoTool --> fs
    ciTool --> ciLog
    todoTool --> server
    ciTool --> server
    server --> client
```

## Установка и запуск

### Docker (рекомендуется)

Сборка образа:

```bash
docker build -t mcp-dev-helper .
```

**Запуск сервера** (слушает порт 8000, endpoint'ы `/mcp` и `/health`):

```bash
docker run --rm -p 8000:8000 mcp-dev-helper serve
```

**Быстрая проверка готовности** (smoke-тест):

```bash
docker run --rm mcp-dev-helper smoke
```

При успехе команда `smoke` завершается с кодом 0 и выводит `smoke: OK — /health returned 200`. При ошибке — код 1 и сообщение в stderr.

### Сетевой контракт (режим `serve`)

- Сервер слушает **порт 8000**.
- **`/mcp`** — MCP Streamable HTTP endpoint (подключение MCP‑клиентов).
- **`/health`** — проверка здоровья: быстрый ответ без тяжёлых операций (удобен для оркестраторов и smoke-теста).

Пример проверки здоровья:

```bash
curl -s http://localhost:8000/health
# {"status":"ok","service":"mcp-dev-helper"}
```

### Локально (без Docker)

Требуется Python **3.11+**.

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

Запуск в режиме HTTP (порт 8000, `/mcp` и `/health`):

```bash
PYTHONPATH=src python -m mcp_dev_helper.entry serve
```

Запуск в STDIO‑режиме (для MCP Inspector / IDE по stdio):

```bash
PYTHONPATH=src python -m mcp_dev_helper.server
```

### Подключение MCP‑клиента

- **Streamable HTTP** (режим `serve`): URL `http://localhost:8000/mcp`.
- **STDIO** (локально): команда `python`, аргументы `["-m", "mcp_dev_helper.server"]`, `PYTHONPATH=src`.

## Tools

### `scan_tech_debt`

- **Назначение**: быстрый обзор техдолга по TODO/FIXME/BUG/HACK и похожим маркерам.
- **Ищет**: `TODO`, `FIXME`, `XXX`, `BUG`, `HACK`.
- **Приоритизация**:
  - `high` — если строка содержит ключевые слова `security`, `leak`, `crash`, `data loss`, `critical`, `prod`, `password`, `secret`, `token` и т.п.;
  - `medium` — при словах `slow`, `optimize`, `performance`, `refactor`, `tech debt`, `legacy`, `cleanup` и пр.;
  - `low` — всё остальное, плюс по умолчанию маркеры без ключевых слов.

**Схема входа (упрощённо)**:

- `root_path?: string` — корневая директория сканирования (по умолчанию `"."`);
- `include_glob?: string` — glob‑фильтр включения, например `"src/**/*.py"`;
- `exclude_glob?: string` — glob‑фильтр исключения, например `"**/venv/**"`;
- `max_files?: integer` — максимум файлов для сканирования (по умолчанию `1000`);
- `max_items?: integer` — максимум находок (по умолчанию `500`).

**Формат результата (JSON, внутри текстового блока)**:

```json
{
  "summary": {
    "total_items": 3,
    "by_priority": {
      "high": 1,
      "medium": 1,
      "low": 1
    },
    "scanned_files": 1,
    "skipped_files": 0,
    "max_files_reached": false,
    "root_path": "/abs/path/to/project"
  },
  "top_files": [
    { "file": "demo_project/app.py", "count": 3 }
  ],
  "items": [
    {
      "file": "demo_project/app.py",
      "line": 2,
      "kind": "TODO",
      "priority": "medium",
      "text": "handle non-numeric inputs safely"
    }
  ]
}
```

Помимо JSON, tool возвращает короткий текстовый summary с основными числами по приоритетам.

### `analyze_ci_log`

- **Назначение**: быстро объяснить, почему упал пайплайн CI.
- **Эвристики**:
  - ищет Python tracebacks (`Traceback (most recent call last)`),
  - строки с `ERROR`, `FAIL`, `FAILED`, `AssertionError` и др.,
  - типичные форматы упавших тестов (pytest, generic).

**Схема входа (упрощённо)**:

- `log_text?: string` — сырой текст лога (основной сценарий);
- `log_path?: string` — путь к лог‑файлу (если `log_text` не передан);
- `ci_flavor?: string` — опциональный хинт (`"github"`, `"gitlab"`, `"generic"` и т.д.).

**Формат результата (JSON, внутри текстового блока)**:

```json
{
  "status": "failed",
  "ci_flavor": "generic",
  "main_errors": [
    {
      "message": "ZeroDivisionError: division by zero",
      "first_seen_line": 8,
      "context_snippet": "..."
    }
  ],
  "failed_tests": [
    {
      "name": "test_divide",
      "file": "tests/test_math.py",
      "line": null
    }
  ],
  "metrics": {
    "total_lines": 20,
    "error_lines": 1,
    "warning_lines": 0,
    "failed_markers": 2
  },
  "summary": "Detected 1 main error(s); first: ZeroDivisionError: division by zero"
}
```

Tool всегда возвращает:

- подробный JSON с полями `status`, `main_errors`, `failed_tests`, `metrics`, `summary`;
- отдельный короткий текстовый summary, удобный для LLM/человека.

## Агентная система и роли

В рамках агентного сценария MCP‑сервер может использоваться как часть более сложной системы.

- **Агент \"Dev‑аналитик\"**:
  - вызывает `scan_tech_debt` перед планированием спринта;
  - агрегирует техдолг по приоритетам и файлам;
  - предлагает план работ (какие файлы/модули трогать в первую очередь).

- **Агент \"CI‑детектив\"**:
  - берёт лог из CI (GitHub Actions, GitLab CI и т.д.);
  - вызывает `analyze_ci_log`;
  - формирует гипотезу о корневой причине падения и список конкретных шагов (починить тест, починить миграцию, проверить конфиг и пр.).

- **Контроль качества**:
  - агенты/разработчик сверяют ответы server‑tools с эталонными примерами из `DEMO.md`;
  - при необходимости агенты могут запускать tools повторно с другими параметрами (ограничивать область поиска, подсовывать конкретные логи).

## Диагностика и отладка

- Если сервер не стартует:
  - убедитесь, что установлен Python 3.11+;
  - проверьте, что зависимости установлены: `pip install -r requirements.txt`;
  - посмотрите трассировку в stdout/stderr (и лог контейнера при запуске Docker).
- Проверка через контейнер: `docker run --rm mcp-dev-helper smoke` — при ошибке вывод в stderr подскажет причину.
- Локальный HTTP: `python -m mcp_dev_helper.entry serve` — сервер на `http://127.0.0.1:8000`, endpoint'ы `/mcp` и `/health`.

