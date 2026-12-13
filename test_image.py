# -*- coding: utf-8 -*-
import io
import urllib.request
from PIL import Image, ImageDraw, ImageFont

TEST_IMAGE_URL = "https://cdn.cloudflare.steamstatic.com/steam/apps/1091500/capsule_616x353.jpg"
FONT_FILE = "font.ttf"
LOGO_FILE = "logo.png"

def generate_test_image():
    print("Скачиваем картинку...")
    try:
        req = urllib.request.Request(TEST_IMAGE_URL, headers={'User-Agent': 'Mozilla/5.0'})
        # Добавлен timeout, чтобы скрипт не завис
        with urllib.request.urlopen(req, timeout=15) as r:
            image_data = r.read()
    except Exception as e:
        print(f"[ERR] Не удалось скачать картинку: {e}")
        return
    
    # Открываем картинку и переводим в RGBA
    img = Image.open(io.BytesIO(image_data)).convert("RGBA")
    width, height = img.size

    # 1. Затемнение снизу
    overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle([(0, height - 80), (width, height)], fill=(0, 0, 0, 180))
    img = Image.alpha_composite(img, overlay)

    # 2. Загружаем шрифты
    try:
        font_big = ImageFont.truetype(FONT_FILE, 45)
        font_small = ImageFont.truetype(FONT_FILE, 26)
    except Exception as e:
        print(f"[ERR] Не удалось загрузить {FONT_FILE}: {e}")
        return

    draw = ImageDraw.Draw(img)
    
    # 3. Рисуем современную плашку скидки (динамическая ширина)
    discount_text = "-90%"
    bbox = draw.textbbox((0, 0), discount_text, font=font_big)
    text_w = bbox[2] - bbox[0]
    
    # Вычисляем ширину плашки на основе текста
    box_width = max(140, text_w + 30) 
    draw.rounded_rectangle([(20, 20), (20 + box_width, 80)], radius=10, fill=(220, 20, 20, 255), outline=(255, 255, 255, 255), width=3)
    draw.text((35, 23), discount_text, font=font_big, fill=(255, 255, 255, 255))
    
    # 4. Вставляем логотип (делаем его круглым)
    try:
        logo = Image.open(LOGO_FILE).convert("RGBA")
        logo_size = (80, 80)
        logo = logo.resize(logo_size, Image.Resampling.LANCZOS)
        
        mask = Image.new('L', logo_size, 0)
        draw_mask = ImageDraw.Draw(mask)
        draw_mask.ellipse((0, 0) + logo_size, fill=255)
        
        logo_x = width - logo_size[0] - 20
        logo_y = 20
        
        img.paste(logo, (logo_x, logo_y), mask=mask)
        draw.ellipse([(logo_x, logo_y), (logo_x + logo_size[0], logo_y + logo_size[1])], outline=(255, 255, 255, 200), width=2)
    except Exception as e:
        print(f"[WARN] Не удалось вставить логотип: {e}")

    # 5. Пишем название игры с легкой тенью (с обрезкой)
    title = "CYBERPUNK 2077"
    if len(title) > 40:
        title = title[:37] + "..."
        
    draw.text((21, height - 54), title, font=font_small, fill=(0, 0, 0, 150))
    draw.text((20, height - 55), title, font=font_small, fill=(255, 255, 255, 255))

    # 6. Сохраняем
    result_filename = "test_result_v2.jpg"
    img.convert("RGB").save(result_filename, "JPEG", quality=95)
    print(f"\n[OK] Новая картинка сохранена как: {result_filename}")

if __name__ == "__main__":
    generate_test_image()