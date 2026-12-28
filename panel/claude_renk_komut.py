"""claude_renk_komut — Claude Renk panelinin yerel (çevrimdışı) Türkçe komut yorumlayıcısı."""
import difflib
import math
import re

import claude_renk_motor as M


def ascii_tr(s):
    return s.translate(str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")).lower()


RENK = {"teal": 255, "camgobegi": 283, "cyan": 283, "mavi": 352, "yesil": 230, "sari": 172, "turuncu": 135, "altin": 150,
        "amber": 150, "kehribar": 150, "kirmizi": 103, "magenta": 50, "pembe": 50, "mor": 15, "sicak": 140, "soguk": 320,
        "turkuaz": 270, "eflatun": 20, "lacivert": 352, "kizil": 103, "bakir": 135, "menekse": 20}


# duygu ve ışık kelimeleri → stil (kelimeler ascii, küçük harf)
DUYGU = [(("mfy",), "mfy_divrigi"),
         (("huzun", "melankol", "kederli"), "duygu_huzunlu"), (("gerilim", "gergin"), "duygu_gerilimli"),
         (("nostalji", "eski gunler", "ani gibi", "hatira"), "duygu_nostaljik"), (("umut", "iyimser", "pozitif"), "duygu_umutlu"),
         (("romantik", " ask ", "ask gibi"), "duygu_romantik"), (("tedirgin", "urkut", "rahatsiz"), "duygu_tedirgin"),
         (("yalniz", "bosluk", "issiz"), "duygu_yalnizlik"), (("ofke", "sinirli", "siddet"), "duygu_ofke"),
         (("huzur", "sakin", "dingin"), "duygu_huzur"), (("aile", "samimi", "sicacik"), "duygu_sicak_aile"),
         (("gizem", "esrarengiz", "gizemli"), "duygu_gizem"), (("cosku", "nese", "enerjik", "eglenceli"), "duygu_coskulu"),
         (("safak",), "isik_safak"), (("sabah",), "isik_sabah"), (("ogle", "tepe gunes", "sert gunes"), "isik_ogle"),
         (("altin saat", "gun batimi", "aksam gunesi", "gun dogumu"), "isik_altin_saat"), (("mavi saat", "alacakaranlik"), "isik_mavi_saat"),
         (("ay isigi", "gece"), "isik_gece_ay"), (("tungsten", "lamba isigi", "ampul"), "isik_tungsten"),
         (("floresan", "neon lamba", "hastane"), "isik_floresan"), (("mum", "ates", "kandil"), "isik_mum_ates"),
         (("bulutlu", "kapali hava"), "isik_bulutlu"), (("neon",), "isik_neon"), (("pencere",), "isik_pencere"),
         (("belgesel",), "baslangic_belgesel"), (("kisa film",), "baslangic_kisa_film"), (("reklam",), "baslangic_reklam"),
         (("klip",), "baslangic_klip"), (("instagram", "sosyal medya", "tiktok", "reels"), "baslangic_sosyal")]


TETIK = (" gibi", " tarz", " hava", " stil", " icin", " olsun", " yap", " his", " look")
TETIK_GEREKEN = {"isik_gece_ay", "isik_mum_ates", "isik_pencere", "isik_neon", "baslangic_belgesel", "baslangic_kisa_film",
                 "baslangic_reklam", "baslangic_klip", "baslangic_sosyal", "isik_sabah", "isik_tungsten"}


def duygu_stili(c, STILLER):
    """Cümlede bir duygu / ışık / tür kelimesi varsa o stilin indeksini döner.
    Işık ve tür kelimeleri ancak 'gibi / tarzı / havası / olsun / yap' gibi bir istekle birlikteyse sayılır."""
    if "efekt" in c or "koru" in c:
        return None
    tetik = any(w in c for w in TETIK)
    for kel, sid in DUYGU:
        if sid in TETIK_GEREKEN and not tetik:
            continue
        if any(re.search(r"(?<![a-z])" + re.escape(k.strip()), c) for k in kel):
            return next((i for i, s in enumerate(STILLER) if s["id"] == sid), None)
    return None


# ---------------------------------------------------------------------------
# Genişletilmiş komut yorumlayıcı
#   1) metin temizlenir (ascii, yazım hatası düzeltme, kalıp birleştirme)
#   2) cümle ve / ama / sonra / virgül ile parçalara bölünür
#   3) her parça: duygu/stil -> sıfırla -> kural tablosu (KURALLAR)
# Kural tablosu: (tür, kalıp, etkiler, kapsam, seçenekler). Yön, şiddet ve sayı
# (yarım stop, %20, "3 yap") ortak yardımcılarla çözülür; her değişiklik bir not üretir.
# ---------------------------------------------------------------------------

LIM = {"guc": (0.0, 1.5), "kontrast": (-1.0, 1.0), "doy": (0.0, 2.0), "sicaklik": (-8.0, 8.0), "tint": (-8.0, 8.0),
       "pozlama": (-2.0, 2.0), "siyah": (-0.05, 0.15), "beyaz": (-0.25, 0.05), "gmik": (0.0, 15.0), "imik": (0.0, 15.0),
       "tenk": (-15.0, 15.0), "tend": (0.5, 1.5), "yesk": (-30.0, 30.0), "yesd": (0.0, 2.0), "mavk": (-30.0, 30.0),
       "mavd": (0.0, 2.0), "sarik": (-30.0, 30.0), "gdoy": (0.0, 2.0), "idoy": (0.0, 2.0), "tenkoru": (0.0, 1.0),
       "gokkoru": (0.0, 1.0), "parcali": (0.0, 1.0), "gaci": (0.0, 360.0), "iaci": (0.0, 360.0)}
CARPAN = {"doy", "gdoy", "idoy", "tend", "yesd", "mavd"}          # çarpımsal parametreler
OLCEK = {"pozlama": 2.0, "kontrast": 1.0, "sicaklik": 8.0, "tint": 8.0, "guc": 1.0, "tenk": 15.0, "yesk": 30.0,
         "mavk": 30.0, "sarik": 30.0, "gmik": 15.0, "imik": 15.0, "tenkoru": 1.0, "gokkoru": 1.0}  # "%50" = bu değerin yarısı
AD = {"guc": "look gücü", "kontrast": "kontrast", "doy": "doygunluk", "sicaklik": "sıcaklık", "tint": "tint",
      "pozlama": "pozlama", "siyah": "siyah seviyesi", "beyaz": "beyaz seviyesi", "gmik": "gölge renk miktarı",
      "imik": "ışık renk miktarı", "gaci": "gölge tonu", "iaci": "ışık tonu", "tenk": "ten tonu", "tend": "ten doygunluğu",
      "yesk": "yeşil tonu", "yesd": "yeşil doygunluğu", "mavk": "mavi tonu", "mavd": "mavi doygunluğu", "sarik": "sarı kayma",
      "gdoy": "gölge doygunluğu", "idoy": "ışık doygunluğu", "tenkoru": "ten koruma", "gokkoru": "gökyüzü koruma",
      "parcali": "parçalı ışık"}

# yazım hatası düzeltmesi için sözlük (ascii, tam sözcükler)
SOZLUK = ("kontrast", "doygunluk", "sicaklik", "pozlama", "golge", "gokyuzu", "karanlik", "aydinlik", "yesil", "siyah",
          "beyaz", "azalt", "artir", "isit", "sogut", "canli", "yumusat", "karart", "aydinlat", "parlat", "saturasyon",
          "magenta", "turuncu", "kirmizi", "sinematik", "dramatik", "koyulastir", "derinlestir", "patliyor", "patlamis", "canlandir",
          "soluk", "pastel", "desature", "efekt", "filtre", "hafiflet", "guclendir", "isiklar", "golgeler", "yukselt",
          "dusur", "bastir", "sifirla", "gunes", "renkler", "yuzler", "agaclar", "altin", "mavi", "kaldir")

PARCALA = re.compile(r"[,;!?]+|(?<!\d)\.|\.(?!\d)|\b(?:ve|ama|fakat|ancak|lakin|sonra|sonrasinda|ardindan|ayrica|birde|bir de|hem de)\b")
DOLGU = re.compile(r"\b(?:lutfen|hadi|iste|simdi|yani|peki|evet|bak|tamam|abi|usta|hocam|su an|sey)\b")
# anlam birimlerini tek sözcüğe indiren ön değişimler
ON_DEGISIM = [
    (r"\bbeyaz denge\w*", "sicaklik"), (r"\bdaha (?:fazla|cok)\b", "daha"), (r"\ben fazla\b", "maksimum"),
    (r"\bbir az\b", "biraz"), (r"\baz (?:olsun|kalsin|olsa|olmali|olursa)\b", "azalsin"),
    (r"\baz (?:olmus|kalmis|geliyor|gorunuyor)\b", "yetersiz"), (r"\bsut gibi\b", "sutlu"), (r"\bbuz gibi\b", "soguk"),
    (r"\bgeri cek\w*", "bastir"), (r"\bcam gobegi\b", "camgobegi"), (r"\bfazla (?:olmasin\w*|olmamali\w*)", "fazla"),
    (r"\bkontrast(?:i|in)? kir\b", "kontrasti dusur"), (r"\bson derece\b", "iyice"), (r"\bsonuna kadar\b", "iyice"),
]

COMPL = re.compile(r"\b(?:kalmis|olmus|fazla|gitmis|cikmis|kacmis|basmis|var|oldu|duruyor|gorunuyor|gozukuyor|hakim|bozuk|"
                   r"gereksiz|asiri|kaymis|bulasmis|abartili|abartilmis|fazlalasmis)\b")
NEG = re.compile(r"\b(?:olmasin|olmasina|olmamali|olmamasi|istemiyorum|istemem|istemiyoruz|olmaz|yapma|yapmayin|yapmasin)\b")
IMP = re.compile(r"\b(?:yap\w*|olsun|olsa|olmali|et|etsene|ol|ver\w*|ekle\w*|getir\w*|cek\w*|koy\w*|ayarla\w*|istiyorum|"
                 r"isterim|isteriz|lazim|gerek\w*|katla\w*|kullan\w*)\b")
DOGRULA = re.compile(r"\b(?:degil|yetmiyor|yetersiz|yeterince)\b")
KEEP = re.compile(r"\b(?:koru\w*|korun\w*|kalsin|kalsa|dokunma\w*|degistirme\w*|degismesin|oldugu gibi|aynen|iyi|guzel|yeterli|ideal|mukemmel|"
                  r"sorun yok|dogru|yerinde|gayet)\b")
KAPAT = re.compile(r"\b(?:kapat\w*|istem\w*|kaldir\w*|olmasin\w*|iptal\w*|gereksiz|devre disi|sil\w*)\b")
KAPAT_K = re.compile(KAPAT.pattern[:-3] + r"|koruma|korumasin|korumayin)\b")
UP_RE = re.compile(r"(?:artir\w*|arttir\w*|yukselt\w*|guclendir\w*|yogunlastir\w*|belirginles\w*|vurgula\w*|kaldir\w*|ekle\w*|"
                   r"isit\w*|ver(?:sene|sin|ir|iniz)?|patlat\w*|canlandir\w*|aydinlat\w*|parlat\w*|ac(?:sana|sin|iver|ip|ar)?|"
                   r"yetersiz|yetmiyor|dusuk|eksik|zayif|arts\w*)")
DOWN_RE = re.compile(r"(?:sogut\w*|azalt\w*|azal\w*|dusur\w*|bastir\w*|kis(?:sana|in|iyor|ip|ar)?|indir\w*|sondur\w*|soldur\w*|"
                     r"hafiflet\w*|yumusat\w*|zayiflat\w*|kir(?:sana|in|iyor)?|kirp\w*|eksilt\w*|karart\w*|koyulastir\w*|"
                     r"koyult\w*|kisil\w*|dus(?:sun|sene))")
NEG_EK = re.compile(r"(.+?)(m[ae](?:s[ia]n|y[ia]n|y[ia]z)?)")

SC = {  # kapsam sözcükleri
    "ten": r"\bten(?:i|in|e|de|ler\w*|imiz\w*)?\b|\bcilt\w*|\byuz(?:u|un|e|ler\w*|umuz\w*)?\b|\bsurat\w*|\binsan\w*",
    "gok": r"\bgok\w*|\bsema\w*|\bdeniz\w*|\bmavi\w*",
    "yes": r"\byesil(?:ler\w*|i|in)?\b|\bagac\w*|\bbitki\w*|\bcimen\w*|\borman\w*|\byaprak\w*",
    "gol": r"\bgolge\w*",
    "isi": r"\bisiklar\w*|\bhighlight\w*|\bparlak (?:bolge|kisim|yer|alan)\w*|\baydinlik (?:bolge|kisim|yer|alan)\w*",
    "siy": r"\bsiyah\w*",
    "bey": r"\bbeyaz\w*",
}
SC["hi"] = SC["isi"] + "|" + SC["bey"]
SC["gk"] = r"\bgok\w*|\bsema\w*|\bdeniz\w*"      # "mavi" sözcüğü olmadan gökyüzü/deniz

SAYI_KEL = {"sifir": 0, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
            "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80, "doksan": 90, "yuz": 100}


def V(*kokler, suf=r"\w*"):
    """Fiil kalıbı. Olumsuz ek (-ma/-masın/-mayın) yakalanırsa 'n' grubu dolar → kural atlanır."""
    return r"\b(?:%s)(?:(?P<n>m[ae](?:s[ia]n|y[ia]n|y[ia]z)?)\b|%s)" % ("|".join(kokler), suf)


def K(tur, pat, etki, sc="", **kw):
    """tur: N = isim (yön fiilden/sıfattan gelir), A = sıfat/fiil (yön kalıpta), S = durum (hep düzelt), T = gölge/ışık tonu."""
    r = dict(tur=tur, pat=pat, etki=etki, sc=sc, also=None, req=None, stative=False, explicit=False, stop=False, keep_ok=False,
             label=None, alt=None, g=None, gv=False, dmul=1.0, daha_ok=False, yok=None)
    r.update(kw)
    if r["g"] is None:
        r["g"] = (sc == "" and tur in ("A", "N", "S"))
    r["verb"] = "(?P<n>" in pat
    sayac = iter(range(100))
    r["pat"] = re.sub(r"\(\?P<n>", lambda _: "(?P<n%d>" % next(sayac), pat)   # birden çok fiil kalıbı → n0, n1 ...
    r["grp"] = r.get("grp") or (etki[0][0] if etki else "")
    return r


LOOK = r"\b(?:look|efekt|filtre|etki|stil|lut)\w*|\brenk (?:ayar|grading)\w*"
RENKN = r"\b(?:renk(?:ler\w*|i|in)?|reng(?:i|in)\w*)\b(?!\s+(?:sicak|ton|denge|ayr|ayar|palet|grading|kod|istem|olmasin))"
ACA = r"\bac(?:(?P<n>m[ae](?:s[ia]n|y[ia]n)?)|(?:sana|sin|ar misin|ip|iver|in)?)\b"
KISA = r"\bkis(?:sana|in|iyor|ip|ar misin)?\b"
SOLUK = r"\bsoluk\w*|\bsonuk\w*|\bsolgun\w*|\brenksiz\w*|\bcansiz\w*"
CANLI = r"\bcanli\w*|\bcanlan\w*|\bzengin\w*|\bpatlat\w*|\brenkli\b"
YUMUSAT = V("yumusat")
SIFAT_DOY = SOLUK + r"|\bcanli\w*|\bcanlan\w*|\bzengin\w*|\brenkli\b|\bdesat\w*|\bpastel\w*"   # doygunluk sıfatı varsa isim kuralı karışmasın

KURALLAR = [
    # --- yönlü güneş ışığı
    K("X", r"gunes isig\w*|isik yon\w*|yonlu isik|parcali|gunes huzme\w*|\bgod ?rays?\b|volumetrik", [("parcali", "=", 1.0)],
      stop=True, keep_ok=True, alt=(KAPAT, [("parcali", "=", 0.0)])),
    # --- koruma
    K("X", r"\bkoru\w*|\bkorun\w*", [("gokkoru", "+", 0.5)], sc="gok,!ten", stop=True, keep_ok=True,
      alt=(KAPAT_K, [("gokkoru", "=", 0.0)]), label="gökyüzü koruma {gokkoru:.2f}"),
    K("X", r"\bkoru\w*|\bkorun\w*|bozulmasin|degismesin|dokunma\w*|\bkalsin\b|aynen|oldugu gibi",
      [("tenkoru", "max", 0.5), ("tenkoru", "+", 0.25)], sc="ten", keep_ok=True, alt=(KAPAT_K, [("tenkoru", "=", 0.0)]),
      label="ten koruma {tenkoru:.2f}"),
    K("X", r"\bdogal\w*", [("tenk", "=", 0.0), ("tend", "=", 1.0)], sc="ten", keep_ok=True, label="ten doğal: ton/doygunluk nötr"),
    K("X", r"siyah ?-? ?beyaz|monokrom|grayscale|\bbw\b|tamamen renksiz|renksiz yap\w*", [("doy", "=", 0.0)], stop=True,
      label="siyah-beyaz: doygunluk 0"),
    # --- genel görünüm (eski davranış korunur)
    K("A", r"filmik|film gibi", [("siyah", "+", 0.015)]),
    K("A", r"sinematik|sinema gibi|filmik|film gibi", [("kontrast", "+", 0.2), ("doy", "*", 0.92), ("iaci", "=", 150.0),
                                                       ("imik", "+", 1.5)], stop=True, label="sinematik"),
    K("A", r"\bdramatik|\bdram\b", [("kontrast", "+", 0.3), ("siyah", "+", -0.01), ("doy", "*", 0.9), ("beyaz", "+", -0.02)],
      stop=True, label="dramatik"),
    K("A", r"\bkaranlik\w*|\bdaha koyu\b|\bkasvetli\b|\bkoyu\b|\blos\b", [("pozlama", "+", -0.3), ("beyaz", "+", -0.06),
                                                                       ("siyah", "+", -0.01)], stop=True, label="daha karanlık",
      sc="!gol,!siy,!hi,!ten,!gok,!yes"),
    K("A", r"\baydinlik\w*|\bferah\b|\bdaha acik\b", [("pozlama", "+", 0.3), ("beyaz", "+", 0.03), ("siyah", "+", 0.01)],
      stop=True, label="daha aydınlık", sc="!gol,!siy,!hi,!ten,!gok,!yes"),
    K("A", r"\bdogal\w*", [("guc", "+", -0.3)], sc="!ten", stop=True),
    K("S", r"\babart(?:ma|mayin|masin|ili|ilmis|mis)\w*", [("guc", "+", -0.3)], stop=True),
    # --- renk kayması şikayetleri
    K("A", r"\bmavi\w*|\bsoguk\w*", [("sicaklik", "+", -1.0)], req="comp", g=False, stop=True,
      sc="!gol,!isi,!ten,!yes,!gk"),
    K("S", r"mavimsi|mavi (?:ton|cast)\w*|maviye (?:kac|kay)\w*", [("sicaklik", "+", 1.0)], g=False),
    K("S", r"yesil\s*(?:kayma|kaymis|basmis|cast|tint|gidiyor|hakim)\w*|yesilimsi\w*|yesilimtirak\w*|yesillik",
      [("tint", "+", 1.0)], stop=True),
    K("S", r"pembemsi|morumsu|magenta (?:kayma|basmis|cast)\w*|pembe (?:kayma|basmis)\w*", [("tint", "+", -1.0)], stop=True),
    K("A", r"\bmagenta\w*", [("tint", "+", 1.0)], sc="!ten,!gol,!isi", g=False),
    K("A", r"\byesile\b|\byesillestir\w*", [("tint", "+", -1.0)], g=False),
    # --- gölge / ışık tonu
    K("T", r"", [], sc="gol|isi", stop=True),
    # --- gölge / ışık doygunluğu (seviye kurallarından önce, çünkü "azalt" ikisinde de geçer)
    K("N", r"\bdoygun\w*", [("gdoy", "*", 1.12)], sc="gol", stop=True),
    K("N", RENKN, [("gdoy", "*", 1.12)], sc="gol", explicit=True, stop=True, yok=SIFAT_DOY),
    K("A", r"\bcanli\w*|\brenkli\b|\bzengin\w*", [("gdoy", "*", 1.12)], sc="gol"),
    K("A", SOLUK + r"|\bdesat\w*|\bpastel\w*", [("gdoy", "*", 0.88)], sc="gol"),
    K("N", r"\bdoygun\w*", [("idoy", "*", 1.12)], sc="isi", stop=True),
    K("N", RENKN, [("idoy", "*", 1.12)], sc="isi", explicit=True, stop=True, yok=SIFAT_DOY),
    K("A", r"\bcanli\w*|\brenkli\b|\bzengin\w*", [("idoy", "*", 1.12)], sc="isi"),
    K("A", SOLUK + r"|\bdesat\w*|\bpastel\w*", [("idoy", "*", 0.88)], sc="isi"),
    # --- ışıklar / beyaz seviyesi
    K("S", r"\bpatl(?:iyor|amis|ak|adi|ayan|ama)\w*|\byanmis\b|\byaniyor\b|\bkirpil\w*|detay (?:yok|kayb\w*)",
      [("beyaz", "+", -0.05)], sc="hi|gok"),
    K("A", V("bastir", "dusur", "azalt", "indir", "yumusat", "kurtar", "koru", "korun", "kirp", "karart", "kisil") + "|" + KISA,
      [("beyaz", "+", -0.05)], sc="hi", keep_ok=True),
    K("A", V("artir", "arttir", "yukselt", "kaldir", "canlandir", "aydinlat", "parlat") + "|" + ACA,
      [("beyaz", "+", 0.02)], sc="hi"),
    K("A", r"\bparlak\w*|\baydinlik\b|\bacik\b", [("beyaz", "+", 0.02)], sc="hi"),
    # --- siyahlar
    K("A", V("derinles", "koyulas", "indir", "dusur", "azalt", "bastir", "karart", "cokert", "coktur") + "|" + KISA + r"|\bcok\s*$",
      [("siyah", "+", -0.015)], sc="siy"),
    K("A", r"\bderin\w*|\bkoyu\w*", [("siyah", "+", -0.015)], sc="siy"),
    K("A", r"\bezik\b|\bezilmis\b|\bkapali\b|\btikanmis\b", [("siyah", "+", -0.015)], sc="siy", stative=True),
    K("A", V("kaldir", "yukselt", "artir", "arttir", "hafiflet", "aydinlat") + "|" + ACA, [("siyah", "+", 0.02)], sc="siy"),
    K("A", r"\bgri\w*|\bsutlu\w*|\bsolmus\b|\bsoluk\w*|\bmat\b|\bkalkmis\b|\bkalkik\b|\byukselmis\b|\bfaded\b|\bwashed\w*",
      [("siyah", "+", 0.02)], sc="siy", stative=True),
    # --- gölgeler
    K("S", r"detay\w* (?:yok|kayb\w*|gelsin|gorunsun|ac\w*)", [("siyah", "+", 0.02)], sc="gol"),
    K("A", V("ac", "aydinlat", "kaldir", "yukselt", "artir", "arttir", "parlat") + "|" + ACA, [("siyah", "+", 0.02)], sc="gol"),
    K("A", V("karart", "koyulastir", "derinles", "indir", "dusur", "bastir", "azalt") + "|" + KISA, [("siyah", "+", -0.015)], sc="gol"),
    K("A", r"\bkaranlik\w*|\bkoyu\b|\bkapali\b|\bezik\b|\bezilmis\b|\bderin\b", [("siyah", "+", -0.015)], sc="gol", stative=True),
    # --- ten
    K("A", r"\bkirmizi\w*|\bpembe\w*|\bkizar\w*|\bkizil\w*|\ballik\w*", [("tenk", "+", 4.0)], sc="ten", stative=True),
    K("A", r"\bsari\w*|\bturuncu\w*|\bportakal\w*|\bbronz\w*", [("tenk", "+", -4.0), ("tend", "*", 0.95)], sc="ten",
      stative=True, label="ten"),
    K("A", r"\bsicak(?!li)\w*|\bsicacik\b|\bilik\b", [("tenk", "+", -4.0), ("tend", "*", 0.95)], sc="ten", label="ten"),
    K("N", r"\bdoygun\w*|" + RENKN, [("tend", "*", 1.1)], sc="ten", explicit=True, yok=SIFAT_DOY),
    K("A", r"\bcanli\w*|\bsaglikli\w*|\bdolgun\w*|\brenkli\b", [("tend", "*", 1.1)], sc="ten"),
    K("A", SOLUK + r"|\bhasta\w*", [("tend", "*", 0.9)], sc="ten", stative=True),
    # --- yeşiller (ağaç, çimen)
    K("A", r"\bteal\w*|\bcamgobegi\w*|\bmavi\w*|\bturkuaz\w*|\bcyan\w*", [("yesk", "+", 10.0)], sc="yes", stative=True),
    K("A", r"\bsari\w*|\baltin\w*|\bturuncu\w*", [("yesk", "+", -10.0)], sc="yes", stative=True),
    K("N", r"\byesil\w*|\bagac\w*|\bbitki\w*|\bcimen\w*|\borman\w*|\byaprak\w*", [("yesd", "*", 1.15)], sc="yes", explicit=True, yok=SIFAT_DOY),
    K("A", r"\bcanli\w*|\bdoygun\w*|" + CANLI[CANLI.index("\\bcanlan"):], [("yesd", "*", 1.15)], sc="yes"),
    K("A", SOLUK + r"|\bdesat\w*|\bpastel\w*", [("yesd", "*", 0.87)], sc="yes"),
    # --- gökyüzü / deniz
    K("A", r"\bteal\w*|\bcamgobegi\w*|\bturkuaz\w*|\bcyan\w*", [("mavk", "+", -10.0)], sc="gok,!yes,!ten"),
    K("A", r"\bmor\b|\bmorumsu\w*|\beflatun\w*|\blacivert\w*|\bmenekse\w*", [("mavk", "+", 10.0)], sc="gok,!yes,!ten"),
    K("N", SC["gok"], [("mavd", "*", 1.15)], sc="gok,!yes,!ten", explicit=True, yok=SIFAT_DOY),
    K("A", r"\bmavi(?!msi)\w*|\bcanli\w*|\bcanlan\w*|\bdoygun\w*|\bzengin\w*|\bpatlat\w*", [("mavd", "*", 1.15)],
      sc="gok,!yes,!ten"),
    K("A", SOLUK + r"|\bdesat\w*|\bpastel\w*|\bgri\b", [("mavd", "*", 0.87)], sc="gok,!yes,!ten"),
    # --- look gücü
    K("X", LOOK, [("guc", "=", 0.0)], also=r"\b(?:kapat\w*|kaldir\w*|iptal\w*|sil\w*|yok et\w*)", stop=True, g=False,
      keep_ok=False),
    K("A", LOOK, [("guc", "+", -0.2)], also=r"\bhafif\w*|\bzayif\w*|\bdusuk\b|\byumusa\w*|\bsoluk\b", stop=True, g=False),
    K("N", LOOK, [("guc", "+", 0.15)], explicit=True, dmul=4.0 / 3.0, g=False),
    K("A", r"\babart\w*|\bdaha guclu\b|\bguclendir\w*", [("guc", "+", 0.15)], g=False),
    # --- isim kalıpları (yön fiilden)
    K("N", r"\bpozlam\w*|\bexposure\b|\bparlakli[kg]\w*", [("pozlama", "+", 0.3)]),
    K("N", r"\bisik\b|\bisig(?:i|a|in|ini)\b", [("pozlama", "+", 0.3)], explicit=True, daha_ok=True),
    K("N", r"\bkontras\w*|\bcontrast\w*", [("kontrast", "+", 0.15)]),
    K("N", r"\bdoygun\w*|\bsaturasyon\w*|\bsaturation\b", [("doy", "*", 1.12)]),
    K("N", RENKN, [("doy", "*", 1.12)], explicit=True, yok=SIFAT_DOY),
    K("N", r"\bsicakli[kg]\w*|\bkelvin\w*|\btemperature\b", [("sicaklik", "+", 1.0)]),
    K("N", r"\btint\w*", [("tint", "+", 1.0)]),
    # --- pozlama
    K("S", r"az pozlan\w*|underexpos\w*", [("pozlama", "+", 0.3)]),
    K("S", r"\bpatl(?:iyor|amis|ak|adi|ayan|ama)\w*|\byanmis\b|\byaniyor\b|\bkirpil\w*|overexpos\w*|asiri poz\w*",
      [("pozlama", "+", -0.3), ("beyaz", "+", -0.04)], label="patlama"),
    K("A", V("aydinlat", "parlat") + "|" + ACA, [("pozlama", "+", 0.3)], gv=True),
    K("A", V("karart", "koyulastir", "koyult", "kisil") + "|" + KISA, [("pozlama", "+", -0.3)], gv=True),
    K("A", r"\bacik\b|\bparlak\b|\bisikli\b", [("pozlama", "+", 0.3)]),
    # --- kontrast
    K("A", r"\bpunch\w*|\bpuntlu\b|\bvurucu\b|\bsertles\w*|\bdaha derin\w*|\bderinles\w*", [("kontrast", "+", 0.15)]),
    K("A", r"\bsert\b", [("kontrast", "+", 0.15)], stative=True),
    K("A", YUMUSAT, [("kontrast", "+", -0.15)], gv=True),
    K("A", r"\byumusak\w*|\bflat\b|\bduz\b|\bsoft\b|\bkontrastsiz\w*", [("kontrast", "+", -0.15)], stative=True),
    # --- doygunluk
    K("A", V("sondur", "soldur"), [("doy", "*", 0.89)], gv=True),
    K("A", r"\bpastel\w*", [("doy", "*", 0.85), ("siyah", "+", 0.01)], label="pastel"),
    K("A", r"\bdesat\w*", [("doy", "*", 0.8)]),
    K("A", SOLUK, [("doy", "*", 0.89)]),
    K("A", CANLI, [("doy", "*", 1.12)]),
    # --- sıcaklık
    K("A", V("isit", "sicaklastir"), [("sicaklik", "+", 1.0)], gv=True),
    K("A", V("sogut", "serinlet"), [("sicaklik", "+", -1.0)], gv=True),
    K("A", r"\bsicak(?!li)\w*|\bsicacik\b|\bilik\b|\bturuncu\w*|\bsari\w*", [("sicaklik", "+", 1.0)]),
    K("A", r"\bsoguk\w*|\bserin\w*|\bbuz\b", [("sicaklik", "+", -1.0)]),
]
# N kuralları (isim) fiil yönüyle, A kuralları kendi yönüyle çalışır. Aşağıdaki çiftler "fiil + ek" yardımcılarıdır.


TERS_ETIKET = {"daha karanlık": "aydınlatıldı", "daha aydınlık": "karartıldı", "sinematik": "sinematik etki azaltıldı",
               "dramatik": "dramatik etki azaltıldı", "patlama": "patlama düzeltildi"}


def _eslestir_sc(sc, bayrak):
    """'gok,!yes|ten' → (gok ve yes değil) ya da ten."""
    if not sc:
        return True
    return any(all(bayrak.get(t.lstrip("!"), False) != t.startswith("!") for t in alt.split(",")) for alt in sc.split("|"))


def _sayi_bul(c):
    """Cümledeki ilk açık sayıyı döner: {'v': değer, 'u': 'stop'|'pct'|'num'} ya da None."""
    m = re.search(r"(?<![\w.])(yarim|ceyrek|bir bucuk|[+-]?\d+(?:[.,]\d+)?|bir|iki|uc|dort)\s*(?:f\s*)?stop\w*", c)
    if m:
        t = m.group(1)
        v = {"yarim": 0.5, "ceyrek": 0.25, "bir bucuk": 1.5, "bir": 1, "iki": 2, "uc": 3, "dort": 4}.get(t)
        return {"v": v if v is not None else float(t.replace(",", ".")), "u": "stop"}
    m = re.search(r"%\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*%|yuzde\s+(\d+(?:[.,]\d+)?|[a-z]+)|(\d+)\s+yuzde", c)
    if m:
        t = next(g for g in m.groups() if g)
        v = float(t.replace(",", ".")) if t[0].isdigit() else SAYI_KEL.get(t)
        if v is not None:
            return {"v": v, "u": "pct"}
    m = re.search(r"(?<![\w.%])((?:eksi\s+)|[+-]\s*)?(\d+(?:[.,]\d+)?)(?![\w%])", c)
    if m:
        v = float(m.group(2).replace(",", "."))
        if m.group(1) and (m.group(1).startswith("eksi") or m.group(1).startswith("-")):
            v = -v
        return {"v": v, "u": "num"}
    m = re.search(r"\b(" + "|".join(k for k in SAYI_KEL if k not in ("sifir", "yuz", "on")) + r"|on)\b\s*(?:birim|derece|puan|kademe)?\s*"
                  r"(?:yap|olsun|ayarla|koy|getir|artir|azalt|isit|sogut|ac|kis|dusur|yukselt)", c)
    if m:
        return {"v": float(SAYI_KEL[m.group(1)]), "u": "num"}
    return None


def _siddet(c):
    if re.search(r"\b(?:maksimum|iyice|tamamen)\b", c):
        return 2.5
    if re.search(r"\b(?:hafif(?:ce|ten)?|biraz\w*|azicik|azcik|bir tik|bir parca|ufak|minik|kucuk|cimcik|belli belirsiz|yavasca)\b", c):
        return 0.5
    if re.search(r"\b(?:cok|epey|baya|bayagi|fazlasiyla|oldukca|hayli|fena|ziyadesiyle|ciddi)\b", c):
        return 1.8
    return 1.0


def _yon_fiili(c):
    """Cümlede ilk yön fiili: (+1/-1, olumsuz_mu) ya da None."""
    for t in c.split():
        mm = NEG_EK.fullmatch(t)
        if mm:
            if UP_RE.fullmatch(mm.group(1)):
                return 1, True
            if DOWN_RE.fullmatch(mm.group(1)):
                return -1, True
        if UP_RE.fullmatch(t):
            return 1, False
        if DOWN_RE.fullmatch(t):
            return -1, False
    return None


NOUNS = re.compile("|".join([r"\bkontras\w*", r"\bdoygun\w*", r"\bsicakli[kg]\w*", r"\bpozlam\w*", r"\btint\w*", r"\bsiyah\w*",
                             r"\bbeyaz\w*", r"\bgolge\w*", r"\bisiklar\w*", SC["ten"], r"\bgok\w*", r"\byesil\w*", LOOK,
                             r"\brenk\w*", r"\bsaturasyon\w*", r"\bagac\w*", r"\bisik\b"]))
FIIL_BITIS = re.compile(r"yap\w*|olsun|olsa|et|ver\w*|ekle\w*|ol|getir\w*|cek\w*")


def _boluk(c):
    """'kontrastı kıs sıcaklığı artır' → iki parça. Fiilden sonra yeni bir hedef sözcük geliyorsa böler
    (fiil-önde sıralama 'artır kontrastı' bozulmasın diye bölmeden önce bir hedef görülmüş olmalı)."""
    tok, out, cur, gordu = c.split(), [], [], False
    for i, w in enumerate(tok):
        cur.append(w)
        gordu = gordu or bool(NOUNS.search(w))
        if gordu and (_yon_fiili(w) or FIIL_BITIS.fullmatch(w)) and i + 1 < len(tok) and NOUNS.search(tok[i + 1]):
            out.append(" ".join(cur))
            cur, gordu = [], False
    out.append(" ".join(cur))
    return out


def _renk_bul(c):
    for t in c.split():
        for k in sorted(RENK, key=len, reverse=True):
            if t.startswith(k) and not (k in ("sicak", "soguk") and t.startswith(("sicakli", "sogukl"))):
                return RENK[k]
    return None


def _duzelt(t):
    """Küçük yazım hatalarını (kotrast, sicaklk, golgge ...) sözlükteki en yakın sözcüğe çeker."""
    out = []
    for w in t.split():
        if len(w) >= 5 and not any(w.startswith(s) for s in SOZLUK):
            yak = difflib.get_close_matches(w, [s for s in SOZLUK if abs(len(s) - len(w)) <= 2], n=1, cutoff=0.84)
            if yak and yak[0][:-1] != w[:-1]:       # yumusak → yumusat gibi geçerli sözcükleri bozma
                w = yak[0]
        out.append(w)
    return " ".join(out)


def _temizle(metin):
    t = ascii_tr(metin)
    t = re.sub(r"['’`´]", "", t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"[^a-z0-9%.,;!?+\-\s]", " ", t)
    t = _duzelt(t)
    t = DOLGU.sub(" ", t)
    for a, b in ON_DEGISIM:
        t = re.sub(a, b, t)
    return " " + re.sub(r"\s+", " ", t) + " "


def _uygula(P, key, op, val, isaret, m, sayi, mutlak):
    """Tek etkiyi P'ye yazar, (eski, yeni) döner."""
    lo, hi = LIM.get(key, (-1e9, 1e9))
    eski = P.get(key, M.VARSAYILAN.get(key, 0.0))
    yeni = eski
    if op == "=":
        yeni = val
    elif op == "max":
        yeni = max(eski, val)
    elif sayi is not None and key in CARPAN:
        v, u = sayi["v"], sayi["u"]
        yukari = (val >= 1.0) == (isaret > 0)
        if mutlak:
            yeni = v / 100.0 if (u == "pct" or v > 5) else v
        else:
            fr = v / 100.0 if (u == "pct" or abs(v) > 2) else v
            yeni = eski * (1 + abs(fr)) if yukari else eski * max(0.0, 1 - abs(fr))
    elif sayi is not None and key in OLCEK and not (sayi["u"] == "stop" and key != "pozlama"):
        v, u = sayi["v"], sayi["u"]
        if u == "pct":
            amt = v / 100.0 * OLCEK[key]
        else:
            amt = v / 100.0 * OLCEK[key] if (OLCEK[key] <= 1.0 and abs(v) >= 2) else v
        yukari = (val >= 0) == (isaret > 0)
        yeni = amt if mutlak else eski + abs(amt) * (1 if yukari else -1)
    elif op == "+":
        yeni = eski + val * isaret * m
    elif op == "*":
        yeni = eski * (val ** (isaret * m))
    if key in ("gaci", "iaci"):
        yeni %= 360.0
    yeni = max(lo, min(hi, yeni))
    P[key] = yeni
    return eski, yeni, op


def _not(key, eski, yeni, op):
    ad = AD.get(key, key)
    if abs(yeni - eski) < 1e-9:
        if op in ("=", "max"):
            if abs(yeni - M.VARSAYILAN.get(key, 0.0)) < 1e-9:
                return f"{ad} zaten " + ("doğal" if key in ("tenk", "tend") else "varsayılanda")
            return f"{ad} zaten bu değerde"
        return f"{ad} zaten sınırda"
    if op == "*" or (key in CARPAN and eski):
        return f"{ad} ×{yeni / eski:.2f}"
    if key == "pozlama":
        return f"pozlama {yeni - eski:+.2f} stop"
    if key in ("siyah", "beyaz"):
        return f"{ad} {yeni - eski:+.3f}"
    if key in ("gaci", "iaci"):
        return f"{ad} {yeni:.0f}°"
    if op in ("=", "max"):
        return f"{ad} → {yeni:.2f}"
    return f"{ad} {yeni - eski:+.2f}"


def _ton_isle(c, P, stil_i, STILLER, m):
    """'gölgelere mavi', 'ışıklara altın', 'gölgeler teal olmasın' → gaci/gmik, iaci/imik."""
    konum = sorted([(mm.start(), "gol") for mm in re.finditer(SC["gol"], c)] +
                   [(mm.start(), "isi") for mm in re.finditer(SC["isi"], c)])
    notlar = []
    for i, (p, ad) in enumerate(konum):
        bas = 0 if i == 0 else p
        son = konum[i + 1][0] if i + 1 < len(konum) else len(c)
        seg = c[bas:son]
        renk = _renk_bul(seg)
        yok = re.search(r"\b(?:notr\w*|temizle\w*|renksiz\w*|sifirla\w*|bosalt\w*|renk istem\w*|rengi istem\w*)", seg) \
            or (re.search(r"\bkaldir\w*", seg) and (renk is not None or re.search(r"\brenk\w*|\bton\w*|\btint\b", seg))) \
            or (NEG.search(seg) and (renk is not None or re.search(r"\brenk\w*|\bton\w*|\btint\b", seg)))
        if renk is None and not yok:
            continue
        ak, mk, ad_tr = ("gaci", "gmik", "gölge") if ad == "gol" else ("iaci", "imik", "ışık")
        if yok:
            try:
                D = STILLER[stil_i]["spl"]
                cb, cr = (D[0], D[1]) if ad == "gol" else (D[4], D[5])
            except (IndexError, KeyError, TypeError):
                cb = cr = 0.0
            if math.hypot(cb, cr) > 1e-6:
                P[ak] = (math.degrees(math.atan2(cr, cb)) + 180.0) % 360.0
            P[mk] = min(15.0, math.hypot(cb, cr) * 200.0 * P["guc"])
            notlar.append(f"{ad_tr} tonu nötrlendi")
        elif COMPL.search(seg) or (re.search(r"\b(?:cok|asiri)\b", seg) and not IMP.search(seg)
                                      and not re.search(r"\b(?:golge|isik)\w*(?:lere|lara|ye|ya)\b", seg)):
            eski = P[mk]
            try:
                D = STILLER[stil_i]["spl"]
                cb, cr = (D[0], D[1]) if ad == "gol" else (D[4], D[5])
            except (IndexError, KeyError, TypeError):
                cb = cr = 0.0
            if eski > 0:
                P[mk] = max(0.0, eski - 3.0 * m)
                notlar.append(f"{ad_tr} rengi azaldı (%{P[mk]:.1f})")
            elif math.hypot(cb, cr) > 1e-6:      # stilin kendi tonu var → nötrle
                P[ak] = (math.degrees(math.atan2(cr, cb)) + 180.0) % 360.0
                P[mk] = min(15.0, math.hypot(cb, cr) * 200.0 * P["guc"])
                notlar.append(f"{ad_tr} tonu nötrlendi")
            else:                                  # karşı ton ekle
                P[ak] = (float(renk) + 180.0) % 360.0 if renk is not None else P[ak]
                P[mk] = min(15.0, 3.0 * m) if renk is not None else 0.0
                notlar.append(f"{ad_tr} dengelendi: karşı ton {P[ak]:.0f}° %{P[mk]:.1f}")
        else:
            P[ak] = float(renk)
            P[mk] = min(15.0, max(P[mk], 0.0) + 3.0 * m)
            notlar.append(f"{ad_tr} tonu {renk}° %{P[mk]:.1f}")
    return notlar


SIFIRLA = re.compile(r"\b(?:sifirla\w*|resetle\w*|reset\w*|normale don\w*|eski hal\w*|varsayilan\w*|default\w*|fabrika\w*|"
                     r"orijinal\w*|ilk haline|geri al\w*)")
TUMU = re.compile(r"\b(?:tum|tumu\w*|hepsi\w*|her sey\w*|butun\w*|komple|tamami\w*|bastan)\b")
PARAM_ISIM = [
    (r"\bsicakli[kg]\w*", ["sicaklik"]), (r"\bkontras\w*", ["kontrast"]), (r"\bdoygun\w*|\bsaturasyon\w*|\brenkler\w*", ["doy"]),
    (r"\bpozlam\w*|\bexposure\b|\bisik\b|\bisig\w*", ["pozlama"]), (r"\btint\w*", ["tint"]), (r"\bsiyah\w*", ["siyah"]),
    (r"\bbeyaz\w*", ["beyaz"]), (SC["ten"], ["tenk", "tend"]), (SC["yes"], ["yesk", "yesd"]),
    (r"\bgok\w*|\bmavi\w*|\bdeniz\w*", ["mavk", "mavd"]), (SC["gol"], ["gaci", "gmik", "gdoy"]),
    (r"\bisiklar\w*|\bhighlight\w*", ["iaci", "imik", "idoy"]), (LOOK, ["guc"]),
    (r"gunes isig\w*|isik yon\w*|parcali", ["parcali"]),
]


def _sifirla_isle(c, P):
    """('sıfırla', 'normale döndür', 'geri al') → tek parametre ya da hepsi. İşlendiyse (P, notlar) döner."""
    if not SIFIRLA.search(c):
        return None
    hedef = []
    for pat, keys in PARAM_ISIM:
        if re.search(pat, c):
            hedef += [k for k in keys if k not in hedef]
    if hedef and not TUMU.search(c):
        for k in hedef:
            P[k] = M.VARSAYILAN.get(k, 0.0)
        return P, [f"{AD.get(hedef[0], hedef[0])} sıfırlandı"] if len(hedef) == 1 else ["ilgili ayarlar sıfırlandı"]
    if re.search(r"geri al", c) and not TUMU.search(c):
        return P, ["geri alma için ayar adı söyle (örn. 'kontrastı geri al')"]
    P = dict(M.VARSAYILAN)
    return P, ["ayarlar sifirlandi"]


YARI = re.compile(r"\byarisina\b|\byari yariya\b|\byariya (?:indir|azalt|dusur|kis)\w*|\byarilat\w*")
CARPIM_YARI = ("doy", "gdoy", "idoy", "yesd", "mavd")


def _yari_isle(c, P):
    """'yarısına indir' / 'yarı yarıya azalt': çarpımsal ayarlar ×0.5, toplamsal ayarlar varsayılana doğru yarıya."""
    hedef = []
    for pat, keys in PARAM_ISIM:
        if re.search(pat, c):
            hedef += [k for k in keys if k not in hedef and k not in ("gaci", "iaci", "parcali")]
    notlar = []
    for k in hedef:
        eski, v = P.get(k, 0.0), M.VARSAYILAN.get(k, 0.0)
        yeni = eski * 0.5 if k in CARPIM_YARI else v + (eski - v) * 0.5
        lo, hi = LIM.get(k, (-1e9, 1e9))
        P[k] = max(lo, min(hi, yeni))
        if abs(P[k] - eski) < 1e-9:
            notlar.append(f"{AD.get(k, k)} zaten varsayılanda")
        else:
            notlar.append(f"{AD.get(k, k)} yarıya indi ({eski:.2f} → {P[k]:.2f})")
    return P, notlar


def _kural_isle(c, P, stil_i, STILLER):
    """Tek bir cümle parçasına kural tablosunu uygular. (P, notlar)"""
    notlar = []
    bayrak = {k: bool(re.search(v, c)) for k, v in SC.items()}
    fiil = _yon_fiili(c)
    neg = bool(NEG.search(c))
    imp = bool(IMP.search(c))
    daha = bool(re.search(r"\bdaha\b", c))
    less = bool(re.search(r"\bdaha az\b|\bbiraz az\b|\baz\s+(?=[a-z])", c))
    sert_comp = bool(COMPL.search(c)) or (bool(re.search(r"\byuksek\b", c)) and not imp)
    bare_cok = bool(re.search(r"\b(?:cok|asiri)\b", c)) and not imp and not daha and fiil is None
    dogrula = bool(DOGRULA.search(c))
    keep = bool(KEEP.search(c)) and not dogrula
    m = _siddet(c)
    sayi = _sayi_bul(c)
    mutlak_fiil = bool(re.search(r"\b(?:yap|olsun|ayarla|koy|getir|sabitle|yapalim|yapsana|olsa)\b|(?:e|a|ye|ya) cek\b", c))
    ates = set()
    fN = fS = False
    for r in R_SIRALI:
        if r["tur"] != "X" and r["grp"] in ates and r["tur"] != "T":
            continue
        if not _eslestir_sc(r["sc"], bayrak):
            continue
        if keep and not r["keep_ok"]:
            continue
        if r["tur"] == "T":
            if not (bayrak["gol"] or bayrak["isi"]):
                continue
            ton = _ton_isle(c, P, stil_i, STILLER, m)
            if ton:
                notlar += ton
                if r["stop"]:
                    break
            continue
        mt = re.search(r["pat"], c)
        if not mt or (r["also"] and not re.search(r["also"], c)):
            continue
        if r["yok"] and re.search(r["yok"], c):
            continue
        if r["g"] and fS:
            continue
        if r["gv"] and (fN or fS):
            continue
        if r["verb"] and any(mt.groupdict().values()):
            continue
        etki, label = r["etki"], r["label"]
        if r["alt"] and re.search(r["alt"][0], c):
            etki = r["alt"][1]
        isaret = 1
        if r["tur"] == "N":
            if fiil and fiil[1]:
                continue
            kos = (fiil is not None or sert_comp or neg or less or bare_cok or (daha and r["daha_ok"]))
            if r["explicit"] and not kos:
                continue
            if fiil:
                isaret = fiil[0]
            elif sert_comp or bare_cok:
                isaret = -1
            elif neg or less:
                isaret = -1
            if less and fiil:
                isaret = fiil[0]
        elif r["tur"] == "A":
            if r["verb"]:
                comp = False
            else:
                comp = sert_comp or (r["stative"] and not imp and not daha) or bare_cok
                if dogrula or neg:
                    comp = False
            if r["req"] == "comp" and not comp:
                continue
            isaret = -1 if (comp ^ (neg and not dogrula) ^ less) else 1
        elif r["tur"] == "X":
            isaret = 1
        # etkileri uygula
        parca, sayi_kullan = [], (len(etki) == 1 and r["tur"] in ("N", "A", "S") and sayi is not None)
        etkin = False
        for (key, op, val) in etki:
            if op == "=" and isaret < 0:
                continue
            if op == "max" and isaret < 0:
                continue
            v = val
            if r["tur"] == "N" and isaret < 0 and r["dmul"] != 1.0:
                v = val * r["dmul"]
            mutlak = bool(sayi_kullan and r["tur"] == "N" and mutlak_fiil and not daha and fiil is None)
            eski, yeni, op2 = _uygula(P, key, op, v, isaret, m, sayi if sayi_kullan else None, mutlak)
            etkin = True
            parca.append((key, eski, yeni, op2))
        if not etkin:
            continue
        ates.add(r["grp"])
        if r["tur"] == "N":
            fN = True
        if r["sc"]:
            fS = True
        if sayi_kullan:
            sayi = None
        if label and "{" in label:
            notlar.append(label.format(**P))
        elif label and len(parca) > 1:
            if isaret < 0:
                ters = TERS_ETIKET.get(label, label + " geri alındı")
                label = ("çok " if m > 1.5 else "") + mt.group(0).strip() + " → " + ters
            notlar.append(label + ": " + ", ".join(_not(*p) for p in parca))
        else:
            notlar += [_not(*p) for p in parca]
        if r["stop"]:
            break
    return P, notlar


R_SIRALI = KURALLAR


def yorumla(metin, P, stil_i, STILLER):
    P = dict(P)
    t = _temizle(metin)
    notlar = []
    parcalar = [p.strip() for p in PARCALA.split(t)]
    parcalar = [x for p in parcalar for x in _boluk(p)]
    parcalar = [p for p in parcalar if len(p) >= 3]
    # "kontrast ve doygunluk azalsın": yönü olmayan kısa parçaya sonrakinin fiilini ödünç ver
    for i in range(len(parcalar) - 1):
        if (len(parcalar[i].split()) <= 3 and _yon_fiili(parcalar[i]) is None
                and all(NOUNS.search(w) or w in ("cok", "biraz", "daha", "hafif") for w in parcalar[i].split())):
            for w in parcalar[i + 1].split():
                if _yon_fiili(w):
                    parcalar[i] += " " + w
                    break
    son_hedef = ""
    for cumle in parcalar:
        hedefler = " ".join(w for w in cumle.split() if NOUNS.search(w))
        if not hedefler and son_hedef and _yon_fiili(cumle) is not None:
            cumle = son_hedef + " " + cumle      # "renkler çok canlı, biraz bastır": fiil önceki hedefe uygulanır
        elif hedefler:
            son_hedef = hedefler
        c = " " + cumle + " "
        # MFY kütüphanesi yalnız tam adıyla seçilir: "mfy drama 03"
        k = next((i for i, s in enumerate(STILLER) if s.get("kutuphane") and f" {ascii_tr(s['ad'])} " in c), None)
        if k is not None:
            stil_i, P["guc"] = k, 1.0
            notlar.append(f"stil → {STILLER[k]['ad']}")
            continue
        # duygu / ışık / tür: "hüzünlü olsun", "altın saat gibi", "biraz nostaljik"
        d = duygu_stili(c, STILLER)
        if d is not None:
            stil_i = d
            P["guc"] = 0.6 if ("biraz" in c or "hafif" in c) else 1.0
            notlar.append(f"stil → {STILLER[d]['ad']} (guc {P['guc']:.1f})")
            continue
        # stil adı
        if any(w in c for w in (" gibi", " stil", " tarz", " havasi", " filmi")):
            for i, s in enumerate(STILLER):
                if s.get("kutuphane"):
                    continue
                anahtar = [a for a in (ascii_tr(x) for x in re.split(r"[ —\-:/&()]+", s["ad"])) if len(a) >= 4 and a not in RENK
                           and a not in ("film", "filmi", "sicak", "soguk", "dogal", "gece", "isik")] + [s["id"].replace("_", " ")]
                if any(" " + a + " " in c or " " + a in c for a in anahtar if len(a) >= 4):
                    stil_i = i
                    notlar.append(f"stil → {s['ad']}")
                    break
        if YARI.search(c):
            P, n = _yari_isle(c, P)
            if n:
                notlar += n
                continue
        s = _sifirla_isle(c, P)
        if s is not None:
            P, n = s
            notlar += n
            continue
        P, n = _kural_isle(c, P, stil_i, STILLER)
        notlar += n
    return P, stil_i, notlar
