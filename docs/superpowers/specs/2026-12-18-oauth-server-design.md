# OAuth-сервер в moses (для MCP-подключений к Cashflow)

**Дата:** 2026-12-18
**Статус:** реализовано в moses 0.20.0 по ответам владельца от 2026-12-18 (раздел 19); MBank ID на веб-странице: контракт в moses 0.20.0, провайдер в `django-moses-mbankid` (раздел 5.1, «Дизайн»)
**Версия moses:** 0.19.1 -> 0.20.0 (аддитивно, по умолчанию выключено)
**Потребитель:** `cashway_backend` (Django 5.2, DRF, Redis-кэш, moses через poetry)

## 1. Зачем и границы

Владелец хочет, чтобы внешние ИИ-клиенты (Claude, ChatGPT, Cursor, MCP Inspector и т.п.)
подключались к аккаунту пользователя Cashflow через MCP. Для этого нужен
стандартный OAuth 2.1-сервер: пользователь в браузере входит, видит экран согласия и
выдаёт клиенту ограниченный набор прав (scopes).

Разделение ответственности (решение владельца, не меняется):

| Слой | Кто | Что делает |
|---|---|---|
| Вход пользователя | moses | логин в браузере (MBank ID, пароль, SMS-код, TOTP), JWT приложения |
| OAuth-протокол | django-oauth-toolkit (DOT) 3.4+ | authorization code + PKCE, refresh, отзыв, DCR, метаданные |
| Склейка, экран согласия, scopes, лимиты, отзыв | **moses** (новый подпакет `moses/oauth/`) | эта спецификация |
| MCP-слой (JSON-RPC, tools) | `cashway_backend/project/mcp/` | не часть moses, сторонних MCP-пакетов нет |

Вне границ: сам MCP-слой; ограничение выдачи телефонов (делается в cashway_backend,
раздел 15); экран «Подключённые приложения» во Flutter (нужны только эндпоинты,
раздел 7); CIMD (поддержка заложена настройкой, по умолчанию выключена, вопрос 8).

## 2. Решения владельца (зафиксированы)

1. moses = вход, DOT = OAuth. MCP-слой тонкий, внутри cashway_backend, moses его не касается.
2. Scopes живут в `MOSES`-конфиге проекта (реестр `{scope: описание на ru/en/kg}`);
   moses читает конфиг, показывает на экране согласия, проверяет permission-классом
   `RequiresScope`. Токены обычного входа (JWT приложения) имеют все scopes.
   Доставка кода (SMS или Telegram) определяется `SEND_SMS_HANDLER` проекта, moses различий не знает.
3. Список scopes cashflow (25): `profile:read, profiles:read, games:read, seasons:read,
   standings:read, participations:read, wallet:read, passes:read, events:read, ads:read,
   community:read, notifications:read, gallup:read, games:signup, games:leave,
   games:create, games:update, games:delete, games:score, feedback:write,
   certificates:gift, certificates:claim, follows:write, ads:write, invite:write`.
   Оплаты, редактирование профиля, удаление аккаунта и коды подтверждения не входят
   ни в один scope.
4. Токены: access 5 минут, refresh 90 дней, в БД (DOT, не JWT), отзыв мгновенный,
   авто-отзыв при удалении аккаунта и смене пароля. Лимит 20 запросов в минуту на
   пару (пользователь, приложение) (настройка в MOSES, решение владельца 2026-12-18), ответ
   429 «Слишком много запросов. Подождите минуту и попробуйте снова.»
5. Регистрация клиентов: открытая DCR; на экране согласия название клиента, домен
   redirect URI и пометка «непроверенное приложение». Поддержать MCP-требования
   (метаданные `/.well-known/oauth-authorization-server` и protected-resource,
   `WWW-Authenticate` при 401).
6. Страница согласия в браузере: вход через MBank ID, логин/пароль, **SMS/Telegram-код (OTP)**
   (решение владельца 2026-12-18) и TOTP для суперюзеров. Только существующие аккаунты, новые
   на этой странице не создаются. Первый шаг плана: spike — работает ли MBank ID на веб-странице вне
   приложения; если нет, зафиксировать в спецификации, не молча отрезать.
7. Тексты согласия на ru/en/kg (код кыргызского `kg`, как в `LANGUAGE_CHOICES`; кыргызские
   тексты это черновик, нужна вычитка носителем) (раздел 11); описания scope по одному
   короткому предложению, хранятся в конфиге проекта.
8. Суперюзеры могут подключаться (видят телефоны); ведущие как обычные пользователи;
   телефоны других людей через OAuth-токены не отдаются обычным игрокам и ведущим
   (реализуется в cashway_backend; точка интеграции: признак «запрос по OAuth-токену»
   на request, раздел 15).
9. Нужны эндпоинты списка подключений и отзыва для экрана «Подключённые приложения».

## 3. Что подтверждено документацией DOT (3.4.x, читалось 2026-12-18)

- Релизы: 3.4.0 (2026-07-23, роль MCP authorization server), 3.4.1 (2026-08-21), 3.4.2
  (2026-12-03). После 3.4.2 в `master` уже есть изменения (Django 5.2 и Python 3.11
  минимум; DCR принимает `logo_uri/client_uri/policy_uri/tos_uri`; троттлы DRF по
  клиенту; `can_introspect`). **Закрепляем `django-oauth-toolkit>=3.4.2,<4.0`.**
  moses требует Python >=3.13 и Django 5.2, совместимо.
- 3.4.0: RFC 8414 (метаданные сервера), RFC 9728 (метаданные ресурса), RFC 7591/7592
  (DCR + управление), CIMD, RFC 8707 (resource indicators, привязка токена к
  аудитории), RFC 9700, RFC 9207 (`iss`). Ключевое в 3.4.1: redirect URI теперь
  сравнивается точно (без query и фрагмента); отзыв access-токена отзывает и связанный
  refresh.
- Настройки DOT (`OAUTH2_PROVIDER`): `SCOPES`/`SCOPES_BACKEND_CLASS`, `DEFAULT_SCOPES`,
  `PKCE_REQUIRED` (True по умолчанию), `ACCESS_TOKEN_EXPIRE_SECONDS`,
  `REFRESH_TOKEN_EXPIRE_SECONDS` (идле-срок, проверяется при предъявлении),
  `ROTATE_REFRESH_TOKEN` (True), `REFRESH_TOKEN_REUSE_PROTECTION`,
  `REFRESH_TOKEN_GRACE_PERIOD_SECONDS`, `ALLOWED_REDIRECT_URI_SCHEMES`,
  `ALLOW_LOCALHOST_LOOPBACK`, `REDIRECT_URI_VALIDATOR`, `DCR_ENABLED`,
  `DCR_REGISTRATION_PERMISSION_CLASSES`, `DCR_REGISTRATION_TOKEN_EXPIRE_SECONDS`,
  `CIMD_ENABLED`, `RESOURCE_SERVER_TOKEN_RESOURCE_VALIDATOR`,
  `OAUTH2_PROTECTED_RESOURCE_IDENTIFIER`, `OAUTH2_PROTECTED_RESOURCE_AUTHORIZATION_SERVERS`,
  `OIDC_ISS_ENDPOINT` (issuer явно), `COMPLIANT_BCP_RFC9700_*` (S256-only PKCE, запрет
  implicit/password, хранение токенов хэшами, `iss` в ответе авторизации, запрет
  токена в query), `REQUEST_APPROVAL_PROMPT`, `PAR_ENABLED` (включён по умолчанию).
- DCR: `POST /<prefix>/register/` -> 201 с `client_id`, `registration_access_token`,
  `registration_client_uri`; `GET/PUT/DELETE /register/{client_id}/` по RFC 7592.
  По умолчанию регистрация только для сессионных пользователей; открыть её можно
  `oauth2_provider.dcr.AllowAllDCRPermission` или своим permission-классом
  (`has_permission(request)`). **Встроенного троттлинга регистрации нет**, документация
  прямо советует ограничивать эндпоинт. Приложения, созданные через DCR, получают
  `registration_source="dcr"` и по умолчанию `can_introspect=True`.
- DCR принимает любые `grant_types` из поддерживаемых (по одному на клиента) и методы
  `private_key_jwt`/`client_secret_jwt` (последний тянет `jwks_uri` наружу, SSRF-поверхность).
  Это нужно сузить (раздел 8).
- Экран согласия: шаблон `oauth2_provider/authorize.html`; контекст `scopes`,
  `scopes_descriptions`, `application`, `redirect_host`, `client_id_host` (CIMD).
  Отдельной пометки «непроверенный» DOT не рисует, её делаем сами. Шаблоны
  переопределяются папкой `oauth2_provider/` с тем же именем.
- Кастомный бэкенд scope: `BaseScopes` с `get_all_scopes/get_available_scopes/get_default_scopes`,
  подключается `SCOPES_BACKEND_CLASS`. Через него реестр из `MOSES` попадает в DOT.
- DRF-часть DOT: `OAuth2Authentication`, `TokenHasScope` и т.д., `OAuth2ProtectedResourceAuthentication`
  (добавляет `resource_metadata` в `WWW-Authenticate`). Throttle DOT ключуется по клиенту,
  не по токену, нам не подходит.
- Метаданные: `metadata_urlpatterns` монтируются **в корень домена** для строгих клиентов
  (`/.well-known/oauth-authorization-server`, `/.well-known/oauth-protected-resource[/path]`),
  сам OAuth под префиксом. Маршрут ресурса называется `oauth-resource-metadata`.
- Management-команды: `cleartokens`, `cleardcrapplications`, `clearcimdapplications`,
  `createapplication`.

Результаты spike по исходникам DOT 3.4.2 (2026-12-18, закрывают прежние «не подтверждено»):

- Метаданные и `WWW-Authenticate` строят ссылки через `reverse("oauth2_provider:<имя>")`
  (`authorize`, `token`, `revoke-token`, `introspect`, `dcr-register`, `oauth-resource-metadata`).
  Поэтому все маршруты moses лежат в **одном** модуле с `app_name = "oauth2_provider"` и
  подключаются **одним** `include` в корень домена (раздел 7), а не двумя.
- `introspection_endpoint` рекламируется только если маршрут `introspect` зарегистрирован; мы
  его не монтируем, поле отсутствует.
- DCR-view подклассируется (`DynamicClientRegistrationView.post`), так что лимит по IP и сужение
  делаются в подклассе. DCR 3.4.2 сам принимает только методы `none/client_secret_basic/
  client_secret_post` (`jwks`/`jwks_uri` не читает), но допускает `grant_types` implicit,
  password, client_credentials, device_code: их мы отклоняем.
- Токен без `resource` у DOT **не проверяется по аудитории** (считается неограниченным), поэтому
  обязательность `resource` обеспечиваем сами на `/authorize/` (`OAUTH_REQUIRE_RESOURCE`) и сверяем
  с `OAUTH_ALLOWED_RESOURCES` точным совпадением.
- Без `scope` DOT подставляет `DEFAULT_SCOPES`; пустой набор он принял бы, поэтому `invalid_scope`
  выдаём сами.
- В 3.4.2 нет настройки `REDIRECT_URI_VALIDATOR`, поля `can_introspect` и команды
  `cleardcrapplications` (они появились в `master` после 3.4.2). Схемы redirect URI DOT берёт из
  списка `ALLOWED_REDIRECT_URI_SCHEMES`, поэтому «любая схема кроме запрещённых» делается списком с
  переопределёнными `__contains__` и `__iter__` (схемы регистрируемых URI передаются через
  `contextvars` на время DCR-запроса). Очистку брошенных клиентов делает наша команда
  `clear_unused_oauth_clients`, `cleartokens` есть в DOT.

## 4. Архитектура

```
Клиент (MCP) --1--> GET /.well-known/oauth-protected-resource/mcp   (RFC 9728)
             --2--> GET /.well-known/oauth-authorization-server     (RFC 8414)
             --3--> POST /oauth/register/                           (DCR, открыто, лимит по IP)
             --4--> браузер: GET /oauth/authorize/?...&code_challenge=...&resource=...
                       |- нет сессии -> /oauth/login/ (пароль | SMS-код | MBank ID) + TOTP
                       `- экран согласия (название, домен, «непроверенное», scopes) -> Разрешить
             --5--> POST /oauth/token/ (code + code_verifier) -> access (5 мин) + refresh (90 дн)
             --6--> POST /mcp/  Authorization: Bearer <opaque>   -> JWTAuthentication
                       |- токен с 2 точками -> JWT приложения (все scopes)
                       `- иначе -> DOT AccessToken (scopes из токена) + лимит 20/мин
Приложение (Flutter) --JWT--> GET/DELETE /moses/oauth/connections/   (отзыв)
```

Принцип: в moses живёт только то, чего нет в DOT (логин-страница, согласие, scopes из
конфига проекта, склейка двух типов токенов, лимит по токену, отзыв по событиям).
Протокол не переписываем.

Пакет: `moses/oauth/` (`defaults.py`, `conf.py`, `scopes.py`, `permissions.py`, `authentication.py`,
`views.py` (согласие), `login.py`, `urls.py`, `gate.py`, `signals.py`, `revoke.py`, `dcr.py`,
`connections.py`, `errors.py`, `checks.py`; лимит и default-deny внутри `authentication.py`), шаблоны в
`moses/templates/`; всё отвечает 404 при `OAUTH_ENABLED=False`. Отдельного `throttle.py` нет.
Проверка значений `MOSES` в `moses/conf.py`; системные проверки `moses.E020` (ослабленный `OAUTH2_PROVIDER`),
`E021` (чужой бэкенд scopes), `E030` (опечатка в `required_scopes`) в `checks.py`.
DOT ставится как опциональная зависимость: `django-moses[oauth]`. Импорты DOT ленивые,
установка без `[oauth]` и без флага не меняется.

## 5. Spike: MBank ID на веб-странице (ШАГ 1 ПЛАНА, до остального кода)

**Что известно** (из `cashway_backend/docs/superpowers/specs/2026-09-09-mbank-id-login-design.md` и
кода `django-moses-mbankid` 0.1.6):

- Поток целиком клиентский: клиент сам генерирует PKCE, открывает
  `https://mbank.cbk.kg/oauth2/v1/api/auth`, пользователь подтверждает **внутри приложения
  MBank**, банк редиректит на `redirect_uri` с параметром `token` (это auth-code, TTL 120 с)
  и `state`. Бэкенд (`MbankIdSignInCompleteView`) меняет код (`grant_type=authorization_token`),
  берёт `user_info`, находит/создаёт `CustomUser` по телефону.
- Веб уже поддержан: у Flutter Web (`app.cashflow.kg`) свой redirect_uri. Значит
  веб-редирект у банка работает; вопрос в **нашем** новом redirect_uri и в браузерном UX.
- Сервисы `exchange_code_for_tokens` / `fetch_user_info` уже отдельны от view; логика
  «найти или создать пользователя» сидит внутри view.

**Что неизвестно и проверяется spike-ом:**

1. Разрешит ли банк зарегистрировать ещё один redirect_uri
   (`https://api.cashflow.kg/oauth/login/mbankid/callback/`, на staging свой). Открытый
   пункт старой спеки: один `client_id` на несколько redirect_uri или пары.
2. UX на десктопе без телефона под рукой: что показывает `mbank.cbk.kg` (QR/ввод номера
   или только deep link в приложение).
3. UX на телефоне в Safari/Chrome: открывается ли приложение MBank, возвращается ли
   пользователь в тот же браузер и на тот же URL; не теряется ли сессия Django (cookie
   `SameSite=Lax` переживает возврат верхнего уровня, должно работать).
4. Что хранить между шагами: `code_verifier`, `state`, `next` лежат в Django-сессии;
   `state` должен проверяться при возврате (защита от CSRF логина).

**Объём spike (минимум, без продакшн-кода):** во вспомогательной ветке `django-moses-mbankid`
вынести из view функцию `authenticate_with_mbankid(code, code_verifier, redirect_uri, state,
domain, allow_create) -> (user, created)` (рефакторинг чистый, view остаётся тонким);
на staging поднять временную страницу `login/mbankid/` (start + callback) и пройти поток
вручную на десктопе и телефоне. Результат записывается сюда, в раздел 5.1 «Результат spike»
(дата, что работает, что нет), и владельцу уходит сообщение.

**Критерий:**
- Работает на телефоне и десктопе -> MBank ID входит в страницу логина как провайдер.
- Работает только на телефоне -> провайдер остаётся, на десктопе страница показывает
  подсказку «откройте эту страницу на телефоне или войдите по SMS-коду».
- Не работает вообще (банк не регистрирует redirect_uri / нет браузерного сценария) ->
  логин-страница выходит с паролем и SMS-кодом, MBank ID вписывается в раздел 5.1 как
  **отложенный с причиной**, владельцу сообщается явно. Молча не отрезаем.

Архитектурно moses не импортирует `mbankid` (пакет приватный, по договору с банком
протокол нельзя публиковать). Контракт: moses определяет интерфейс
`WebLoginProvider` (`key`, `label(lang)`, `start(request) -> HttpResponse`,
`callback(request) -> user | error`), проект перечисляет провайдеры в
`MOSES["OAUTH_LOGIN_PROVIDERS"]`, а `mbankid` отдаёт реализацию
`mbankid.web.MbankIdWebLoginProvider`.

### 5.1 Результат spike (2026-12-18)

**Метод и оговорка.** Разбор кода `django-moses-mbankid` 0.1.6, спецификации интеграции
(`cashway_backend/docs/superpowers/specs/2026-09-09-mbank-id-login-design.md`) и клиента
Flutter (`mbank_id_auth_launcher.dart`). Живой проход у банка (кабинет партнёра, телефон с
приложением MBank) из этого окружения невозможен, поэтому пункты 2 и 3 ниже **не проверены
вживую**.

**Подтверждено по коду.**
- Поток целиком браузерный и без нашего приложения: `GET https://mbank.cbk.kg/oauth2/v1/api/auth`
  (`client_id`, `redirect_uri`, `scope`, `state`, `response_type=token`, `code_challenge`,
  `code_challenge_method=S256`), банк возвращает пользователя на `redirect_uri?token=<код, 120 с>&state=`,
  бэкенд меняет код (`POST {BASE}/oauth2/v1/api/token`, `grant_type=authorization_token`, нужны тот же
  `redirect_uri`, `code_verifier`, `state`, `client_secret`) и читает `user_info`. Сервисы
  `exchange_code_for_tokens` и `fetch_user_info` пакета уже отделены от view.
- Flutter Web (`app.cashflow.kg`) уже проходит этот поток в обычном браузере (redirect_uri
  `https://app.cashflow.kg/mbankid/callback`), значит банк обслуживает браузерный сценарий.
- Универсальная ссылка iOS не мешает: AASA относится к `app.cashflow.kg`, наш адрес на
  `api.cashflow.kg` останется в Safari.
- `code_verifier`, `state`, `next` хранятся в Django-сессии; `state` сверяется при возврате.

**Не проверено вживую (нужны банк и телефон).**
1. Согласует ли банк ещё один redirect_uri (`https://api.cashflow.kg/oauth/login/mbankid/callback/`,
   staging свой) на том же `client_id`; регистрирует его владелец (redirect_uri задаём мы, совпадение
   побайтовое на `/auth` и `/token`).
2. Что показывает `mbank.cbk.kg` на десктопе (подтверждение происходит внутри приложения MBank, то есть
   телефон нужен в любом случае).
3. Возврат в тот же браузер на телефоне.

**Вердикт: MBank ID на веб-странице технически выполним, но в этой версии НЕ подключён.**
Причины: нет подтверждённого redirect_uri у банка, нет живой проверки, и пакет `mbankid` до выхода
moses 0.20.0 ограничен `django-moses <0.20`. Логин-страница выходит с паролем и SMS/Telegram-кодом;
контракт `WebLoginProvider` в moses реализован и покрыт тестами на фейковом провайдере, так что
MBank ID добавляется без правок moses: в `django-moses-mbankid` класс
`mbankid.web.MbankIdWebLoginProvider` (`start`: PKCE + `state` в сессию, редирект на `/auth`;
`callback`: сверка `state`, `exchange_code_for_tokens`, `fetch_user_info`, поиск существующего
пользователя по телефону с `+` без создания, привязка `MbankIdentity`), и запись в
`MOSES["OAUTH_LOGIN_PROVIDERS"]`. Отложено до согласования redirect_uri с банком.

### 5.1 Дизайн MBank ID на странице согласия (решение владельца, 2026-12-18)

Банку регистрируется **новый redirect_uri** на api; банк возвращает браузер прямо на страницу moses, пересылок нет.

**Контракт (меняется только вместе в обоих пакетах и у банка):**

| Что | Значение |
|---|---|
| redirect_uri у банка | prod `https://api.cashflow.kg/oauth/login/mbankid/callback/`, staging `https://staging-api.cashflow.kg/oauth/login/mbankid/callback/`; совпадение побайтовое, включая слэш в конце, на `/auth` и `/token`. Задаётся настройкой проекта `MBANKID['WEB_REDIRECT_URI']` (читает провайдер из `django-moses-mbankid`, moses её не использует) |
| callback-URL в moses | `GET /oauth/login/mbankid/callback/?token=<код>&state=<state>` (общий маршрут `/oauth/login/<key>/callback/`, `key='mbankid'`) |
| `state` | случайный (`moses.oauth.login.issue_state(request)`), одноразовый, хранится в сессии Django на домене api вместе с PKCE verifier; cookie `SameSite=Lax` переживает возврат верхнего уровня |

**Порядок:** `GET /oauth/login/mbankid/` (провайдер `start`: `issue_state`, PKCE verifier в сессию, редирект на `/auth` банка) ->
подтверждение в приложении MBank -> банк на `redirect_uri?token=..&state=..` -> `provider_callback`.

**Что делает moses** (`provider_callback`, общий для всех провайдеров): `state` обязателен и совпадает с выданным в этой
сессии (сравнение постоянного времени); значение одноразовое, при несовпадении провайдер не вызывается и страница входа
показывается снова (400). Дальше `provider.callback(request)`: вернул активного пользователя -> обычное продолжение потока
авторизации (`finish_login`, затем `/oauth/authorize/` и согласие); `None` -> «Неверный номер или код.»;
`WebLoginError(key)` -> текст `key` (`provider_no_account`, `provider_failed`) на странице входа.

**Что делает `mbankid.web.MbankIdWebLoginProvider`** (`django-moses-mbankid` 0.2.0): обмен кода (`exchange_code_for_tokens`),
`fetch_user_info`, поиск пользователя по телефону с `+` на `OAUTH_SITE_DOMAIN`, привязка `MbankIdentity`. **Новые аккаунты
не создаются**: нет такого телефона (или аккаунт неактивен) -> `WebLoginError('provider_no_account')`.

**Единый redirect_uri для всех потоков (решение владельца, 2026-12-18).** Тот же адрес банка используют OAuth-страница,
мобильное приложение и Flutter web. `provider_callback` различает их по `state`: совпал с сессией -> вход как выше; не совпал ->
необязательный хук `WebLoginProvider.foreign_callback(request) -> HttpResponse | None`; `None` -> 400 как раньше. Провайдер
`mbankid` при заданном `MBANKID['WEB_RELAY_URL']` (например `https://app.cashflow.kg/mbankid/callback`) отвечает 302 на этот
фиксированный URL с query без изменений (только GET, адрес берётся из настройки, не из запроса: open redirect исключён),
вход завершает клиент через `POST /mbankid/token/complete/`. Этот эндпоинт (`django-moses-mbankid` 0.3.0) сверяет `redirect_uri`
с `WEB_REDIRECT_URI` + `LEGACY_REDIRECT_URIS` (старые адреса app.cashflow.kg на переходный период, потом убрать).

Остаётся: владелец регистрирует redirect_uri у банка; живой проход (телефон с MBank) не проверен.

## 6. Модель данных и миграции

**Новых моделей moses не добавляет.** Используются стандартные модели DOT, без swap:

| Модель DOT | Использование |
|---|---|
| `Application` | зарегистрированный клиент (DCR), `registration_source="dcr"`; `user` пуст |
| `Grant` | одноразовый auth-code (60 с по умолчанию) |
| `AccessToken` | `scope`, `expires`, `user`, `application`, `source_refresh_token` |
| `RefreshToken` | идле-срок 90 дней, ротация, `revoked` |

Почему без swap: нам не нужны свои поля (все «непроверенные», подтверждения нет),
а swap-миграции DOT 3.4 требуют бэкфилла контрольных сумм. Цена: добавить своё поле в
`Application` позже будет дорого (риск 4).

Миграции:
- moses: **миграции нет**. (Отдельно: у потребителя `makemigrations --check` уже показывает
  одну старую ожидающую миграцию moses `0009` из-за дрейфа `LANGUAGE_CHOICES`/`Meta`,
  к этой работе не относится; не смешивать, не лечить в этой ветке.)
- Потребитель: добавить `oauth2_provider` в `INSTALLED_APPS` и выполнить миграции DOT.
  Миграции DOT используют `swappable_dependency(AUTH_USER_MODEL)`, и FK на пользователя
  получается UUID (PK `CustomUser` это UUID); проверить на пустой БД и на копии staging.
- `moses` должен стоять в `INSTALLED_APPS` **раньше** `oauth2_provider` (шаблон
  `oauth2_provider/authorize.html` из moses должен победить, как сейчас с `admin/login.html`).
- Включить хранение токенов хэшами (`COMPLIANT_BCP_RFC9700_TOKEN_STORAGE=True`) **до**
  первой выдачи токена: включение позже оставляет старые токены в открытом виде.
- Чистка: celery beat ежедневно `cleartokens` и `cleardcrapplications` (брошенные DCR-клиенты
  без токенов старше `OAUTH_DCR_UNUSED_TTL_DAYS`); добавляется в cashway_backend.

## 7. Эндпоинты

Две точки подключения в проекте-потребителе:

```python
# project/urls.py
path('moses/', include(moses_urls)),             # как сейчас; + oauth/connections/ (404 при OAUTH_ENABLED=False)
path('', include('moses.oauth.urls')),           # /oauth/* и /.well-known/* одним include в корень
```

Издатель (issuer) без пути: `https://api.cashflow.kg`. Так строгие клиенты находят
`/.well-known/oauth-authorization-server` без вставки пути. Задаётся явно
(`OIDC_ISS_ENDPOINT`), чтобы не зависеть от прокси.

### 7.1 Протокол (без JWT, для внешних клиентов)

| Метод и путь | Откуда | Заметки |
|---|---|---|
| `GET /.well-known/oauth-authorization-server` | DOT RFC 8414 | `issuer`, endpoints, `scopes_supported` из реестра, `code_challenge_methods_supported=[S256]`, `registration_endpoint`, `grant_types_supported=[authorization_code, refresh_token]` |
| `GET /.well-known/oauth-protected-resource[/mcp]` | DOT RFC 9728 | `resource`, `authorization_servers`, `scopes_supported` |
| `POST /oauth/register/` | DOT DCR (подкласс moses) | открыто, лимит по IP, см. раздел 8 |
| `GET/PUT/DELETE /oauth/register/{client_id}/` | DOT RFC 7592 | по `registration_access_token` |
| `GET, POST /oauth/authorize/` | подкласс `AuthorizationView` | согласие всегда спрашивается (`REQUEST_APPROVAL_PROMPT="force"`, `skip_authorization` не выставляется) |
| `POST /oauth/token/` | DOT | `authorization_code`, `refresh_token` |
| `POST /oauth/revoke_token/` | DOT RFC 7009 | |

**Не монтируем:** `introspect/` (у DCR-клиентов `can_introspect=True` по умолчанию; нам не
нужен), device flow, PAR (`PAR_ENABLED=False`), управленческие страницы DOT
(`applications/`, `authorized_tokens/`), OIDC (`OIDC_ENABLED=False`, `openid` не в реестре).
Если метаданные всё равно рекламируют `introspection_endpoint`, подкласс metadata-view
вычищает поле (проверяется spike-ом).

### 7.2 Браузерные страницы (сессия Django, без JWT)

| Путь | Что |
|---|---|
| `GET/POST /oauth/login/` | форма: телефон + пароль, телефон + код (кнопка «Отправить код» это тот же POST с `send_code`), TOTP |
| `GET /oauth/login/<provider>/` и `/oauth/login/<provider>/callback/` | внешние провайдеры (MBank ID) |

### 7.3 API для приложения (JWT приложения; OAuth-токены сюда НЕ допускаются)

`GET /moses/oauth/connections/` -> список подключённых приложений пользователя:

```json
{"data": [{
  "id": 17,
  "name": "Claude",
  "redirect_host": "claude.ai",
  "scopes": [{"code": "games:read", "description": "Смотреть игры"}],
  "connected_at": "2026-12-18T10:00:00Z",
  "last_token_issued_at": "2026-12-18T12:05:00Z",
  "last_used_at": "2026-12-18T12:07:00Z",
  "expires_at": "2027-03-18T12:05:00Z"
}], "errors": {}}
```

Формат конверта как у остального API cashflow (`CustomJSONRenderer`). Подключением считается
пара (пользователь, приложение) с живым refresh-токеном или неистёкшим access-токеном.
`scopes` берутся из scope последнего токена; описание на языке пользователя
(`preferred_language`). `last_token_issued_at` = последний выпуск/ротация токена
(отдельно от него `last_used_at`, см. ниже).

`last_used_at` (добавлено после первого решения владельца, 2026-12-18) = время последнего запроса по access-токену этого
подключения, `null`, если запросов не было. Хранится в `moses.OAuthConnection` (`user`, `application_id` целым числом,
без FK на DOT, чтобы миграция moses не зависела от `django-oauth-toolkit`; уникально по паре). Пишется в
`authenticate_oauth` после всех проверок (отказанные запросы не считаются), не чаще раза в минуту на пару: гейт через
`cache.add(..., 60)`. Отзыв подключения удаляет строку. Формат значения обычный datetime ответа проекта.

`DELETE /moses/oauth/connections/{application_id}/` -> 204. Отзывает все access- и
refresh-токены пользователя этого приложения и неиспользованные grants. Сам `Application`
не трогается (им могут пользоваться другие). 404, если подключения нет.

Оба эндпоинта: `IsAuthenticated`, и отказ, если запрос пришёл по OAuth-токену
(приложение «Подключённые приложения» не должно управляться из подключённого агента).
Это следует из default-deny (раздел 9), отдельного кода не требует.

## 8. Настройки MOSES

Все ключи новые, по умолчанию `OAUTH_ENABLED=False`. Они читаются через существующий
`moses.conf.Settings`; неизвестные/невалидные значения при включении дают
`ImproperlyConfigured` (как `LOGIN_METHODS`) плюс системные проверки (`checks.py`).

| Ключ | По умолчанию | Смысл |
|---|---|---|
| `OAUTH_ENABLED` | `False` | выключатель всего подпакета |
| `OAUTH_ISSUER` | `URL_PREFIX` | issuer, без слеша на конце |
| `OAUTH_PROJECT_NAME` | `DOMAIN` | название продукта в текстах («Cashflow») |
| `OAUTH_SCOPES` | `{}` (обязателен непустой) | реестр `{scope: {lang: описание}}` |
| `OAUTH_DEFAULT_SCOPES` | `[]` | остаётся пустым: клиент без `scope` получает `invalid_scope` (решение владельца, вопрос 6); непустой список включил бы выдачу по умолчанию |
| `OAUTH_ACCESS_TOKEN_TTL` | `300` | секунды |
| `OAUTH_REFRESH_TOKEN_TTL` | `7776000` (90 дней) | идле-срок, секунды |
| `OAUTH_RATE_LIMIT` | `(20, 60)` | (запросов, окно секунд) на пару (пользователь, приложение); `None` = без лимита |
| `OAUTH_ALLOWED_RESOURCES` | `[]` | допустимые значения `resource` (RFC 8707), например `["https://api.cashflow.kg/mcp"]`; при включённом OAuth обязателен непустой |
| `OAUTH_REQUIRE_RESOURCE` | `True` | запрос без `resource` отклоняется `invalid_target` |
| `OAUTH_DCR_ENABLED` | `True` | |
| `OAUTH_DCR_IP_LIMIT` | `(10, 3600)` | регистраций с одного IP; ответ 429 |
| `OAUTH_DCR_AUTH_METHODS` | `("none", "client_secret_basic", "client_secret_post")` | JWT-методы запрещены (SSRF по `jwks_uri`) |
| `OAUTH_DCR_UNUSED_TTL_DAYS` | `7` | когда брошенных клиентов удалять (команда очистки) |
| `OAUTH_FORBIDDEN_REDIRECT_SCHEMES` | `("javascript", "data", "file", "vbscript")` | любые схемы redirect URI разрешены (https, `http://localhost`, кастомные `cursor://`, `vscode://`), кроме перечисленных; http только для loopback (решение владельца, вопрос 11) |
| `OAUTH_RESERVED_CLIENT_NAMES` | `()` | нельзя регистрировать клиента с такими именами (анти-фишинг) |
| `OAUTH_CIMD_ENABLED` | `False` | CIMD выключен (решение владельца, вопрос 8) |
| `OAUTH_LOGIN_PROVIDERS` | `("password", "code")` | порядок и состав способов входа; внешние задаются dotted-путём класса `WebLoginProvider` |
| `OAUTH_LOGIN_IP_LIMIT` | `(10, 600)` | неудачных входов на странице с IP |
| `OAUTH_SITE_DOMAIN` | `DOMAIN` | `Site.domain` пользователей, входящих на странице |
| `OAUTH_CONSENT_PER_SCOPE` | `False` | отдельные галочки по каждому scope на экране согласия (все отмечены, можно снять; токен получает только отмеченные); в cashflow `True` (вопрос 5) |
| `OAUTH_TEXTS` | английские дефолты | тексты экрана согласия и ошибок по языкам (раздел 11) |

Коды языков в `OAUTH_SCOPES` и `OAUTH_TEXTS` те же, что в `LANGUAGE_CHOICES` проекта. В cashflow
кыргызский называется `kg` (не `ky`); словари используют `kg` (вопрос 7). Встроенные тексты
`OAUTH_TEXTS` есть для `ru`, `en`, `kg`; проект переопределяет любой ключ любого языка.

Вспомогательная функция `moses.oauth.conf.provider_settings(overrides=None)` собирает
**безопасный набор `OAUTH2_PROVIDER`** из этих ключей, чтобы проект не дублировал числа:

```python
OAUTH2_PROVIDER = moses_oauth_provider_settings()   # в settings.py после MOSES
```

Что она выставляет: `SCOPES_BACKEND_CLASS=moses.oauth.scopes.MosesScopes`; TTL;
`ROTATE_REFRESH_TOKEN=True`, `REFRESH_TOKEN_REUSE_PROTECTION=True`,
`REFRESH_TOKEN_GRACE_PERIOD_SECONDS=0`; `PKCE_REQUIRED=True`;
`COMPLIANT_BCP_RFC9700_{IMPLICIT_GRANT,PASSWORD_GRANT,PKCE_METHOD,ACCESS_TOKEN_TRANSPORT,
AUTHZ_RESPONSE_ISS,TOKEN_STORAGE}=True`; `OAUTH2_GRANT_TYPES_SUPPORTED=[authorization_code,
refresh_token]`; `OAUTH2_RESPONSE_TYPES_SUPPORTED=["code"]`; `OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED`
из `OAUTH_DCR_AUTH_METHODS`; `ALLOWED_REDIRECT_URI_SCHEMES=["https","http"]+...`,
`ALLOWED_REDIRECT_URI_SCHEMES` = список «любая схема кроме запрещённых» (см. spike в разделе 3;
http только loopback `localhost/127.0.0.1/[::1]`, проверяет DCR-подкласс), `ALLOW_LOCALHOST_LOOPBACK=True`;
`REQUEST_APPROVAL_PROMPT="force"`; `PAR_ENABLED=False`; `DCR_ENABLED`,
`DCR_REGISTRATION_PERMISSION_CLASSES=("moses.oauth.dcr.OpenRegistrationPermission",)`,
`CIMD_ENABLED`; `OIDC_ISS_ENDPOINT=OAUTH_ISSUER`; `OAUTH2_PROTECTED_RESOURCE_*`;
`RESOURCE_SERVER_TOKEN_RESOURCE_VALIDATOR` по умолчанию DOT (проверка аудитории).
Системная проверка `moses.E02x` ругается, если проект перебил эти значения на небезопасные
(PKCE выключен, grant password/implicit, токены не хэшируются и т.п.).

### DCR: сужение по умолчанию

`moses.oauth.dcr` (подкласс DCR-view; если подклассить нельзя, то permission-класс,
читающий JSON-тело, выбор делается в spike):
- лимит `OAUTH_DCR_IP_LIMIT` через `otp_login.count_hit` (общий Redis-кэш);
- `grant_types` только `authorization_code` (+`refresh_token`), `response_types` только `code`;
- `token_endpoint_auth_method` из `OAUTH_DCR_AUTH_METHODS`; `jwks`/`jwks_uri` отклоняются;
- `redirect_uris`: непусто, максимум 5; любая схема, кроме `OAUTH_FORBIDDEN_REDIRECT_SCHEMES`;
  `http` только на loopback (`localhost`, `127.0.0.1`, `[::1]`);
- `client_name`: 1..100 символов, без управляющих и bidi-символов, не из
  `OAUTH_RESERVED_CLIENT_NAMES` (сравнение без регистра и пробелов); `logo_uri/client_uri`
  DOT 3.4.2 не хранит; логотип на экране согласия **не показываем** (решение владельца,
  вопрос 10: внешняя картинка = трекинг и подмена доверия);
- запись в лог (structlog) `oauth_client_registered` с IP, именем, redirect-доменами.

## 9. Scopes и `RequiresScope`

```python
from moses.oauth.permissions import RequiresScope

class GameViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, RequiresScope]
    required_scopes = {                     # по action; либо список для всей вью
        'list': ['games:read'], 'retrieve': ['games:read'],
        'create': ['games:create'], 'partial_update': ['games:update'],
        'destroy': ['games:delete'],
    }
```

Правила:
1. Запрос по JWT приложения: `RequiresScope` пропускает всегда (все scopes).
2. Запрос по OAuth-токену: нужны **все** scopes из `required_scopes` для данного
   action/метода (AND). Ключ action/метода отсутствует = **отказ** (default-deny).
   `required_scopes = []` (явно пустой) = «достаточно любого валидного OAuth-токена»
   (для MCP-эндпоинта, где scope проверяется по инструменту).
3. Отказ: 403, код `oauth_insufficient_scope`, заголовок
   `WWW-Authenticate: Bearer error="insufficient_scope", scope="<нужные>", resource_metadata="..."`
   (чтобы MCP-клиент мог запросить расширение прав). DRF сам такой заголовок для 403 не
   ставит, это делает обработчик исключений moses (`moses.common.exception_handlers`).
4. Функциональная форма для MCP-слоя: `moses.oauth.scopes.require_scopes(request, ["games:read"])`
   (бросает то же исключение, для JWT ничего не делает).
5. Реестр читается `MosesScopes` (бэкенд DOT): `get_all_scopes` = ключи `OAUTH_SCOPES` с
   описанием на языке по умолчанию, `get_available_scopes` = все, `get_default_scopes` =
   `OAUTH_DEFAULT_SCOPES`. Клиент, запросивший неизвестный scope, получает `invalid_scope`.
   Несуществующий scope в `required_scopes` ловит системная проверка `moses.E03x`
   (обход всех URL-ов при `manage.py check`), это защита от опечаток.

**Default-deny на уровне аутентификации** (главная защита от «забыли поставить permission»):
после успешной проверки OAuth-токена аутентификатор проверяет, что у view среди
`get_permissions()` есть экземпляр `RequiresScope`. Нет -> 403
`oauth_scope_not_allowed`. Так все существующие эндпоинты cashflow (оплаты, профиль,
удаление аккаунта, коды подтверждения, админские) по OAuth недоступны автоматически, пока
их не пометили явно, даже если у них свой `permission_classes` без `RequiresScope`.
Эндпоинты `connections/` (7.3) тоже закрыты для OAuth по этому же правилу.

## 10. Интеграция с `JWTAuthentication` moses (два типа токенов в одном заголовке)

Токены различаются по форме: JWT всегда `xxx.yyy.zzz` (две точки); токен DOT это случайная
строка `[A-Za-z0-9]` без точек (дефолтный генератор oauthlib; закрепляется тестом).

`moses.authentication.JWTAuthentication.authenticate` (при `OAUTH_ENABLED`):

```
raw = bearer из заголовка
if raw.count(b'.') == 2:  поведение как сейчас (JWT)
else:                      user, token = DOT OAuth2Authentication().authenticate(request)
                           # DOT сам проверяет срок, отзыв, hash, аудиторию (resource), is_usable
                           проверки moses: user.is_active, привязка к Site, при
                           REQUIRE_PHONE_NUMBER_CONFIRMATION_FOR_LOGIN телефон подтверждён
                           default-deny (раздел 9) -> лимит (раздел 12)
                           return user, token        # request.auth = AccessToken
```

- Для JWT `request.auth` остаётся `None`, как сейчас (поведение не меняется).
- `request.auth` для OAuth = экземпляр `AccessToken` (`.scope`, `.application`, `.user`).
  Хелпер для проекта: `moses.oauth.is_oauth_request(request) -> bool` (раздел 15).
- Ошибки 401: `WWW-Authenticate: Bearer realm="api", error="invalid_token", resource_metadata="<url>"`.
  `authenticate_header()` при включённом OAuth всегда добавляет `resource_metadata`
  (URL маршрута `oauth-resource-metadata`; можно задать `OAUTH_RESOURCE_METADATA_URL`).
  Это требование MCP: клиент по этому заголовку находит сервер авторизации.
- `JWTTokenUserAuthentication` (без БД) OAuth не поддерживает: нужна запись токена в БД.
  OAuth-токен у такого класса даёт 401.
- Заголовок `OTP` и декоратор `otp_required` для OAuth-токенов не применимы; такие
  эндпоинты в scopes не входят.
- Проверка пароля: JWT живёт на `CHECK_REVOKE_TOKEN`; для OAuth отзыв по смене пароля
  делается явно (раздел 13), а не проверкой на каждый запрос.

## 11. Страница входа и согласия

### 11.1 Вход (`/oauth/login/`)

Способы (порядок из `OAUTH_LOGIN_PROVIDERS`):
- **Телефон + пароль** (`LOGIN_METHODS` содержит `WITH_PASSWORD`): `authenticate()` через
  `MFAModelBackend` с `domain=OAUTH_SITE_DOMAIN` (по умолчанию `MOSES["DOMAIN"]`).
  **TOTP** (`otp`) обязателен для суперюзеров и пользователей с MFA-ключом
  (`check_mfa_otp`; в DEBUG работает `000000`, как везде).
- **Телефон + SMS-код** (`WITHOUT_PASSWORD`): `otp_login.request_login_code` /
  `verify_login_code`, те же лимиты на IP и на номер, TTL и правило «первое доказательство
  номера» (вопрос 2: owner назвал «логин/пароль/OTP», но в cashflow большинство
  пользователей входят по коду и пароля не имеют, без этого способа они не смогут
  подключиться).
- **MBank ID** (провайдер из `mbankid`, по итогам spike).
- Реализация формы: переиспользуем логику `OTPAdminAuthenticationForm` (сервисный слой
  `otp_login`, `MFAModelBackend`), но без требования `is_staff`.
- Антибрутфорс: `OAUTH_LOGIN_IP_LIMIT` (общий кэш), ошибки не раскрывают, существует ли номер.
- Новые аккаунты не создаются (решение владельца, вопрос 1), и подтверждение номера кодом на
  этой странице не засчитывается как регистрация: входит только пользователь с уже
  подтверждённым номером. Чтобы не раскрывать, есть ли номер в системе, ответы нейтральные:
  «Если аккаунт с таким номером есть, код отправлен» и «Неверный номер или код». Подсказка
  «зарегистрируйтесь в приложении» стоит на странице постоянно.
- Код отправляется своим путём (не `request_login_code`, который создаёт пользователя):
  поиск существующего активного пользователя и `otp_login.send_login_code`.
- Сессия: стандартный `django.contrib.auth.login`. Если сессия создана этой страницей
  (флаг `request.session["moses_oauth_login"]`), то после «Разрешить»/«Отмена» она
  завершается (`logout`), чтобы вход не оставался в чужом браузере; админская сессия
  пользователя (флага нет) не трогается. Время жизни такой сессии 1 час.
- Защита: CSRF включён; `X-Frame-Options: DENY` и `frame-ancestors 'none'` на страницах входа
  и согласия (clickjacking кнопки «Разрешить»); `Referrer-Policy: no-referrer`.
- `next` не открытый редирект: только на `/oauth/authorize/` с исходной query.

### 11.2 Согласие (`/oauth/authorize/`)

Экран выводит: название клиента (HTML-экранировано), домен redirect URI, красную пометку
«непроверенное приложение», список scopes с описаниями, кнопки. Для loopback
(`http://localhost:порт`) вместо домена показывается «localhost (приложение на вашем
компьютере)».

Тексты (ключи `OAUTH_TEXTS[lang]`; плейсхолдеры `{name}`, `{domain}`, `{project}`):

| Ключ | ru (дословно от владельца) | en | kg (черновик, нужна вычитка) |
|---|---|---|---|
| `consent_title` | Приложение «{name}» просит доступ к вашему аккаунту Cashflow | The app "{name}" is asking for access to your {project} account | «{name}» колдонмосу сиздин Cashflow аккаунтуңузга кирүүнү суранууда |
| `unverified_warning` | Непроверенное приложение. Адрес возврата: {domain}. Разрешайте только если вы сами его подключали. | Unverified app. Return address: {domain}. Allow only if you connected it yourself. | Текшерилбеген колдонмо. Кайтаруу дареги: {domain}. Аны өзүңүз кошсоңуз гана уруксат бериңиз. |
| `allow` | Разрешить | Allow | Уруксат берүү |
| `deny` | Отмена | Cancel | Жокко чыгаруу |
| `rate_limited` | Слишком много запросов. Подождите минуту и попробуйте снова. | Too many requests. Wait a minute and try again. | Өтө көп суроо. Бир мүнөт күтүп, кайра аракет кылыңыз. |

Описания scope хранятся в `OAUTH_SCOPES` проекта, один короткий вариант на язык, например
`games:read` -> «Смотреть игры», `games:signup` -> «Записываться на игры», `games:create` ->
«Создавать игры». moses не содержит описаний cashflow. Остальные тексты интерфейса входа
(поля формы, ошибки) тоже в `OAUTH_TEXTS`; английские дефолты зашиты, каталогов `.po/.mo`
moses не поставляет (то же решение, что в спецификации шаблонов сообщений 2026-07-18).

Язык страницы: `?lang=`/`ui_locales`, затем `preferred_language` вошедшего пользователя,
затем `Accept-Language`, затем `DEFAULT_LANGUAGE`. Если `OAUTH_CONSENT_PER_SCOPE=True`,
у каждого scope своя галочка (все отмечены по умолчанию); выданный токен содержит только
отмеченные scopes; если снято всё, «Разрешить» неактивна (и сервер отклоняет пустой набор).
При `False` экран «всё или ничего». Клиент без `scope` в запросе получает `invalid_scope`
(редирект с ошибкой), токен без scopes не выдаётся.

## 12. Лимит запросов

- 20 запросов в минуту на пару (пользователь, приложение), настройка `OAUTH_RATE_LIMIT=(20, 60)`;
  частый refresh лимит не обходит (решение владельца, вопрос 3).
- Считаем в аутентификаторе (то есть работает на всех view без настройки троттлов в DRF),
  фиксированным окном через `otp_login.count_hit`, ключ `moses:oauth_rl:<id пользователя>:<id приложения>`;
  кэш общий (Redis, у cashflow уже так; `LocMemCache` недопустим при нескольких воркерах,
  как и для OTP-лимитов).
- Превышение: 429 `Throttled`, `Retry-After`, код `oauth_rate_limited`, текст
  `OAUTH_TEXTS[lang].rate_limited` (язык по `preferred_language` пользователя).
- JWT приложения лимитом не затрагивается.
- Оговорка: окно фиксированное, на границе возможно до 40 запросов за короткое время.

## 13. Отзыв токенов

| Событие | Что происходит |
|---|---|
| Пользователь нажал «Отключить» (`DELETE connections/{id}/`) | отзыв всех токенов и grants этого приложения |
| Смена пароля, сброс пароля, затирание пароля при первом доказательстве номера, админская смена | отзыв **всех** OAuth-токенов пользователя |
| Анонимизация / удаление аккаунта | отзыв всех токенов (приёмник сигнала `user_anonymized`, в той же транзакции; `anonymize_user` дополнительно вызывает отзыв явно) |
| `is_active=False` | аутентификатор отказывает; токены также отзываются |
| Клиент вызвал `/oauth/revoke_token/` | стандартно DOT (access отзывает и refresh) |
| Повторное использование уже ротированного refresh | `REFRESH_TOKEN_REUSE_PROTECTION`: отзыв всей «семьи» токенов |

Определение смены пароля без лишних запросов: сигнал `post_init` запоминает
`instance._moses_loaded_password`; в `post_save` при отличии (и не `created`) вызывается
`revoke_all_oauth_tokens(user)` через `transaction.on_commit`. Побочный эффект: автообновление
хэша пароля Django (смена hasher) тоже отзовёт токены, это допустимо и редко. Обход:
`QuerySet.update(password=...)` не вызывает сигнал, документируется. Отзыв мгновенный: токены
в БД, проверка при каждом запросе.

## 14. Версионирование и упаковка

- `pyproject.toml`: `[project.optional-dependencies] oauth = ["django-oauth-toolkit (>=3.4.2,<4.0)"]`.
  Потребитель ставит `django-moses[oauth]`. Версия moses 0.20.0, запись в Changelog и README
  (раздел «OAuth server»).
- `django-moses-mbankid`: поднять допустимую версию moses до `<0.21`, выпустить тег с
  провайдером (если spike успешен).
- `test_project`: `oauth2_provider` в `INSTALLED_APPS` (dev-зависимость), `OAUTH_ENABLED`
  включается через `override_settings(MOSES=...)` (настройки перечитываются по
  `setting_changed`), по умолчанию выключен, чтобы 100% старых тестов не менялись.

## 15. Что нужно от cashway_backend

1. Зависимость `django-moses[oauth]` (>=0.20.0), `INSTALLED_APPS`: `moses` раньше `oauth2_provider`;
   `python manage.py migrate` (миграции DOT), проверить на копии staging.
2. `settings.py`: ключи `OAUTH_*` в `MOSES` (реестр 25 scopes с ru/en/kg-описаниями,
   `OAUTH_ISSUER=https://api.cashflow.kg`, `OAUTH_ALLOWED_RESOURCES`, `OAUTH_LOGIN_PROVIDERS`,
   тексты), `OAUTH2_PROVIDER = moses_oauth_provider_settings()`.
3. `urls.py`: `path('oauth/', ...)` и well-known в корне домена.
4. Расстановка `RequiresScope` + `required_scopes` на тех view, что входят в scopes (список
   в разделе 2). Всё остальное закрыто default-deny, трогать не нужно.
5. **Телефоны.** Признак «запрос по OAuth-токену»: `moses.oauth.is_oauth_request(request)`
   (`isinstance(request.auth, AccessToken)`). Сериализаторы, которые отдают чужие телефоны
   (`guest_phone`, телефон участника, `by_phone`, community match/search и т.п.), должны при
   `is_oauth_request(request) and not request.user.is_superuser` не отдавать номер (`null`);
   суперюзеры видят. Метод аудита: grep по всем полям с `phone` в serializers и тест
   «OAuth-токен игрока/ведущего не видит ни одного чужого телефона» по всем эндпоинтам scopes.
6. Celery beat: ежедневно `cleartokens`, `cleardcrapplications`.
7. Nginx/Cloudflare: пропустить `/.well-known/oauth-*` и `/oauth/*` без кэша и без
   bot-challenge (POST DCR и token приходят с серверов ИИ-провайдеров); CORS для
   `/.well-known/*`, `/oauth/token/`, `/oauth/register/` (браузерные MCP-клиенты вроде
   Inspector); проверить `XFrameOptionsMiddleware` и что `SECURE_PROXY_SSL_HEADER`/
   `USE_X_FORWARDED_HOST` настроены (иначе URL аудитории не совпадёт с `resource`).
8. MCP-слой (`project/mcp/`): view с `authentication_classes=[JWTAuthentication]`,
   `required_scopes=[]` + `require_scopes(request, [...])` внутри инструмента; на 401 отдаёт
   заголовок из раздела 10 (даёт сам аутентификатор). Решение владельца (вопрос 4):
   инструменты вызывают существующие DRF-view. Токен привязан к `resource` (его адрес
   должен быть в `OAUTH_ALLOWED_RESOURCES`); аудитория проверяется по URL запроса префиксом,
   поэтому view MCP-слоя вызывают в процессе с уже аутентифицированным запросом (не новым
   HTTP-запросом по другому URL), а `RequiresScope` на этих view по-прежнему обязателен.
9. Flutter: экран «Подключённые приложения» на эндпоинтах раздела 7.3 (отдельная задача).
10. Принудительный апдейт не нужен: старые клиенты приложения эндпоинтов не затронуты,
    поведение JWT не меняется.
11. Расширение `sync_staging_from_prod.sh`: таблицы `oauth2_provider_*` на staging не
    тащить с прода (чужие токены на staging не нужны), либо очищать после синхронизации.

## 16. План тестов

Все тесты в moses (pytest, Postgres в Docker, как сейчас); DOT-сторона мокается только там,
где сеть (CIMD, `jwks_uri`).

- **Конфиг:** `OAUTH_ENABLED=False` -> URL-ы oauth не отвечают, аутентификатор работает как
  раньше (регрессия 100% текущих тестов); невалидные ключи -> `ImproperlyConfigured`;
  проверки `moses.E02x/E03x` на небезопасные значения и несуществующие scopes.
- **Поток:** DCR -> authorize (не вошёл -> редирект на логин -> вошёл -> согласие -> Разрешить)
  -> token -> запрос с Bearer -> refresh (ротация, повтор старого refresh отзывает семью)
  -> revoke. Отказ «Отмена» -> `access_denied`.
- **PKCE:** без `code_challenge` и с `plain` -> ошибка; неверный verifier -> `invalid_grant`.
- **resource (RFC 8707):** нет/чужой `resource` -> `invalid_target`; токен для `/mcp/` не
  проходит на URL вне аудитории (по итогам spike).
- **DCR:** лимит по IP (11-я регистрация 429); запрещённые grant/auth_method/`jwks_uri`;
  `redirect_uris` (http не-loopback отклонён, loopback принят, лишняя схема отклонена);
  имя (управляющие/bidi символы, зарезервированное); `can_introspect=False`.
- **Scopes:** все токены без scope-у на view -> 403 (default-deny) на **каждом** URL проекта
  (тест обходит `urlpatterns` тестового проекта); AND-семантика; `required_scopes=[]`;
  неизвестный scope при авторизации; JWT проходит всегда; заголовок
  `insufficient_scope`.
- **Аутентификатор:** JWT и OAuth в одном заголовке, оба работают; истёкший, отозванный,
  неизвестный OAuth-токен -> 401 с `resource_metadata`; неактивный пользователь; токен
  DOT никогда не содержит точек (генерация 10 000 токенов).
- **Лимит:** 21-й запрос за минуту -> 429 `Retry-After`; JWT не затронут; ключ по токену;
  сообщение на языке пользователя.
- **Отзыв:** смена пароля (set_password, reset_password_confirm, первое доказательство
  номера), анонимизация, деактивация -> следующий запрос 401 мгновенно; отзыв приложения
  из `connections` не трогает другие приложения и других пользователей; hash-update
  пароля тоже отзывает (документированный эффект).
- **Connections API:** список, формат, язык описаний, чужие подключения не видны, DELETE
  204/404, OAuth-токеном недоступно.
- **Страница:** логин паролем (+TOTP суперюзера, без TOTP отказ), логин SMS-кодом (лимиты),
  антибрутфорс по IP, `next` не открытый редирект, экранирование имени клиента
  (`<script>`), заголовки `X-Frame-Options`/CSP, сессия завершается после решения, админская
  сессия не завершается, тексты на ru/en/kg, пометка «непроверенное» и домен присутствуют.
- **Провайдер внешнего входа:** фейковый `WebLoginProvider` (контракт); реальный MBank ID
  тестируется в `django-moses-mbankid` с моками банка.
- **Метаданные:** оба `.well-known` отдают ожидаемые поля, `introspection_endpoint` отсутствует,
  `code_challenge_methods_supported == ["S256"]`, `iss` в ответе авторизации.
- **Ручной сценарий на staging** (после реализации): MCP Inspector и реальный клиент
  (Claude/ChatGPT) от регистрации до вызова инструмента.

## 17. Порядок реализации (шаги плана)

0. **Spike MBank ID** (раздел 5), параллельно **spike DOT 3.4.2** на исходниках: имена
   URL-листов, подкласс DCR-view, метаданные без introspection, audience без `resource`,
   аргументы `cleardcrapplications`; результаты в разделы 3 и 5.1, владельцу сообщение.
1. Каркас: `moses/oauth/`, опциональная зависимость, флаг и валидация настроек,
   `provider_settings()`, `MosesScopes`, системные проверки, тестовый проект.
2. URL-ы протокола + well-known + метаданные (без логина, с тестовой сессией).
3. Логин-страница: пароль + TOTP, SMS-код; интерфейс `WebLoginProvider`; антибрутфорс;
   session-политика; заголовки безопасности.
4. Экран согласия: шаблон, тексты ru/en/kg, пометка, домен, scopes; подкласс
   `AuthorizationView`.
5. DCR-сужение и лимит.
6. Аутентификатор (два типа токенов), `RequiresScope`, default-deny, `require_scopes`,
   заголовки 401/403, лимит 20/мин.
7. Отзыв: сигналы пароля/анонимизации, `connections` API.
8. MBank ID провайдер в `django-moses-mbankid` (если spike положительный).
9. README, Changelog, версия 0.20.0, тег.
10. Интеграция в cashway_backend (раздел 15) на staging, ручной сценарий с реальными
    MCP-клиентами; затем прод по обычному процессу (`dev -> main`, merge владельца).

Каждый шаг: тесты раньше кода (TDD), перед завершением шага прогон всего набора.

## 18. Риски

1. **Открытая DCR.** Любой может зарегистрировать клиента с любым названием (фишинг «Cashflow
   Official»). Смягчение: «непроверенное», домен, всегда спрашиваем согласие, имя
   экранируется и ограничивается, список зарезервированных имён, лимит по IP, логотип не
   показываем. Остаточный риск остаётся: пользователь может нажать «Разрешить» и сам.
2. **Широкие права при согласии «всё или ничего»**: клиент может запросить все 25 scopes,
   включая `games:delete`, `ads:write`. Смягчение: ограничение по scope и лимит; полноценное
   смягчение это выборочные галочки (вопрос 5) или разбиение запросов на уровни.
3. **Default-deny опирается на `view.get_permissions()` во время аутентификации**;
   `UserViewSet` меняет `permission_classes` по action. Проверяется тестами обхода URL-ов;
   action к моменту `initial()` уже определён.
4. **Без swap моделей DOT** позже нельзя дёшево добавить поля (например, «проверенное
   приложение»). Смягчение: решение владельца пока «все непроверенные».
5. **Зависимость от молодой части DOT** (3.4.0 вышла в июле 2026; в `master` после 3.4.2
   уже идут ломающие изменения: introspection, DCR-поля). Закрепляем `<4.0`, версия в
   lock, обновления вручную.
6. **Лимит на пару (пользователь, приложение)** не обходится частым refresh; остаётся
   фиксированное окно (до 40 запросов на границе).
7. **Несовпадение audience**: если MCP-слой вызывает DRF-view внутри процесса, а токен
   привязан к `/mcp/`, URL view не совпадёт. Закрывается выбором способа доступа к данным
   (вопрос 4) и spike-ом.
8. **Сессии на api-домене**: используются ради логина; сессия завершается после согласия;
   но cookie общая с админкой. Смягчение: флаг «создана OAuth-страницей».
9. **MBank ID вне приложения может не заработать** (раздел 5); логин через пароль/SMS
   останется.
10. **Cloudflare/WAF** может блокировать POST регистрации и token-запросы серверов ИИ.
    Проверяется на staging с реальным клиентом.
11. **Регистрация через SMS-логин на OAuth-странице** создаёт аккаунты как побочный эффект,
    отключено флагом (вопрос 1).
12. **Дрейф миграции moses `0009`** у потребителя не связан с этой работой, но легко
    перепутать при ревью.
13. **Хэширование токенов включается один раз**: после первой выдачи токенов менять нельзя без
    инвалидации; решение принимается до выкатки.
14. **Хэш-апгрейд пароля отзывает токены** (раздел 13): редкий побочный эффект.

## 19. Вопросы к владельцу и ответы (2026-12-18)

1. Новый аккаунт на странице входа создавать? **Нет**, только существующие.
2. Вход по SMS/Telegram-коду на веб-странице? **Да**, в дополнение к логин/пароль и MBank ID;
   суперюзерам TOTP.
3. Ключ лимита 20/мин? **Пара (пользователь, приложение)**; значение в настройке MOSES.
4. Как MCP-слой берёт данные? **Вызывает существующие DRF-view**; токен привязан к тому же API.
5. Галочки по scope? **Да**, у каждого scope своя (все отмечены, можно снять), токен содержит
   только отмеченные; включается настройкой `OAUTH_CONSENT_PER_SCOPE` (cashflow: `True`);
   если снято всё, «Разрешить» неактивна.
6. Клиент не указал scope? **Отказ `invalid_scope`.**
7. Код кыргызского? **`kg`**; тексты черновик. Языки ru/en/kg.
8. CIMD? **Выключен.**
9. «Последнее использование»? **Не делаем.**
10. Логотип клиента на согласии? **Не показываем.**
11. Схемы redirect URI? **Любые** (https, `http://localhost`, кастомные `cursor://`, `vscode://`
    и т.д.), **кроме** `javascript:`, `data:`, `file:` (и `vbscript:`).

Тексты экрана согласия (ru, дословно от владельца): заголовок «Приложение «{название}» просит
доступ к вашему аккаунту Cashflow» (название продукта в настройке `OAUTH_PROJECT_NAME`),
предупреждение «Непроверенное приложение. Адрес возврата: {домен}. Разрешайте только если вы сами
его подключали.», кнопки «Разрешить» и «Отмена».
