# station-max-mcp

Модульный MCP-сервер (Model Context Protocol) на чистом Python stdlib (0 внешних зависимостей) для управления **Яндекс Станцией Макс** (`YNDX-0008`, Android 9 ARM64, root) в связке с **[Quasar Bridge](https://github.com/skrashevich/quasar-bridge)**.

## Возможности

- **Ноль внешних зависимостей** — только стандартная библиотека Python 3.10+, быстрый холодный старт на Android 9 ARM64 (`python-build-standalone` `musl`).
- **Два транспорта из коробки:**
  - `stdio` — автономный запуск прямо на самой колонке (без ПК и сети);
  - `http` — MCP Streamable HTTP (`/mcp`, `/healthz`, опциональный Bearer-токен) для запуска на ПК/сервере.
- **Три бэкенда исполнения команд:**
  - `local` — напрямую через `/system/bin/am` на станции (без shell);
  - `adb` — удалённо через `adb -s <ip>:5555 shell`;
  - `ssh` — удалённо через `ssh -p 2222 root@<ip>`.
- **Модульный реестр инструментов** (`src/station_max_mcp/tools/`) — легко расширяется новыми тулами.

### Текущие инструменты

| Инструмент | Описание |
| --- | --- |
| `open_smarttube` | Открывает SmartTube (`org.smarttube.stable`) на телевизоре. Без параметров открывает главный экран; `url` открывает валидированную ссылку YouTube (`youtube.com` / `youtu.be`); `query` открывает поиск в SmartTube. |

---

## Быстрый старт

### Запуск локально (stdio)
```bash
PYTHONPATH=src python3 -m station_max_mcp --transport stdio --executor local
```

### Запуск по Streamable HTTP (например, на ПК → станция по ADB/SSH)
```bash
PYTHONPATH=src python3 -m station_max_mcp \
  --transport http \
  --host 0.0.0.0 \
  --port 8765 \
  --executor ssh \
  --station-ip 192.168.10.21
```

### Просмотр зарегистрированных инструментов
```bash
PYTHONPATH=src python3 -m station_max_mcp --list-tools
```

---

## Подключение к Quasar Bridge

### Вариант 1: Автономно на Станции Макс (`stdio` + Python 3.12 ARM64 musl)
В `/data/opt/quasar-bridge/config.json`:
```json
"assistant_tools": {
  "enabled": true,
  "mcp_servers": [
    {
      "name": "smarttube",
      "transport": "stdio",
      "command": "/odm/opt/python/bin/python3",
      "args": ["-s", "-B", "-m", "station_max_mcp", "--transport", "stdio", "--executor", "local"],
      "env": {
        "PYTHONPATH": "/data/opt/station-max-mcp/src"
      },
      "allowed_tools": ["open_smarttube"],
      "timeout_ms": 15000,
      "max_result_chars": 4000
    }
  ]
}
```

### Вариант 2: Удалённо по HTTP (`streamable_http`)
```json
"assistant_tools": {
  "enabled": true,
  "mcp_servers": [
    {
      "name": "smarttube",
      "transport": "streamable_http",
      "url": "http://192.168.10.54:8765/mcp",
      "allowed_tools": ["open_smarttube"],
      "timeout_ms": 15000,
      "max_result_chars": 4000
    }
  ]
}
```

Проверка подключения со стороны Quasar Bridge:
```bash
/odm/bin/quasar-bridge -config /data/opt/quasar-bridge/config.json -check-mcp
```

---

## Как добавить новый инструмент

1. Создайте модуль в `src/station_max_mcp/tools/<your_tool>.py` с функцией `register(registry: ToolRegistry) -> None`.
2. Подключите его одной строкой в `src/station_max_mcp/tools/__init__.py` внутри `build_default_registry()`.
3. Добавьте юнит-тест в `tests/` и при необходимости добавьте имя инструмента в `allowed_tools` в `config.json` Quasar Bridge.

---

## Тестирование

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Лицензия

MIT
