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

## Общий диалог Web и iPhone

Оба клиента используют один токен демо-клиента и один `conversationId`. На компьютере адрес API — `http://localhost:8000/bubi/v1`. На iPhone укажите IP компьютера в общей локальной сети вместо `localhost`. Если Web запущен с другого origin, добавьте его в `BUBI_WEB_ORIGINS` в `.env` и пересоздайте сервис API. Несколько origin разделяются запятыми.

1. Отправьте `POST /bubi/v1/conversations` с JSON `{}` и сохраните полученный `conversationId`.
2. С Web отправьте `POST /bubi/v1/conversations/{id}/messages` с телом `{"clientMessageId":"{{$guid}}","text":"Найди последнюю оплату","channel":"WEB"}`. В Postman для проверки повтора сохраните сгенерированный UUID и используйте его повторно.
3. На iPhone выполните `GET /bubi/v1/conversations/{id}`: в истории появятся реплика и ответ с общим `traceId`. На этапе B2 сервер возвращает уточняющий ответ, а `activeDraft` равен `null`.

Диалоги сохраняются в PostgreSQL при перезапуске API. Сброс банковских фикстур сохраняет историю.

## Проверки

В Python 3.12 установите `requirements-dev.txt`. Для интеграционных проверок подготовьте отдельную пустую БД PostgreSQL с именем, оканчивающимся на `_test`. Задайте `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DB_HOST`, `DB_PORT` и `BANK_JWT_SECRET` через окружение или `.env`.

```sh
alembic upgrade head
ruff check .
ruff format --check .
mypy . ../tests
pytest -x -q
```
