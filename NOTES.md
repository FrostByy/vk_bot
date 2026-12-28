# NOTES.md — шпаргалка проекта VK Giveaways Bot

_Обновлено: 28.12.2026. Этот файл живёт в репозитории — git хранит каждую версию,
потерять его больше нельзя. Актуальная версия бота: v5.18.0._

---

## 🚨 Если сломалось

Короткий чек-лист на случай, если прогон упал или бот молчит. Полный «План Б» —
в конце файла.

| Симптом в логе | Где смотреть | Что делать |
|---|---|---|
| `session is compromised` | «Run bot» | Цепочка refresh оборвалась. Переавторизация: `python get_token.py gen` → обмен → refresh_token в секрет `VK_REFRESH_TOKEN` |
| `invalid refresh` / обмен не удался | «Run bot» → лаунчер | То же самое — переавторизация. Лаунчер v5.18.0 также шлёт TG-алерт |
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

---

## Что это

Бот-автопилот для сообщества ВКонтакте: сам находит бесплатные игры и крупные
скидки Steam, публикует брендированные посты на стену сообщества и дублирует их в
Telegram. Работает круглосуточно на GitHub Actions — компьютер владельца может быть выключен.

## Состав репозитория

| Файл | Назначение |
|---|---|
| `vk_giveaways_bot.py` | Сам бот: ленты, скидки Steam, картинки, публикация (v5.18.0) |
| `vk_refresh_launcher.py` | Лаунчер: обмен refresh-токена на access-токен под IP раннера (v5.18.0: + TG-алерты) |
| `get_token.py` | Первичная авторизация VK ID (PKCE), получение токенов |
| `notify_vk.py` | Алерт о падении бота в личку админу |
| `notify_tg.py` | Дубль постов и алертов в Telegram (с поддержкой HTML) |
| `healthcheck.py` | Health-check: алерт в ВК и ТГ, если бот молчит (v5.18.0: расширенные проверки) |
| `dashboard.py` | Локальная админ-панель (Flask) для мониторинга и управления |
| `diag.py` | Диагностика: почему бот не находит раздачи |
| `test_bot.py` | Юнит-тесты (pytest) — 15 тестов в v5.18.0 |
| `bot.db` | База данных SQLite (публикации, цены) |
| `health.json` | Состояние: `last_run`, `last_post` |
| `ratings_cache.json` | Кэш рейтингов Steam (TTL 7 дней) |
| `feed.xml` | Генерируемая RSS-лента (для Дзена и др.) |
| `font.ttf` | Шрифт (Montserrat Bold) для генерации картинок |
| `logo.png` | Логотип сообщества для водяного знака |
| `run_bot.bat` | Локальный запуск (должен содержать заглушки, а не реальные токены) |
| `.github/workflows/` | Конфигурации Actions (Cron, CI, Health-check) |
| `NOTES.md` | Этот файл |

## Авторизация: цепочка refresh-токенов (v5.9–v5.13.1)

VK ID выдаёт access-токен, привязанный к IP. Запуски на GitHub Actions идут
с IP раннеров — при запуске бота напрямую ВК отвечал `session is compromised`.

1. Workflow «Run bot» запускает `vk_refresh_launcher.py`.
2. Лаунчер обменивает refresh на access-токен под IP раннера.
3. Запускается бот с новым токеном.
4. Новый refresh пишется в `vk_refresh_new.txt`.
5. Шаг «Rotate refresh token» кладёт его в секреты с помощью `GH_PAT`.

**v5.18.0:** при любом сбое обмена (сеть, invalid refresh, нет нового refresh)
лаунчер шлёт алерт в Telegram через `notify_tg.send_alert`.

**Если цепочка оборвалась**: `python get_token.py gen` → ссылка → вставить адрес в `get_token.py` → взять `refresh_token` → в секрет `VK_REFRESH_TOKEN`.

**Скоупы:** `wall photos groups offline`. CLIENT_ID = 54876735.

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
| `TG_CHAT_ID` | ID канала Telegram |
| `TG_ADMIN_ID` | ID админа TG (для алертов) |
| `GH_PAT` | Пат для обновления секретов (срок до 08.07.2027) |

## Расписание и отложка (v5.13.22)

- Cron: `23 9 * * *` (12:23 МСК) и `50 12 * * *` (15:50 МСК).
- **Epic Games:** всегда уходят в отложку на **19:00 МСК**.
- **Остальные раздачи (Steam, GOG и т.д.):** публикуются сразу, если сейчас **с 10:00 до 21:00 МСК**. Ночью — откладываются до 10 утра.
- Лимит за прогон: `MAX_POSTS_PER_RUN + STEAM_MAX_PER_RUN + STEAM_MAX_EXTRA_PER_RUN = 1 + 2 + 1 = 4` поста. Приоритет сортировки: `mystery → deal → giveaway_group`.
- Внутри `deal`-очереди: Steam (до 2), Steam DLC/издания (до 1), VK Play, CheapShark (до 2).

## Ленты раздач

- LootScraper (Epic, itch.io, GOG, Humble, Steam), VGTimes, PS Plus.
- **GamerPower API (v5.14.0):** поиск мобильных и ПК раздач (`platform=pc`). При 404 API бот не падает, а пропускает его.
- **Извлечение нескольких ссылок (v5.14.4):** если в статье упоминается несколько игр, бот вытаскивает *все* ссылки и выводит их списком в тексте, а первую прикрепляет как превью.
- **Редиректы (v5.14.3):** бот разворачивает редиректы GamerPower, чтобы ссылаться напрямую на Epic/Steam.
- **itch.io:** жесткий фильтр (ищет маркеры "free", "100% off", отсеивает мусор по стоп-словам "asset", "nsfw", "template").
- **CheapShark API (v5.18.0):** скидки в GOG, Epic, Humble, Fanatical и других магазинах. Порог `CHEAPSHARK_MIN_SAVINGS=70%`, до 2 постов за прогон (`CHEAPSHARK_MAX_PER_RUN`). Отключить: `ENABLE_CHEAPSHARK=0`.
- **VK Play (v5.18.0):** парсер скидок и бесплатных игр. Отключить: `ENABLE_VKPLAY=0`.
- **Steam Search HTML (v5.18.0):** `_merge_steam_search_games` обходит лимит `featuredcategories` (10 specials на регион) — догружает страницы `/search/results/?specials=1&category1=998&cc=ru&l=russian&infinite=1`. Даёт больше скидок за прогон.
- **DLC и издания (v5.18.0):** `fetch_steam_extra_deals` — скидки ≥70% на DLC (`category1=21`) и издания (`category1=996`), `count=30`, `cc=ru&l=russian`. До 1 поста за прогон (`STEAM_MAX_EXTRA_PER_RUN`).

## Скидки Steam

- Регионы: RU, KZ, US. `STEAM_MIN_DISCOUNT = 50`.
- **Smart Discount (v5.13.15):** 50-60% проходят только для игр с рейтингом 90%+ и 80%+. Для остальных порог 70%.
- **Price History (v5.14.1):** бот запоминает минимальную цену в `bot.db` и добавляет бейдж **«🔥 Исторический минимум!»**.
- **VK Polls (v5.14.2):** бот создает опрос («Берём игру?») и прикрепляет к посту (если есть права).
- **Рейтинг:** каскад (Web API → appreviews → HTML с куками → SteamSpy). Кэшируется на 7 дней.
- **Брендинг:** наложение градиента, плашки скидки, названия и логотипа.
- **Коллаж 2×2 (v5.18.0):** `make_collage` — для сборок из нескольких раздач собирает коллаж из первых 4 обложек и брендирует его. Одиночные посты идут с одной обложкой.

## Дедупликация (v5.18.0)

- **`giveaway_title_key`** — нормализует заголовок (убирает `Giveaway`, `(Epic Games)`, `(Game, PC)`, `free`/`раздача`/`ключ`, приводит к нижнему регистру) и строит ключ `giveaway_title:<norm>`. Один и тот же тайтл из GamerPower, LootScraper и VK Play не попадёт в очередь дважды.
- **100% Steam ↔ раздачи:** если скидка 100% (или `final_price <= 0`) уже была опубликована как раздача (`giveaway_title_key` в `seen`), deal-пост не создаётся. Обратное тоже: сборка раздач фильтрует игры, уже опубликованные как 100% скидка (`seen` по `giveaway_title_key`).
- **Слоты `__sched:YYYY-MM-DD`** — один отложенный пост на день; если слот занят, следующий пост уходит сразу.
- **TTL 30 дней** для `giveaway_title:*`, `gamerpower:*`, `vkplay:*`, `cheapshark:*`, `steam:*`, `steam_extra:*`, `epic-mystery:*`, `http*` — старые ключи чистятся `_cleanup()`.

## bot.db (SQLite, v5.13.17)

- Заменил `seen.json` (старый файл переименовывается в `seen.json.migrated` при первом запуске).
- Таблица `seen`: хранит ключи опубликованного (слоты `__sched`, тизеры, скидки, ссылки).
- Таблица `published_posts`: хранит последние 50 постов для генерации RSS.
- Таблица `price_history`: хранит исторические минимумы цен.

## Telegram (v5.18.0)

- **`_tg_escape`** в `vk_giveaways_bot.py` — экранирует `&`, `<`, `>` перед отправкой в Telegram, но сохраняет `<b>` / `</b>` (их использует `parse_mode=HTML`). `notify_tg.py` менять не нужно.
- Дубль постов: `notify_tg.send_post(_tg_escape(text), image_bytes=..., image_url=..., reply_markup=...)`.
- Кнопка «▶️ Смотреть трейлер» (YouTube-поиск по названию) — в `reply_markup` каждого поста.
- Опросы: для `deal`-постов `notify_tg.send_poll("Берём эту игру?", [...])`.
- `healthcheck.py` и `vk_refresh_launcher.py` дублируют алерты в TG через `notify_tg.send_alert`.

## Очистка обложек (v5.18.0)

- `cleanup_orphan_covers(db)` вызывается в конце каждого не-dry-run прогона.
- Смотрит на `cover_file` в `published_posts` (последние 50 постов), удаляет из `static/covers` все `*.jpg`/`*.jpeg`/`*.png`, не привязанные к постам.
- Если файлов в `static/covers` больше `MAX_COVERS` (по умолчанию 2000) — `healthcheck.py` шлёт алерт.

## Healthcheck (v5.18.0)

`healthcheck.py` (запускается отдельным workflow в 10:00 МСК) проверяет:

1. `last_run` старше `MAX_RUN_AGE_HOURS` (24) — cron сломан.
2. `last_post` старше `MAX_POST_AGE_DAYS` (3) — бот молчит.
3. `bot.db` отсутствует, пуст (`seen=0` и `published_posts=0`) или последний пост в нём старше порога.
4. Обложек в `static/covers` больше `MAX_COVERS` (2000).
5. В `bot.log` за сутки ≥ `MAX_LOG_ERRORS_24H` (5) строк с `[err]`, `Traceback`, `invalid access_token`, `no access to call this method`, `user authorization failed`.

Алерт уходит в ВК (`VK_TOKEN` + `VK_ADMIN_ID`, `messages.send` от сообщества) и дублируется в Telegram (`TG_TOKEN` + `TG_ADMIN_ID` или `TG_CHAT_ID`).

## Диагностика и Тесты

- `python diag.py` — покажет, почему бот не берет игры (причины `in-seen`, `old`, `no-rubric-match`).
- `python dashboard.py` — запуск веб-интерфейса на `http://localhost:5000` (кнопки diag, dry-run, git pull).
- `pytest test_bot.py` — 15 тестов в v5.18.0: `extract_deadline`, `clean_title`, `fmt_price`, `is_free_weekend`, `SeenDB`, TTL, `build_deal_post` (исторический минимум), `all_links`, weekend CTA + хэштег, RSS, `giveaway_title_key` (кросс-источник), `backfill_giveaway_titles`, `_tg_escape`, `_parse_price_to_cents`.

## История версий (сокращенно)

- **v5.13.17** — Переход на SQLite (`bot.db`). Кэш цен.
- **v5.14.0** — Добавлен GamerPower (моб. игры) и генератор RSS (`feed.xml`).
- **v5.14.1** — Внедрен бейдж «Исторический минимум».
- **v5.14.2** — Автоматические опросы (VK Polls) для скидок.
- **v5.14.3** — Разворачивание редиректов GamerPower, фикс дублей ссылок.
- **v5.14.4** — Извлечение списка всех ссылок из статьи.
- **v5.14.5** — Фикс бага с `user_token` в функции `publish`.
- **v5.14.6** — HTML-форматирование в Telegram (`parse_mode`), ссылки в TG.
- **v5.14.7** — Возврат ссылок в текст постов ВК (убраны из `attachments`, чтобы ВК не ругался на превью).
- **v5.18.0** — Steam Search HTML (обход лимита 10 specials/регион), DLC/издания (`fetch_steam_extra_deals`), CheapShark API, дедуп 100% Steam ↔ раздачи, коллаж 2×2 для сборок (`make_collage`), `_tg_escape` для Telegram HTML, `cleanup_orphan_covers`, TG-алерты в `vk_refresh_launcher.py`, расширенный `healthcheck.py` (bot.db, обложки, ошибки в логе), `ENABLE_VKPLAY` / `ENABLE_CHEAPSHARK`, `bot.log` в `.gitignore`, 15 тестов.

## Известные особенности и риски

- **ВК требует верификацию (Business ID)** для загрузки фото и создания опросов. Бот автоматически откатывается на текстовые посты, если ВК блокирует методы.
- **User Token ВК заблокирован** для постинга (`Method is not available`). Бот постит через токен сообщества.
- **403 от сайтов-источников:** бот пропускает статью, но не падает.
- **`GH_PAT` истекает 08.07.2027** — продлить заранее.
- **`bot.log` в `.gitignore`** (v5.18.0) — лог не коммитится, но `healthcheck.py` читает его локально (на раннере файл есть, в репо — нет).
- **`ENABLE_CHEAPSHARK=0`** / **`ENABLE_VKPLAY=0`** — быстрый способ отключить источник без правки кода.
- **Обложки** чистятся автоматически, но `MAX_COVERS=2000` в healthcheck — страховка на случай, если `cleanup_orphan_covers` перестанет отрабатывать.

## Открытые дела

- [x] Переход на SQLite.
- [x] Добавление дашборда.
- [x] Интеграция GamerPower и генерация RSS.
- [x] Внедрение истории цен и опросов.
- [x] CheapShark, Steam Search HTML, DLC/издания, коллаж, дедуп 100%, `_tg_escape` (v5.18.0).
- [ ] Продлить `GH_PAT` до 08.07.2027.
- [ ] Следить за постами в ВК (из-за ограничений прав ВК посты выходят текстом, без картинок).

## План «Б» (если ротация сломается)

1. Открыть лог прогона. Если ошибка обмена токена — идём переавторизовываться (`get_token.py gen` → обмен → refresh_token в секрет `VK_REFRESH_TOKEN`). В v5.18.0 лаунчер уже шлёт TG-алерт при сбое.
2. Если упал только «Rotate refresh token» — проблема в `GH_PAT`.
3. Запустить напрямую (пока действует последний access-токен).