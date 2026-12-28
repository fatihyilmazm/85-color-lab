"""85 Color Lab · Puan ve rapor: yapılan renge puan verme, öneri yazma ve bunları TEK dosyada toplama (24 Aralık 2026).

Gerçek Resolve'da DENENMEDİ (pencere ve düğmeler); bu modül saf Python, Resolve'a dokunmaz ve testlidir.
Hiçbir şey kendiliğinden gönderilmez: rapor kullanıcının kendi bilgisayarında bir zip dosyası olarak hazırlanır, içinde ne olduğu
gönderilmeden önce gösterilir, dosyayı kullanıcı kendisi iletir. Varsayılan içerik yalnız not, puanlar ve ayar sayılarıdır;
kare/görüntü, profil adları, program dosyaları kullanıcı işaretlemedikçe girmez. API anahtarı, yol ve kullanıcı adı hiçbir zaman girmez."""
import datetime
import hashlib
import json
import os
import platform
import re
import zipfile

PUAN_ADLARI = ["5 · Çok iyi, sinematik", "4 · İyi", "3 · Olur, düzeltme ister", "2 · Zayıf", "1 · Kötü"]
PUAN_DEGERLERI = [5, 4, 3, 2, 1]
ALAN_ADLARI = ["(belirtme)", "Işık / pozlama", "Kontrast", "Doygunluk", "Sıcaklık / beyaz dengesi", "Ten", "Siyah ve beyaz uçlar",
               "Sinematik durmuyor", "Diğer"]
KLASOR = "geri_bildirim"
PUAN_DOSYASI = "puanlar.jsonl"
PUAN_SINIRI = 300           # raporda en çok son bu kadar kayıt
DOSYA_SINIRI = 1_500_000    # tek dosya bundan büyükse rapora girmez
YOL_DESENI = re.compile(r"/Users/[^/\s\"']+|/home/[^/\s\"']+")
ANAHTAR_DESENI = re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|api[_-]?key\s*[:=]\s*\S+)", re.I)


def temiz_metin(s):
    """Kullanıcının yazdığı metinde ev klasörü yolu ve anahtar benzeri dizgiler gizlenir."""
    s = YOL_DESENI.sub("~", str(s))
    return ANAHTAR_DESENI.sub("[gizlendi]", s)


def sayilari_ayikla(x, derinlik=0):
    """Yalnız sayı, doğru/yanlış ve onlardan oluşan liste/sözlükleri tutar (metin, yol, ad atılır). Ayar ve ölçü kayıtları için."""
    if derinlik > 4:
        return None
    if isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        return round(float(x), 4) if isinstance(x, float) else x
    if isinstance(x, (list, tuple)):
        y = [sayilari_ayikla(v, derinlik + 1) for v in x[:64]]
        return [v for v in y if v is not None]
    if isinstance(x, dict):
        y = {str(k)[:40]: sayilari_ayikla(v, derinlik + 1) for k, v in list(x.items())[:80]}
        return {k: v for k, v in y.items() if v is not None and v != []}
    return None


def ayar_farki(P, varsayilan):
    """Varsayılandan farklı olan ayarlar: {anahtar: [varsayılan, şimdiki]}."""
    f = {}
    for k, v in (P or {}).items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and k in varsayilan and abs(float(v) - float(varsayilan[k])) > 1e-9:
            f[k] = [round(float(varsayilan[k]), 4), round(float(v), 4)]
    return f


def olcu_ozeti(t):
    """panelin ölçüsünden (M.olc) kaydedilecek sayılar."""
    if not t:
        return None
    return sayilari_ayikla({a: t.get(a) for a in ("q10", "q50", "q90", "taban", "tavan", "n", "sat", "ten_aci")})


def klasor(kit):
    yol = os.path.join(kit, KLASOR)
    os.makedirs(yol, exist_ok=True)
    return yol


def kayit_ekle(kit, kayit):
    """Puan ya da Geliştir kaydını yerel deftere ekler (yalnız bu bilgisayarda kalır; rapora girmesi için kullanıcı işaretlemeli)."""
    yol = os.path.join(klasor(kit), PUAN_DOSYASI)
    k = {"zaman": datetime.datetime.now().isoformat(timespec="seconds")}
    k.update(kayit)
    for a in ("neden", "not"):
        if a in k:
            k[a] = temiz_metin(k[a])[:600]
    with open(yol, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(k, ensure_ascii=False) + "\n")
    return k


def kayitlari_oku(kit, son=PUAN_SINIRI):
    yol = os.path.join(kit, KLASOR, PUAN_DOSYASI)
    try:
        with open(yol, encoding="utf-8") as fh:
            satirlar = fh.read().splitlines()[-son:]
    except OSError:
        return []
    cikis = []
    for s in satirlar:
        try:
            cikis.append(json.loads(s))
        except ValueError:
            pass
    return cikis


def _ozet(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as fh:
        for p in iter(lambda: fh.read(1 << 20), b""):
            h.update(p)
    return h.hexdigest()


def degisen_program_dosyalari(kit):
    """Kit'teki program dosyalarından, resmi manifest'teki özetle uyuşmayanlar (kullanıcı elle değiştirmiştir)."""
    try:
        with open(os.path.join(kit, "manifest.json"), encoding="utf-8") as fh:
            dosyalar = json.load(fh)["dosyalar"]
    except (OSError, ValueError, KeyError):
        return []
    sonuc = []
    for goreli, ozet in sorted(dosyalar.items()):
        yol = os.path.join(kit, *goreli.split("/"))
        try:
            if os.path.isfile(yol) and _ozet(yol) != ozet:
                sonuc.append(goreli)
        except OSError:
            pass
    return sonuc


def _yaz(zf, ad, veri):
    if isinstance(veri, str):
        veri = veri.encode("utf-8")
    zf.writestr(zipfile.ZipInfo(ad, date_time=datetime.datetime.now().timetuple()[:6]), veri)


def rapor_hazirla(kit, varsayilan_P, panel_ozeti, not_metni, secenekler, bilgi=None, hedef_klasor=None):
    """Raporu tek zip olarak yazar. Döner: (zip_yolu, [(ad, bayt, açıklama)]).
    secenekler: {"ayar": bool, "puanlar": bool, "profil": bool, "kod": bool}. Hiçbir şey gönderilmez."""
    bilgi = dict(bilgi or {})
    simdi = datetime.datetime.now()
    surum = ""
    try:
        with open(os.path.join(kit, "manifest.json"), encoding="utf-8") as fh:
            surum = json.load(fh).get("surum", "")
    except (OSError, ValueError):
        pass
    hedef = hedef_klasor or klasor(kit)
    os.makedirs(hedef, exist_ok=True)
    zip_yol = os.path.join(hedef, f"85_Color_Lab_Rapor_{simdi:%Y%m%d_%H%M%S}.zip")
    liste = []
    kayitlar = kayitlari_oku(kit) if secenekler.get("puanlar") else []
    with zipfile.ZipFile(zip_yol, "w", zipfile.ZIP_DEFLATED) as zf:
        not_md = (f"# 85 Color Lab raporu\n\nTarih: {simdi:%Y-%m-%d %H:%M}\nPanel sürümü: {surum or 'bilinmiyor'}\n\n"
                  f"## Not / öneri\n\n{temiz_metin(not_metni).strip() or '(not yazılmadı)'}\n")
        _yaz(zf, "NOT.md", not_md)
        liste.append(("NOT.md", len(not_md.encode("utf-8")), "yazdığın not"))
        b = {"panel_surumu": surum, "tarih": simdi.isoformat(timespec="seconds"), "macos": platform.mac_ver()[0] or platform.platform(),
             "python": platform.python_version()}
        b.update({k: temiz_metin(v) for k, v in bilgi.items() if isinstance(v, str)})
        _yaz(zf, "bilgi.json", json.dumps(b, ensure_ascii=False, indent=1))
        liste.append(("bilgi.json", 0, "panel ve Resolve sürümü, macOS (kullanıcı adı ve yol yok)"))
        if secenekler.get("ayar"):
            P = sayilari_ayikla(panel_ozeti.get("P", {})) if panel_ozeti else {}
            ay = {"P": P, "varsayilandan_farkli": ayar_farki(panel_ozeti.get("P", {}), varsayilan_P or {}) if panel_ozeti else {}}
            if panel_ozeti:
                for a in ("stil_id", "kamera", "kamera_adi", "node_sayisi", "karistir", "olcum", "klip_kaydi", "gelistir_gecmisi"):
                    if panel_ozeti.get(a) is not None:
                        ay[a] = sayilari_ayikla(panel_ozeti[a]) if not isinstance(panel_ozeti[a], str) else temiz_metin(panel_ozeti[a])[:80]
            veri = json.dumps(ay, ensure_ascii=False, indent=1)
            _yaz(zf, "ayarlar.json", veri)
            liste.append(("ayarlar.json", len(veri.encode("utf-8")), "şu anki panel ayarları ve klibin ölçüleri (yalnız sayılar)"))
        if kayitlar:
            veri = "\n".join(json.dumps(k, ensure_ascii=False) for k in kayitlar) + "\n"
            _yaz(zf, "puanlar.jsonl", veri)
            liste.append(("puanlar.jsonl", len(veri.encode("utf-8")), f"verdiğin {len(kayitlar)} puan/Geliştir kaydı ve o andaki ayarlar"))
        if secenekler.get("profil"):
            n = 0
            for kok, _, fl in os.walk(os.path.join(kit, "profiller")):
                for f in sorted(fl):
                    yol = os.path.join(kok, f)
                    if f.endswith(".json") and os.path.getsize(yol) <= DOSYA_SINIRI:
                        with open(yol, encoding="utf-8") as fh:
                            _yaz(zf, "profiller/" + os.path.relpath(yol, os.path.join(kit, "profiller")).replace(os.sep, "/"), temiz_metin(fh.read()))
                        n += 1
            ks = os.path.join(kit, "kullanici_stiller.json")
            if os.path.isfile(ks) and os.path.getsize(ks) <= DOSYA_SINIRI:
                with open(ks, encoding="utf-8") as fh:
                    _yaz(zf, "kullanici_stiller.json", temiz_metin(fh.read()))
                n += 1
            liste.append(("profiller/…", n, f"kendi profil ve stillerin ({n} dosya; adlarda müşteri adı olabilir, bak)"))
        if secenekler.get("kod"):
            d = degisen_program_dosyalari(kit)
            for goreli in d:
                yol = os.path.join(kit, *goreli.split("/"))
                if os.path.getsize(yol) <= DOSYA_SINIRI:
                    with open(yol, encoding="utf-8", errors="replace") as fh:
                        _yaz(zf, "degisen_dosyalar/" + goreli, temiz_metin(fh.read()))
            _yaz(zf, "degisen_dosyalar/LISTE.txt", "\n".join(d) + ("\n" if d else "(resmi sürümden farklı program dosyası yok)\n"))
            liste.append(("degisen_dosyalar/…", len(d), f"elle değiştirdiğin program dosyaları ({len(d)} adet)"))
    return zip_yol, liste


def onizleme_metni(liste, zip_yol):
    satir = ["Rapor hazır. İçindekiler:"]
    for ad, boy, aciklama in liste:
        satir.append(f"  • {ad}: {aciklama}")
    satir += ["", "Kare, görüntü, API anahtarı, klasör yolu ve kullanıcı adı rapora girmedi.",
              "Dosyayı sen ilet (AirDrop, WhatsApp ya da e-posta); panel kendiliğinden hiçbir yere göndermez.",
              f"Dosya: {os.path.basename(zip_yol)}"]
    return "\n".join(satir)
