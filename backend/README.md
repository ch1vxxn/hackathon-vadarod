# BUBI Backend

## Локальный запуск

В каталоге `backend` скопируйте `.env.example` в `.env`. Укажите пароль локальной БД и секрет JWT длиной от 32 байт. Секрет можно сгенерировать командой `python -c "import secrets; print(secrets.token_hex(32))"`.

```sh
docker compose up --build -d --wait
docker compose exec api python -m app.cli token 2000000020
```

Swagger открыт на http://localhost:8000/docs. Для банковских GET передавайте `Authorization: Bearer <токен>` и отдельный UUID в `X-Request-ID`. Токен действует 12 часов и привязан к одному клиенту. Для проверки остатка в 18 BYN выпустите токен для клиента `2000000022`.

Фикстуры берутся из `docs/api-reference/api-bank` и загружаются при первом запуске. Если один IBAN встречается у нескольких клиентов, остаток определяется по ID клиента и IBAN. Для счетов без данных об остатке API возвращает `ACCOUNT_BALANCE_UNAVAILABLE`. Все денежные операции относятся к симуляции.

Для контрагентов с несколькими счетами справочник возвращает отдельную запись на каждый счёт. Если в пакете есть связь с клиентом, но нет записи в справочнике, реквизиты из такой связи в API недоступны.

Сброс банковских данных между прогонами:

```sh
docker compose exec api python -m app.cli reset
```

## Проверки

В Python 3.12 установите `requirements-dev.txt`. Для интеграционных проверок подготовьте отдельную пустую БД PostgreSQL с именем, оканчивающимся на `_test`. Задайте `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DB_HOST`, `DB_PORT` и `BANK_JWT_SECRET` через окружение или `.env`.

```sh
alembic upgrade head
ruff check .
ruff format --check .
mypy . ../tests
pytest -x -q
```
