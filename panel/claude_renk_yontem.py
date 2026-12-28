"""Çalışma tarzı (yöntem) profilleri: ağaç tarifi veri olarak durur.

Klasik profil node listesini claude_renk_drx.AGAC'tan okur; halation vb. eklenince kendiliğinden güncellenir.
Sade (15 Aralık) ve Grup / Timeline (19 Aralık) panele bağlı; üçü de "deneme", gerçek Resolve'da DENENMEDİ.
Grup ve Timeline'da klip ağacı aynıdır (01–04 ve 11: panelin klip başına ölçüp CDL ile ayarladığı node'lar); look (05–08) klibin renk
grubunun post-clip grafiğine (Grup) ya da timeline'ın kendi grafiğine (Timeline) .drx ile yazılır (claude_renk_katman.py).
pre_clip katmanı şimdilik kullanılmaz: grup/timeline grafiğinde CDL yazılamadığı için 01–03 klipte kalmak zorunda.
"""

YERLER = ("pre_clip", "klip", "post_clip", "timeline")  # Resolve grafik katmanları


def _klasik():
    import claude_renk_drx as X
    return {"id": "klasik", "ad": "Klasik sıralı", "durum": "hazir",
            "aciklama": "Her klipte aynı sıra, tam ağaç.",
            "katmanlar": {"klip": list(X.AGAC) + ([X.HALATION] if getattr(X, "HALATION", None) else [])}, "dal": list(getattr(X, "DAL", ())),
            "sablon": "Claude_9node"}


# Klip başına ölçülen ve CDL ile yazılan node'lar (numaraları 1–4 ve 11 klasikle aynı kalır) ve ortak look katmanı.
KLIP_KISA = ("01 CST IN", "02 DENGE", "03 ELLE", "04 DRT", "11 PARLAKLIK")
LOOK_ORTAK = ("05 KONTRAST", "06 DOYGUNLUK", "07 RENK AYRIMI", "08 RENK TONU")

# Taslaklar: node adları claude_renk_drx.AGAC'taki gerçek adlardır (panel değerleri node adıyla yazar).
TASLAK = {
    "sade": {"id": "sade", "ad": "Sade / hızlı", "durum": "taslak",
             "aciklama": "7 node, mevcut adlarla (DOYGUNLUK/AYRIM/GLOW/GREN/HALATION yok); freelance ve editör işi.",
             "katmanlar": {"klip": ["01 CST IN", "02 DENGE", "03 ELLE", "04 DRT", "05 KONTRAST", "08 RENK TONU", "11 PARLAKLIK"]},  # 1-4 numaraları klasikle aynı kalmalı (panel 02/03/04'ü numarayla yazar)
             "dal": [], "sablon": "Claude_Sade"},
    "grup": {"id": "grup", "ad": "Grup (pre/post-clip)", "durum": "deneme",
             "aciklama": "Klipte 01–04 ve 11 (denge, ince ayar, parlaklık); look (05–08) klibin renk grubunun post-clip grafiğinde, "
                         "gruptaki bütün kliplerde ortak. Look değişince tek yerde değişir. Pre-clip şimdilik boş.",
             "katmanlar": {"klip": list(KLIP_KISA), "post_clip": list(LOOK_ORTAK)},
             "dal": [], "sablon": None},
    "timeline": {"id": "timeline", "ad": "Timeline düzeyi look", "durum": "deneme",
                 "aciklama": "Klipler yalnız dengelenir (01–04 ve 11); look (05–08) timeline'ın kendi grafiğinde, bütün kliplerin üstünde. "
                             "Film ya da müşteri look'u tek yerde durur.",
                 "katmanlar": {"klip": list(KLIP_KISA), "timeline": list(LOOK_ORTAK)},
                 "dal": [], "sablon": None},
}

# Look akışındaki kapsam → katman
KAPSAM = {"film": "timeline", "sahne": "pre_clip", "klip": "klip"}


def profiller():
    return {"klasik": _klasik(), **TASLAK}


def profil(kimlik="klasik"):
    return profiller().get(kimlik) or _klasik()


def dogrula(p):
    """Hata listesi döner (boşsa tamam)."""
    h = []
    for kat, nodlar in p["katmanlar"].items():
        if kat not in YERLER:
            h.append("bilinmeyen katman: " + kat)
        if len(set(nodlar)) != len(nodlar):
            h.append("tekrar eden node adı: " + kat)
    if not p["katmanlar"].get("klip"):
        h.append("klip katmanı boş")
    if p["katmanlar"].get("pre_clip"):
        h.append("pre_clip katmanı henüz desteklenmiyor")
    ortak = [a for yer in ("post_clip", "timeline") for a in p["katmanlar"].get(yer, ())]
    if set(ortak) & set(p["katmanlar"].get("klip", ())):
        h.append("aynı node hem klipte hem paylaşılan katmanda")
    return h


def secili(kit_klasoru, proje=None):
    """Seçili tarzın kimliği. calisma_tarzi.json: {"varsayilan": "klasik", "projeler": {proje: kimlik}}. Yoksa klasik."""
    import json, os
    try:
        d = json.load(open(os.path.join(kit_klasoru, "calisma_tarzi.json"), encoding="utf8"))
    except (OSError, ValueError):
        return "klasik"
    kimlik = (d.get("projeler") or {}).get(proje) or d.get("varsayilan") or "klasik"
    return kimlik if kimlik in profiller() else "klasik"


def kaydet(kit_klasoru, kimlik, proje=None):
    import json, os
    yol = os.path.join(kit_klasoru, "calisma_tarzi.json")
    try:
        d = json.load(open(yol, encoding="utf8"))
    except (OSError, ValueError):
        d = {}
    if proje:
        d.setdefault("projeler", {})[proje] = kimlik
    else:
        d["varsayilan"] = kimlik
    json.dump(d, open(yol, "w", encoding="utf8"), ensure_ascii=False, indent=1)


def agac_nodlari(kimlik="klasik"):
    """claude_renk_drx.agac_kur(..., nodlar=) için klip katmanındaki node adları; klasikte None (tam ağaç)."""
    return None if kimlik == "klasik" else tuple(profil(kimlik)["katmanlar"]["klip"])


def katman(kimlik="klasik"):
    """(yer, node adları): paylaşılan katmanın yeri ("post_clip": renk grubu, "timeline") ve node adları; yoksa (None, ())."""
    k = profil(kimlik)["katmanlar"]
    for yer in ("post_clip", "timeline"):
        if k.get(yer):
            return yer, tuple(k[yer])
    return None, ()
