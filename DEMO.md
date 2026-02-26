### DEMO: Сканер техдолга (`scan_tech_debt`)

**Цель**: показать, как MCP‑сервер находит и приоритизирует техдолг в реальном проекте.

1. Соберите и запустите сервер:
   - **Docker (рекомендуется)**:
     ```bash
     docker build -t mcp-dev-helper .
     docker run --rm -p 8000:8000 mcp-dev-helper serve
     ```
   - либо локально (HTTP на порту 8000):
     ```bash
     pip install -r requirements.txt
     PYTHONPATH=src python -m mcp_dev_helper.entry serve
     ```

2. Подключите MCP‑клиент к **Streamable HTTP** endpoint: `http://localhost:8000/mcp`.

3. Вызовите tool `scan_tech_debt`:
   - **рекомендуемые аргументы** (в контейнере рабочая директория `/app`, в ней лежит `demo_project/`):
     ```json
     {
       "root_path": "demo_project",
       "max_files": 100,
       "max_items": 100
     }
     ```
   - При локальном запуске из корня репозитория также используйте `"root_path": "demo_project"`.

4. Ожидаемый результат:
   - в JSON‑ответе:
     - `summary.total_items` ≥ 3;
     - `summary.by_priority` с хотя бы одним ненулевым значением;
     - в `top_files[0].file` фигурирует `demo_project/app.py` (или `app.py` внутри `demo_project`);
     - в `items` — записи с `kind` из множества `["TODO", "FIXME", "HACK"]`.
   - в текстовом summary:
     - строка вида: `Tech debt scan completed. Total items: X, high: Y, medium: Z, low: W.`

5. Проверьте, что IDE/агент может использовать результат:
   - по `top_files` выбрать файлы с наибольшим техдолгом;
   - по `priority` определить, с чего начинать рефакторинг.

---

### DEMO: Анализ CI‑лога (`analyze_ci_log`)

**Цель**: быстро понять, почему упал тест в CI, на примере лога `pytest`.

1. Сервер должен быть уже запущен (см. шаги выше).

2. Вызовите tool `analyze_ci_log` с тестовым логом из репозитория (в контейнере путь относительно `/app`):

```json
{
  "log_path": "demo_project/ci_logs/pytest_fail.log",
  "ci_flavor": "generic"
}
```

3. Ожидаемый результат:
   - поле `status` в JSON‑ответе равно `"failed"`;
   - в `main_errors[0].message` содержится `ZeroDivisionError: division by zero`;
   - в `failed_tests[0].name` фигурирует `test_divide`;
   - `metrics.total_lines` соответствует размеру файла (около 20 строк);
   - `summary` начинается примерно с  
     `Detected 1 main error(s); first: ZeroDivisionError: division by zero`.

4. В текстовом summary:
   - вы увидите краткое человеческое описание («Detected 1 main error(s)...»);
   - агент/разработчик может использовать его как заголовок отчёта CI.

5. Дополнительные проверки:
   - измените лог, убрав строки с `FAILED` и `ZeroDivisionError` — статус может смениться на `unknown`;
   - добавьте в лог строки `All tests passed` — статус может стать `passed` (если явных ошибок не останется).

---

### DEMO: Комбинированное использование агентами

**Сценарий**:

1. Агент \"Dev‑аналитик\":
   - запускает `scan_tech_debt` по основному репозиторию (без ограничения на `root_path`);
   - сортирует файлы по числу находок из `top_files`;
   - формирует предложение плана техдолга (список файлов/модулей и уровень приоритета).

2. Агент \"CI‑детектив\":
   - при падении пайплайна забирает лог CI (скопировать лог в `log_text` или передать `log_path`);
   - вызывает `analyze_ci_log`;
   - по `main_errors` и `failed_tests` формирует гипотезу: «упал тест X из файла Y из‑за ZeroDivisionError»;
   - предлагает конкретные шаги по фиксу (например, добавить обработку деления на ноль в `demo_project/app.py`).

3. Человек‑разработчик:
   - использует вывод обоих tools как вход для принятия решений;
   - при необходимости повторно запускает tools с более узкими параметрами (например, только по директории `demo_project/` или по обновлённому логу).

---

### Проверка контейнера (smoke)

Перед прохождением демо можно убедиться, что образ собран и сервер в контейнере отзывается:

```bash
docker build -t mcp-dev-helper .
docker run --rm mcp-dev-helper smoke
```

Ожидание: код выхода 0, в stdout строка `smoke: OK — /health returned 200`. При ошибке — код 1 и сообщение в stderr.

