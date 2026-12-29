# 85 Color Lab

DaVinci Resolve'un Color sayfasında çalışan renk paneli. Klibi ölçer, kameraya göre dönüşümü kurar, stili açık ve düzenlenebilir node'larla uygular; sonuç elle ayarlanabilir. Arayüz ve kod yorumları Türkçedir.

> **Durum: erken sürüm.** Panelin çekirdeği Resolve 21.1'de Mac'te kullanılıyor. Kurulum paketi ikinci bir Mac'te denendi (kurulum çalıştı, panel açıldı). Kendiliğinden güncelleme motoru gerçek GitHub adresinden Resolve'suz ayrı bir klasörde denendi; Resolve penceresindeki "Güncelle" düğmesi gerçek Resolve'da henüz denenmedi. Windows desteği yok.

## Kullanmak
Gerekenler: Mac, **DaVinci Resolve Studio** (Resolve 21.1 ücretsiz sürümden script desteğini kaldırdı).
Resolve 20.x (Studio) için `.drx` biçimi, Sis ve CST sürüm dizesi uyarlandı; **gerçek Resolve 20'de henüz denenmedi**, Resolve'suz testi `testler/test_uyum20.py`.
[Releases](../../releases/latest) bölümünden zip'i indir, içindeki `OKU.md` kurulumu anlatır. Bir kez kurduktan sonra yeni sürümler kendiliğinden gelir.

## Depo
| Yer | Ne |
|---|---|
| `panel/` | Programın kendisi: panel gövdesi, motor, DCTL'ler, stil tablosu, temiz şablon |
| `resolve_scripts/` | Resolve'un Scripts menüsüne konan küçük yükleyiciler |
| `varsayilan/` | Kurulumda kişisel katmana bir kez konan başlangıç dosyaları (örn. "85 Tarzı" profili); güncelleme dokunmaz |
| `Kur.command`, `Kaldir.command` | Mac kurulum ve kaldırma |
| `yap.py` | Sürümü paketler: `python3 yap.py --surum 1.2.3` → manifest, zip ve (isteğe bağlı) `guncelleme.json` |
| `yayinla.sh` | Sürüm yayınlar: paketler, testi çalıştırır, GitHub'da Release açar (zip + `guncelleme.json`) |
| `testler/` | Güncelleme motorunun ve Geliştir / geri bildirim modüllerinin testleri |

Panelin Resolve'suz çalışan taklit testlerinin büyük kısmı henüz bu depoya taşınmadı.

## Güncelleme düzeni
Kurulu klasör (`~/Library/Application Support/85 Color Lab`) iki katmanlıdır. Program dosyaları `manifest.json`'da listelenir ve resmi sürümden gelir. Kişisel veri (stiller, profiller, ayarlar, API anahtarı) listede olmayan her şeydir; güncelleme ona dokunmaz. Elle değiştirilmiş bir program dosyası güncellemede `kullanici_yedek/` içine yedeklenir. Ayrıntı: `panel/claude_renk_guncelle.py`.

Panel açılırken bu deponun son Release'indeki `guncelleme.json` duyurusuna bakar (`releases/latest/download/guncelleme.json`). Yeni sürüm varsa zip'i indirir, SHA-256 özetini ve içindeki her dosyanın özetini doğrular, panel yeni sürümle açılır. Panel açıkken saatte bir yeniden bakar; ayrıca panelin başlığında **Güncelle** düğmesi vardır. Program dosyaları yalnız panel açılırken değişir. Ön sürüm (pre-release) olarak işaretlenen Release kullanıcılara gitmez. Henüz imza yok: özetler zip ile aynı yerden gelir.

Önemli: bir sürümde artık olmayan program dosyası, güncellemede kullanıcının klasöründen de kaldırılır. Bir dosyayı sürümden çıkarmadan önce bunu hesaba kat.

**Sürüm çıkarmak:** `./yayinla.sh 0.4.2 "kısa not"` (GitHub CLI `gh` depoya yazma yetkisiyle giriş yapılmış olmalı). Betik paketler, testi çalıştırır ve Release'i açar; kurulu paneller bir sonraki açılışta günceller. Sürüm numarası bir öncekinden büyük olmalı, yoksa paneller "güncel" der.

## Katkı
Fork'la, değişikliğini bir pull request ile gönder. Çekirdeğin çizgisi:
- Parade her kanalda 10 bit ölçekte **1–1022** içinde kalır; ten çizgisi korunur; stabilizasyon bozulmaz.
- Orijinal timeline'a dokunulmaz, toplu işler kopyada çalışır.
- Gerçek Resolve'da denenmeyen şey "çalışıyor" diye yazılmaz.
- **Veri kuralı:** şartı içeriğin yapay zekâ ya da algoritma geliştirmede kullanılmasını yasaklayan kaynaklardan (ShotDeck gibi) ölçüm eklenmez; ticari LUT paketlerinin kendisi (ARRI adını taşıyanlar dahil, `.cube` dosyaları) eklenmez; **85 Look Seti** yalnız panelin kendi araç değerlerinden oluşur, `.cube` içermez; müşteri karesi ya da kişisel veri eklenmez.
- **Resolve still'leri (`.drx`) dikkat ister:** Resolve o anki kareyi ve node küçük resimlerini dosyanın içine gömer, LUT yolları da proje ve klip adlarını taşır. Depoya `.drx` eklemeden önce `<Buffer>` ve `<ClipThumbnails>` içini boşalt, `GalleryPath` ve `SrcHint` satırlarına bak.

## Lisans ve marka
Kod **GPL-3.0** ([LICENSE](LICENSE)). "85 Color Lab" adı ve logo lisansa dahil değildir; kural taslağı [MARKA.md](MARKA.md).

Stil galerisinin örnek karesi (`panel/ornek_kare_224x126.rgb`) "Tears of Steel" filmindendir: (CC) Blender Foundation | mango.blender.org, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
