# Allied Testing Knowledge Assistant

Учебный RAG-ассистент, отвечающий на вопросы по документам
об Allied Testing.

## Возможности

- Семантический поиск в PostgreSQL с расширением pgvector.
- Локальная генерация ответов через Ollama.
- FastAPI: чтение, создание, изменение и удаление документов.
- Собственный веб-интерфейс и сохранение истории чатов.
- Трассировка через Langfuse.
- Интеграционные API-тесты и браузерный Selenium-тест.
- Ручной запуск браузерного теста через GitHub Actions и Selenoid.

## Архитектура

Вопрос → эмбеддинг → поиск документов → контекст для модели →
ответ → интерфейс.

Используемые модели:

- `nomic-embed-text` — эмбеддинги размерностью 768;
- `qwen3:1.7b` — генерация ответов.

## Требования

- Windows и PowerShell.
- Python 3.13 для локального приложения.
- Git.
- Docker Desktop в режиме Linux containers.
- Ollama.

GitHub Actions запускает браузерный тест на Python 3.12
в собственном Linux runner.

## Первоначальная установка

Выполняйте команды из корня проекта.

```powershell
git clone https://github.com/oleaproca0-cell/AI.git
cd AI

py -3.13 -m venv venv313
.\venv313\Scripts\python.exe -m pip install -r requirements.txt
.\venv313\Scripts\python.exe -m pip install -r requirements-ui.txt
```

Скопируйте `.env.example` в `.env`, если `.env` ещё не существует.
Установите собственные пароли. Пароль в `AT_DB_DSN` должен совпадать
с `POSTGRES_PASSWORD`.

Файл `.env` содержит секреты и не должен попадать в Git.

Загрузите модели:

```powershell
ollama pull nomic-embed-text
ollama pull qwen3:1.7b
```

Ollama должна быть запущена.

## Создание базы знаний

Запустите PostgreSQL:

```powershell
docker compose --env-file .env -f db/docker-compose.yaml up -d postgres
docker exec at_postgres pg_isready -U vlada -d at_data_db
```

Дождитесь сообщения `accepting connections`.

Создайте схему:

```powershell
Get-Content -Raw .\db\init.sql | docker exec -i at_postgres psql -v ON_ERROR_STOP=1 -U vlada -d at_data_db
```

Только для новой, пустой базы загрузите Markdown-документы из `files/`:

```powershell
.\venv313\Scripts\python.exe localdb.py
.\venv313\Scripts\python.exe embeddings.py
```

`localdb.py` разделяет документы по заголовкам и добавляет записи.
Повторный запуск может создать дубликаты.

`embeddings.py` обрабатывает записи, у которых отсутствует хотя бы
один из векторов. Проверяйте вывод: эти скрипты печатают ошибки,
но не обязательно завершаются с ненулевым кодом.

Проверка результата:

```powershell
docker exec at_postgres psql -U vlada -d at_data_db -c "SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE page_vector IS NULL OR title_vector IS NULL OR context_vector IS NULL) AS incomplete FROM at_data;"
```

Ожидается `total > 0` и `incomplete = 0`.

Не удаляйте и не перемещайте файлы внутри `db/pgdata`.

## Запуск приложения

Порядок: PostgreSQL → Ollama → API → интерфейс.

```powershell
docker start at_postgres
```

В первом терминале:

```powershell
.\venv313\Scripts\python.exe atassistantapi.py
```

Во втором терминале:

```powershell
.\venv313\Scripts\python.exe gradio_app.py
```

Адреса:

- Интерфейс: http://127.0.0.1:7860
- Документация API: http://127.0.0.1:8000/docs
- Классический интерфейс Gradio: http://127.0.0.1:7860/classic/

История чатов хранится в схеме `allied_ui` PostgreSQL.
История привязана к браузерной cookie; это не система пользовательских
аккаунтов.

## API-тесты

При работающих PostgreSQL, Ollama и API:

```powershell
.\venv313\Scripts\python.exe attest.py
.\venv313\Scripts\python.exe test-api.py
```

`attest.py` проверяет CRUD, поиск и обработку некорректных запросов.
Он создаёт собственные тестовые записи и удаляет их после проверки.

`test-api.py` проверяет ответ на вопрос о годе основания компании.

## Браузерный тест через Selenoid

```powershell
docker pull selenoid/vnc_chrome:128.0
docker compose -f selenoid/docker-compose.yaml up -d
```

Панель: http://127.0.0.1:8082

Чтобы Chrome внутри Docker мог открыть приложение, остановите
интерфейс и запустите его так:

```powershell
$env:UI_HOST = "0.0.0.0"
.\venv313\Scripts\python.exe gradio_app.py
```

Этот режим делает интерфейс доступным через сетевые интерфейсы
компьютера. Для обычного локального запуска используйте `127.0.0.1`.

В другом терминале:

```powershell
$env:SELENOID_URL = "http://127.0.0.1:4444/wd/hub"
$env:UI_URL = "http://host.docker.internal:7860"
.\venv313\Scripts\python.exe test_selenium.py
```

Тест отправляет вопрос и проверяет наличие `2000` в ответе.

Если `SELENOID_URL` не задан, тест использует локальный Edge.

## GitHub Actions

Workflow: `.github/workflows/browser-test.yml`.

Запуск: GitHub → Actions → Browser test → Run workflow.

Необходимы:

- включённый компьютер и Docker Desktop;
- зарегистрированный и подключённый self-hosted runner
  с метками `linux` и `x64`;
- работающие PostgreSQL, Ollama, API, интерфейс и Selenoid;
- доступность интерфейса по `host.docker.internal:7860`.

Runner регистрируется для собственного репозитория через
Settings → Actions → Runners. Его конфигурация находится
в `actions-runner/`; секреты регистрации не публикуются.

Workflow скачивает тест из GitHub и проверяет уже запущенное
локальное приложение. Он не разворачивает приложение с нуля.

## Langfuse

Langfuse разворачивается отдельно; его Docker Compose не входит
в этот репозиторий.

После запуска Langfuse создайте проект и API-ключи. В `.env` укажите:

- `LANGFUSE_TRACING_ENABLED=true`
- `LANGFUSE_BASE_URL`
- `LANGFUSE_PUBLIC_KEY`
- `LANGFUSE_SECRET_KEY`
- `LANGFUSE_TIMEOUT=30`

Перезапустите API. В Langfuse появляются записи `answer`
с вложенными шагами `embed` и `ollama-chat`.

## Ограничения и проверенные результаты

- API-тесты прошли локально.
- Браузерный тест прошёл локально через Edge и через Selenoid.
- Browser test #1 успешно прошёл в GitHub Actions.
- Трассировка Langfuse проверена отдельно.
- На компьютере с 5,8 ГБ RAM совместный запуск Langfuse
  и Chrome в Docker приводил к нестабильной работе.
  Успешный прогон Selenoid выполнен с остановленными
  сервисами Langfuse и отключённой трассировкой API.
- Полная установка на чистом компьютере пока не проверена.
- Ответы зависят от содержания базы знаний и найденного контекста.