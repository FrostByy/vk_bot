# -*- coding: utf-8 -*-
"""Отладка: показывает, что бот видит в ленте PlayStation Blog
(рубрика PS Plus) и какие заголовки проходят фильтр PS Plus."""
import vk_giveaways_bot as b

items = b.fetch_feed("https://blog.playstation.com/category/ps-plus/feed/")
need = b.RUBRIC_FILTERS["PS Plus"]
print(f"Фильтр: {need}\n")
for it in items:
    ok = any(w in it["title"].lower() for w in need)
    pub = it["published"].strftime("%d.%m.%Y") if it["published"] else "нет даты"
    print(f"[{'ПРОЙДЁТ ' if ok else 'пропуск '}] {pub} | {it['title'][:90]}")
