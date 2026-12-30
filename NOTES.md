# NOTES.md — шпаргалка проекта VK Giveaways Bot

_Обновлено: 30.12.2026. Этот файл живёт в репозитории — git хранит каждую версию,
потерять его больше нельзя. Актуальная версия бота: v5.18.8._

---

## 🚨 Если сломалось

Короткий чек-лист на случай, если прогон упал или бот молчит. Полный «План Б» —
в конце файла.

| Симптом в логе | Где смотреть | Что делать |
|---|---|---|
| `session is compromised` | «Run bot» | Цепочка refresh оборвалась. Переавторизация: `python get_token.py gen` → обмен → refresh_token в секрет `VK_REFRESH_TOKEN` |
| `invalid refresh` / обмен не удался | «Run bot» → лаунчер | То же самое — переавторизация. Лаунчер шлёт TG-алерт |
| `Access denied` на `wall.post` | «Run bot» | Проверить права ключа сообщества (Управление + Сообщения + Стена) |
| `Access denied` на алертах | `notify_vk.py` | Пользователь должен сам первым написать сообществу |
| `CERTIFICATE_VERIFY_FAILED` на `id.vk.com` | «Run bot» → лаунчер | Чинить `ca-certificates` на раннере, НЕ отключать проверку |
| «Rotate refresh token» падает | Одноимённый шаг | Проблема в `GH_PAT` (истёк или без scope `repo`). Обновить пат в секретах |
| Бот запускается, но «новых нет» днями | Логи лент | Скорее всего все записи в `bot.db`. См. «Диагностика» |
| `ModuleNotFoundError: PIL` | «Run bot» | `pip install -r requirements.txt` |
| `bot.db повреждён` | Лог бота | Если бот не восстановил сам, удалите `bot.db` (он начнёт собирать заново) |
| Пришёл алерт `⚠️ HEALTH: бот не запускался N ч` | Workflow «Run bot» | Cron отключён / workflow упал / токен отозван. Проверить Actions |
| Пришёл алерт `⚠️ HEALTH: последний пост N д назад` | Ленты / bot.db | Прогнать `diag.py` локально, посмотреть `[skip]` в логе |
| Пришёл алерт `⚠️ HEALTH: в bot.log за сутки N ошибок` | `bot.log` | Открыть лог, найти строки `[err]`/`Traceback`. Последняя ошибка — в тексте алерта |
| Пришёл алерт `⚠️ HEALTH: обложек слишком много` | `static/covers` | `cleanup_orphan_covers` не отработал. Проверить права на запись / `bot.db` |
| `Method is not available for this profile type` | «Run bot» | ВК заблокировал постинг через user_token. Бот автоматически уйдет в текстовый режим. Это норма для неверифицированных приложений |
| `CheapShark ... timed out` / `HTTP Error 400` | «Run bot» | Источник недоступен: из РФ — connection reset на уровне провайдера, с IP раннеров GitHub — 400 даже без параметров. Отключён в workflow (`ENABLE_CHEAPSHARK=0`, v5.18.8). Вернуть при смене окружения: `ENABLE_CHEAPSHARK=1` |
| `VK Play ... не JSON` / `404 Not Found` | «Run bot» | Эндпоинты VK Play недоступны/сменились. По умолчанию выключены (`ENABLE_VKPLAY=0`) |
| `GamerPower (itch.io) ... 404` | «Run bot» | Исправлено на `platform=itchio` (v5.18.4) |
| `lootscraper_*_game.xml — записей: 0` | Логи лент | Источник временно пуст (это не падение). Epic/VGTimes/PS Plus/GamerPower продолжают работать |
| `ВК не сократил ссылку: invalid access_token (4)` в `--dry-run` | Локальный запуск | Норма для локального dry-run без продового `VK_TOKEN` — сработает fallback `is.gd` |
| `страница раздачи недоступна: HTTP 403` | Генерация обложки | Источник закрыл парсер — бот сгенерирует брендированную картинку-заглушку |
| Кнопка в дашборде «Run bot» даёт 404 | `dashboard.py` | Проверь `WORKFLOW_MAP`: там должен быть `vk_giveaways.yaml` (а не `.yml`) |
| `wall-загрузка не удалась (токен vk2.a....): ... photo is undefined` / `messages ... Invalid hash` | «Run bot» | VK ID-токен `vk2.a` не смог загрузить фото этим методом — бот корректно откатился на `vk1.a` + `messages` (`photo-..._...`). Если пост вышел с фото — всё штатно. Если нужны фото на стене именно через user-token — проверить права/верификацию приложения |
| `Не удалось создать опрос: ... should be at least one answer` | «Run bot» | В v5.18.6+ `answers` передаётся как JSON-массив строк. Если предупреждение осталось: (1) убедиться, что на раннере актуальный `vk_giveaways_bot.py`; (2) у `VK_TOKEN_USER` нет scope `polls` или VK ID-токен не позволяет `polls.create` от имени сообщества — тогда опрос просто не создаётся, пост выходит без него |
| Сборка из 2+ игр вышла без сетки/слайдера, только 1 фото | «Run bot» | В v5.18.7 для сборок грузится отдельная обложка на каждую игру и передаётся `attachments=photo1,photo2,...`. Если в логе нет `[ok] загружено обложек для галереи: N` — проверить, что на раннере версия ≥ v5.18.7 |

---

## Что это

Бот-автопилот для сообщества ВКонтакте: сам находит бесплатные игры и крупные
скидки Steam, публикует брендированные посты на стену сообщества и дублирует их в
Telegram. Работает круглосуточно на GitHub Actions — компьютер владельца может быть выключен.

## Состав репозитория

| Файл | Назначение |
|---|---|
| `vk_giveaways_bot.py` | Сам бот: ленты, скидки Steam, картинки, публикация (**v5.18.8**) |
| `vk_refresh_launcher.py` | Лаунчер: обмен refresh-токена на access-токен под IP раннера (+ TG-алерты) |
| `get_token.py` | Первичная авторизация VK ID (PKCE), получение токенов |
| `notify_vk.py` | Алерт о падении бота в личку админа |
| `notify_tg.py` | Дубль постов и алертов в Telegram (HTML, кнопки, альбомы, несколько чатов) |
| `healthcheck.py` | Health-check: алерт в ВК и ТГ, если бот молчит (расширенные проверки) |
| `dashboard.py` | Локальная админ-панель (Flask): health, логи, dispatch, dry-run preview, обложки, seen |
| `diag.py` | Диагностика: почему бот не находит раздачи |
| `test_bot.py` | Юнит-тесты (pytest) — 15 тестов |
| `bot.db` | База данных SQLite (публикации, цены, seen) |
| `health.json` | Состояние: `last_run`, `last_post` |
| `ratings_cache.json` | Кэш рейтингов Steam (TTL 7 дней) |
| `translate_cache.json` | Кэш переводов описаний |
| `feed.xml` | Генерируемая RSS-лента (для Дзена и др.) |
| `font.ttf` | Шрифт (Montserrat Bold) для генерации картинок |
| `logo.png` | Логотип сообщества для водяного знака |
| `run_bot.bat` | Локальный запуск (заглушки, без реальных токенов) |
| `.github/workflows/` | `vk_giveaways.yaml` (+ шаг health-check внутри, v5.18.8), `ci.yaml`, `healthcheck.yaml` |
| `NOTES.md` | Этот файл |

> **Примечание:** в `vk_bot/.github/workflows/` используется расширение `.yaml` (`vk_giveaways.yaml`). Для GitHub Actions `.yml` и `.yaml` равнозначны.

## Авторизация: цепочка refresh-токенов

VK ID выдаёт access-токен, привязанный к IP. Запуски на GitHub Actions идут
с IP раннеров — при запуске бота напрямую ВК отвечал `session is compromised`.

1. Workflow «Run bot» запускает `vk_refresh_launcher.py`.
2. Лаунчер обменивает refresh на access-токен под IP раннера.
3. Запускается бот с новым токеном.
4. Новый refresh пишется в `vk_refresh_new.txt`.
5. Шаг «Rotate refresh token» кладёт его в секреты с помощью `GH_PAT`.

При любом сбое обмена (сеть, invalid refresh, нет нового refresh) лаунчер шлёт алерт в Telegram через `notify_tg.send_alert`.

**Если цепочка оборвалась**: `python get_token.py gen` → ссылка → вставить адрес в `get_token.py` → взять `refresh_token` → в секрет `VK_REFRESH_TOKEN`.

**Скоупы:** `wall photos groups offline`. CLIENT_ID = 54876735.
(Для `vk.cc` нужен scope `shorten`; сейчас при недоступности ВК-сокращения работает fallback `is.gd`.)

## Секреты GitHub (Settings → Secrets and variables → Actions)

| Секрет | Что это |
|---|---|
| `VK_TOKEN` | Ключ доступа сообщества |
| `VK_GROUP_ID` | Числовой ID сообщества |
| `VK_TOKEN_USER` | Пользовательский токен (`vk2.a...` или `vk1.a...`, картинки/опросы) |
| `VK_ADMIN_ID` | ID админа для алертов ВК |
| `VK_REFRESH_TOKEN` | Refresh-токен VK ID |
| `VK_DEVICE_ID` | Device ID |
| `TG_TOKEN` | Токен Telegram-бота |
| `TG_CHAT_ID` | ID канала Telegram (можно несколько через запятую) |
| `TG_ADMIN_ID` | ID админа TG (для алертов) |
| `TG_THREAD_ID` | (опц.) ID топика в супергруппе |
| `GH_PAT` | Пат для обновления секретов и dispatch (срок до 08.07.2027) |

## Расписание и отложка

- Cron: `23 9 * * *` (12:23 МСК) и `50 12 * * *` (15:50 МСК) в `vk_giveaways.yaml`.
- **Epic Games:** всегда уходят в отложку на **19:00 МСК**.
- **Остальные раздачи и скидки (Steam и т.д.):** публикуются сразу, если сейчас **с 10:00 до 21:00 МСК**. Ночью — откладываются до 10:00.
- Лимит за прогон: `MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN + STEAM_MAX_EXTRA_PER_RUN = 1 + 2 + 1 = 4` поста. Приоритет: `mystery → deal → giveaway_group`.
- Внутри `deal`-очереди: Steam (до 2), Steam DLC/издания (до 1), VK Play (если включён), CheapShark (до 2, если включён — с v5.18.8 отключён).

## Ленты раздач и источники

- LootScraper (Epic, itch.io, GOG, Humble, Steam), VGTimes, PS Plus.
- **GamerPower API:** поиск мобильных и ПК раздач (`pc`, `steam`, `epic-games-store`, `ubisoft`, `gog`, `itchio`). При 404/не-список — `[warn]` и продолжение.
- **Извлечение нескольких ссылок:** если в статье упоминается несколько игр, бот вытаскивает все ссылки списком, первую ставит превью.
- **Редиректы:** бот разворачивает редиректы GamerPower на прямые ссылки Epic/Steam.
- **itch.io:** жесткий фильтр (маркеры `free`, `100% off`, отсев `asset`, `nsfw`, `template` и т.п.).
- **CheapShark API:** скидки в GOG/Epic/Humble/Fanatical. **Отключён с v5.18.8** (`ENABLE_CHEAPSHARK=0` в workflow): cheapshark.com недоступен из РФ (connection reset у провайдера — проверено браузером и urllib с домашнего IP), а с IP GitHub Actions API отвечает `400 Bad Request` даже на запрос без параметров (`GET /stores`). Steam-specials и ленты покрывают те же данные. Вернуть: `ENABLE_CHEAPSHARK=1`.
- **VK Play:** парсер скидок/бесплатных игр. По умолчанию выключен (`ENABLE_VKPLAY=0`), т.к. API отдаёт 404/не-JSON. Включить: `ENABLE_VKPLAY=1`.
- **Steam Search HTML:** `_merge_steam_search_games` обходит лимит `featuredcategories` (10 specials/регион), догружая `/search/results/?specials=1&category1=998&cc=ru&l=russian&infinite=1`.
- **DLC и издания:** `fetch_steam_extra_deals` — скидки ≥70% на DLC (`21`) и издания (`996`), `count=30`, `cc=ru&l=russian`. До 1 поста за прогон.

## Скидки Steam

- Регионы: RU, KZ, US. `STEAM_MIN_DISCOUNT = 50`.
- **Smart Discount:** 50–60% проходят только для игр с рейтингом 90%+ и 80%+. Для остальных порог 70%. (В логах: `Rust` 50% при 87% и `GTA V` 50% при 85% корректно отсеиваются).
- **Price History (v5.18.2):** бот запоминает минимальную цену в `bot.db` и ставит бейдж **«🔥 Исторический минимум!»** только при строгом снижении (`<`). Цена `0` (100%) учитывается (`is not None`).
- **VK Polls:** опрос «Берём эту игру?» для скидок.
- **Рейтинг:** каскад (Web API → appreviews → HTML с куками → SteamSpy). Кэш 7 дней.
- **Брендинг:** градиент, плашка скидки, название, логотип.
- Пропуск уже опубликованных `steam:<appid>` явно логируется (`[skip] ... уже в seen`).

## Картинки и ВК-галерея (v5.18.7)

- **Одиночные посты (deal / mystery / 1 игра):** одна брендированная обложка → `photos.getWallUploadServer` + `saveWallPhoto` (через `VK_TOKEN_USER`), fallback на `messages`-загрузку.
- **Сборки 2+ игр (`giveaway_group`):**
  - для каждой игры скачивается/брендируется отдельная обложка (если нет `image_url` — генерируется заглушка с названием);
  - каждая загружается отдельно;
  - в `wall.post` уходит строка `attachments=photo1,photo2,...,poll...` — ВК показывает **сетку/слайдер** под текстом;
  - лимит ВК — 10 вложений; у нас максимум 5 игр + 1 опрос = 6.
- **Коллаж (`make_collage`)** оставлен в коде, но для ВК больше не вызывается.
- **`vk2.a` vs `vk1.a`:** если `VK_TOKEN_USER` (`vk2.a...`) не может загрузить фото на стену (`photo is undefined` / `Invalid hash`), бот автоматически пробует `VK_TOKEN` (`vk1.a...`) и messages-загрузку (`photo-..._...`). Это штатный fallback; пост выходит с фото.
- **Обложки на диске:** `save_cover` сохраняет первую обложку поста в `static/covers/<post_id>.jpg`; `cleanup_orphan_covers` чистит лишние.

## Дедупликация

- **`giveaway_title_key`** — нормализует заголовок (убирает `Giveaway`, `(Epic Games)`, `(Game, PC)`, `free`/`раздача`/`ключ`, lower) → `giveaway_title:<norm>`. Один и тот же тайтл из GamerPower, LootScraper и VK Play не попадёт в очередь дважды.
- **100% Steam ↔ раздачи:** если 100%-скидка уже была как раздача (`giveaway_title_key` в `seen`), deal-пост не создаётся. И наоборот: сборка раздач исключает игры, уже опубликованные как 100% скидка.
- **Слоты `__sched:YYYY-MM-DD`** — один отложенный пост на день; если слот занят, следующий уходит сразу.
- **TTL 30 дней** для `giveaway_title:*`, `gamerpower:*`, `vkplay:*`, `cheapshark:*`, `steam:*`, `steam_extra:*`, `epic-mystery:*`, `http*`.

## bot.db (SQLite)

- Таблица `seen`: ключи опубликованного (слоты, тизеры, скидки, ссылки).
- Таблица `published_posts`: последние 50 постов (для RSS и обложек).
- Таблица `price_history`: исторические минимумы цен (`appid`, `min_price_cents`, `currency`).

## Telegram (v5.18.1)

- **`_tg_escape`** в `vk_giveaways_bot.py` экранирует `&`, `<`, `>` перед отправкой в Telegram, сохраняя `<b>`/`</b>`.
- `notify_tg.py`: поддержка **нескольких каналов** (`TG_CHAT_ID=id1,id2`), топиков (`TG_THREAD_ID`), кнопки «🎮 Забрать игру» (`button_url`), `disable_web_page_preview`, `silent`-алертов.
- **Альбомы (`sendMediaGroup`):** для сборок бот передаёт `images_urls`, если `notify_tg.send_post` поддерживает этот параметр (fallback: коллаж → фото по URL → текст).
- **Caption overflow:** если подпись > 1024 символов — фото с обрезанной подписью + продолжение reply-сообщением.
- Кнопка «▶️ Смотреть трейлер» (YouTube-поиск по названию) и опросы для `deal`.
- `healthcheck.py` и `vk_refresh_launcher.py` дублируют алерты в TG.

## Очистка обложек

- `cleanup_orphan_covers(db)` вызывается в конце каждого не-dry-run прогона.
- Смотрит на `cover_file` в `published_posts` (последние 50), удаляет из `static/covers` несвязанные `*.jpg`/`*.jpeg`/`*.png`.
- Если файлов больше `MAX_COVERS` (2000) — `healthcheck.py` шлёт алерт.

## Healthcheck

`healthcheck.py` проверяет:

1. `last_run` старше `MAX_RUN_AGE_HOURS` (24).
2. `last_post` старше `MAX_POST_AGE_DAYS` (3).
3. `bot.db` отсутствует, пуст или последний пост в нём старше порога.
4. Обложек в `static/covers` больше `MAX_COVERS` (2000).
5. В `bot.log` за сутки ≥ `MAX_LOG_ERRORS_24H` (5) строк с `[err]`, `Traceback`, `invalid access_token`, `no access to call this method`, `user authorization failed`.

Запускается двумя способами: workflow `healthcheck.yaml` (10:00 МСК) и **шагом «Health-check» в `vk_giveaways.yaml` сразу после «Run bot» с `if: always()` (v5.18.8)**. На раннере основного workflow шаг видит только bot.log текущего прогона (файл не коммитится) — это закрывает проверку №5 для свежих падений; полные «сутки» по-прежнему покрывает отдельный workflow.

Алерт уходит в ВК (`VK_TOKEN` + `VK_ADMIN_ID`) и дублируется в Telegram (`TG_TOKEN` + `TG_ADMIN_ID`/`TG_CHAT_ID`).

## Дашборд (`dashboard.py`, v5.18.1)

- Health-баннер (авто-опрос `/api/health` раз в 30 сек, пороги как в `healthcheck.py`).
- Viewer `bot.log` (`/api/logs`) с фильтрами: `all`, `err`, `warn`, `skip`, `info`.
- `workflow_dispatch` из UI (`/api/dispatch/<bot|health|ci>`) — требует `GH_PAT` в env и актуальный `WORKFLOW_MAP` (`vk_giveaways.yaml`).
- Предпросмотр `--dry-run` карточками (парсит `[RUBRIC]`, `[IMAGE]`, `[POLL]`, `[ATTACH]`, `[info]`).
- Удаление ключей из `seen` кнопкой (`POST /api/seen/delete`).
- Просмотр `static/covers` с пометкой orphans и кнопка очистки (`/api/covers`, `/api/covers/cleanup`).
- `/api/price-history/<appid>` — текущий минимум из `price_history` (без спарклайна — хранится только минимум).

## Диагностика и Тесты

- `python diag.py` — почему бот не берёт игры (`in-seen`, `old`, `no-rubric-match`).
- `python dashboard.py` — админ-панель на `http://localhost:5000`.
- `pytest test_bot.py -v` — **15 тестов**.
- Локальный `python vk_giveaways_bot.py --dry-run` без токенов ВК — нормально: в логе будет `invalid access_token (4)` и сокращение через `is.gd`.

## История версий (сокращенно)

- **v5.13.17** — Переход на SQLite (`bot.db`). Кэш цен.
- **v5.14.0** — GamerPower и RSS (`feed.xml`).
- **v5.14.1** — Бейдж «Исторический минимум».
- **v5.14.2** — VK Polls.
- **v5.14.3** — Редиректы GamerPower, фикс дублей ссылок.
- **v5.14.4** — Список всех ссылок из статьи.
- **v5.14.5** — Фикс `user_token` в `publish`.
- **v5.14.6** — HTML в Telegram, ссылки в TG.
- **v5.14.7** — Ссылки возвращены в текст постов ВК.
- **v5.18.0** — Steam Search HTML, DLC/издания, CheapShark, дедуп 100%, коллаж, `_tg_escape`, `cleanup_orphan_covers`, TG-алерты в лаунчере, расширенный healthcheck, `ENABLE_VKPLAY`/`ENABLE_CHEAPSHARK`, 15 тестов.
- **v5.18.1** — Альбомы Telegram (`images_urls`); обновлены `notify_tg.py` и `dashboard.py`.
- **v5.18.2** — Фикс «Исторического минимума»: строгое `<` и учёт цены `0`.
- **v5.18.3** — CheapShark: браузерные заголовки; Steam: лог `[skip] ... уже в seen`.
- **v5.18.4** — GamerPower: `itchio` (фикс 404); CheapShark: убран `savings=`, timeout 30 с; `ENABLE_VKPLAY=0` по умолчанию.
- **v5.18.5** — `upload_photo`: разрешён `vk2.a...` для wall-загрузки; `create_vk_poll`: компактный JSON.
- **v5.18.6** — `create_vk_poll`: `answers` как JSON-массив строк `["Да","Нет","Уже есть"]`.
- **v5.18.7** — ВК-галерея для сборок: отдельная обложка на каждую игру, `attachments=photo1,photo2,...` → сетка/слайдер. Коллаж для ВК больше не используется.
- **v5.18.8** — CheapShark отключён в workflow (`ENABLE_CHEAPSHARK=0`): недоступен из РФ (connection reset), с IP раннеров — 400 даже без параметров. Шаг «Health-check» в основном workflow после «Run bot» (`if: always()`) — проверка №5 (bot.log) теперь реально работает на раннере.

## Известные особенности и риски

- **ВК требует верификацию (Business ID)** для загрузки фото и опросов.
- **VK ID-токен `vk2.a...`** может не проходить `photos.saveWallPhoto` / `saveMessagesPhoto` (`photo is undefined` / `Invalid hash`) — бот откатывается на токен сообщества и messages-загрузку.
- **`polls.create`:** если опрос не создаётся (`should be at least one answer` / `Access denied`) — у токена нет scope `polls` или метод недоступен для профиля; пост выходит без опроса, это не критично.
- **CheapShark** недоступен из РФ (connection reset у провайдера) и отвечает `400 Bad Request` с IP GitHub Actions даже на запрос без параметров. Отключён (v5.18.8); данные дублируются Steam-скидками и лентами.
- **VK Play** API отдаёт не-JSON/404 — по умолчанию выключен (`ENABLE_VKPLAY=0`).
- **LootScraper-фиды** (steam/humble/gog/itch) периодически пустые.
- **`vk.cc`** требует scope `shorten`; иначе fallback `is.gd`.
- **`GH_PAT` истекает 08.07.2027** — продлить заранее.
- **`bot.log` в `.gitignore`** — не коммитится. Шаг «Health-check» в основном workflow (v5.18.8) читает bot.log только что завершившегося прогона; отдельный workflow `healthcheck.yaml` на своём раннере этого файла не видит.

## Открытые дела

- [x] Переход на SQLite.
- [x] Дашборд (v5.18.1).
- [x] GamerPower и RSS.
- [x] История цен и опросы.
- [x] CheapShark, Steam Search HTML, DLC/издания, дедуп 100%, `_tg_escape`, альбомы TG.
- [x] Фикс `itchio`, чистка CheapShark URL, отключение VK Play (v5.18.4).
- [x] Wall-загрузка через `vk2.a...`, фикс poll JSON (v5.18.5–v5.18.6).
- [x] ВК-галерея (сетка/слайдер) для сборок (v5.18.7).
- [x] Отключение CheapShark + шаг health-check в основном workflow (v5.18.8).
- [ ] Продлить `GH_PAT` до 08.07.2027.
- [ ] (Опц.) Добавить `shorten` в `get_token.py`, если нужен именно `vk.cc`.
- [ ] (Опц.) Разобраться с `polls.create` под `vk2.a` (scope `polls` / доступ метода).
- [ ] Исключить `steam:*`/`cheapshark:*` из TTL-чистки 30 дней (риск повторного поста затяжной распродажи).
- [ ] Синхронизировать digest (просит 100) ↔ `published_posts` (хранит 50).
- [ ] Перевести штампы `log()` в UTC (gmtime): локально МСК, на Actions UTC — окно «за сутки» в healthcheck локально врёт на 3 часа.
- [ ] Гейт `cleanup_orphan_covers` по отложкам: не трогать обложки постов с `published_at` в будущем.
- [ ] Дополнить тест бейджа случаем 100%-скидки (цена `0`).

## План «Б» (если ротация сломается)

1. Открыть лог прогона. Если ошибка обмена токена — `get_token.py gen` → обмен → `refresh_token` в секрет `VK_REFRESH_TOKEN`. Лаунчер шлёт TG-алерт.
2. Если упал только «Rotate refresh token» — проблема в `GH_PAT`.
3. Запустить напрямую (пока действует последний access-токен).
