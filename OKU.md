# 85 Color Lab

DaVinci Resolve'un Color sayfasında çalışan renk paneli. Klibi ölçer, kameraya göre dönüşümü kurar, stili açık ve düzenlenebilir node'larla uygular. Sonuç elle ayarlanabilir.

## Gerekenler
- **Mac** (Windows bu sürümde yok).
- **DaVinci Resolve Studio.** Resolve 21.1 ücretsiz sürümden script desteğini kaldırdı; ücretsiz sürümde panel açılmaz.
- **Resolve 20.x (Studio) için uyum modu var, ama gerçek Resolve 20'de HENÜZ DENENMEDİ** (ayrıntı: aşağıda "Resolve 20"). Panel 21.1'de geliştirildi ve ölçüldü; 21'de davranış değişmedi.
- İsteğe bağlı: **Claude Code** (kendi Claude hesabınla) ya da kendi API anahtarın. Yoksa panel çevrimdışı yerel yorumlayıcıyla çalışır.

## Kurulum
1. Zip'i aç.
2. `Kur.command` dosyasına **sağ tıkla › Aç**. Mac "doğrulanamıyor" derse **Aç**'a bas. Yine açılmazsa Terminal'e `bash ` yaz, `Kur.command` dosyasını sürükleyip bırak, Enter.
3. Resolve'u kapatıp aç. Color sayfası › **Workspace › Scripts › 85 Color Lab**.

Kaldırmak için `Kaldir.command`. Tekrar kurmak güvenlidir, ayarların silinmez.

## Gizlilik
Claude Code kuruluysa panel varsayılan olarak onunla konuşur: yazdığın istek ve klibin küçük karesi Claude'a gider (kendi hesabından). Hiçbir şey gönderilmesini istemezsen panelde **Yorumlayan** kutusunu "Yerel yorumlayıcı" yap. Panel bir sunucuya bilgi göndermez, kendi güncelleme kontrolü dışında (aşağıda).
Panelde ayrıca **Yerel yapay zekâ (LM Studio)** seçeneği var: LM Studio'yu kendin kurarsan model bu bilgisayarda çalışır, hiçbir şey dışarı çıkmaz. LM Studio pakette yok.

## "85 Tarzı"
Kurulumda profil listesine iki profil eklenir: **85 › 85 Tarzı** ve **85 › Belgesel (ölçülmüş)**. İkincisi bitmiş bir belgesel işinin 23 karesinden ölçülmüş sayılardan oluşur (kare, LUT ya da müşteri bilgisi içermez); bir referans kartıdır, panelin kendi araçlarıyla uygulanır. Gerçek Resolve'da denenmedi, "Güç"ü düşük başla.

**85 Tarzı** şunları içerir: sıcak ve altın tonlar, gölgede teal/mavi yok, ten çizgisi 123°, Parade 1–1022, Glow ve Halation kapalı. Sayıları başlangıç değeridir. Kendi zevkine göre ayarlayıp kendi adınla kaydedebilirsin. Kurulum bunu yalnız yoksa ekler, değiştirdiğini ezmez.

## "Rengi oluştur" neye göre karar verir
Kodda doğrulandı; neyi puanladığını bilmen için. Sırayla:
1. **Kamera ve log.** Klibin dosyasına bakar: Sony yan dosyası (S-Log3), R3D, BRAW, DJI (10-bit ise D-Log M, değilse Rec.709), GoPro ve 8-bit dosyalar (Rec.709), fotoğraflar (CST yok). Dosya adından çıkan tahmin "tahmin" diye işaretlenir; **Kamera kutusunu kontrol et**, yanlışsa elle seç. Seçimin projede hatırlanır. Dönüşüm 01 CST IN ve 04 DRT node'larına yazılır.
2. **Beyaz dengesi** (02 DENGE): karedeki nötr yüzeylerden bulunur.
3. **Pozlama** (02 DENGE): yüz bulunursa yüzün parlaklığı hedef aralığa (10 bit ≈ 583–675), yüz yoksa orta ton (≈ 430–573), çok koyu sahnede daha geniş bir aralığa oturtulur. Yüzü macOS'un kendi yüz bulucusu arar. Ten çizgisi vektöroskopta 123°.
4. **Look.** Panelde o an **seçili stil** uygulanır (05 KONTRAST, 06 DOYGUNLUK, 07 RENK AYRIMI, 08 RENK TONU, 09 GLOW, 10 GREN; "Look gücü" kaydırıcısı yoğunluğu belirler). Sıfır kurulumda açılışta seçili stil **Başlangıç Paketi › Belgesel, doğal temiz başlangıç**tır (hafif kontrast, ışıklarda çok az sıcaklık); sinematik bir şey istiyorsan stili sen seç ya da **Seç ve öner** penceresinden sahneye göre öneri al. Panel zevkini kendisi seçmez: ölçüm otomatiktir, görünüş seçtiğin stilden gelir.
5. **11 PARLAKLIK** (son node): yalnız seviye ayarıdır, orta ton eğrisi yoktur, tene dokunmaz. Ölçülen siyah ve beyaz uçlarını Parade'in **1–1022** aralığına oturtur (en çok 5 yazım; "İyi" modda klibin 3 karesi ölçülür). Uç olarak tek piksel değil, kanal başına en uçtaki %1 sayılır; pencere gibi küçük aşırı parlak ya da koyu bir küme bulunursa kayıtta söylenir ve grafiği en çok %6'ya kadar yönetebilir. Oturmayan klipler işin sonunda listelenir.
6. **Parçalı ışık** (12–14, gerekirse): yüz, kişi, ana nesne ya da ışıklı alan bulunursa özneyi hafif açıp arka planı hafif kısar. Yüzsüz karelerin çoğunda kurulur, hepsinde değil.
7. **Klipler arası devamlılık** kutusu açıkken, aynı kameradan son kurduğun klibin tonuna yaklaşır; benzemeyen klip tek başına kurulur.

Yapay zekâ bu akışın ölçüm kısmında yok. İstek yazarsan ya da son bakış açıksa devreye girer; Parade 1–1022'ye oturduysa son bakış atlanır.

## Geliştir
**Rengi oluştur**'dan sonra sonuç genel olarak iyi ama bir yönü olmadıysa: **Geliştir**'e bas. Panel rengi baştan kurmaz; klibin şimdiki görüntüsünü ölçer ve yalnız eksik yönü küçük adımlarla düzeltir (kaydırıcıyı oynatmak gibi), her adımdan sonra yeniden ölçüp ilerlemediyse geri alır. Soru sormaz, tekrar basılabilir, beğenmezsen **↶ Geri al**.
- **Otomatik (panel bakar):** ışık (orta ton), kontrast ve ten açısı ölçülür; sınır dışında olanlar düzeltilir. Eksik yoksa "eksik yok" der.
- **Seçerek:** Işık/pozlama, Kontrast, Doygunluk, Sıcaklık/beyaz dengesi, Ten ya da Siyah ve beyaz uçlar (bu sonuncu yalnız Parade'i 1–1022'ye yeniden oturtur, 11 PARLAKLIK'ı çalıştırır). Yön kutusu "Panel karar versin" ya da "Daha fazla / Daha az" (doygunluk ve sıcaklıkta yönü sen söylersin, ölçü tek başına karar vermez).
- Ayar değişirse sonunda Parade yeniden 1–1022'ye oturtulur (siyah ve beyaz uçlar hep 11'in işidir, Geliştir onları ayrıca oynatmaz).
- Her Geliştir basışı yerel deftere (ayarlar ve ölçülerle) yazılır.

## Puan ve rapor
Panelde **Puan / Rapor** düğmesi bir pencere açar.
- **Puan:** panelin yaptığı renge 1–5 puan, "neresi olmadı" ve kısa neden. Kayıt o klibin ayarları ve ölçüleriyle (yalnız sayılar) deftere girer. Amaç bu notlardan ders çıkarmak; gelen notlar otomatik uygulanmaz, önce gözden geçirilir.
- **Öneri / rapor:** notunu yaz, rapora girecekleri işaretle, **Raporu hazırla**. Rapor **tek bir zip dosyasıdır**; içinde ne olduğu önce ekranda listelenir. **Hiçbir şey kendiliğinden gönderilmez**: dosyayı Finder'da gösterir, sen iletirsin (AirDrop, WhatsApp, e-posta).
- Varsayılan içerik: notun, puanların, panel ayarların ve klibin ölçüleri (sayılar). İşaretlersen: kendi profil ve stillerin, elle değiştirdiğin program dosyaları. Kare ya da görüntü hiçbir zaman girmez, API anahtarı, klasör yolu ve kullanıcı adı da girmez. İstersen ekran görüntülerini zip'le birlikte ayrıca gönder.
- **Kendi bilgisayarında istediğin gibi değiştir:** kaydırıcılar, profiller, stiller serbest. Program dosyasını (`.py`) elle değiştirirsen güncelleme eski halini `kullanici_yedek` klasörüne alır; ayrıca rapora "elle değiştirdiğim program dosyaları" kutusuyla ekleyebilirsin. Değişikliğin bize dönmesi bugün **dosyayı ilettiğinde** olur; otomatik eşitleme sonraki adım.

## Bu Mac'in LUT'ları ve öğrenilenleri sıfırlama
- Stil kategorilerinde **Bu Mac'in LUT'ları** çıkar: Resolve'un LUT klasöründeki (alt klasörler dahil) Rec.709 look `.cube` dosyalarını listeler; paket hiçbir LUT taşımaz. Panel onları kamera dönüşümünden sonra uygular. "Log → Rec.709" gibi dönüşüm LUT'ları look olmadığı için listeye girmez (kamera dönüşümünü panel kendisi yapar).
- **Gelişmiş › Araçlar › Öğrenilenleri sıfırla:** panelin senden öğrendiği zevk ve dersleri siler değil, `85 Color Lab/ogrenilen_yedek/<tarih>` altına taşır; önce onay sorar. İsteğe bağlı: `85 Color Lab/ARRI_tarifleri.json` (kişinin kendi dosyası) varsa panel, tarifi olan look'ları bu bilgisayardaki kendi ARRI LUT'larından kurar.

## Sıra, renk koruma ve en iyi hal
- **Sıra:** "Rengi oluştur" önce kamera dönüşümünü, beyaz dengesini ve ışığı (02 DENGE) stil KAPALIYKEN kurar; beyaz dengesi bitmiş karede ölçülüp hedefle karşılaştırılır (tutmazsa en iyi deneme kalır). Stil bunlardan sonra gelir.
- **Renk koruma:** stil yazılınca aynı karede gri/beyaz yüzeyler ve ten stilden önceki haliyle karşılaştırılır. Look onları boyarsa (nötrde Cb/Cr kayması parlaklığın %5'inden, ten açısı 10°'den, ten doygunluğu 0,6–1,7 katından fazla) stilin gücü %80, %60, en çok %45'e kadar indirilir; look yalnız geri kalanı boyasın. Günlükte "Renk koruma" satırı. Kapatmak için `85 Color Lab` klasörüne boş bir `renk_koru_kapali.txt` koy. Sınırlar tahmindir, gerçek kliplerde ayarlanır.
- **En iyi hal:** ten, ışık, Parade (1–1022) ve beyaz dengesi denemelerinde son deneme ölçüyü kötüleştirirse son hal değil en iyi hal geri yazılır; adımlar günlükte ("Ayar denemeleri", "Parade sabitleme", "Beyaz dengesi ölçümü").
- **Yorumlayıcı bağlama:** panel açılırken Claude kuruluysa Claude, yoksa ChatGPT ile giriş yapılmış Codex seçilir; ikisi de yoksa yapay zekâsız yerel yoruma sessizce düşmez, bağlama penceresi açılır. "Yorumlayan" satırındaki **Bağla** düğmesi aynı adımı sonra da çalıştırır (resmî kurulum komutu Terminal'de görünür biçimde çalışır). Pencere tek seferde açılır, üst üste basış ikinci pencere açmaz; giriş bitince panel kendiliğinden algılar. Codex girişi `codex login status`, `~/.codex/auth.json` ya da penceredeki **Zaten giriş yaptım** onayıyla (`codex_giris_onay.txt`) sayılır.
- **Kişisel ek looklar:** `85 Color Lab/ek_looklar.json` (`[{"id","ad","tarif","deger"}]`, deger: 3 × 141 sayı, 85 Look Seti ile aynı biçim) 85 Look Seti kategorisine eklenir. Program dosyası olmadığı için Güncelle bu dosyaya dokunmaz.

## 85 Look Seti
Stüdyo'da **MFY Special** grubunun içinde **85 Look Seti** sekmesi: 18 hazır look (Akşam Sofrası, Kış Sessizliği, Yaz Sokağı, Eski Mektup, Son Karar, Sabah Penceresi, Eski Albüm, Bahar Pikniği, Sonbahar Yürüyüşü, Zeytinlik, Çöl Vahası, Şeftali Bahçesi, Gül ve Zümrüt, Buz Mavisi, Pembe Şafak, Kül ve Ateş, Bakır ve Çelik, Kobalt Gece).
- Her look panelin kendi araçlarıyla kurulur (eğri, doygunluk, renk ayrımı, renk tonu; 05–08 node'ları). **LUT dosyası pakette yok**, yalnız araç değerleri var; Resolve'a LUT klasörü eklenmez.
- Önce **Rengi oluştur**'un ışık ve beyaz ayarı oturur, look onun üstüne biner. "Look gücü" kaydırıcısı (0–150) yoğunluğu ayarlar; varsayılan 100.
- Tarifler gerçek bir look'a yakın bir karşılık olacak şekilde uydurulmuştur, birebir kopya değildir. Ten ve parlak uç korumaları açık kalır. Kobalt Gece ve Pembe Şafak gibi stilize olanlarda ten biraz zayıf ya da kaymış görünebilir.

## Ayarların nerede
`~/Library/Application Support/85 Color Lab`: kendi stillerin, profillerin, zevk ayarların, API anahtarın burada durur. Güncellemeler bunlara dokunmaz. Program dosyasını elle değiştirirsen güncellemede eski halin `kullanici_yedek` klasörüne kopyalanır, resmi sürüm yüklenir.

## Güncelleme
Bir kez kurduktan sonra yeni sürümler kendiliğinden gelir:
- **Panel açılırken** yeni sürüme bakar. Varsa indirir, doğrular ve panel yeni sürümle açılır; panelin altındaki yazıda "güncellendi" notu görünür.
- **Panel açıkken** saatte bir yeniden bakar. Yeni sürüm indiyse başlıktaki düğme **● Güncelle** olur: paneli kapatıp açınca kurulur.
- Başlıktaki **Güncelle** düğmesi hemen bakar.

Kendi stillerine, profillerine ve ayarlarına dokunulmaz. Kaydı `guncelleme_kaydi.txt` dosyasında. Kapatmak için ayar klasöründeki `guncelleme.json` dosyasında `"acik": false` yap. Panel bu iş için yalnız GitHub'daki sürüm sayfasına bağlanır, hiçbir bilgi göndermez.

## Dürüst notlar: neyi neyle denedik
**Gerçek Resolve'da (Resolve Studio 21.1, Mac) denendi:** Rengi oluştur ve toplu uygulama (11 node'luk ağaç), Parade 1–1022 ölçümü, parçalı ışık (yüzsüz kliplerde ölçülen ve hesaplanan değişim uyuştu), Glow, Film Grain ve gürültü temizleme araçları, ek kameraların dönüşüm ölçümü (`kamera_ek.json`), klipler arası devamlılığın mekaniği (etkisi küçük çıktı, 2. iyileştirme denenmedi), **Geliştir (Otomatik, Panel karar versin)**: bir kopya klipte ışığı 3 adımda yükseltti ve deftere yazdı; **Puan / Rapor** penceresi: puan kaydı ve rapor zip'i (içinde ad, klasör yolu ya da kare yok).
**Gerçek Resolve'da DENENMEDİ:** 85 Look Seti (paketteki hali: LUT dosyasız, yalnız araç değerleriyle), Geliştir'in alan ve yön seçimleri ile ↶ Geri al'ı (yalnız Otomatik denendi; mantık sahte ölçümle test edildi: 14 + 5 test), Puan penceresindeki "Dosyayı Finder'da göster", Güncelle düğmesi ve kendiliğinden güncelleme (kurulum ikinci bir Mac'te 0.3.1 ile denendi), fotoğraf renklendirme, Sis (Haze) kaydırıcısı (efekt ölçüldü, panel arayüzü denenmedi), referans look önerileri ve sahne sınıfı (kapalı ya da yalnız öneri), 85 Tarzı ve Belgesel (ölçülmüş) profilleri, Windows (yok).
- **Resolve 20 (20.0 ve üstü, Studio):** panelin kullandığı bütün script çağrıları Resolve 20.0'ın resmî script belgesinde var. Panel `.drx` kayıtları yazarken çalışan sürümü okur ve 20'de şunları yapar: kaydın başlığına çalışan sürümü yazar (21 kayıtlarında `DbPrjVer="17"`, 20'de `15`), yalnız 21 kayıtlarında bulunan ek alanı yazmaz ve CST efektinin sürüm dizesini 20.1 ve öncesi için `1.3` yazar. **Sis (Cinematic Haze) Resolve 20.2 ile geldi:** 20.0 ve 20.1'de Sis kaydırıcısı kapalı kalır. Bunlar gerçek 20.x ve 21.x `.drx` dosyalarıyla karşılaştırılarak ve taklit testle (`testler/test_uyum20.py`) doğrulandı; **gerçek Resolve 20'de çalıştırılmadı**. 20'de ilk denemeyi kopya timeline'da yap; bir şey açılmazsa panelin kayıt metnini ve `hata.txt` dosyasını gönder. Resolve 20'de panelin ölçüm sayıları (CST ofsetleri, Parade ayarı) 21.1'de ölçüldü; panel her klipte Parade'i kendisi yeniden ölçer, yine de küçük kaymalar olabilir.
- **Güncelleme adresi yayında** (github.com/fatihyilmazm/85-color-lab › Releases). Güncelleme motoru ve açılıştaki sarmalayıcı eski bir sürümle Resolve olmadan ayrı bir klasörde denendi (indirme, özet doğrulama, kişisel dosyalara dokunmama). Resolve penceresindeki **Güncelle** düğmesi ve "güncellendi" notu gerçek Resolve'da henüz denenmedi. Elle zip almak istersen aynı `Kur.command` üstüne kurulur, ayarların silinmez.
- Bir pencere ya da düğme beklediğin gibi açılmazsa panelin altındaki kayıt metnini ve `~/Library/Application Support/85 Color Lab/hata.txt` dosyasını gönder.
- "MFY" look'ları (ticari bir LUT paketinden türediği için) pakete girmedi; stil listesinde o başlıklar boş görünebilir. Yalnız **85 Look Seti** sekmesi doludur: onun kaynağı bir LUT karışımıdır, LUT dosyası pakette yok, yalnız panelin araç değerlerine uydurulmuş tarifler var.
- Panel bir deneme sürümüdür: önemli bir işte **kopya timeline'da** dene, her klipte ↶ Geri al çalışır.

## Lisans
GPL-3.0 (bkz. `LICENSE`). "85 Color Lab" adı ve logo için `MARKA.md` (taslak).
Stil galerisinin örnek karesi "Tears of Steel" filmindendir: (CC) Blender Foundation | mango.blender.org, CC BY 3.0.
