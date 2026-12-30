"""85 Color Lab güncelleme motoru (yalnız standart kütüphane).

Düzen: kit klasörü = program dosyaları (manifest.json'da listeli) + kişisel veri (listede olmayan her şey).
Güncelleme yalnız manifest'teki program dosyalarına dokunur; kişisel veriye (ayarlar, stiller, profiller, anahtarlar,
yedekler) dokunmaz. Program dosyaları yalnız panel AÇILIRKEN değişir (panel açıkken değişmez):
  - açılışta kısa bir bakış (hizli_kontrol): yeni sürüm varsa hemen indirilir ve panel yeni sürümle açılır;
  - panel açıkken saatte bir arka plan bakışı (arka_kontrol) ve paneldeki "Güncelle" düğmesi (simdi): yeni sürüm indirilir,
    panel haber verir, kapatıp açınca kurulur.

kit/guncelleme.json (kullanıcıya ait; güncelleme dokunmaz): {"adres": "https://.../guncelleme.json", "acik": true}
Adres boşsa ya da acik false ise hiçbir şey yapılmaz. Adres şu biçimde bir JSON verir:
  {"surum": "0.2.0", "zip": "https://.../85_Color_Lab_0.2.0.zip", "sha256": "<zip dosyasının SHA-256 özeti>"}
Zip'in içinde manifest.json ({"surum": "0.2.0", "dosyalar": {"yol": "sha256", ...}}) ve o dosyalar bulunur: ya zip'in
kökünde ya da kurulum zip'indeki gibi "<ad>/panel/" altında (aynı zip hem kurulum hem güncelleme için kullanılır).

Sınır: özetler aynı kaynaktan geldiği için kaynak ele geçirilirse korumaz; imza sonraki adımdır.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zipfile

KONTROL_ARASI = 3600              # arka planda en sık saatte bir sor
HIZLI_ARASI = 600                 # açılıştaki kısa bakış en sık 10 dakikada bir
HIZLI_SURE = (4, 25)              # açılıştaki bakışın süre sınırı (sn): duyuru, zip'in tamamı
HAZIR = [""]                      # indirilip doğrulanmış, sonraki açılışı bekleyen sürüm (panel buradan okur)
ZIP_SINIRI = 60 * 1024 * 1024     # indirilen zip
ACILMIS_SINIR = 200 * 1024 * 1024
IZINLI_UZANTI = {".py", ".dctl", ".drx", ".png", ".rgb", ".md", ".txt"}
IZINLI_JSON = {"stiller_tablo.json", "LUT_araclar.json", "kamera_ek.json"}
# Kişisel veri: manifest'te görünse bile yazılmaz
KORUNAN_AD = {"tercihler.json", "kullanici_stiller.json", "secim_tercih.json", "calisma_tarzi.json", "toplu_sure.json",
              "guncelleme.json", "claude_api_key.txt", "openai_api_key.txt", "hata.txt", "guncelleme_kaydi.txt",
              "ek_looklar.json", "ARRI_tarifleri.json", "renk_koru_kapali.txt", "panel_gunlugu.txt", "kurulum_raporu.txt",
              "codex_giris_onay.txt"}  # kişisel look katmanı, kişinin ARRI tarifi, günlükler, Codex giriş onayı
KORUNAN_KLASOR = {"profiller", "projeler", "yedekler", "kareler", "raporlar", "belgeler", "planlar", "paylasim", "komutlar",
                  "referanslar", "onizleme", "bilgi", "kullanici", "kullanici_yedek", ".guncelleme", "silinen_profiller",
                  "ARRI_karisim", "ARRI_LUT", "ogrenilen_yedek", "DJI_yerlesik"}


class GuncellemeHatasi(Exception):
    pass


def _json_oku(yol):
    with open(yol, encoding="utf-8") as fh:
        return json.load(fh)


def _json_yaz(yol, veri):
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(veri, fh, ensure_ascii=False, indent=1, sort_keys=True)


def _ozet(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as fh:
        for parca in iter(lambda: fh.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def surum_sayilari(metin):
    """'0.2.0-deneme' → (0, 2, 0). Sayı yoksa (0,)."""
    s = re.findall(r"\d+", str(metin).split("-")[0])
    return tuple(int(x) for x in s[:4]) or (0,)


def kit_manifest(kit):
    try:
        j = _json_oku(os.path.join(kit, "manifest.json"))
        return {"surum": str(j.get("surum", "0")), "dosyalar": dict(j.get("dosyalar", {}))}
    except (OSError, ValueError, TypeError):
        return {"surum": "0", "dosyalar": {}}


def guvenli_yol(kit, goreli):
    """Manifest'teki yol kit'in içinde kalan, izinli türde ve kişisel veri olmayan bir program dosyası mı? Değilse hata."""
    if not isinstance(goreli, str) or not goreli or goreli.startswith(("/", "\\")) or "\\" in goreli or "\x00" in goreli:
        raise GuncellemeHatasi(f"geçersiz yol: {goreli!r}")
    parca = goreli.split("/")
    if any(p in ("", ".", "..") for p in parca):
        raise GuncellemeHatasi(f"geçersiz yol: {goreli!r}")
    ad = parca[-1]
    if parca[0] in KORUNAN_KLASOR or ad in KORUNAN_AD:
        raise GuncellemeHatasi(f"kişisel veri yolu yazılamaz: {goreli}")
    uz = os.path.splitext(ad)[1].lower()
    if uz == ".json":
        if len(parca) != 1 or ad not in IZINLI_JSON:
            raise GuncellemeHatasi(f"izinsiz json: {goreli}")
    elif uz not in IZINLI_UZANTI:
        raise GuncellemeHatasi(f"izinsiz dosya türü: {goreli}")
    hedef = os.path.realpath(os.path.join(kit, *parca))
    kok = os.path.realpath(kit)
    if not hedef.startswith(kok + os.sep):
        raise GuncellemeHatasi(f"kit dışına çıkıyor: {goreli}")
    return os.path.join(kit, *parca)


def kayit(kit, metin):
    try:
        yol = os.path.join(kit, "guncelleme_kaydi.txt")
        eski = ""
        if os.path.exists(yol) and os.path.getsize(yol) < 100_000:
            with open(yol, encoding="utf-8") as fh:
                eski = fh.read()
        with open(yol, "w", encoding="utf-8") as fh:
            fh.write(eski + time.strftime("%Y-%m-%d %H:%M:%S ") + metin + "\n")
    except OSError:
        pass


def ayar(kit):
    try:
        j = _json_oku(os.path.join(kit, "guncelleme.json"))
        return str(j.get("adres") or "").strip(), bool(j.get("acik", True))
    except (OSError, ValueError, TypeError, AttributeError):
        return "", False


def _adres_kontrol(url):
    p = urllib.parse.urlparse(url)
    yerel = p.hostname in ("127.0.0.1", "localhost")
    if p.scheme != "https" and not (p.scheme == "http" and yerel):
        raise GuncellemeHatasi("yalnız https adresi kabul edilir")
    return url


class _Yonlendirme(urllib.request.HTTPRedirectHandler):
    """Yönlendirilen adres de aynı kurala uymalı (GitHub Release dosyaları başka bir https adresine yönlenir)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _adres_kontrol(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_ACICI = urllib.request.build_opener(_Yonlendirme)

# python.org'dan kurulan Python Mac'te kök sertifikasız gelir ("Install Certificates.command" çalışmadıysa her https çağrısı
# [SSL: CERTIFICATE_VERIFY_FAILED] verir). O durumda doğrulama KAPATILMAZ: aynı doğrulama certifi'nin ya da Mac'in kendi sertifika dosyasıyla yapılır.
SERTIFIKA_ADAYLARI = ["/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"]
_YEDEK = {"acici": None, "kullan": False}


def _sertifika_hatasi(e):
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError)


def _sertifika_dosyasi():
    adaylar = []
    try:
        import certifi
        adaylar.append(certifi.where())
    except Exception:
        pass
    for yol in adaylar + list(SERTIFIKA_ADAYLARI):
        if yol and os.path.isfile(yol):
            return yol
    return None


def _yedek_acici():
    if _YEDEK["acici"] is None:
        dosya = _sertifika_dosyasi()
        if not dosya:
            return None
        _YEDEK["acici"] = urllib.request.build_opener(_Yonlendirme, urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=dosya)))
    return _YEDEK["acici"]


def _istek(url, zaman=10):
    def yeni():
        return urllib.request.Request(_adres_kontrol(url), headers={"User-Agent": "85-Color-Lab-guncelle"})
    if not _YEDEK["kullan"]:
        try:
            return _ACICI.open(yeni(), timeout=zaman)
        except (urllib.error.URLError, ssl.SSLError) as e:
            if not _sertifika_hatasi(e) or _yedek_acici() is None:
                raise
            _YEDEK["kullan"] = True  # bu Python'un kendi sertifikası yok: bu oturumda hep sistem dosyasıyla
    return _yedek_acici().open(yeni(), timeout=zaman)


def _json_al(url, zaman=10):
    with _istek(url, zaman) as r:
        veri = r.read(1_000_001)
    if len(veri) > 1_000_000:
        raise GuncellemeHatasi("güncelleme bilgisi çok büyük")
    return json.loads(veri.decode("utf-8"))


def _zip_indir(url, hedef, sure=None):
    """sure: indirmenin tamamı için saniye sınırı (None: sınırsız, yalnız bağlantı zaman aşımı)."""
    toplam, son = 0, (time.time() + sure if sure else None)
    with _istek(url, min(30, sure) if sure else 30) as r, open(hedef, "wb") as fh:
        for parca in iter(lambda: r.read(1 << 16), b""):
            toplam += len(parca)
            if toplam > ZIP_SINIRI:
                raise GuncellemeHatasi("indirilen dosya çok büyük")
            if son and time.time() > son:
                raise GuncellemeHatasi("indirme süresi doldu")
            fh.write(parca)


def _zip_koku(adlar):
    """manifest.json zip'in kökünde ya da kurulum zip'indeki gibi '<ad>/panel/' altında. Dönen: dosya adlarının ön eki."""
    if "manifest.json" in adlar:
        return ""
    aday = [a for a in adlar if a.count("/") == 2 and a.endswith("/panel/manifest.json")]
    if len(aday) != 1:
        raise GuncellemeHatasi("zip içinde manifest.json yok")
    return aday[0][:-len("manifest.json")]


def _durum_yolu(kit):
    return os.path.join(kit, ".guncelleme", "durum.json")


def kontrol(kit, zorla=False, sure=None):
    """Yeni sürüm varsa indirip doğrular, kit/.guncelleme/hazir içine açar. Dönen: 'kapali', 'bekle', 'guncel', 'hazir:<surum>'.
    sure: (duyuru, zip) için saniye sınırları; None ise olağan zaman aşımları."""
    adres, acik = ayar(kit)
    if not adres or not acik:
        return "kapali"
    ara = os.path.join(kit, ".guncelleme")
    os.makedirs(ara, exist_ok=True)
    try:
        durum = _json_oku(_durum_yolu(kit))
    except (OSError, ValueError):
        durum = {}
    if not zorla and time.time() - float(durum.get("son", 0)) < KONTROL_ARASI:
        return "bekle"
    durum["son"] = time.time()
    _json_yaz(_durum_yolu(kit), durum)
    j = _json_al(adres, sure[0] if sure else 10)
    surum, zip_adres, ozet = str(j.get("surum", "")), str(j.get("zip", "")), str(j.get("sha256", "")).lower()
    if not surum or not zip_adres or not re.fullmatch(r"[0-9a-f]{64}", ozet):
        raise GuncellemeHatasi("güncelleme bilgisi eksik")
    if surum_sayilari(surum) <= surum_sayilari(kit_manifest(kit)["surum"]):
        return "guncel"
    hazir = os.path.join(ara, "hazir")
    try:
        hz = _json_oku(os.path.join(ara, "hazir.json"))
        if hz.get("surum") == surum and os.path.isdir(hazir):
            HAZIR[0] = surum
            return "hazir:" + surum
    except (OSError, ValueError):
        pass
    shutil.rmtree(hazir, ignore_errors=True)
    zip_yol = os.path.join(ara, "indirilen.zip")
    _zip_indir(zip_adres, zip_yol, sure[1] if sure else None)
    if _ozet(zip_yol) != ozet:
        os.remove(zip_yol)
        raise GuncellemeHatasi("indirilen dosyanın özeti tutmadı, atıldı")
    try:
        with zipfile.ZipFile(zip_yol) as z:
            if sum(i.file_size for i in z.infolist()) > ACILMIS_SINIR:
                raise GuncellemeHatasi("zip açılınca çok büyük")
            on = _zip_koku(z.namelist())
            man = json.loads(z.read(on + "manifest.json").decode("utf-8"))
            if str(man.get("surum")) != surum:
                raise GuncellemeHatasi("zip içindeki sürüm, duyurulan sürümle uyuşmuyor")
            dosyalar = man.get("dosyalar")
            if not isinstance(dosyalar, dict) or not dosyalar:
                raise GuncellemeHatasi("manifest boş")
            for goreli, beklenen in dosyalar.items():
                guvenli_yol(hazir, goreli)  # yol denetimi (hazir klasörü içinde ve kit kurallarına uygun)
                hedef = os.path.join(hazir, *goreli.split("/"))
                os.makedirs(os.path.dirname(hedef), exist_ok=True)
                with open(hedef, "wb") as fh:
                    fh.write(z.read(on + goreli))
                if _ozet(hedef) != str(beklenen).lower():
                    raise GuncellemeHatasi(f"{goreli} özeti manifest ile tutmadı")
            _json_yaz(os.path.join(hazir, "manifest.json"), {"surum": surum, "dosyalar": dosyalar})
    except BaseException:
        shutil.rmtree(hazir, ignore_errors=True)
        raise
    finally:
        try:
            os.remove(zip_yol)
        except OSError:
            pass
    _json_yaz(os.path.join(ara, "hazir.json"), {"surum": surum})
    kayit(kit, f"{surum} indirildi ve doğrulandı; bir sonraki açılışta uygulanacak")
    HAZIR[0] = surum
    return "hazir:" + surum


def hizli_kontrol(kit):
    """Panel açılırken: kısa süre sınırıyla bakar. Dönen: 'hazir' (yeni sürüm indirildi, hemen uygulanabilir), 'yok'
    (kapalı, güncel ya da az önce bakıldı), 'olmadi' (ağ yavaş ya da hata: arka planda yeniden denenmeli)."""
    try:
        adres, acik = ayar(kit)
        if not adres or not acik:
            return "yok"
        try:
            son = float(_json_oku(_durum_yolu(kit)).get("son", 0))
        except (OSError, ValueError, TypeError, AttributeError):
            son = 0
        if 0 <= time.time() - son < HIZLI_ARASI:
            return "yok"
        return "hazir" if kontrol(kit, True, HIZLI_SURE).startswith("hazir:") else "yok"
    except BaseException as hata:
        kayit(kit, f"açılıştaki güncelleme bakışı olmadı: {hata}")
        return "olmadi"


def simdi(kit):
    """Paneldeki 'Güncelle' düğmesi: hemen bakar. Dönen: kullanıcıya gösterilecek cümle."""
    adres, acik = ayar(kit)
    if not adres:
        return "Güncelleme adresi ayarlı değil (85 Color Lab klasöründeki guncelleme.json)."
    if not acik:
        return "Güncelleme kapalı (guncelleme.json içinde acik: false)."
    try:
        sonuc = kontrol(kit, True)
    except Exception as hata:
        kayit(kit, f"güncelleme kontrolü olmadı: {hata}")
        return f"Güncelleme kontrolü olmadı: {hata}"
    if sonuc.startswith("hazir:"):
        return f"Yeni sürüm {sonuc[6:]} indirildi. Paneli kapatıp aç, kurulur."
    return f"Güncel: {kit_manifest(kit)['surum']} sürümü kurulu, daha yenisi yok."


def uygula(kit):
    """Önceki açılışta hazırlanan sürümü program dosyalarına yazar. Yerelde değiştirilmiş program dosyası kullanici_yedek'e
    kopyalanır. Hata olursa dosyalar geri konur. Dönen: yazılan dosya sayısı (0 = bir şey yapılmadı)."""
    ara = os.path.join(kit, ".guncelleme")
    hazir = os.path.join(ara, "hazir")
    try:
        surum = _json_oku(os.path.join(ara, "hazir.json"))["surum"]
        yeni = _json_oku(os.path.join(hazir, "manifest.json"))
    except (OSError, ValueError, KeyError):
        return 0
    HAZIR[0] = ""
    eski = kit_manifest(kit)
    if surum_sayilari(yeni["surum"]) <= surum_sayilari(eski["surum"]):
        shutil.rmtree(hazir, ignore_errors=True)
        return 0
    geri = os.path.join(ara, "geri")
    yedek = os.path.join(kit, "kullanici_yedek", f"{eski['surum']}_{time.strftime('%Y%m%d_%H%M%S')}")
    shutil.rmtree(geri, ignore_errors=True)
    yazilan, silinen = [], []
    try:
        for goreli, ozet in yeni["dosyalar"].items():
            hedef = guvenli_yol(kit, goreli)
            kaynak = os.path.join(hazir, *goreli.split("/"))
            if _ozet(kaynak) != ozet:
                raise GuncellemeHatasi(f"{goreli} hazır klasörde bozulmuş")
            if os.path.isfile(hedef):
                if _ozet(hedef) == ozet:
                    continue  # zaten aynı
                if _ozet(hedef) != eski["dosyalar"].get(goreli):  # elle değiştirilmiş (ya da listede yoktu): kullanıcıya yedekle
                    os.makedirs(os.path.dirname(os.path.join(yedek, *goreli.split("/"))), exist_ok=True)
                    shutil.copy2(hedef, os.path.join(yedek, *goreli.split("/")))
                os.makedirs(os.path.dirname(os.path.join(geri, *goreli.split("/"))), exist_ok=True)
                shutil.copy2(hedef, os.path.join(geri, *goreli.split("/")))
                yazilan.append((goreli, True))
            else:
                yazilan.append((goreli, False))
            os.makedirs(os.path.dirname(hedef), exist_ok=True)
            gecici = hedef + ".yeni"
            shutil.copyfile(kaynak, gecici)
            os.replace(gecici, hedef)
        for goreli, beklenen in eski["dosyalar"].items():  # yeni sürümde artık olmayan program dosyaları
            if goreli in yeni["dosyalar"]:
                continue
            try:
                hedef = guvenli_yol(kit, goreli)
            except GuncellemeHatasi:
                continue
            if os.path.isfile(hedef):
                if _ozet(hedef) != beklenen:
                    os.makedirs(os.path.dirname(os.path.join(yedek, *goreli.split("/"))), exist_ok=True)
                    shutil.copy2(hedef, os.path.join(yedek, *goreli.split("/")))
                os.makedirs(os.path.dirname(os.path.join(geri, *goreli.split("/"))), exist_ok=True)
                shutil.copy2(hedef, os.path.join(geri, *goreli.split("/")))
                os.remove(hedef)
                silinen.append(goreli)
        gecici = os.path.join(kit, "manifest.json.yeni")
        _json_yaz(gecici, yeni)
        os.replace(gecici, os.path.join(kit, "manifest.json"))
    except BaseException as hata:
        for goreli, vardi in yazilan:  # geri al
            hedef = os.path.join(kit, *goreli.split("/"))
            try:
                if vardi:
                    shutil.copy2(os.path.join(geri, *goreli.split("/")), hedef)
                elif os.path.isfile(hedef):
                    os.remove(hedef)
            except OSError:
                pass
        for goreli in silinen:
            try:
                shutil.copy2(os.path.join(geri, *goreli.split("/")), os.path.join(kit, *goreli.split("/")))
            except OSError:
                pass
        kayit(kit, f"{surum} uygulanamadı, eski dosyalar geri konuldu: {hata}")
        shutil.rmtree(hazir, ignore_errors=True)
        try:
            os.remove(os.path.join(ara, "hazir.json"))
        except OSError:
            pass
        return 0
    shutil.rmtree(geri, ignore_errors=True)
    shutil.rmtree(hazir, ignore_errors=True)
    try:
        os.remove(os.path.join(ara, "hazir.json"))
    except OSError:
        pass
    kayit(kit, f"{eski['surum']} → {surum}: {len(yazilan)} dosya yazıldı, {len(silinen)} kaldırıldı"
          + (f"; elle değiştirilenlerin yedeği: kullanici_yedek/{os.path.basename(yedek)}" if os.path.isdir(yedek) else ""))
    return len(yazilan)


def arka_kontrol(kit, zorla=False, surekli=False, ara=None):
    """Kontrolü arka plan iş parçacığında başlatır; panelin açılışını geciktirmez, hata verirse yalnız kayda yazar.
    surekli: panel açık kaldıkça `ara` saniyede bir (varsayılan KONTROL_ARASI) yeniden bakar. Aynı anda tek sürekli bakış çalışır."""
    ad = "85cl-guncelle-surekli" if surekli else "85cl-guncelle"
    if surekli:
        for t in threading.enumerate():
            if t.name == ad and t.is_alive():
                return t

    def is_():
        ilk, bekle = zorla, threading.Event()
        while True:
            sonuc = ""
            try:
                sonuc = kontrol(kit, ilk)
            except BaseException as hata:  # ağ yok, adres yanlış, özet tutmadı...
                kayit(kit, f"güncelleme kontrolü olmadı: {hata}")
            if not surekli or sonuc == "kapali" or not os.path.isdir(kit):  # kapalıysa ya da kit kaldırıldıysa bakış biter
                return
            ilk = False
            bekle.wait(max(0.05, ara or KONTROL_ARASI))
    t = threading.Thread(target=is_, name=ad, daemon=True)
    t.start()
    return t
