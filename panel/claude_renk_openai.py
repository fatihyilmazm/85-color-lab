"""OpenAI Responses API üzerinden tek karelik renk önerisi."""

import base64
import http.client
import json

from claude_renk_yerel import SISTEM, YANIT_BOYUTU, YerelModelHatasi, oneri_baglam, oneri_dogrula

MODEL = "gpt-4.1-mini"


def renk_oner(anahtar, metin, png, kamera, olcum, ayarlar, stil, stiller, sinirlar):
    baglam = oneri_baglam(metin, kamera, olcum, ayarlar, stil, stiller, sinirlar)
    sema = {
        "type": "object", "additionalProperties": False, "required": ["sahne", "P", "stil", "aciklama"],
        "properties": {
            "sahne": {"type": "string"},
            "P": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["alan", "deger"],
                "properties": {"alan": {"type": "string", "enum": list(sinirlar)}, "deger": {"type": "number"}}
            }},
            "stil": {"type": ["string", "null"], "enum": [None, *stiller]},
            "aciklama": {"type": "string"},
        },
    }
    istek = {
        "model": MODEL, "store": False, "max_output_tokens": 700,
        "instructions": SISTEM + " P alanını alan/deger çiftleri listesi olarak ver. Bir değeri bir kez öner. "
        "Değişiklik gerekmiyorsa boş liste kullan. RGB Parade hedefi 1–1022. Gölge, orta ton ve parlak alan ayrımını koru.",
        "input": [{"role": "user", "content": [
            {"type": "input_text", "text": json.dumps(baglam, ensure_ascii=False)},
            {"type": "input_image", "detail": "low", "image_url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")},
        ]}],
        "text": {"format": {"type": "json_schema", "name": "renk_onerisi", "strict": True, "schema": sema}},
    }
    baglanti = http.client.HTTPSConnection("api.openai.com", timeout=40)
    try:
        baglanti.request("POST", "/v1/responses", json.dumps(istek).encode("utf-8"),
                         {"Authorization": "Bearer " + anahtar, "Content-Type": "application/json"})
        cevap = baglanti.getresponse()
        if cevap.status in (401, 403):
            raise YerelModelHatasi("OpenAI API anahtarını ve model erişimini kontrol et.")
        if cevap.status == 429:
            raise YerelModelHatasi("OpenAI API kullanım sınırına ulaşıldı. API hesabını kontrol et.")
        if cevap.status != 200:
            raise YerelModelHatasi(f"ChatGPT önerisi alınamadı (HTTP {cevap.status}).")
        veri = cevap.read(YANIT_BOYUTU + 1)
        if len(veri) > YANIT_BOYUTU:
            raise ValueError
        yanit = json.loads(veri)
        if yanit["status"] != "completed":
            raise YerelModelHatasi("ChatGPT renk önerisini tamamlayamadı.")
        parcalar = [p["text"] for c in yanit["output"] if c["type"] == "message"
                   for p in c["content"] if p["type"] == "output_text"]
        sonuc = json.loads("".join(parcalar))
        ayar = {p["alan"]: p["deger"] for p in sonuc["P"]}
        if len(ayar) != len(sonuc["P"]):
            raise ValueError
        sonuc["P"] = ayar
        return oneri_dogrula(sonuc, sinirlar, stiller)
    except (OSError, http.client.HTTPException) as exc:
        raise YerelModelHatasi("OpenAI API bağlantısı kurulamadı veya zaman aşımına uğradı.") from exc
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise YerelModelHatasi("ChatGPT geçerli bir renk önerisi döndürmedi.") from exc
    finally:
        baglanti.close()
