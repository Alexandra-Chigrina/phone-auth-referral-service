# Сервис авторизации по номеру телефона (TB4)

Сервис авторизации по номеру телефона с одноразовым кодом (OTP) и реферальной системой (инвайт-коды).  
Поддерживает симуляцию отправки SMS и реального провайдера (SMS Aero), JWT-авторизацию, автодокументацию (Swagger/Redoc), базовый HTML-интерфейс для тестирования и контейнеризацию в Docker.

## Содержание
- [Функционал](#функционал)
- [Стек](#стек)
- [Структура проекта](#структура-проекта)
- [Установка и запуск](#установка-и-запуск)
  - [Локально](#локально)
  - [В Docker](#в-docker)
- [Переменные окружения](#переменные-окружения)
- [Документация API](#документация-api)
- [JWT-авторизация](#jwt-авторизация)
- [Эндпоинты API и примеры](#эндпоинты-api-и-примеры)
- [HTML-демо интерфейс](#html-демо-интерфейс)
- [Модели данных](#модели-данных)
- [Ограничения скорости (Throttling)](#ограничения-скорости-throttling)
- [Тесты и покрытие](#тесты-и-покрытие)
- [Postman-коллекция](#postman-коллекция)
- [Частые проблемы](#частые-проблемы)

---

## Функционал
- Авторизация по номеру телефона:
  - Запросить 4-значный OTP (с серверной задержкой 1–2 сек в симуляции).
  - Верифицировать код → выдать JWT (access/refresh). При первом входе — создать пользователя.
- Реферальная система:
  - У каждого пользователя — уникальный 6-символьный инвайт-код `[A-Z0-9]`.
  - Можно **один раз** активировать чужой инвайт-код (нельзя свой).
  - В профиле виден активированный код и список твоих рефералов.
- Документация: Swagger UI, Redoc, OpenAPI JSON.
- Базовый HTML-интерфейс для ручного тестирования (Django Templates).
- Контейнеризация (Docker + docker-compose, Nginx).

## Стек
- **Backend:** Python, Django, DRF, SimpleJWT, drf-spectacular
- **DB:** PostgreSQL
- **SMS:** Симуляция (stdout) / SMS Aero
- **Deploy:** Docker, Nginx, Gunicorn

## Структура проекта
```
.
├─ .venv/
├─ accounts/
│  ├─ models.py            # User, LoginCode
│  ├─ admin.py             
│  ├─ serializers.py       # RequestCode, VerifyCode, Profile, ActivateInvite
│  ├─ views.py             # API + HTML view
│  ├─ throttles.py         # PhoneRateThrottle (scope="otp")
│  ├─ services.py          # generate_otp(), send_sms(), smsaero
│  ├─ urls.py
│  ├─ tests.py             # тестирование
│  ├─ templates/accounts/  # auth_request.html, auth_verify.html, user_profile.html
│  └─ management/commands/ # кастомная команда createadmin
├─ config/
│  ├─ settings.py
│  ├─ urls.py
│  └─ wsgi.py
├─ nginx/
│  ├─ Dockerfile
│  └─ nginx.conf
├─ htmlcov/
├─ media/
├─ static/
├─ staticfiles/
├─ postman/
│  ├─ api_postman_collection.json
│  ├─ api_postman_environment.json
├─ coverage
├─ .gitignore
├─ .flake8
├─ Dockerfile
├─ docker-compose.yml
├─ .dockerignore
├─ pyproject.toml / poetry.lock
├─ .env
├─ .env.example
├─ manage.py
└─ README.md
```

---

## Установка и запуск

### Локально
1. Подготовьте окружение:
   ```bash
   # c Poetry
   poetry install
   poetry shell
   ```

2. Настройте `.env` (см. образец ниже). Если используете локальную БД — `POSTGRES_HOST=localhost`.

3. Примените миграции и запустите сервер:
   ```bash
   python manage.py migrate
   python manage.py runserver 0.0.0.0:8000
   ```

4. Откройте документацию:
   - Swagger: `http://127.0.0.1:8000/schema/swagger-ui/`
   - Redoc: `http://127.0.0.1:8000/schema/redoc/`
   - HTML-демо: `http://127.0.0.1:8000/`

### В Docker
```bash
docker compose up -d --build
```
- Nginx: `http://localhost` (проксирует на web:8000)
- Swagger: `http://localhost/schema/swagger-ui/`
- Redoc: `http://localhost/schema/redoc/`
- HTML-демо: `http://localhost/`

Полезные команды:
```bash
docker compose logs -f web
docker compose restart web
docker compose down
```

---

## Переменные окружения
Создайте файл `.env` по образцу `.env.sample`:

---

## Документация API
- OpenAPI JSON: `/schema/`
- Swagger UI: `/schema/swagger-ui/`
- Redoc: `/schema/redoc/`

---

## JWT-авторизация
- При успешной верификации OTP получаете `access` и `refresh` токены.
- Дальнейшие защищённые запросы отправляйте с заголовком:
  ```
  Authorization: Bearer <access_token>
  ```
- Обновление access: `POST /token/refresh/` с `{"refresh": "..."}`.

---

## Эндпоинты API и примеры

### 1) Запрос OTP
`POST /auth/request-code/`  
Body (JSON):
```json
{ "phone": "+79991234567" }
```
Успех (`201`):
```json
{
  "detail": "Code sent",
  "debug_code": "1234",
  "provider": "simulated"
}
```
Ошибки (`400/429`):
```json
{ "phone": ["Укажите телефон в формате +79991234567"] }
```
или
```json
{ "detail": "Request was throttled. Expected available in X seconds." }
```

### 2) Верификация OTP → JWT
`POST /auth/verify-code/`  
Body:
```json
{ "phone": "+79991234567", "code": "1234" }
```
Успех (`200`):
```json
{
  "refresh": "<...>",
  "access": "<...>",
  "is_new": true
}
```
Ошибка:
```json
{ "non_field_errors": ["Неверный или просроченный код"] }
```

### 3) Профиль (JWT)
`GET /profile/`  
Headers: `Authorization: Bearer <access>`  
Ответ:
```json
{
  "phone": "+79991234567",
  "invite_code": "A1B2C3",
  "activated_invite": "Z9Y8X7",
  "referrals": ["+79990001122", "+79990003344"]
}
```

### 4) Активироваия чужого инвайт-кода (JWT)
`PATCH /profile/activate-invite-code/`  
Body:
```json
{ "code": "Z9Y8X7" }
```
Успех:
```json
{ "detail": "Invite activated" }
```
Ошибки:
```json
{ "non_field_errors": ["Инвайт-код уже активирован"] }
```
```json
{ "non_field_errors": ["Нельзя активировать свой собственный инвайт-код"] }
```
```json
{ "non_field_errors": ["Инвайт-код не найден"] }
```

### 5) Обновление access по refresh
`POST /token/refresh/`  
Body:
```json
{ "refresh": "<refresh_token>" }
```
Ответ:
```json
{ "access": "<new_access_token>" }
```

---

## HTML-демо интерфейс
- Домашняя: `/` (редирект на запрос кода)
- Запрос кода: `/auth/request/` — форма отправки телефона
- Верификация: `/auth/verify/` — форма ввода телефона и кода
- Профиль: `/user_profile/` — страница профиля (показывает код пользователя, активированный код и рефералов)

---

## Модели данных

### `User` (кастомный)
- `phone` (unique, логин)
- `invite_code` (unique) — генерируется при первом запросе профиля/успешной верификации
- `referred_by` (FK → User) — кто меня пригласил; обратная связь: `users` — мои рефералы
- `avatar` (optional)
- `date_joined`

### `LoginCode` (OTP)
- `phone`
- `code_hash` (хэш 4-значного кода)
- `created_at`, `expires_at`
- `attempt_count`, `is_used`

> Коды хранятся **только в хэшированном виде**; проверка учитывает срок действия и статус.

---

## Ограничения скорости (Throttling)
Задано глобально в `REST_FRAMEWORK` + отдельный throttle по телефону:
- `otp` (по телефону или по IP): **5/мин**
- `anon`: **100/мин**
- `user`: **200/мин**

При превышении — `429 Too Many Requests`.

---

## Тесты и покрытие
```bash
python manage.py test
coverage run --source='.' manage.py test
coverage report
coverage html  # отчет в htmlcov/index.html
```
Требование по диплому: покрытие **≥ 75%** основных функций.

---

## Postman-коллекция

Готовые файлы уже лежат в репозитории в папке **`postman/`**:

- `postman/postman_collection.json` — коллекция запросов
- `postman/postman_environment.json` — окружение (переменные `base_url`, `access_token`, `refresh_token`)

### Как импортировать
1. Откройте Postman → **Import** → **Files** и выберите оба файла из папки `postman/`  
   — или просто перетащите всю папку `postman/` в окно Postman.
2. Выберите импортированное окружение **PhoneAuth Env** (или своё) перед выполнением запросов.
3. При необходимости обновите переменные:
   - `base_url`: `http://127.0.0.1:8000` (локально) или `http://localhost` (через Docker/nginx)
   - `access_token` и `refresh_token`: подставьте после успешной верификации OTP.


---

## Частые проблемы
- **В ответе `provider: simulated`, хотя поставлен `SMS_PROVIDER=smsaero`:**
  - Перезапустите процесс/контейнер (`docker compose up -d --build`).
  - Убедитесь, что `.env` подхватывается текущим процессом.
  - Проверьте лишние пробелы/символы.
- **429 Too Many Requests:**
  - Сработал throttling (`otp` 5/мин по телефону/IP, `anon`/`user` глобально).

---

### Быстрый старт

- `poetry install && poetry shell`
- Create `.env` (see `.env.example`), run:
  - `python manage.py migrate`
  - `python manage.py runserver`
- Docs: `/schema/swagger-ui/`, `/schema/redoc/`
- Flow:
  1) `POST /auth/request-code/` → send OTP
  2) `POST /auth/verify-code/` → get JWT
  3) `GET /profile/` (Bearer) → invite code & referrals
  4) `PATCH /profile/activate-invite-code/` (Bearer) → activate someone\'s code
