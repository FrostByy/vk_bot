# ============================ RSS & ATOM ============================

def _local(tag: str) -> str:
    """Имя тега без пространства имён — работает и для RSS, и для Atom."""
    return tag.rsplit("}", 1)[-1].lower()

def _child(el, name: str):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None

def _text(el, name: str) -> str:
    c = _child(el, name)
    return (c.text or "").strip() if c is not None else ""

def parse_feed(xml_bytes: bytes):
    """Читает RSS 2.0 (item) и Atom (entry). Возвращает список словарей:
    title, link, summary, published, image."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        print(f"[warn] XML невалиден: {e}")
        return 

    # Ищем все элементы, которые могут быть записями (item или entry)
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    items = 
    
    for e in entries:
        title = html.unescape(_text(e, "title"))
        if not title:
            continue

        # Получаем ссылку (в Atom она часто в атрибуте href тега link)
        link = ""
        for c in e:
            if _local(c.tag) != "link":
                continue
            href = c.get("href")
            if href:
                # В Atom обычно rel="alternate" — это и есть ссылка на статью
                if (c.get("rel") or "alternate") == "alternate" or not link:
                    link = href
            elif c.text and c.text.strip():
                link = c.text.strip()
        
        if not link:
            # Если не нашли в link, пробуем взять из description/summary как fallback
            desc_text = _text(e, "description") or _text(e, "summary") or ""
            m = re.search(r'href=["\']([^"\']+)', desc_text)
            if m:
                link = m.group(1)

        # Получаем описание
        desc = _text(e, "description") or _text(e, "summary") or _text(e, "content")
        # Очищаем от HTML, если там есть теги
        desc_clean = re.sub(r"<[^>]+>", " ", desc)
        desc_clean = html.unescape(re.sub(r"\s+", " ", desc_clean)).strip()[:400]

        # Получаем дату
        pub_raw = _text(e, "pubDate") or _text(e, "published") or _text(e, "updated")
        published = None
        if pub_raw:
            try:
                published = parsedate_to_datetime(pub_raw)
            except Exception:
                pass

        # Получаем картинку
        image = None
        # 1. Пробуем enclosure (RSS)
        enc = _child(e, "enclosure")
        if enc is not None:
            image = enc.get("url")
        
        # 2. Пробуем media:content (Atom/RSS)
        if not image:
            for c in e:
                if _local(c.tag) == "content":
                    u = c.get("url")
                    if u:
                        image = u
                        break
        
        # 3. Пробуем найти в тексте описания
        if not image:
            m = re.search(r'<img[^>]+src=["\']([^"\']+)', desc, re.I)
            if m:
                image = m.group(1)

        items.append({
            "title": title,
            "link": link,
            "summary": desc_clean,
            "published": published,
            "image": image,
        })
    
    return items

def fetch_feed(url: str):
    try:
        return parse_feed(http_get(url))
    except Exception as e:
        print(f"[warn] лента недоступна: {url} — {e}")
        return 
