# Week 1 (Part IV) — Karar Günlüğü: "Fikir Biriktirmekten" Otonom Sisteme (30 Kasım 2026)

> Bu dosya bir oturumda sorduğum soruların, verdiğimiz kararların ve kırılma noktalarının kaydıdır.
> Koordinat, aday kimliği ve grid hücre kodu içermez. İleride rehber (guide) olarak yayımlanacak.

Format: **Soru → Teşhis → Karar → Neden.** ⚡ işaretliler kırılma noktası.

---

## 1. "Nerelere bakalım, ihtimalimiz ne?"
- **Teşhis:** Uydu doğrulamasını geçen 6 aday triage'da 6/6 reddedilmişti. Sistem bilinen 6 yeri ipucu verilmeden tekrar bulmuştu (Yazıhöyük, Limnae, Tyana su kemeri, Kınık, Karahüyük, Aşlama), yani dedektör çalışıyordu; ama en çok araştırılmış çekirdek ovalar doymuş görünüyordu.
- ⚡ **Kırılma:** "Envanterde yok" (UNLISTED) ≠ "yeni keşif". Sistem sadece Wikidata/OSM/Vici'ye bakıyor; Türkiye Arkeolojik Yerleşmeleri (TAY) ve Kültür Envanteri çok daha dolu. 7 m'den yüksek "listede yok" höyükler büyük ihtimalle zaten tescilli.
- **Karar:** Gerçek şans 3.5–5 m'lik alçak, sürülmüş höyüklerde ve daha az araştırılmış kuzey Niğde ovasında. Kasım PU'ları yanmadan 289 PU ile 7 alçak rölyefli aday doğrulandı → 1 geçti, triage'da reddedildi. Bilinen Limnae yine kör bulundu.
- **Neden:** Yüzde uydurmak yerine projenin kendi baz oranına bakmak.

## 2. "Antigravity de bir yandan buluyor, üst üste yazmaz mı?"
- **Teşhis:** Aynı checkout'ta iki ajan aynı anda çalışıyordu; ortak dosyalar (grid durumu, triage kayıtları) bütün olarak yeniden yazılıyor ve aynı PU kotası paylaşılıyordu. Örtüşen bölgelerde aynı höyük iki kere satın alınabiliyordu.
- **Karar:** Her koşu kendi klasörüne + bir FINDINGS dosyasına yazar; ortak dosyaların tek sahibi olur.
- **Neden:** Sessiz veri kaybı, görünür bir hatadan daha tehlikelidir.

## 3. "Hangi uydular, hangi yapay zekâ, nasıl öğreniyor?"
- **Teşhis:** Sistemde ML yok: Gauss high-pass, z-skor, Canny + Hough, DEM kubbe geometrisi ve eşik vetoları.
- **Karar:** Bu bilinçli. Etiketli "kayıtsız Roma duvarı" verisi olmadan CNN ezber yapar; eşik kuralları ise her eleme için nedenini söyler. "Öğrenme" = benchmark'lar + insan triage'ı.

## 4. ⚡ "LLM'ler 'burada bir şey yok' diyebiliyor, benden iyi. Otomatik feed yapamaz mı?"
- ⚡ **Kırılma (baz oran yanılsaması):** Adayların neredeyse tamamı negatifken her resme "yok" diyen bir taş bile hiç hata yapmaz. LLM'in değeri tek soruyla ölçülür: gerçek bir yere "var" diyebiliyor mu?
- **Karar:** Sistemi kurmadan önce kör test (0 PU): 6 bilinen yer + 8 reddedilmiş aday, isimsiz ve karışık.
- **Sonuç:**

  | Model | Bilinen 6 yerden "var" | Reddedilmiş 8 adaydan "var" |
  |---|---|---|
  | Claude Opus 5.5 | 4/6 | 1/8 |
  | Claude Haiku 5.5 | 3/6 | 0/8 |
  | Gemini 3.1 Flash Lite | 5/6 | 5/8 (14 resmin 10'una "var") |

  Tüm modeller gömülü/silik yerleri (Faustinopolis, Amorium) kaçırdı; yakaladıklarının hepsi normal fotoğrafta da görünen kazılmış höyüklerdi. Gemini neredeyse her şeye evet dedi: her şeye "var" diyen taş da bilinen yerleri yakalar.
- **Karar:** API'de LLM yok. LLM'in silme yetkisi asla olmayacak. Pazar günleri bekleyenler ve reddedilenler oturumda Claude ile ikinci kez gözden geçirilir (ek maliyet yok).

## 5. "Public repoda Actions + LLM + Telegram planım"
- ⚡ **Kırılma (güvenlik açığı):** Gece batch'leri aday görüntülerini public repoya şifresiz koyuyordu. Üstüne "aday X = pozitif" yazan bir dosya commit'lemek, kaçak kazıcıya hangi görüntüyü arayacağını söylemek olurdu.
- **Kararlar:**
  - Tüm durum (kuyruk, kararlar, aday dosyaları) `COORD_SECRET` ile şifreli tutulur.
  - LLM'e ve Telegram'a link/koordinat değil, sadece panel görüntüsü ve anlamsız kimlik gider.
  - Telegram cevapları 24 saat saklanıyor → ayrı bir cevap toplayıcı cron.
  - Serbest metin yerine butonlar (✅ ❌ 🚩); butonların arkasında anlamsız kod.
  - Tarama cevap beklemez; cevapsız aday "bekliyor"da kalır, otomatik negatife düşmez.

## 6. "60 m birleştirme bulduğumuzun etrafını elemez mi?"
- **Teşhis:** Kural, aynı höyüğün örtüşen taramalarda iki kimlikle gelmesini önlemek içindi. Ama haklı bir risk vardı: reddedilen bir adayın yanındaki yeni aday gizlenebilirdi.
- **Karar:** Birleştirme sadece aynı DEM tepesi için (30 m). Yakındaki aday gizlenmez, "yakında reddedilen var" notuyla gösterilir.

## 7. "Buraya ML atamaz mıyız?"
- **Teşhis:** 14 red, 0 onaylı yeni bulgu → model eğitmek için çok az.
- ⚡ **Kırılma:** Envanterdeki höyükler büyük ve belirgin oldukları için kayıtlı. Onlarla eğitilen model "büyük höyük ara" demeyi öğrenir.
- **Karar:** Faz F'ye park. Pozitif örnek olarak sadece alçak (3–6 m) envanter höyükleri + bekleyenler kuyruğunda biriken kararlar. Emsal araştırılacak: Kuzey Mezopotamya'da bilinen höyüklerle eğitilmiş antropojenik toprak sınıflandırıcısı (Menze & Ur, 2012 — doğrulanacak).

## 8. ⚡ "Tamamen otomatik bir sistem istiyorum: aylarca tarasın, en sonunda 'buna bak' desin"
- **Teşhis:** Elimizde onaylı pozitif yokken sistem "olma ihtimali %80" diyemez; diyebileceği "bu ayın en güçlü adayı, şu kanıtlarla". Aylarca taramanın sonu sıfır bulgu da olabilir; sistem o durumda da değer üretmeli (taranmış alan, paleokanallar, elenme nedenleri).
- **Karar (mimari):** GitHub Actions tek yazıcı. Kampanya planlayıcı → DEM (0 PU) → ön eleme (0 PU) → uydu doğrulaması (yaz başı + sonbahar) → puanlama → kuyruk → haftalık Telegram nabzı / eşik geçilirse "BUNA BAK".
  - ✅ → dosya hazırlanır → yerelde son kontrol → ikinci ✅ → müzeye mail **taslağı**. Resmi bildirimi kullanıcı gönderir (2863 s. Kanun).
- **Fazlar:** Ö öncelik katmanı, A iskelet, B höyük hattı buluta, C sonbahar penceresi, D "buna bak" kapısı, E dosya ve mail taslağı, F öğrenme.

## 9. ⚡ "Zaten var olanları pozitif olarak kullanamaz mıyız?"
- **Karar:** Evet: TESS injection-recovery mantığı. Bilinen yerler cetvel olur.
  - Eşik en silik bilinen yere göre konur (Limnae 3.6–4.8 m), Kınık'a (21 m) göre değil.
  - Ayar Niğde'deki bilinen yerlerle, başarı ölçümü başka illerdeki yerlerle (sızıntı olmasın).
  - Sonuç cümlesi: "eşik X: bilinen yerlerin N'si geçiyor, ayda ~M yanlış alarm".
  - **Kanarya testi:** Sistem her ay bilinen yerleri yeniden tarar; Limnae'yi bulamazsa "kanarya öldü" alarmı.

## 10. "Sistemi yerleşim teorileriyle destekleyelim mi?"
- **Karar:** Evet, ama araştırma okunacak rapor değil, sayıya ve harita katmanına dönüşmeli (suya uzaklık, höyükler arası boşluk, Roma istasyon aralıkları, yeri bulunamamış istasyonlar).
- ⚡ **Kırılma (kendini doğrulayan kehanet):** Sistem sadece teorinin işaret ettiği yere bakarsa, oralarda bulur ve "teori doğruymuş" der. Kuraldan sapan bilinmeyenler hiç taranmaz.
- **Kurallar:** Öncelik katmanları sadece sıralar, asla elemez. PU bütçesinin %20'si kuraldan bağımsız hücrelere.
- Araştırma Gemini Deep Research ile yapılacak (4 prompt). Her kuralın kaynağı bağlanmadan önce doğrulanır.

## 11. ⚡ "Uydular max 5 cm deliyor, 4000 yıl öncesine bakmayalım mı?"
- ⚡ **Kırılma:** Optik uydular hiç delmez (0 cm); radar kuru toprakta birkaç cm. Sistem toprağın altını değil, altındakinin yüzeye bıraktığı izi görür:
  - ekin izi (buğday kökleri 1–1.5 m),
  - pulluğun çıkardığı toprak izi,
  - höyüğün kendisi, yani yerin üstündeki bir tepe.
- **Karar:** Derinliği yaş değil jeomorfoloji belirler. Sabit yüzeyde Tunç Çağı pulluk derinliğinde olabilir; dolan ovada Roma bile metrelerce altta kalabilir. Höyük aramaya devam; düz gömülü yerleşimler için "dolan ova" maskesi (sadece sıralar).

## 12. "Şanlıurfa'daki gizemli yerin yakınında yerleşim yok, uyduyla tarayan oldu mu?"
- **Düzeltme:** Şanlıurfa'daki Göbekli Tepe; Çatalhöyük Konya'da. "Yakında yerleşim yok" anlatısı eskidi: Taş Tepeler projesiyle aynı döneme ait bir düzineden fazla yer biliniyor. Çoğu uyduyla değil yüzey araştırması ve jeofizikle bulundu.
- **Karar:** Kampanya dışı → park listesi.

## 13. "Lidarla Maya keşfeden araştırmacıdan ders var mı?"
- **Dersler:** (1) Lidar = yüksek çözünürlüklü DEM; bizim darboğazımız 30 m GLO-30. (2) Başka amaçla toplanmış veriyi yeniden kullanmak. (3) Yerel rölyef gösterimi, kızılötesi panelden çok daha okunur. (4) Keşif sahada uzmanla tamamlanır.
- **Karar:** Daha ince DEM araştırması (TanDEM-X 12 m, Copernicus EEA-10, ulusal lidar) ve yerel rölyef paneli plana girdi; ücretsiz veri kaynakları 4. deep research promptuna eklendi.

## 14. ⚡ "Başlamadan son deep research sonucunu bekleyelim"
- **Karar:** Kod yok; 4 rapor bekleniyor:
  1. yerleşim kuralları,
  2. Roma yolları ve yeri bulunamamış istasyonlar,
  3. gömülme derinliği,
  4. ücretsiz yüksek çözünürlüklü veri.
  
  Raporlar `journal/research/` altına girecek. Not: Faz A (şifreli durum, kuyruk, Telegram nabzı, kanarya) araştırmadan bağımsız.

## 15. "Bor ovası makalesini doğrula"
- **Sonuç:** Makale gerçek (Quaternary Science Reviews 2026; 76 yer: 19 Erken Neolitik, 36 Geç Neolitik–Erken Kalkolitik, 21 Kalkolitik; ANN + GIS). Özetteki sayılar Gemini raporuyla tutuyor; "%35 uygunluk alanı" ve "1,090–1,100 m" tam metin açılmadığı için doğrulanmadı.
- **Fırsat:** İlk yazar Niğde Ömer Halisdemir Üniversitesi'nde → hem kalibrasyon verisi hem yerel uzman doğrulaması için temas noktası.

## 16. ⚡ "Bunu bilimsel bir çalışma gibi yapalım"
- **Karar:** `journal/research/` altında protokol (soru, hipotezler, sabit metrik tanımları, geçerlilik tehditleri) + yalnızca eklenen sonuç defteri.
- **Neden:** Metrikler sonuçtan önce tanımlanmazsa "başarı" sonradan bize göre yeniden tanımlanır.
- **İlk ölçüm:** 4,987 km² DEM ile tarandı; 170 aday → 83 S2 → 9 geçti → 0 onay. Bilinen höyük geri bulma 4/9 (%44).

## 17. ⚡ "Kaçan 5 höyüğü ölç" — dedektörün kendi önyargısı
- **Bulgu:** 3'ü engebeli arazide (tasarım dışı), Divarlı 0.09 m farkla, **Kızıl Höyük (5.4 m, düz ova) kubbe şekil filtresiyle elendi** — tam aradığımız sınıf. Ayrıca aday listesi kesimi (top_n = 60) Z07'de 37 adayı hiç göstermemişti.
- **Karar:** top_n kesimi kaldırılacak (DEM aşaması 0 PU; kesimin faydası yok).

## 18. ⚡ "Dış testi yap" — ön kayıt bizi aşırı uyumdan kurtardı
- **Tasarım:** Karar kuralı sonuçtan önce deftere yazıldı: geri bulma ≥ +10 puan ve aday artışı ≤ %50 → kabul; < +5 puan → red.
- **Sonuç:** 18 Niğde dışı hücrede gevşek ayar 11/27 → 12/27 (+3.7 puan), aday +%23 → **RED.** Niğde'deki +22 puan aşırı uyumdu.
- **Ders:** Üretim ayarı her yerde ~%40 yakalıyor; sorun eşik değil yapı (engebe, köy altı, 30 m çözünürlük). İyileştirme yolu: daha ince DEM, eğimi çıkarılmış rölyef, DEM dışı sinyal.

## 19. ⚡ Araştırma 2: çözünürlük duvarı
- **Bulgu:** 0.5–1 m duvarlar için ≤0.5 m görüntü gerekir; Sentinel-2 ancak >20–30 m yapıları görür. Çiftlik ve küçük yol istasyonu (150–600 m²) görünmez; 1–18 ha köyler görünür.
- **Karar (iş bölümü):** DEM → tarih öncesi höyükler; sonbahar toprak izi → Geç Roma/Bizans köyleri; tek bina/duvar → sadece CORONA ile insan gözü. Gece çizgi dedektörünün bütçesi sorgulanıyor.

## 20. "Itiner-e ve Peutinger'i doğrula"
- **Itiner-e:** Doğrulandı (Scientific Data 2025, CC BY 4.0, Zenodo). Bölge segmentleri henüz kontrol edilmedi.
- **Peutinger:** Gemini'nin rakamları doğru ama sırası yanlış (Tetra, Scolla ile Cibistra arasında). Tarsus kolu transkripsiyonda yok. Andaval–Tyana: Peutinger 27, Bordeaux 18, Antoninus 16 mil; gerçek ~17 mil → Peutinger'de kopya hatası. Scolla'nın konumu sadece bu tablodan geldiği için arama penceresi geniş tutulacak.
- **Ders:** Deep research'te rakamların doğru olması yetmiyor; yapı (sıra, yön) da kontrol edilmeli.

## 21. Araştırma 3: gömülme ve pencereler
- **Bulgu:** Dolan yelpazede düz yerler 1.5–8 m altında; stabil yüzeylerde (marn düzlüğü, teras) birikim ~0. Pulluk 20–30 cm. Duvar ekin izi 0.2–0.5 m, hendek ekin izi 0.5–1.5 m, toprak izi 0–0.3 m. Radar desimetreden derine inmiyor.
- **Çelişki:** Toprak izi ayları için Araştırma 2 "Temmuz–Ekim", Araştırma 3 "Kasım–Nisan" diyor; A3 ölçümümüzde Eylül–Kasım iyiydi.
- **Karar:** Pencereyi literatür değil, A3 üzerinde ön kayıtlı test belirleyecek. Radar park.

## 22. ⚡ Araştırma 4: ince DEM kapalı, CORONA ve GÖKTÜRK-2 açık
- **Bulgu:** 2–3 m'lik höyük için ≤10–12 m DEM gerekiyor; TanDEM-X 12 m, EEA-10 ve HGM vatandaş bilimcisine kapalı veya ücretli. Ölçtüğümüz %41 geri bulma bu sınırın sonucu.
- **Doğrulama:** CORONA Atlas lisansı CC BY-SA 4.0 (Gemini "public domain" demişti; atlas için yanlış). GÖKTÜRK-2 2.5 m görüntüleri e-Devlet ile ücretsiz; kullanım koşulları henüz okunmadı.
- **Karar:** (1) Her adaya otomatik CORONA 1968 kesiti. (2) NASADEM−GLO-30 farkıyla 2000 sonrası düzleştirilmiş höyükler (0 PU). (3) GÖKTÜRK-2 koşulları okunduktan sonra elle. (4) İnce DEM için üniversite ortaklığı resmi plan adımı.

## 23. ⚡ Dört araştırma bitti — plan güncellendi
- **Sıra (kullanıcı kararı):** Araştırmalar → otomasyon → tarama.
- **Güncellenen plan:** bkz. `journal/research/05_plan_v2.md`.

## 24. ⚡ Gemini hakem değerlendirmesi: "önce sinyal, sonra altyapı"
- **Ne oldu:** Plan v2 bağlamıyla Gemini'ye hakem olarak soruldu. 14 iddianın 12'si kabul, 1'i test, NASADEM farkı plandan çıktı.
- **En önemli düzeltmeler:** Hat A kapatılır; eşik "en silik yere çapa" yerine sabit yanlış-alarm bütçesinde geri bulma; Faz C ayrık pencereler + ≥25 kazılmamış bilinen yer; kazılı yerler ayar setinden çıkar; düz yerleşim için yüzey durumuna koşullu analiz.
- **Doğrulanan yeni yol:** AWS `sentinel-cogs` (hesapsız, PU'suz Sentinel-2 L2A) + Earth Search STAC; GEE Community 150 EECU-saat/ay.
- **Ayrıntı:** `journal/research/07_gemini_review_verdicts.md`. Sıra kararı kullanıcıda.

## 25. ⚡ "Ne gerekirse yap" — sıra değişti: önce sinyal
- **Karar (kullanıcı yetkisiyle):** Plan v3 (`journal/research/08_plan_v3.md`). Gece çizgi taraması GitHub'da durduruldu (`gh workflow disable`, geri alınabilir). Bor ovası yazarına mail taslağı hazırlandı (gönderen kullanıcı). Sıradaki iş: PU'suz, ön kayıtlı sinyal deneyi (S1).

## 26. ⚡ Deney S1: ilk pozitif sinyal (ve Gemini'nin bir önerisi reddedildi)
- **Sonuç:** Ağustos–Eylül, tüm sahnelerin medyanı, kazılmamış bilinen höyükleri arka plandan ayırıyor (AUC 0.745, %95 GA 0.63–0.85). DEM ile birleşince bilinen höyüklerin 13/25'i (%52) yakalanıyor; spektral, DEM'in kaçırdığı 16 höyükten 4'ünü buluyor.
- **Reddedilen:** "Sadece çıplak toprak pikselleri" kompoziti her pencerede daha kötü. Kış penceresi çalışmıyor.
- **Karar:** Höyük doğrulama penceresi 1 Ağustos – 30 Eylül olacak; veri AWS'den, 0 PU. Sıradaki adım DEM ∪ spektral aday üretimi ve sabit yanlış-alarm bütçesiyle kalibrasyon.

## 27. ⚡ Deney S2: spektral sinyal alan taramasında çöktü
- **Sonuç:** 5 dış hücrede, 100 km²'de 2 aday bütçesinde DEM-tek 15'te 5 höyük buldu; spektral-tek 0; birleşim 3. Ön kayıt kuralına göre spektral kol aday üretiminden **reddedildi**.
- **Neden:** S1'de höyükler rastgele tarla noktalarına karşı ayrılıyordu (AUC 0.745). Alan taramasında rakip, hücredeki en güçlü anomaliler; höyükler 600–1,150 tepe arasında 45. ile 986. sıra arasında kaldı.
- **Ders:** Bir dedektörü, gerçek kullanımdaki rakip dağılımına karşı test etmeden "çalışıyor" demek baz oran yanılsamasıdır. S1 tek başına yanıltıcıydı; S2 olmasaydı yanlış hat otomatikleşirdi.
- **Karar:** Aday üretimi DEM'de kalır. Sıradaki aday hipotez: spektral skorla DEM adaylarını yeniden sıralamak (S3).

## 28. Deney S3: yeniden sıralama belirsiz — darboğaz aday üretiminde
- **Sonuç:** Spektral skorla yeniden sıralama 4 → 5 (kural +2 istiyordu), sıra medyanı kötüleşti → kabul edilmedi.
- **Asıl bulgu:** 25 alanda DEM listesinde yer alan bilinen höyük sadece 5. Sıralama değil, aday üretimi darboğaz.
- **Karar:** Plan v3 adım 2'ye geç: FABDEM testi, ova kenarı (eğim çıkarılmış rölyef) modu, jeoloji maskesi, triage'a CORONA. Hepsi ön kayıtlı.

## 29. Deney S5: ova kenarı modu reddedildi — 30 m tavanı
- **Sonuç:** Dış 18 hücrede eğim çıkarılmış rölyef geri bulmayı 8 → 8 bıraktı, aday sayısını %68 artırdı → red.
- **Birikmiş ders:** Eşik (dış test), sıralama (S3) ve ova seviyesi (S5) denemelerinin hiçbiri 30 m DEM'in ~%40 tavanını aşamadı. Kalan kollar: farklı yükseklik verisi (FABDEM, ince DEM) veya CORONA ile insan gözü.

## 30. Deney S4: FABDEM reddedildi, ama yeni bir ipucu verdi
- **Veri:** Resmi Bristol paketinden sadece 8 karo (178 MB / 1.62 GB) HTTP parça okumasıyla çekildi.
- **Sonuç:** Dış 18 hücrede geri bulma 8 → 5, aday −%71 → kural gereği red. Ağaç/bina temizleme bazı höyükleri de düzleştiriyor.
- **İpucu:** Aday başına bilinen höyük oranı ~2.2 kat arttı. "GLO-30 ∩ FABDEM" kesişimini sabit bütçede test etmek (S6) ön kayıtla yapılacak; şimdilik üretimde değişiklik yok.

## 31. Deney S6: FABDEM kesişim filtresi de reddedildi
- **Sonuç:** Sabit bütçede GLO-30 tek başına 7, GLO-30 ∩ FABDEM 5 höyük → red. FABDEM üretime girmiyor.
- **Ders:** S4'teki "2.2 kat zenginleşme" ipucu, doğru ölçütle (sabit bütçede geri bulma) test edilince tutmadı. Sonuca bakıp üretilen hipotezi ayrıca test etmek bu yüzden şart.

## 32. CORONA triage'da: tek tuşla adayın 1968 görüntüsü
- **Yapılan:** `c` tuşu artık CORONA Atlas'ı adayın tam üstünde açıyor (atlasın kendi `#center=x,y&zoom=z` adres biçimi, Web Mercator). Eskiden ana sayfa açılıyor, koordinat elle aranıyordu.
- **Yapılmayan ve neden:** Görüntüyü triage ekranına otomatik gömmek. Atlas çerçeve bazlı bir GeoServer kullanıyor; çerçevelerin kapsama kutuları servis tanımında güvenilir değil ve konum araması belgelenmemiş iç uç noktalarla yapılıyor. Belgelenmemiş bir API'yi kazımak yerine insan gözü + tek tuş seçildi.
- **Test:** Web Mercator dönüşümü için birim testi; uçtan uca triage testi yeni adrese güncellendi.

---

## Park listesi
- Aksaray / Nevşehir / Kayseri / Konya / Ankara kampanyaları (Niğde hücreleri kapanmadan açılmıyor)
- V7 blob dedektörü (offline prototip negatifti)
- Google görüntülerini otomatik çekmek (kullanım şartları)
- API'de LLM ile otomatik eleme
- Şanlıurfa / Taş Tepeler
- Radar (Sentinel-1, NISAR, ALOS-2), PRISMA, EnMAP, ECOSTRESS
- ML sıralayıcı (Faz F) — etiket birikene kadar

## Ölçümler (bu oturumdan)
- 289 PU: 7 alçak rölyefli aday → 1 geçti → triage'da reddedildi; Limnae kör bulundu.
- LLM kör testi: tablo yukarıda (madde 4).
- Test paketi: 61/61.
