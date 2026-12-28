#!/usr/bin/env python3
"""85 Color Lab sürümünü paketler: panel/ klasöründen manifest ve zip üretir (yalnız standart kütüphane, Mac/Linux).

Kullanım: python3 yap.py --surum 0.1.0 [--cikti cikti] [--indirme https://.../releases/download/v0.1.0]
Çıktı: cikti/85_Color_Lab_<surum>/ klasörü, cikti/85_Color_Lab_<surum>.zip ve (--indirme verilirse) cikti/guncelleme.json.
guncelleme.json, panelin güncelleme motorunun okuduğu duyurudur: {"surum", "zip", "sha256"}.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile

KOK = os.path.dirname(os.path.abspath(__file__))
EK = ["Kur.command", "Kaldir.command", "OKU.md", "MARKA.md", "LICENSE"]
ATLA = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "manifest.json", "*.yeni")


def ozet(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as fh:
        for parca in iter(lambda: fh.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--surum", required=True, help="örn. 0.1.0")
    ap.add_argument("--cikti", default=os.path.join(KOK, "cikti"))
    ap.add_argument("--indirme", default="", help="zip'in yayınlanacağı klasör adresi; verilirse guncelleme.json yazılır")
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.surum):
        sys.exit("HATA: sürüm 1.2.3 biçiminde olmalı")
    ad = f"85_Color_Lab_{a.surum}"
    cikti = os.path.abspath(a.cikti)
    paket = os.path.join(cikti, ad)
    shutil.rmtree(paket, ignore_errors=True)
    shutil.copytree(os.path.join(KOK, "panel"), os.path.join(paket, "panel"), ignore=ATLA)
    shutil.copytree(os.path.join(KOK, "resolve_scripts"), os.path.join(paket, "resolve_scripts"), ignore=ATLA)
    # varsayilan/: kişisel katmana kurulumda bir kez konan başlangıç dosyaları (örn. "85 Tarzı" profili). Manifest dışıdır, güncelleme dokunmaz.
    shutil.copytree(os.path.join(KOK, "varsayilan"), os.path.join(paket, "varsayilan"), ignore=ATLA)
    for f in EK:
        shutil.copyfile(os.path.join(KOK, f), os.path.join(paket, f))
    # manifest: güncelleme motorunun yazabileceği program dosyaları. Motorun kendi yol kuralına uymayan dosya varsa yapım durur.
    sys.dont_write_bytecode = True   # içe aktarma pakete önbellek yazmasın
    sys.path.insert(0, os.path.join(paket, "panel"))
    import claude_renk_guncelle as G
    panel = os.path.join(paket, "panel")
    dosyalar = {}
    for kok, _, fl in os.walk(panel):
        for f in fl:
            yol = os.path.join(kok, f)
            goreli = os.path.relpath(yol, panel).replace(os.sep, "/")
            try:
                G.guvenli_yol(panel, goreli)
            except G.GuncellemeHatasi as hata:
                sys.exit(f"HATA: panel/{goreli} güncelleme tarafından yazılabilir bir program dosyası değil ({hata}). "
                         "Dosya türü ya da yer izinli listede değil: claude_renk_guncelle.py")
            dosyalar[goreli] = ozet(yol)
    with open(os.path.join(panel, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"surum": a.surum, "dosyalar": dosyalar}, fh, ensure_ascii=False, indent=1, sort_keys=True)
    zip_ad = ad + ".zip"
    zip_yol = os.path.join(cikti, zip_ad)
    with zipfile.ZipFile(zip_yol, "w", zipfile.ZIP_DEFLATED) as z:   # sıralı ve sabit tarihli: aynı girdi aynı zip'i verir
        for kok, _, fl in sorted(os.walk(paket)):
            for f in sorted(fl):
                yol = os.path.join(kok, f)
                bilgi = zipfile.ZipInfo(os.path.join(ad, os.path.relpath(yol, paket)).replace(os.sep, "/"), date_time=(2026, 1, 1, 0, 0, 0))
                bilgi.external_attr = (0o755 if f.endswith(".command") else 0o644) << 16
                bilgi.compress_type = zipfile.ZIP_DEFLATED
                with open(yol, "rb") as fh:
                    z.writestr(bilgi, fh.read())
    sha = ozet(zip_yol)
    print(f"Zip: {zip_yol} ({os.path.getsize(zip_yol) // 1024} KB, {len(dosyalar)} program dosyası)\nSHA-256: {sha}")
    if a.indirme:
        duyuru = {"surum": a.surum, "zip": a.indirme.rstrip("/") + "/" + zip_ad, "sha256": sha}
        with open(os.path.join(cikti, "guncelleme.json"), "w", encoding="utf-8") as fh:
            json.dump(duyuru, fh, indent=1)
        print("Duyuru:", os.path.join(cikti, "guncelleme.json"))


if __name__ == "__main__":
    main()
