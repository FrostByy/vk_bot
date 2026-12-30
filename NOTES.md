# NOTES.md — шпаргалка проекта VK Giveaways Bot

_Обновлено: 30.12.2026. Этот файл живёт в репозитории — git хранит каждую версию,
потерять его больше нельзя. Актуальная версия бота: v5.18.4._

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
| `CheapShark ... timed out` / `HTTP Error 400` | «Run bot» | Сеть/Cloudflare режет запрос. Не критично, но можно временно отключить: `ENABLE_CHEAPSHARK=0` |
| `VK Play ... не JSON` / `404 Not Found` | «Run bot» | Эндпоинты VK Play недоступны/сменились. С v5.18.4 по умолчанию выключены (`ENABLE_VKPLAY=0`) |
| `GamerPower (itch.io) ... 404` | «Run bot» | В v5.18.4 исправлено на `platform=itchio` |
| `lootscraper_*_game.xml — записей: 0` | Логи лент | Источник временно пуст (это не падение). Epic/VGTimes/PS Plus/GamerPower продолжают работать |
| `ВК не сократил ссылку: invalid access_token (4)` в `--dry-run` | Локальный запуск | Норма для локального dry-run без продового `VK_TOKEN` — сработает fallback `is.gd` (для `vk.cc` нужен scope `shorten`, которого нет в `get_token.py`) |
| `страница раздачи недоступна: HTTP 403` | Генерация обложки | Источник закрыл парсер — бот сгенерирует брендированную картинку-заглушку |
| Кнопка в дашборде «Run bot» даёт 404 | `dashboard.py` | Проверь `WORKFLOW_MAP`: там должен быть `vk_giveaways.yaml` (а не `.yml`) |

---

## Что это

Бот-автопилот для сообщества ВКонтакте: сам находит бесплатные игры и крупные
скидки Steam, публикует брендированные посты на стену сообщества и дублирует их в
Telegram. Работает круглосуточно на GitHub Actions — компьютер владельца может быть выключен.

## Состав репозитория

| Файл | Назначение |
|---|---|
| `vk_giveaways_bot.py` | Сам бот: ленты, скидки Steam, картинки, публикация (**v5.18.4**) |
| `vk_refresh_launcher.py` | Лаунчер: обмен refresh-токена на access-токен под IP раннера (+ TG-алерты) |
| `get_token.py` | Первичная авторизация VK ID (PKCE), получение токенов |
| `notify_vk.py` | Алерт о падении бота в личку админу |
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
| `.github/workflows/` | `vk_giveaways.yaml`, `ci.yaml`, `healthcheck.yaml` |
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
(Если нужен именно `vk.cc` вместо `is.gd`, потребуется добавить `shorten` в `SCOPES` и переавторизоваться; сейчас работает fallback `is.gd`.)

## Секреты GitHub (Settings → Secrets and variables → Actions)

| Секрет | Что это |
|---|---|
| `VK_TOKEN` | Ключ доступа сообщества |
| `VK_GROUP_ID` | Числовой ID сообщества |
| `VK_TOKEN_USER` | Пользовательский токен (картинки) |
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
- Внутри `deal`-очереди: Steam (до 2), Steam DLC/издания (до 1), VK Play (если включён), CheapShark (до 2).

## Ленты раздач и источники

- LootScraper (Epic, itch.io, GOG, Humble, Steam), VGTimes, PS Plus.
- **GamerPower API:** поиск мобильных и ПК раздач (`pc`, `steam`, `epic-games-store`, `ubisoft`, `gog`, `itchio`). Если платформа отдаёт 404/не список — бот пишет `[warn]` и продолжает.
- **Извлечение нескольких ссылок:** если в статье упоминается несколько игр, бот вытаскивает все ссылки списком, первую ставит превью.
- **Редиректы:** бот разворачивает редиректы GamerPower на прямые ссылки Epic/Steam.
- **itch.io:** жесткий фильтр (маркеры `free`, `100% off`, отсев `asset`, `nsfw`, `template` и т.п.).
- **CheapShark API:** скидки в GOG/Epic/Humble/Fanatical и др. Порог `70%`, до 2 постов. В v5.18.4 параметр `savings=` убран из URL (фильтр идёт в Python), timeout увеличен до 30 с, используются браузерные заголовки. Отключить: `ENABLE_CHEAPSHARK=0`.
- **VK Play:** парсер скидок и бесплатных игр. С v5.18.4 выключен по умолчанию (`ENABLE_VKPLAY=0`), включить: `ENABLE_VKPLAY=1`.
- **Steam Search HTML:** `_merge_steam_search_games` обходит лимит `featuredcategories` (10 specials/регион), догружая `/search/results/?specials=1&category1=998&cc=ru&l=russian&infinite=1`.
- **DLC и издания:** `fetch_steam_extra_deals` — скидки ≥70% на DLC (`21`) и издания (`996`), `count=30`, `cc=ru&l=russian`. До 1 поста за прогон.

## Скидки Steam

- Регионы: RU, KZ, US. `STEAM_MIN_DISCOUNT = 50`.
- **Smart Discount:** 50–60% проходят только для игр с рейтингом 90%+ и 80%+. Для остальных порог 70%. (Пример из лога: `Rust` 50% при 87% и `GTA V` 50% при 85% корректно отсеиваются).
- **Price History (v5.18.2):** бот запоминает минимальную цену в `bot.db` и ставит бейдж **«🔥 Исторический минимум!»** только при строгом снижении (`<`). Цена `0` (100%) учитывается (`is not None`).
- **VK Polls:** опрос «Берём эту игру?» для скидок.
- **Рейтинг:** каскад (Web API → appreviews → HTML с куками → SteamSpy). Кэш 7 дней.
- **Брендинг:** градиент, плашка скидки, название, логотип.
- **Коллаж 2×2:** `make_collage` для сборок из нескольких раздач (до 4 обложек).
- Пропуск уже опубликованных `steam:<appid>` явно логируется (`[skip] ... уже в seen`, v5.18.3).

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

`healthcheck.py` (workflow `healthcheck.yaml`, 10:00 МСК) проверяет:

1. `last_run` старше `MAX_RUN_AGE_HOURS` (24).
2. `last_post` старше `MAX_POST_AGE_DAYS` (3).
3. `bot.db` отсутствует, пуст или последний пост в нём старше порога.
4. Обложек в `static/covers` больше `MAX_COVERS` (2000).
5. В `bot.log` за сутки ≥ `MAX_LOG_ERRORS_24H` (5) строк с `[err]`, `Traceback`, `invalid access_token`, `no access to call this method`, `user authorization failed`.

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
- `pytest test_bot.py -v` — **15 тестов**: `extract_deadline`, `clean_title`, `fmt_price`, `is_free_weekend`, `SeenDB`, TTL, `build_deal_post`, `all_links`, weekend CTA + хэштег, RSS, `giveaway_title_key`, `backfill_giveaway_titles`, `_tg_escape`, `_parse_price_to_cents`.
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
- **v5.18.0** — Steam Search HTML, DLC/издания, CheapShark, дедуп 100% Steam↔раздачи, коллаж 2×2, `_tg_escape`, `cleanup_orphan_covers`, TG-алерты в лаунчере, расширенный healthcheck, `ENABLE_VKPLAY`/`ENABLE_CHEAPSHARK`, 15 тестов.
- **v5.18.1** — Альбомы Telegram (`images_urls`) для сборок; обновлён `notify_tg.py` (multi-chat, threads, кнопка «Забрать игру», caption overflow) и `dashboard.py` (health, логи, dispatch, preview, covers, seen delete).
- **v5.18.2** — Фикс «Исторического минимума»: строгое `<` и учёт цены `0`.
- **v5.18.3** — CheapShark: браузерные заголовки (`STEAM_UA`, `Accept: application/json`); Steam: явный лог `[skip] ... уже в seen`.
- **v5.18.4** — GamerPower: `itch.io` → `itchio` (фикс 404); CheapShark: убран `savings=` из URL, timeout 30 с; `ENABLE_VKPLAY` по умолчанию `0` (API VK Play недоступен).

## Известные особенности и риски

- **ВК требует верификацию (Business ID)** для загрузки фото и опросов. Бот откатывается на текст.
- **User Token ВК заблокирован** для постинга (`Method is not available`). Постинг идёт через токен сообщества.
- **403 от сайтов-источников:** бот пропускает статью/картинку и генерирует заглушку, не падает.
- **CheapShark** может отдавать `timed out` (сеть/Cloudflare на стороне раннера). Не критично; при желании `ENABLE_CHEAPSHARK=0`.
- **VK Play** эндпоинты отдают не-JSON/404 — с v5.18.4 выключен по умолчанию (`ENABLE_VKPLAY=0`).
- **LootScraper-фиды** (steam/humble/gog/itch) периодически пустые — это не ошибка бота.
- **`vk.cc` (`utils.getShortLink`)** требует scope `shorten`; в текущих скоупах его нет, поэтому используется fallback `is.gd`.
- **`GH_PAT` истекает 08.07.2027** — продлить заранее.
- **`bot.log` в `.gitignore`** — не коммитится, но healthcheck читает его на раннере.

## Открытые дела

- [x] Переход на SQLite.
- [x] Дашборд (v5.18.1).
- [x] GamerPower и RSS.
- [x] История цен и опросы.
- [x] CheapShark, Steam Search HTML, DLC/издания, коллаж, дедуп 100%, `_tg_escape`, альбомы TG.
- [x] Фикс `itchio` в GamerPower, чистка CheapShark URL, отключение VK Play по умолчанию (v5.18.4).
- [ ] Продлить `GH_PAT` до 08.07.2027.
- [ ] Следить за постами в ВК (при ограничениях прав посты выходят текстом).
- [ ] (Опц.) Добавить `shorten` в `get_token.py`, если нужен именно `vk.cc` вместо `is.gd`.

## План «Б» (если ротация сломается)

1. Открыть лог прогона. Если ошибка обмена токена — `get_token.py gen` → обмен → `refresh_token` в секрет `VK_REFRESH_TOKEN`. Лаунчер шлёт TG-алерт.
2. Если упал только «Rotate refresh token» — проблема в `GH_PAT`.
3. Запустить напрямую (пока действует последний access-токен).