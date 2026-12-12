import os
import re
import io
import json
import shutil
import base64
import requests
from datetime import datetime

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

API_KEY_TYPE = os.environ.get("API_KEY_TYPE", "paid")
INPUT_TYPE = os.environ.get("INPUT_TYPE", "url")
RECIPE_INPUT = os.environ.get("RECIPE_INPUT")
RECIPE_MODE = os.environ.get("RECIPE_MODE", "faithful").strip().lower()
if RECIPE_MODE not in ("faithful", "enhance"):
    RECIPE_MODE = "faithful"
CUSTOM_TITLE = os.environ.get("CUSTOM_TITLE", "").strip()

if not RECIPE_INPUT:
    raise ValueError("Brak danych wejściowych z przepisem!")

def compress_data_url_image(data_url, max_side=1600, quality=82):
    if not HAS_PIL or not data_url.startswith("data:image/") or "," not in data_url:
        return data_url
    try:
        header, encoded = data_url.split(",", 1)
        raw_bytes = base64.b64decode(encoded)
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            elif img.mode != "RGB":
                img = img.convert("RGB")
            w, h = img.size
            if max(w, h) > max_side:
                if w >= h:
                    new_w = max_side
                    new_h = max(1, int(h * (max_side / w)))
                else:
                    new_h = max_side
                    new_w = max(1, int(w * (max_side / h)))
                img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=quality, optimize=True)
            new_b64 = base64.b64encode(out.getvalue()).decode("utf-8")
            return f"data:image/jpeg;base64,{new_b64}"
    except Exception:
        return data_url

def load_image_item_as_data_url(item):
    item = item.strip()
    if not item:
        return ""
    if item.startswith("data:image/"):
        return compress_data_url_image(item)
    if os.path.isfile(item):
        with open(item, "rb") as f:
            raw_bytes = f.read()
        ext = os.path.splitext(item)[1].lower()
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        data_url = f"data:{mime};base64,{base64.b64encode(raw_bytes).decode('utf-8')}"
        return compress_data_url_image(data_url)
    raise FileNotFoundError(f"Nie znaleziono pliku zdjęcia: {item}")

def slugify(text):
    text = text.lower().strip()
    replacements = {
        'ł': 'l', 'ą': 'a', 'ę': 'e', 'ć': 'c', 'ń': 'n',
        'ó': 'o', 'ś': 's', 'ź': 'z', 'ż': 'z'
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    text = re.sub(r'\s+', '-', text)
    text = re.sub(r'[^\w\-]+', '', text)
    return re.sub(r'\-+', '-', text)

if RECIPE_MODE == "enhance":
    mode_instruction = """1. **Ulepszenie przepisu**: Bazuj na przepisie z dostarczonych materiałów (łącząc kolejne strony/zdjęcia w spójną całość), ale możesz dopracować jego czytelność, doprecyzować niejasne kroki, czasy lub temperatury oraz dodać praktyczne wskazówki kulinarne lub ulepszenia podnoszące jakość dania, zachowując charakter oryginalnego przepisu.
9. **Kierunek ulepszeń**: Ulepszaj przepis z głową — porządkuj etapy, wyjaśniaj kluczowe momenty przygotowania i proponuj praktyczne usprawnienia, nie gubiąc istoty potrawy ze źródła."""
    temp_value = 0.4
else:
    mode_instruction = """1. **Przepisanie 1:1 (bez zmian merytorycznych)**: Przepisz przepis dokładnie tak, jak widnieje w źródle. Zachowaj wszystkie składniki, dokładne ilości, jednostki, czasy, temperatury, kolejność kroków oraz treść instrukcji. Nie zmieniaj składników ani proporcji, nie łącz ani nie rozbijaj kroków po swojemu, nie dopisuj własnych porad ani zamienników i niczego nie pomijaj. Jeśli przepis jest na kilku zdjęciach lub stronach, połącz je w spójną całość zgodnie z kolejnością stron.
9. **Zakaz przerabiania i dopisywania**: Nie zmieniaj sensu, składników, ilości, czasów, temperatur ani kroków ze źródła i nie dodawaj własnych komentarzy kulinarnych ani „ulepszeń”, których nie ma w materiale."""
    temp_value = 0.0

prompt_base = f"""Przeanalizuj dostarczone materiały (link lub zdjęcia kolejnych stron przepisu) i wygeneruj KOMPLETNY, SAMOWYSTARCZALNY kod pliku HTML dla strony książki kucharskiej.

Najważniejsze zasady:
{mode_instruction.splitlines()[0]}
2. **Brak zdjęć**: Nie dodawaj żadnych zdjęć ani grafik potrawy. Strona ma zawierać **wyłącznie czysty tekst**, sformatowany w czytelny sposób.
3. **Responsywność mobilna i A4**: Strona musi wyglądać świetnie na telefonach oraz idealnie mieścić się na **jednej stronie A4** po wydrukowaniu. Użyj stylów CSS: `@page {{ size: A4 portrait; margin: 10mm; }}`.
4. **Bezpieczne szerokości**: Używaj elastycznych kontenerów (`max-width: 100%`, `box-sizing: border-box`). Teksty i listy składników muszą się zawijać i nigdy nie wychodzić poza ekran telefonu.
5. Styl ma przypominać elegancką, tradycyjną książkę kucharską (estetyczne ramki, klasyczne czcionki serif, wyraźny podział na składniki i przygotowanie krok po kroku).
6. **Koniecznie dodaj na samej górze kodu HTML (w sekcji <head> oraz w <body>) następujący styl i widget z przyciskiem drukowania, udostępniania PDF i powrotu:**
  - W sekcji <head> dodaj: `<script src="https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js"></script>`
  - W sekcji <style> dodaj: `body {{ padding-top: 64px; }} .no-print {{ display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; flex-wrap: nowrap; }} @media print {{ body {{ padding-top: 0; }} .no-print {{ display: none; }} }}`
  - W sekcji <body> (jako pierwszy element) dodaj pływający panel:
     <div class="no-print" style="position: fixed; top: 8px; right: 8px; max-width: calc(100vw - 16px); background: #fff; padding: 7.2px 9.6px; border-radius: 5px; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 9999; font-size: 14.4px;">
       <button onclick="window.print()" style="background: #8b5e3c; color: #fff; border: none; padding: 6px 9.6px; border-radius: 4px; cursor: pointer; font-weight: bold; font-size: 13.2px; white-space: nowrap;">🖨️ Drukuj / PDF</button>
       <button id="sharePdfBtn" onclick="shareRecipePdf()" style="background: #5c3a21; color: #fff; border: none; padding: 6px 9.6px; border-radius: 4px; cursor: pointer; font-weight: bold; font-size: 13.2px; white-space: nowrap;">📤 Udostępnij</button>
       <a href="../index.html" style="background: #f4ede4; color: #8b5e3c; text-decoration: none; padding: 6px 9.6px; border-radius: 4px; font-weight: bold; font-size: 13.2px; white-space: nowrap; display: inline-block;">← Powrót</a>
     </div>
- **W sekcji <script> (na samym dole przed zamknięciem </body>) dodaj kod udostępniania PDF na jednej stronie A4 oraz kod zapobiegający wygaszaniu ekranu telefonu podczas gotowania:**
     <script>
       async function shareRecipePdf() {{
           const btn = document.getElementById('sharePdfBtn');
           const panels = document.querySelectorAll('.no-print');
           const targetEl = document.querySelector('.page-container') || document.body;
           const prevPaddingTop = document.body.style.paddingTop;
           const prevMarginBottom = targetEl.style.marginBottom;
           const titleText = (document.querySelector('h1')?.innerText || 'przepis').trim();
           const safeName = titleText.toLowerCase().replace(/[^a-z0-9ąćęłńóśźż]+/gi, '-').replace(/^-+|-+\$/g, '') || 'przepis';

           if (typeof html2pdf === 'undefined') {{
               alert('Nie udało się załadować generatora PDF.');
               return;
           }}

           const prevLabel = btn ? btn.innerText : '';
           if (btn) {{
               btn.disabled = true;
               btn.innerText = '⏳ PDF...';
           }}
           panels.forEach(el => el.style.display = 'none');
           document.body.style.paddingTop = '0px';
           targetEl.style.marginBottom = '0px';

           try {{
               const pdfBlob = await html2pdf().set({{
                   margin: [8, 8, 8, 8],
                   filename: `${{safeName}}.pdf`,
                   image: {{ type: 'jpeg', quality: 0.98 }},
                   html2canvas: {{ scale: 1.5, useCORS: true }},
                   pagebreak: {{ mode: ['avoid-all'] }},
                   jsPDF: {{ unit: 'mm', format: 'a4', orientation: 'portrait' }}
               }}).from(targetEl).outputPdf('blob');

               const pdfFile = new File([pdfBlob], `${{safeName}}.pdf`, {{ type: 'application/pdf' }});

               if (navigator.share && navigator.canShare && navigator.canShare({{ files: [pdfFile] }})) {{
                   await navigator.share({{
                       title: titleText,
                       files: [pdfFile]
                   }});
               }} else {{
                   const url = URL.createObjectURL(pdfBlob);
                   const a = document.createElement('a');
                   a.href = url;
                   a.download = `${{safeName}}.pdf`;
                   document.body.appendChild(a);
                   a.click();
                   a.remove();
                   setTimeout(() => URL.revokeObjectURL(url), 1000);
               }}
           }} catch (err) {{
               if (err && err.name !== 'AbortError') {{
                   console.error('Błąd udostępniania PDF:', err);
                   alert('Błąd PDF: ' + (err && err.message ? err.message : err));
               }}
           }} finally {{
               targetEl.style.marginBottom = prevMarginBottom;
               document.body.style.paddingTop = prevPaddingTop;
               panels.forEach(el => el.style.display = '');
               if (btn) {{
                   btn.disabled = false;
                   btn.innerText = prevLabel || '📤 Udostępnij';
               }}
           }}
       }}

       async function preventScreenSleep() {{
           if ('wakeLock' in navigator) {{
               try {{
                   let wakeLock = await navigator.wakeLock.request('screen');
                   document.addEventListener('visibilitychange', async () => {{
                       if (wakeLock !== null && document.visibilityState === 'visible') {{
                           wakeLock = await navigator.wakeLock.request('screen');
                       }}
                   }});
               }} catch (err) {{
                   console.log(`Błąd Wake Lock: ${{err.name}}, ${{err.message}}`);
               }}
           }}
       }}
       preventScreenSleep();
     </script>
7. ZWRÓĆ WYŁĄCZNIE CZYSTY KOD HTML, bez znaczników ```html na początku ani końcu. Kod musi zaczynać się od <!DOCTYPE html>.
8. Pierwszy znacznik <h1> musi zawierać pełny, dokładny tytuł przepisu.
{mode_instruction.splitlines()[1]}"""

if CUSTOM_TITLE:
    prompt_base += f"\n10. **WAŻNE**: Główne nagłówek H1 na tej stronie HTML MUSI brzmieć dokładnie: '{CUSTOM_TITLE}'."

html_code = ""

# LOGIKA DLA MODELU GROQ
if API_KEY_TYPE == "groq":
    GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
    if not GROQ_API_KEY:
        raise ValueError("Brak klucza GROQ_API_KEY w secretach repozytorium!")
    
    print("Używam darmowego API Groq (qwen/qwen3.8-27b)")
    
    messages_content = []
    
    if INPUT_TYPE == "image":
        messages_content.append({"type": "text", "text": prompt_base})
        image_parts = RECIPE_INPUT.split("|||")
        for item in image_parts:
            img_data = load_image_item_as_data_url(item)
            if img_data:
                messages_content.append({
                    "type": "image_url",
                    "image_url": {"url": img_data}
                })
    else:
        full_text = f"{prompt_base}\n\nLink do przepisu: {RECIPE_INPUT}"
        messages_content.append({"type": "text", "text": full_text})

    payload = {
        "model": "qwen/qwen3.8-27b",
        "messages": [{"role": "user", "content": messages_content}],
        "temperature": temp_value
    }
    
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    
    groq_url = "https://" + "api.groq.com" + "/openai/v1/chat/completions"
    response = requests.post(groq_url, json=payload, headers=headers)
    if not response.ok:
        raise RuntimeError(f"Błąd API Groq ({response.status_code}): {response.text}")
    
    res_data = response.json()
    html_code = res_data["choices"][0]["message"]["content"]

# LOGIKA DLA MODELI GEMINI (PAID / FREE)
else:
    if API_KEY_TYPE == "free":
        GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY_DARMOWY")
        print("Używam darmowego klucza API (GEMINI_API_KEY_DARMOWY)")
    else:
        GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
        print("Używam płatnego klucza API (GEMINI_API_KEY)")

    if not GEMINI_API_KEY:
        raise ValueError(f"Brak klucza API dla wybranego typu Gemini ({API_KEY_TYPE})!")

    contents_payload = [{"text": prompt_base}]

    if INPUT_TYPE == "image":
        image_parts = RECIPE_INPUT.split("|||")
        for item in image_parts:
            img_data = load_image_item_as_data_url(item)
            if not img_data:
                continue
            header, encoded = img_data.split(",", 1)
            mime_type = header.split(";")[0].replace("data:", "")
            contents_payload.append({
                "inline_data": {
                    "mime_type": mime_type,
                    "data": encoded
                }
            })
    else:
        contents_payload[0]["text"] = f"{prompt_base}\n\nLink do przepisu: {RECIPE_INPUT}"

    MODEL_NAME = "gemini-3.8-flash"
    gemini_url = "https://" + "generativelanguage.googleapis.com" + f"/v1beta/models/{MODEL_NAME}:generateContent?key={GEMINI_API_KEY}"

    payload = {
        "contents": [{"parts": contents_payload}],
        "generationConfig": {"temperature": temp_value}
    }
    response = requests.post(gemini_url, json=payload)
    
    if not response.ok:
        raise RuntimeError(f"Błąd API Gemini ({response.status_code}): {response.text}")

    res_data = response.json()
    
    # BEZPIECZNE POBIERANIE TREŚCI Z GEMINI (OBSŁUGA FILTRÓW BEZPIECZEŃSTWA / BŁĘDÓW)
    try:
        html_code = res_data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"Gemini nie zwróciło poprawnej treści (prawdopodobnie blokada bezpieczeństwa lub pusta odpowiedź). Pełny komunikat API: {json.dumps(res_data, ensure_ascii=False)}")

# CZYSZCZENIE OTRZYMANEGO HTML
html_code = re.sub(r'^```html\s*', '', html_code, flags=re.I)
html_code = re.sub(r'```\s*$', '', html_code).strip()

if CUSTOM_TITLE:
    recipe_title = CUSTOM_TITLE
else:
    title_match = re.search(r'<h1[^>]*>(.*?)</h1>', html_code, re.I | re.S)
    recipe_title = re.sub(r'<[^>]+>', '', title_match.group(1)).strip() if title_match else "Nowy Przepis"

file_slug = slugify(recipe_title) or f"przepis-{int(datetime.now().timestamp())}"
os.makedirs("przepisy", exist_ok=True)
html_file_path = f"przepisy/{file_slug}.html"

with open(html_file_path, "w", encoding="utf-8") as f:
    f.write(html_code)

# AKTUALIZACJA RECIPES.JSON
recipes_file = "recipes.json"
recipes = []

if os.path.exists(recipes_file):
    try:
        with open(recipes_file, "r", encoding="utf-8") as f:
            recipes = json.load(f)
    except Exception:
        recipes = []

new_entry = {
    "id": file_slug,
    "title": recipe_title,
    "file": html_file_path,
    "date": datetime.now().strftime("%Y-%m-%d")
}

recipes = [r for r in recipes if r["id"] != file_slug]
recipes.insert(0, new_entry)

with open(recipes_file, "w", encoding="utf-8") as f:
    json.dump(recipes, f, ensure_ascii=False, indent=2)

# SPRZĄTANIE TYMCZASOWYCH PLIKÓW Z TMP_UPLOADS
if INPUT_TYPE == "image":
    for item in RECIPE_INPUT.split("|||"):
        path = item.strip()
        if path and not path.startswith("data:image/") and os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass
if os.path.isdir("tmp_uploads") and not os.listdir("tmp_uploads"):
    try:
        os.rmdir("tmp_uploads")
    except Exception:
        pass

print(f"Pomyślnie wygenerowano przepis: '{recipe_title}' w pliku {html_file_path}")
