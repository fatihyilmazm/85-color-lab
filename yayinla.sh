#!/bin/bash
# Sürüm yayınlar: paketler, güncelleme testini çalıştırır, GitHub'da Release açar (kurulum zip'i + guncelleme.json).
# Kurulu paneller "releases/latest/download/guncelleme.json" adresine bakar; bu yüzden Release ön sürüm değildir.
# Kullanım: ./yayinla.sh 0.4.2 ["kısa sürüm notu"]
# Gerekenler: python3 ve gh (GitHub CLI), depoya yazma yetkisiyle giriş yapılmış olmalı.
set -euo pipefail
cd "$(dirname "$0")"
SURUM="${1:-}"
NOT="${2:-Kurulum: zip'i indir, aç, içindeki OKU.md'yi izle. Daha önce kurduysan panel kendiliğinden günceller.}"
REPO="${GITHUB_REPOSITORY:-fatihyilmazm/85-color-lab}"
[[ "$SURUM" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Kullanım: ./yayinla.sh 1.2.3 [not]"; exit 1; }
SON="$(gh release view --repo "$REPO" --json tagName -q .tagName 2>/dev/null || true)"; SON="${SON#v}"
if [ -n "$SON" ] && [ "$(printf '%s\n%s\n' "$SON" "$SURUM" | sort -V | tail -1)" != "$SURUM" ] || [ "$SON" = "$SURUM" ]; then
  echo "HATA: $SURUM, son yayındaki $SON sürümünden büyük olmalı (paneller yalnız daha büyük sürümü indirir)."; exit 1
fi
CIKTI="$(mktemp -d)"; trap 'rm -rf "$CIKTI"' EXIT
python3 -B yap.py --surum "$SURUM" --cikti "$CIKTI" --indirme "https://github.com/$REPO/releases/download/v$SURUM"
python3 -B testler/test_guncelle.py "$CIKTI/85_Color_Lab_$SURUM/panel"
python3 -B testler/test_uyum20.py "$CIKTI/85_Color_Lab_$SURUM/panel"   # Resolve 20 uyumu (zstd kitaplığı yoksa atlanır)
# gizlilik kapısı: kişisel yol (örnek şablon yolu /Users/kullanici hariç) ya da anahtar benzeri metin varsa durur
python3 -B - "$CIKTI/85_Color_Lab_$SURUM" <<'PY'
import os, re, sys
ara = re.compile(r"/Users/(?!kullanici\b|\[\^)[A-Za-z0-9._-]+|sk-[A-Za-z0-9]{20,}|BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY")
bulunan = []
for kok, _, fl in os.walk(sys.argv[1]):
    for f in fl:
        if f.endswith((".png", ".rgb")):
            continue
        yol = os.path.join(kok, f)
        for n, satir in enumerate(open(yol, encoding="utf-8", errors="replace"), 1):
            if ara.search(satir):
                bulunan.append(f"{os.path.relpath(yol, sys.argv[1])}:{n}")
if bulunan:
    sys.exit("HATA: kişisel iz olabilir, yayın durdu:\n  " + "\n  ".join(bulunan[:20]))
print("Gizlilik kapısı: temiz")
PY
gh release create "v$SURUM" "$CIKTI/85_Color_Lab_$SURUM.zip" "$CIKTI/guncelleme.json" --repo "$REPO" \
  --title "85 Color Lab $SURUM" --latest --notes "$NOT"
echo "Yayınlandı: https://github.com/$REPO/releases/tag/v$SURUM"
