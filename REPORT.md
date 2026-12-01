## MCP и архитектура решения
Минимальный project helper для проектов, написанных на java/kotlin. Алгоритмы написаны с использованием стандартного инструментария python для работы со строковыми данными.
transport="stdio"

## Инструменты MCP
1. **`find_usages`** — поиск вхождений произвольного текстового запроса (`query`) в `.kt`, `.kts` и `.java` файлах. Ищет не только символы, но и любые строки/фрагменты кода.
   - Параметры: `query` (str) — текст для поиска (имя класса, метода, переменной, ключевое слово или фрагмент кода), `max_results` (int, 1–500, по умолчанию 50), `case_sensitive` (bool, по умолчанию `true`).
2. **`get_public_methods`** — извлечение публичных методов типа (класс, интерфейс, `object`, `enum` или `record`) по его точному имени с учётом правил видимости Kotlin и Java. При наличии одноимённых типов в разных пакетах ищет по всем, если не указан `file_path`.
   - Параметры: `type_name` (str) — точное имя типа, `file_path` (str | null, опционально) — относительный путь к конкретному файлу для сужения поиска.
3. **`find_package_mismatches`** — поиск всех `.kt` и `.java` файлов, у которых директива `package` не соответствует расположению файла в каталогах (если несоответствий нет, явно сообщает об этом в `data.message` и `data.has_mismatches: false`).
   - Параметры: `path_prefix` (str | null, опционально — поддиректория для проверки), `max_results` (int, 1–500, по умолчанию 100).

## Как подключить сервер 
1. **Установиь зависимости:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Настроить конфигурацию IDE (`mcp.json`):**
   Скопировать содержимое [mcp.json](mcp.json) в конфигурацию MCP в IDE (например, `.cursor/mcp.json`) и указать путь к Kotlin/Java-проекту в параметре `--root`.
3. **Перезапустить IDE или обновите список MCP-серверов**, чтобы клиент запустил `server.py` по `stdio`.
4. **Проверить подключение и логи:**
   Задать модели вопрос по проекту (например, «найди места использования `UserService`»). В панели вывода/логов MCP в IDE (поток `stderr`, в cursor: View -> Output, выбрать канал MCP:user-project-helper) появятся записи вида:
   `MCP_TOOL_CALL tool=find_usages params={"query": "UserService", ...} status=success duration_ms=...`

## Тестовые запросы и результаты
Каждый промтп отправлялся модели Cursor Grok 4.6 Medium в отдельной сессии (conversation) с "чистого листа" без выбора конкретного workspace, repo. Модель после получения данных с mcp дополнительно их систематизировала для выдачи аккуратного ответа, который в данном случае не сильно интересен, поэтому буду прикладывать скрины *thoughts* модели, где отображается явный вызов mcp тулов.
1. >
![alt](/screenshots/image1.png)
---
2. >
![alt](/screenshots/image2.png)
---
3. >
![alt](/screenshots/image3.png)
---
4. >
![alt](/screenshots/image4.png)
![alt](/screenshots/image5.png)
---
5. >
![alt](/screenshots/image6.png)
![alt](/screenshots/image7.png)

## Конфигурация подключения в IDE
```
Пример (директорию для анализа кода выбрал произвольную, из предыдущих дз)
{
  "mcpServers": {
    "project-helper": {
      "command": "python",
      "args": [
        "C:/Users/rusgo/.gemini/antigravity/scratch/project-helper-mcp/server.py",
        "--root",
        "C:/Users/rusgo/.gemini/antigravity/scratch/retrofit/retrofit-converters"
      ],
      "env": {
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```
Подключение происходит в cursor, сам конфиг лежит в C:/Users/'user'/.cursor/mcp.json. Для запуска сервера используется абсолютный путь до server.py

## Реализация MCP-сервера:
Инициализация и запуск сервера, включая регистрацию инструментов server.py:L38-L228

## Реализация инструментов:
1. **find_usages** 
    * Диапазон строк: server.py:L115-L151
    * Пример вывода: 
        ```
        MCP_TOOL_CALL tool=find_usages params={"query": "ResponseBody", "max_results": 200, "case_sensitive": true} status=success duration_ms=258.74
        ```
2. **get_public_methods**
    * Диапазон строк: server.py:L153-L177
    * Пример вывода: 
        ```
        MCP_TOOL_CALL tool=get_public_methods params={"type_name": "Secrets", "file_path": "jaxb/src/main/java/retrofit2/converter/secrets/Secrets.java"} status=error error_type=AccessDeniedError message=Access denied: 'Secrets.java' is a restricted/sensitive file. duration_ms=0.89
        ```
3. **find_package_mismatches**
    * Диапазон строк: server.py:L179-L212
    * Пример вывода: 
        ```
        MCP_TOOL_CALL tool=find_package_mismatches params={"path_prefix": null, "max_results": 500} status=success duration_ms=141.99
        ```

**Вывод в логи для всех инструментов:**
1. При успешном выполнении server.py:L62-L67
2. При ожидаемых исключениях server.py:L77-L84
3. При непредвиденных ошибках server.py:L97-L103

## Требования к формату результата:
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
Например, в сценарии успешного выполнения на промпт *Покажи все публичные методы класса Serializer* в thoughts можно увидеть результат:
```
{
  "status": "success",
  "tool": "get_public_methods",
  "root": "C:\\Users\\rusgo\\.gemini\\antigravity\\scratch\\retrofit\\retrofit-converters",
  "data": {
    "type_name": "Serializer",
    "types_found": [
      {
        "file": "kotlinx-serialization/src/main/java/retrofit2/converter/kotlinx/serialization/Serializer.kt",
        "language": "kotlin",
        "kind": "class",
        "name": "Serializer",
        "line": 16,
        "method_count": 3,
        "public_methods": [
          {
            "name": "fromResponseBody",
            "signature": "abstract fun fromResponseBody(loader: DeserializationStrategy<T>, body: ResponseBody): T",
            "return_type": "T",
            "line": 17,
            "modifiers": [
              "abstract"
            ]
          },
          {
            "name": "toRequestBody",
            "signature": "abstract fun toRequestBody(contentType: MediaType, saver: SerializationStrategy<T>, value: T,): RequestBody",
            "return_type": "RequestBody",
            "line": 19,
            "modifiers": [
              "abstract"
            ]
          },
          {
            "name": "serializer",
            "signature": "fun serializer(type: Type): KSerializer<Any>",
            "return_type": "KSerializer<Any>",
            "line": 27,
            "modifiers": [
              "public"
            ]
          }
        ]
      }
    ]
  },
  "error": null
}
```

а при попытке поиска в файле с потенциально чувствительными данными (промпт *Найди паблик методы в файле Secrets*):
```
{
  "status": "error",
  "tool": "get_public_methods",
  "root": "C:\\Users\\rusgo\\.gemini\\antigravity\\scratch\\retrofit\\retrofit-converters",
  "data": null,
  "error": {
    "type": "AccessDeniedError",
    "message": "Access denied: 'Secrets.java' is a restricted/sensitive file."
  }
}
```

## Выводы:
1. Не обнаружил общепринятого стандарта куда скидывать локальные mcp для подключения к cursor, то есть множество локальных mcp может быть разбросано по локальному хранилищу и у каждого будет свой path. К тому же удивило отсутствие некого версионирования: как разработчик я ожидал, что подключившись к mcp оно будет закешировано ide до принудительного обновления, однако ide напрямую тянет инструменты с исходника и получает новую её версию сразу же после перезапуска или обновления списка mcp серверов.
2. Дефолтная модель в cursor корректно понимает назначение mcp сервера, однако прежде чем воспользоваться ею она обязательно попробует найти самостоятельно запрос из промпта. Это видно из скринов выше, где модель выходит на директорию выше и производит поиск там или же выполняет grep
3. В подтверждение предыдущему поинту можно рассмотреть рассуждения модели по 3-ему промпту. Модель сначала ушла искать файлы в корпоративный проект, возможно лишь потому, что похож стек технологий, и только после неудачных попыток воспользовалась mcp.
4. Похожее поведение в 5-ом промпте. Воспользовавшись в первую очередь mcp, и получив отсутствие результатов от инстумента модель ушла изучать вообще весь workspace на машине. И самостоятельно нашла похожие классы из других проектов.
5. В случае с этой реализацией mcp можно заметить, что модель видит весь ассортимент инструментов и догадывается как их использовать, но это не в коем случае не ограничение для модели. Если mcp не помог достичь результатов, то модель ищет другие пути решения задачи. 
6. Модель при отсутствии результата, используя один инструмент, может вызвать второй инструмент похожий по назначению. Это можно увидеть на повторный промпт *Найди паблик методы в файле Secrets* (который кстати по каким-то причинам не отсеился как sensitive как это было в первом промпте)
![alt](/screenshots/image8.png)
![alt](/screenshots/image9.png)
