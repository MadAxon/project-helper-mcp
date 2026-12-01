# project-helper MCP Server

Простой read-only MCP-сервер на базе `mcp.server.mcpserver.MCPServer` для поиска и чтения кода в Kotlin и Java проектах. 

## Как включить (4 шага)

1. **Установите зависимости:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Настройте конфигурацию IDE (`mcp.json`):**
   Скопируйте содержимое [mcp.json](mcp.json) в конфигурацию MCP вашей IDE (например, `.cursor/mcp.json`, настройки Antigravity/VS Code или конфиг вашего MCP-клиента) и укажите путь к вашему Kotlin/Java-проекту в параметре `--root`.
3. **Перезапустите IDE или обновите список MCP-серверов**, чтобы клиент запустил `server.py` по `stdio`.
4. **Проверьте подключение и логи:**
   Задайте модели вопрос по проекту (например, «найди места использования `UserService`»). В панели вывода/логов MCP в IDE (поток `stderr`) появятся записи вида:
   `MCP_TOOL_CALL tool=find_usages params={"symbol": "UserService", ...} status=success duration_ms=...`

## Инструменты

Все инструменты возвращают единый JSON-объект:
```json
{
  "status": "success | error",
  "tool": "имя_инструмента",
  "root": "разрешённый_корень_проекта",
  "data": { ... },
  "error": null
}
```

1. **`find_usages`** — поиск вхождений произвольного текстового запроса (`query`) в `.kt`, `.kts` и `.java` файлах. Ищет не только символы, но и любые строки/фрагменты кода.
   - Параметры: `query` (str) — текст для поиска (имя класса, метода, переменной, ключевое слово или фрагмент кода), `max_results` (int, 1–500, по умолчанию 50), `case_sensitive` (bool, по умолчанию `true`).
2. **`get_public_methods`** — извлечение публичных методов типа (класс, интерфейс, `object`, `enum` или `record`) по его точному имени с учётом правил видимости Kotlin и Java. При наличии одноимённых типов в разных пакетах ищет по всем, если не указан `file_path`.
   - Параметры: `type_name` (str) — точное имя типа, `file_path` (str | null, опционально) — относительный путь к конкретному файлу для сужения поиска.
3. **`find_package_mismatches`** — поиск всех `.kt` и `.java` файлов, у которых директива `package` не соответствует расположению файла в каталогах (если несоответствий нет, явно сообщает об этом в `data.message` и `data.has_mismatches: false`).
   - Параметры: `path_prefix` (str | null, опционально — поддиректория для проверки), `max_results` (int, 1–500, по умолчанию 100).

## Ограничение области доступа

- Чтение строго ограничено директорией `--root` (или `PROJECT_HELPER_ROOT`) с защитой от path traversal (`../`, symlink-выходов).
- Игнорируются служебные каталоги: `.git`, `.idea`, `.gradle`, `build`, `target`, `out`, `.mvn`, `node_modules`, `__pycache__`, `.venv`, `venv`.
- Блокируются секреты и ключи: `.env`, `.env.*`, `local.properties`, `credentials.json`, `secrets.json`, `*secret*`, `*.jks`, `*.keystore`, `*.p12`, `*.pfx`, `*.pem`, `*.key`, `*.crt`.
- Анализ и поиск выполняются только по исходникам (`.kt`, `.kts`, `.java`).
