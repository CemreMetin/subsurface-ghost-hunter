# Sonuç Defteri (Results Ledger)

Kurallar: her ölçüm tarihiyle eklenir, eski satırlar silinmez; düzeltme yeni satır olarak yazılır.
Koordinat ve aday kimliği–konum eşlemesi yok. Tanımlar: [00_protocol.md §6](00_protocol.md).
"ölçüldü" = dosyadan hesaplandı; "tahmin" = birim maliyetten türetildi.

---

## 2026-11-30 — İlk durum ölçümü (Kampanya 1, Niğde)

### A. Höyük hunisi (Hat B, V8.1) — bölge bazında (ölçüldü)
| Bölge | Alan km² | DEM adayı | Bilinen (envanter) | 0 PU veto | S2 kontrol | S2 veto | Geçen | Triage red |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Z01 | 253 | 18 | 1 | 12 | 6 | 5 | 0 | 0 |
| Z02 | 272 | 27 | 1 | 3 | 23 | 20 | 3 | 3 |
| Z03 | 530 | 7 | 1 | 1 | 5 | 3 | 2 | 2 |
| Z04 | 673 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Z05 | 299 | 2 | 0 | 0 | 2 | 2 | 0 | 0 |
| Z06 | 341 | 12 | 0 | 0 | 12 | 11 | 1 | 1 |
| Z07 | 1,891 | 60 | 2 | 9 | 7 | 6 | 1 | 1 |
| Z08 | 418 | 8 | 0 | 4 | 4 | 4 | 0 | 0 |
| Z14-batı | 425 | 4 | 1 | 1 | 2 | 2 | 0 | 0 |
| Z14-doğu | 425 | 32 | 1 | 9 | 22 | 20 | 2 | 2 |
| **Toplam** | **4,987 (birleşim)** | **170** | **7 kayıt / 6 yer** | **39** | **83** | **73** | **9** | **9** |

Notlar: Z07'de 49 aday henüz S2'ye gönderilmedi (Z07'nin 7 m altı ikinci koşusunda 14'ü NOT_CHECKED).
Z14-doğu'nun S2 koşusu paralel çalışan ikinci ajan (Antigravity) tarafından yapıldı. Bölge alanlarının toplamı
5,538 km²; örtüşmeler çıkınca birleşim 4,987 km².

### B. Temel oranlar (ölçüldü)
| Metrik | Değer |
|---|---|
| DEM ile taranan alan | 4,987 km² |
| Envanteri görmeden yeniden bulunan bilinen yer | 6 (Yazıhöyük, Limnae, Tyana Su Kemeri, Kınık Höyük, Karahüyük, Aşlama Höyüğü) |
| **Bilinen höyük geri bulma** (envanterde "höyük/hüyük" adlı yerler, 300 m) | **4 / 9 = %44** · kaçanlar: Bekçitepe, Divarlı, Köşk, Kızıl, Tepebağları Höyük |
| S2 vetosundan geçme oranı | 9 / 83 = %11 |
| Triage kesinliği | 0 / 9 (9'u da reddedildi) |
| Yanlış alarm (geçip reddedilen) | 0.18 / 100 km² |
| Onaylanan yeni yer | 0 |

Yorum: Kaçan 5 höyüğün neden kaçtığı ölçülmedi (olası nedenler: rölyef < 3.5 m, köy altında,
aday listesi kesme sınırı, envanter konum hatası). Bu, bir sonraki ölçümün konusu.

Düzeltme: Önceki notlarda "Zencirli Höyük kör bulundu" yazıyordu. Bölge raporlarında bu ad yok; doğru liste yukarıdaki 6 yer.

### C. Çizgi dedektörü (Hat A, gece) (ölçüldü)
| Metrik | Değer |
|---|---|
| İşlenen karo (imleç) | 48 × 4 km² = 192 km² |
| run_log'daki 3 koşu (24 karo) | 6 aday; vetoların %92'si SURFACE_VISIBLE (284 / 309) |
| Triage | 4 red, 0 onay |
| Yan ürün | 88 paleokanal, 328 yazın kurumayan nem noktası kaydı |

### D. Maliyet
| Kalem | PU | Tür |
|---|---:|---|
| A3 pozitif kontrol önbelleği (10 yer × 3 mevsim × 12 bant) | 2,824 | ölçüldü (journal Part III) |
| Höyük S2 doğrulaması (83 aday) | ≈ 3,400–3,650 | tahmin (ölçülen 41.3 PU/aday, Z07) |
| Gece çizgi taraması (48 karo) | ≈ 2,100 | tahmin (~44 PU/karo) |

### E. LLM kör testi (ölçüldü) — ayrıntı: `data/benchmark_cache/llm_blind/` (yerel)
14 isimsiz panel: 6 bilinen yer, 8 reddedilmiş aday.
| Model | Bilinen yere "var" | Reddedilmişe "var" |
|---|---|---|
| Claude Opus 5.5 | 4/6 | 1/8 |
| Claude Haiku 5.5 | 3/6 | 0/8 |
| Gemini 3.1 Flash Lite | 5/6 | 5/8 |
Tüm modeller Faustinopolis ve Amorium'u kaçırdı. Sonuç: API'de LLM yok, silme yetkisi yok.

### F. A3 gerçek yer benchmark'ı (journal Part III'ten)
- V6 çizgi dedektörü: 30 yer-mevsimin 1'inde tespit.
- En iyi pencere `spring_late`; en güçlü kontrastlar: Kültepe NDVI z = −2.53, Kınık TCB z = −2.24 (5/5 yıl kalıcı).
- Faustinopolis ve Amorium sinyali `autumn_soil` penceresinde.

### G. Açık ölçümler (sıradaki)
1. Kaçan 5 bilinen höyüğün nedeni (DEM rölyefi, yerleşim altı, liste kesimi).
2. Eşik kalibrasyonu: bilinen yerler + reddedilenler + rastgele tarlalar → "eşik X: N yer geçer, M yanlış alarm".
3. Z07'de bekleyen 49 adayın S2 doğrulaması (≈ 2,000 PU).
4. Sonbahar penceresinin A3'te Faustinopolis/Amorium'u yakalayıp yakalamadığı.

---

## 2026-11-30 — Kaçan bilinen höyüklerin teşhisi (ölçüldü, 0 PU)

Yöntem: Her envanter höyüğü için GLO-30 üzerinde (a) ham yerel rölyef = 150 m içindeki en yüksek nokta − 400–800 m
halkasının medyanı, (b) gevşek ayarlı bulucu (tüm filtreler kapalı), (c) üretim ayarlı bulucu (aday listesi kesimi
olmadan) çalıştırıldı. Kapsam: kaçan 5 + referans olarak bulunan 4.

| Höyük | Ham rölyef | Halka SD | Gevşek bulucu | Elendiği filtre | Sınıf |
|---|---:|---:|---|---|---|
| Bekçitepe | 13.6 m | 27.0 m | aday yok | Düz ova değil | Arazi kapsam dışı |
| Köşk | 8.9–9.5 m | 17.6 m | h 16.4, plain_sd 10.3 | plain_sd > 3.0 | Arazi kapsam dışı |
| Tepebağları | 15.6 m | 8.4 m | h 17.9, plain_sd 5.3, eğim 18.7° | plain_sd > 3.5, eğim > 18.5° | Arazi kapsam dışı |
| Divarlı | 12.7 m | 6.4 m | h 13.0, plain_sd 3.59 | plain_sd > 3.5 (kıl payı) | Eşik sınırı |
| **Kızıl** | **5.4 m** | **2.8 m** | **h 5.6, plain_sd 1.8, fill 0.048** | **fill_ratio < 0.08** | **Şekil filtresi alçak höyüğü öldürdü** |
| Aşlama · Karahüyük · Kınık · Yazıhöyük | 10.9–21.4 m | 0.9–6.0 m | — | geçti | Bulundu |

Bulgular:
1. **Kaçanların 3'ü engebeli arazide** (halka SD 6–27 m). "Düz ova höyüğü" bulucusunun tasarım dışı bıraktığı
   sınıf: ova kenarı, yelpaze yamacı, köy içi. Düzeltme yolu: halka SD yerine eğimi çıkarılmış yerel yüzey (düzlem uydurma).
2. **Kızıl Höyük (5.4 m, düz ova) tam hedef sınıfımız ve `min_fill_ratio = 0.08` tarafından elendi.** Kınık'ın
   envanterdeki ikinci noktası da aynı şekilde (h 5.4 m, fill 0.062) elenirdi. Alçak höyüklerin 30 m DEM'deki kubbe
   doluluğu düşük çıkıyor → bu filtre aradığımız sınıfa karşı sistematik önyargılı.
3. **Divarlı 0.09 m farkla elendi** (plain_sd 3.59 vs 3.5).
4. **Aday listesi kesimi (top_n = 60) Z07'de 37 adayı hiç göstermedi.** Kesim olmadan Z07'de 97 aday var.
   Kesilenler en düşük belirginlikli olanlar, yani muhtemelen en silik adaylar.

Gevşetme maliyeti (DEM aşaması, 7 bölge, kesim yok):
| Ayar | Aday sayısı |
|---|---:|
| Üretim (fill ≥ 0.08, plain_sd bölge sınırı) | 171 |
| Gevşek (fill ≥ 0.04, plain_sd +0.5 m) | 240 (+%40) |
Gevşek ayar bu 9 höyükten Kızıl ve Divarlı'yı ekler → 6/9 = %67. Ek 69 adayın 0 PU vetolarından sonra yaklaşık
yarısı S2'ye gider (tahmin ≈ 1,400 PU).

Uyarı (sızıntı): Bu eşikler aynı 9 höyüğe bakılarak bulundu. Yeni eşiğin gerçek kazancı başka bir bölgedeki bilinen
höyüklerle ölçülmeden üretime alınmaz (Protokol §7).

Sonraki ölçümler:
- `top_n` kesimini kaldırıp sıralamayı S2 bütçesine bırakmak (DEM aşaması 0 PU olduğu için kesim gereksiz).
- `min_fill_ratio` 0.04 ve plain_sd +0.5 için dış-bölge testi (Aksaray/Konya envanter höyükleri).
- Engebeli arazi için düzlem-uydurmalı rölyef modu (Bekçitepe, Köşk, Tepebağları test seti).

---

## 2026-11-30 — Dış-bölge testi: ÖN KAYIT (sonuçtan önce yazıldı)

Soru: Niğde'deki 9 höyüğe bakılarak bulunan gevşek DEM ayarı (fill ≥ 0.04, plain_sd sınırı +0.5 m) başka bölgelerde de
bilinen höyükleri daha iyi yakalıyor mu, ve bedeli ne?

Test bölgeleri (Niğde dışı, hiç ayar yapılmamış): Aksaray ovası 2 hücre, Konya Çumra–Karapınar batısı 2 hücre,
Kayseri Kültepe kuzeyi 1 hücre. plain_sd sınırı: üretim 3.0 m, gevşek 3.5 m. Diğerleri üretimle aynı
(h 3.5–25 m, eğim ≤ 18.5°, dome ≥ 6 px, uzama ≤ 2.5, aday kesimi yok).

Pozitifler: Bölgelerde OSM/Wikidata/Vici envanterinde adı höyük/hüyük/tell olan yerler (konum tekilleştirilmiş, 300 m).

Karar kuralı (önceden):
- Gevşek ayar **kabul** edilir: geri bulma en az +10 puan artarsa VE aday sayısı artışı %50'yi geçmezse.
- Geri bulma artışı < 5 puan ise **red**; arada kalırsa "belirsiz", daha büyük örneklem gerekir.
- Envanter konum hataları nedeniyle mutlak geri bulma oranı değil, iki ayar arasındaki **fark** değerlendirilir.

Ara sonuç (ilk 5 hücre): 12 pozitif; üretim 7/12, gevşek 8/12 (+8 puan); aday 306 → 361 (+%18).
Kurala göre **belirsiz** → aynı tanım ve aynı kuralla örneklem büyütülüyor (ek hücreler: AKS-B2, AKS-B3, AKS-D2,
KON-E4, KON-H5, KON-I5, KON-J5, NEV-B4, NEV-C4, KAY-B3, KAY-B4, KAY-C4, KAY-D2). Vici servisi bu koşuda HTTP hatası verdi;
pozitifler sadece OSM + Wikidata.

### Dış-bölge testi: SONUÇ (18 hücre, Niğde dışı, 0 PU)
| | Üretim (fill ≥ 0.08, sd ≤ 3.0) | Gevşek (fill ≥ 0.04, sd ≤ 3.5) |
|---|---:|---:|
| Bilinen höyük geri bulma | 11 / 27 = %41 | 12 / 27 = %44 |
| DEM adayı | 695 | 854 (+%23) |
Gevşek ayarın kazandırdığı tek yer: Kuru Höyük (Aksaray). Kaybettirdiği: yok.

**Karar: RED** (ön kayıt kuralı: geri bulma artışı +3.7 puan < 5 puan). Niğde'de görülen +22 puanlık kazanç
(Kızıl, Divarlı) aşırı uyumdu: aynı höyüklere bakılarak ayarlanmıştı. Üretim eşikleri değişmiyor.

Yan bulgu: Üretim ayarının geri bulması Niğde'de %44, dış bölgelerde %41. Yani DEM bulucusu adı höyük olan kayıtlı
yerlerin ~10'da 4'ünü yakalıyor ve bunu eşik oynatarak düzeltemiyoruz. Kaçışın asıl nedeni yapısal:
engebeli/ova kenarı arazi, köy altı, 30 m çözünürlük. Bir sonraki iyileştirme eşikte değil, (1) daha ince DEM
(Araştırma 4), (2) eğimi çıkarılmış yerel yüzey modu, (3) DEM dışı sinyal (sonbahar toprak izi) kolunda.

Geçerlilik notları: Pozitifler ada dayalı; OSM'de "Höyük" adlı köy/mahalle kayıtları pozitif sayılmış olabilir
(geri bulmayı düşük gösterir; iki ayar arasındaki farkı etkilemez). Vici bu koşuda erişilemedi. 18 hücrenin 6'sında pozitif yok.
Ham sonuç: `data/benchmark_cache/outside_test/result.json` (yerel).

Ek ölçüm (eşikten bağımsız, kabul): `top_n = 60` aday kesimi DEM aşamasında kaldırılmalı. Z07'de 37 adayı
gizliyordu; DEM aşaması PU harcamadığı için kesimin faydası yok. (Kod değişikliği Faz B'de.)

---

## 2026-11-30 — Deney S1: Çıplak toprak koşullu Sentinel-2 sinyali — ÖN KAYIT (sonuçtan önce yazıldı)

**Soru:** Sentinel-2'de yalnızca çıplak toprak piksellerinden yapılan kompozit, kazılmamış bilinen höyükleri tarım arka
planından ayırıyor mu? Hangi ayrık mevsim penceresinde en iyi? Tüm sahnelerin medyanından (mevcut yöntem) iyi mi?
Özellikle DEM'in kaçırdığı bilinen höyüklerde sinyal var mı?

**Veri:** AWS `sentinel-cogs` (Sentinel-2 L2A COG, hesapsız, 0 PU), Earth Search STAC. Yıllar 2023–2025.
Pencere başına yıl başına en az bulutlu 3 sahne (sahne bulutu < %40).

**Ayrık pencereler (pre-registered):**
- W1 Ekin: 1 Mayıs – 30 Haziran
- W2 Hasat sonrası kuru: 1 Ağustos – 30 Eylül
- W3 Sürüm + ilk yağmur: 15 Ekim – 30 Kasım
- W4 Kış: 15 Aralık – 28 Şubat (Ara bir önceki yıl)

**Kompozitler:** (a) TÜM: SCL ∈ {4, 5} piksellerin medyanı; (b) ÇIPLAK: aynı + NDVI < 0.25 piksellerin medyanı.

**Pozitifler:** Niğde ve 18 dış hücrenin envanterinde (OSM + Wikidata) adı höyük/hüyük/tell olan yerler, 300 m tekilleştirme.
Çıkarılanlar (önceden): kazılmış/kazı alanı olanlar — Acemhöyük, Boncuklu Höyük, Köşk Höyük, Kınık Höyük, Çatalhöyük
(doğu/batı), Türkmen-Karahöyük; yer adı olabilecek genel adlar — "Höyük", "Höyüklü", "Hüyük Tren İstasyonu".
Her yere aynı filtre: WorldCover çekirdekte yapı ≥ 0.2 ise çıkar.

**Arka plan (negatif):** Aynı hücrelerde rastgele noktalar; WorldCover tarım/otlak (30, 40) çekirdekte ≥ 0.6, yapı < 0.2,
herhangi bir envanter kaydına ≥ 1.5 km. Pozitif başına 3 nokta (tohum 2863).

**Skor (önceden tanımlı yön):** Çekirdek r ≤ 100 m, halka 250–600 m; `ring_z` (medyan/MAD).
`skor = (z_BSI − z_NDMI) / 2` → höyük/antropojenik toprak = daha çıplak ve daha kuru = pozitif.

**Uç noktalar:**
- Birincil: Her (pencere × kompozit) için AUC (pozitif vs arka plan); 1000 bootstrap ile %95 GA.
- İkincil: Arka plandaki %5 yanlış alarm eşiğinde geri bulma (Recall@FPR5); DEM'in kaçırdığı bilinen höyük alt kümesinde aynı.

**Karar kuralı:**
- Bir (pencere × kompozit) **çalışıyor** sayılır: AUC ≥ 0.70 VE GA alt sınırı > 0.60.
- ÇIPLAK kompozit TÜM'den **iyi** sayılır: aynı pencerede AUC farkı ≥ 0.05.
- Hiçbiri çalışmazsa: düz yerleşim kolu için Sentinel-2 spektral yaklaşım negatif sonuç olarak kaydedilir; CORONA/insan koluna geçilir.

### Deney S1: SONUÇ (96 yer: 25 kazılmamış bilinen höyük, 71 arka plan; 0 PU; her pencerede yer başına 9 sahne)
| Pencere × kompozit | AUC [%95 GA] | Recall@FPR5 | DEM'in kaçırdıklarında (16) |
|---|---|---:|---:|
| W1 Ekin (May–Haz) · tüm | 0.731 [0.614, 0.838] | 0.24 | 0.12 |
| W1 Ekin · çıplak | 0.512 [0.361, 0.670] | 0.22 | 0.14 |
| **W2 Kuru (Ağu–Eyl) · tüm** | **0.745 [0.626, 0.849]** | **0.40** | **0.25** |
| W2 Kuru · çıplak | 0.623 [0.490, 0.762] | 0.24 | 0.19 |
| W3 Sürüm (Eki–Kas) · tüm | 0.685 [0.541, 0.810] | 0.32 | 0.19 |
| W3 Sürüm · çıplak | 0.656 [0.527, 0.782] | 0.28 | 0.19 |
| W4 Kış (Ara–Şub) · tüm | 0.468 [0.326, 0.606] | 0.12 | 0.06 |
| W4 Kış · çıplak | 0.465 [0.328, 0.604] | 0.12 | 0.07 |

**Kararlar (ön kayıt kuralına göre):**
1. **Çalışan:** W2 Kuru · tüm (AUC 0.745, GA alt 0.626) ve W1 Ekin · tüm (0.731, GA alt 0.614). En iyisi **W2 (1 Ağustos – 30 Eylül)**.
2. **ÇIPLAK kompozit TÜM'den iyi değil** — her pencerede daha kötü (W1'de −0.22). Hipotez (yüzey durumuna koşullu
   kompozit) bu hedef sınıfta **reddedildi**. Olası açıklama: höyük sinyali, ekili tarla ile ekilmeyen/seyrek bitkili
   höyük yüzeyi arasındaki kontrasttan geliyor; sadece çıplak pikselleri tutmak bu kontrastı siliyor ve piksel sayısını düşürüyor.
3. **Kış penceresi çalışmıyor** (AUC < 0.5; büyük olasılıkla kar ve ıslak toprak).
4. **DEM + spektral birleşimi:** W2'de %5 yanlış alarm eşiğinde spektral 10/25, DEM 9/25, **birleşim 13/25 (%52)**.
   Spektral, DEM'in kaçırdığı 16 höyükten 4'ünü yakalıyor. W1 ile birleşim 11/25.

**Ön kayıttan sapmalar (dürüstlük notu):** Arka plan "aynı hücrelerde" yerine her pozitifin 5 km çevresinde örneklendi
(daha sıkı eşleşmiş tasarım). Bazı sahnelerde mavi bant yansıması ~0 çıktı (L2A ofset/atmosfer düzeltmesi); pozitif ve
arka plana aynı işlem uygulandığı için karşılaştırmayı bozmaz, ama BSI mutlak değerleri güvenilir değil.
Kazılmamış pozitiflerin bir kısmı hâlâ büyük ve belirgin höyükler olabilir; 25 örnek küçük, GA'lar geniş.

**Üretime etkisi:** Mevcut gece penceresi (8 Haziran – 12 Temmuz) iki çalışan pencerenin arasında kalıyor. Höyük
doğrulaması için pencere **1 Ağustos – 30 Eylül, tüm sahne medyanı** olarak değişecek; AWS COG ile 0 PU.
Sıradaki: DEM ∪ spektral aday üretimi + sabit yanlış-alarm bütçesinde kalibrasyon (Plan v3 adım 2–3).

---

## 2026-11-30 — Deney S2: DEM ∪ spektral aday üretici, sabit triage bütçesinde — ÖN KAYIT

**Soru:** Bir hücrede, haftalık bakılabilecek aday sayısı sabitken, DEM + Ağustos–Eylül spektral birleşimi bilinen
höyükleri DEM'den tek başına daha fazla yakalıyor mu?

**Hücreler (hepsi Niğde dışı, hiçbir eşik bu hücrelerde ayarlanmadı):** AKS-B2, AKS-C3, AKS-D2, KON-F5, KAY-D2.
**Pozitifler:** S1 ile aynı tanım ve aynı çıkarma listesi (kazılmış + genel adlar + yapı ≥ 0.2), hücre içinde.
**Eşik:** Bilinen yerlerle **ayarlanmaz**; sadece bütçeyle belirlenir (sızıntı yok).

**Aday üretimi:**
- DEM: üretim ayarı (h ≥ 3.5 m, plain_sd ≤ 3.0, kesim yok), sıralama `prominence_z`.
- Spektral: Ağustos–Eylül 2023–2025, yer başına en az bulutlu 3 sahne/yıl, tüm geçerli piksellerin (SCL 4, 5) medyanı,
  20 m ızgara. Her piksel için halka (250–600 m) ortalama/std'sine göre z (S1'deki medyan/MAD yerine hızlı yaklaşım),
  çekirdek 100 m ortalaması; `skor = (z_BSI − z_NDMI)/2`. Yerel maksimumlar, 450 m ayrım; WorldCover yapı ≥ 0.2 olanlar atılır.
- Birleşim: Bütçe K = b × alan/100 km². K/2 DEM'den (en yüksek belirginlik), K/2 spektralden (en yüksek skor);
  300 m içindeki tekrarlar birleşir, boşalan yer sıradaki adayla doldurulur.

**Uç noktalar:** Bütçe b ∈ {1, 2, 5} aday/100 km². Birincil: **b = 2**'de geri bulma (300 m), BİRLEŞİM vs DEM-TEK
(DEM'den K aday). İkincil: b = 1 ve 5, spektral-tek.
**Karar kuralı:** BİRLEŞİM, DEM-TEK'ten en az 3 bilinen höyük fazla yakalarsa (b = 2) → üretime alınır.
Fark 0–2 ise belirsiz, ≤ 0 ise spektral kol aday üretimi için reddedilir (sadece doğrulamada kalır).

### Deney S2: SONUÇ (5 Niğde dışı hücre, 3,353 km², 15 kazılmamış bilinen höyük, 0 PU, 13 dk)
| Bütçe (aday/100 km²) | K toplam | DEM-tek | Spektral-tek | Birleşim |
|---|---:|---:|---:|---:|
| 1 | 33 | 2 | 0 | 2 |
| **2** | **67** | **5** | **0** | **3** |
| 5 | 164 | 6 | 0 | 5 |

**Karar (ön kayıt kuralına göre): RED.** b = 2'de birleşim − DEM = −2 ≤ 0 → spektral kol **aday üretimi için reddedildi**;
sadece doğrulamada kalır. Spektral-tek hiçbir bütçede tek bir bilinen höyük bulamadı.

**Teşhis (ek ölçüm):** Bilinen höyüklerin spektral tepe listesindeki sıraları: AKS-B2 [213, 150]/615, AKS-C3
[553, 238, 556, 150, 343]/768, AKS-D2 [576, 598]/735, KON-F5 [986, 879]/1147, KAY-D2 [672, 45, 704, 495]/790.
En iyisi 45. sıra; bütçe hücre başına 12–19 aday.

**Ders (önemli):** S1'deki AUC 0.745, bilinen höyükleri *rastgele tarla noktalarına* karşı ölçtü. Alan taramasında ise
rakip rastgele tarla değil, hücredeki **en güçlü anomaliler** (WorldCover'ın kaçırdığı yapılar, ocaklar, harmanlar,
çıplak tepeler). Höyükler bu rakipler arasında ortalarda kalıyor. "Eşleşmiş testte ayırıyor" ≠ "alan taramasında üste çıkıyor";
bu, baz oran yanılsamasının ölçülmüş hali.

**Üretim etkisi:** Aday üretimi DEM ile kalır (b = 2'de 15'te 5 = %33). Spektral skor DEM adaylarını yeniden
sıralamak için kullanılabilir mi — ayrı bir hipotez (S3), henüz test edilmedi.

---

## 2026-11-30 — Deney S3: Spektral skorla DEM adaylarını yeniden sıralama — ÖN KAYIT

**Soru:** DEM'in bulduğu adaylar arasında, Ağustos–Eylül spektral skoru bilinen höyükleri listenin üstüne taşıyor mu?

**Hücreler:** S2'nin 18 dış hücresi + Niğde bölgeleri Z01, Z02, Z03, Z05, Z06, Z07, Z08. Sadece re-ranking'in sonucu
değiştirebileceği hücreler girer: DEM aday sayısı > K (b = 2/100 km²) VE en az 1 pozitif. (Bu filtre pozitiflerin
sırasına bakmadan, sadece sayılarla uygulanır.)
**Pozitifler:** S1/S2 tanımı (kazılmamış, genel ad değil, yapı < 0.2).
**DEM adayları:** Üretim ayarı, kesim yok. Eşleşme 300 m.

**Sıralamalar:**
- A (taban): `prominence_z` azalan.
- B: Sıra toplamı = rank(prominence_z) + rank(spektral skor); spektral skor = Ağustos–Eylül skor haritasının adayın
  100 m çevresindeki en yüksek değeri (S2 ile aynı harita tanımı). Eşitlikte prominence_z.

**Uç noktalar:** Birincil: tüm hücrelerde toplam geri bulma @K (b = 2), A vs B. İkincil: eşleşen pozitiflerin
normalize sıra medyanı (sıra / aday sayısı; küçük daha iyi).
**Karar kuralı:** B kabul: geri bulma @K ≥ A + 2 VE normalize sıra medyanı A'dan küçük. B ≤ A ise red. Arada belirsiz.

### Deney S3: SONUÇ (25 alandan 7'si filtreye girdi; 0 PU)
| | Geri bulma @K (b = 2) | Eşleşen pozitif | Normalize sıra medyanı |
|---|---:|---:|---:|
| A: belirginlik | 4 | 5 | 0.030 |
| B: belirginlik + spektral | 5 | 5 | 0.041 |

Hücre bazında: AKS-C3 A 2 → B 3; KON-F5 ve KON-H5'te B, höyüğü listede aşağı itti; KON-E4, Z01, Z07'deki pozitifler
DEM listesinde hiç yoktu.

**Karar (ön kayıt kuralına göre): BELİRSİZ, kabul edilmedi.** B, A'dan sadece +1 (kural ≥ +2 istiyor) ve sıra medyanı
daha kötü. Üretim sıralaması belirginlikte kalır; spektral skor triage ekranında bilgi olarak gösterilir.

**Asıl bulgu:** Tüm hücrelerde sadece 5 bilinen höyük DEM listesinde vardı. Yani sorun sıralamada değil, **DEM'in
aday listesine giremeyen höyüklerde**. İyileştirme aday üretiminde olmalı (FABDEM, ova kenarı modu, CORONA), sıralamada değil.
Örneklem (5) küçük; bu deney güçsüz ve bunu sonuç olarak kaydediyoruz.

---

## 2026-11-30 — Deney S5: Eğimi çıkarılmış rölyef ("ova kenarı modu") — ÖN KAYIT

**Soru:** DEM bulucusunda ova seviyesi halka medyanı yerine halkaya uydurulan düzlemle hesaplanırsa (eğim çıkarılırsa),
eğimli yelpaze ve ova kenarındaki bilinen höyükler aday listesine girer mi, ve bedeli ne?
**Not:** Fikir Niğde'deki kaçan höyüklerin teşhisinden geldi → **birincil sonuç sadece Niğde dışı 18 hücrede** ölçülür.

**Değişiklik (tek):** Halka (400–800 m) yüksekliklerine en küçük kareler düzlemi; ova = düzlemin merkezdeki değeri;
plain_sd = halka artıklarının std'si; kubbe geometrisi düzlem çıkarılmış pencerede. Halka-SD ön filtresi bu modda atlanır.
Diğer tüm eşikler üretimle aynı (h ≥ 3.5 m, plain_sd ≤ 3.0, eğim ≤ 18.5°, dome ≥ 6, uzama ≤ 2.5, fill ≥ 0.08, kesim yok).

**Pozitifler:** S1–S3 tanımı. **Uç noktalar:** Geri bulma (aday 300 m içinde) ve aday sayısı; üretim vs eğimsiz-mod.
**Karar kuralı (dış 18 hücre):** Kabul: geri bulma ≥ +3 VE aday artışı ≤ %50. Red: geri bulma ≤ +1. Arada belirsiz.

### Deney S5: SONUÇ (0 PU, 6 sn)
| Grup | Pozitif | Geri bulma üretim → eğimsiz-mod | Aday |
|---|---:|---|---|
| **Dış 18 hücre (birincil)** | 19 | **8 → 8** | 695 → 1,166 (**+%68**) |
| Niğde 7 bölge | 5 | 1 → 2 | 118 → 337 (+%186) |
Dışta kazanılan: Kuru Höyük, Beçene Höyük; kaybedilen: Hacısuyun Höyük, Çimelihöyük.

**Karar (ön kayıt kuralına göre): RED** (dışta +0, aday +%68). Eğim çıkarma bazı höyükleri kazandırıp bazılarını
kaybettiriyor ve aday sayısını şişiriyor. Üretim ayarı değişmiyor; `detrend` seçeneği kodda varsayılan kapalı kalır
(testli, ileride ince DEM ile yeniden denenebilir).

**Birikmiş ders (S2, S3, S5):** 30 m GLO-30 ile aday üretimini eşik, sıralama veya ova seviyesi hesabıyla iyileştiremedik.
Geri bulma her denemede ~%40'ta kalıyor. Kalan kollar: farklı bir yükseklik verisi (FABDEM / ince DEM) veya yükseklikten
bağımsız bir kaynak (CORONA ile insan gözü).

---

## 2026-11-30 — Deney S4: FABDEM (ağaç/bina arındırılmış 30 m) vs GLO-30 — ÖN KAYIT

**Veri:** FABDEM V1-2 (Bristol, CC BY-NC-SA 4.0), resmi zip'ten HTTP parça okumasıyla sadece 8 karo (178 MB).
**Değişiklik (tek):** Aynı bulucu, aynı üretim eşikleri (h ≥ 3.5 m, plain_sd ≤ 3.0, eğim ≤ 18.5°, dome ≥ 6, uzama ≤ 2.5,
fill ≥ 0.08, kesim yok, eğim çıkarma kapalı); sadece yükseklik verisi GLO-30 yerine FABDEM.
**Alanlar ve pozitifler:** S5 ile aynı (18 dış hücre birincil, 7 Niğde bölgesi ikincil). Eşleşme 300 m.
**Karar kuralı (dış 18 hücre):** Kabul: geri bulma ≥ +3 VE aday artışı ≤ %50. Red: geri bulma ≤ +1. Arada belirsiz.

### Deney S4: SONUÇ (0 PU, 9 sn)
| Grup | Pozitif | Geri bulma GLO-30 → FABDEM | Aday |
|---|---:|---|---|
| **Dış 18 hücre (birincil)** | 19 | **8 → 5** | 695 → 202 (**−%71**) |
| Niğde 7 bölge | 5 | 1 → 1 | 118 → 52 (−%56) |
Dışta kaybedilen: Hacısuyun, Çimelihöyük, Hatıpoğlutolu Höyük; kazanılan: yok.

**Karar (ön kayıt kuralına göre): RED** (geri bulma −3). FABDEM'in ağaç/bina temizleyen modeli bazı höyükleri de
"nesne" sayıp düzleştiriyor.

**Ön kayıtsız gözlem (yeni hipotez, kabul edilmedi):** FABDEM aday sayısını %71 azaltırken bilinen höyüklerin %63'ünü
koruyor → aday başına bilinen höyük oranı ~2.2 kat artıyor. Sabit triage bütçesinde FABDEM'i GLO-30 adaylarını *elemek*
için (iki DEM'in kesişimi) kullanmak ayrı bir deney olarak ön kayıtla test edilmeli (S6).

---

## 2026-11-30 — Deney S6: GLO-30 ∩ FABDEM eleme filtresi, sabit bütçede — ÖN KAYIT

**Not:** Hipotez S4 sonucuna bakılarak üretildi; bu yüzden aynı 18 dış hücrede değil, **daha önce hiç test edilmemiş
ölçütte** (sabit bütçede geri bulma) karar verilir ve sonuç "keşif amaçlı" etiketlenir.
**A:** GLO-30 adayları, belirginliğe göre. **B:** Sadece 300 m içinde bir FABDEM adayı da olan GLO-30 adayları, belirginliğe göre.
**Bütçe:** b = 2 aday/100 km², hücre başına K. **Birincil:** toplam geri bulma @K (dış 18 hücre).
**Karar kuralı:** B ≥ A + 2 → kabul (üretimde eleme filtresi). B ≤ A → red. +1 → belirsiz.

### Deney S6: SONUÇ (0 PU)
| Grup | Pozitif | Aday A → B | Geri bulma @K A → B |
|---|---:|---|---|
| **Dış 18 hücre** | 19 | 695 → 174 | **7 → 5** |
| Niğde 7 bölge | 5 | 118 → 39 | 1 → 1 |
**Karar: RED** (B < A). Kesişim sahte adayları azaltıyor ama bütçe zaten çoğu hücrede bağlayıcı değil; kaybedilen
höyükler, kazanılan bütçe alanından fazla. FABDEM üretimde kullanılmayacak.

---

## 2026-12-02 — Deney S7 (Pilot): GÖKTÜRK-2 2.5 m (NDVI + 2.5 m Doku) Sinyal Testi — ÖN KAYIT

**Soru:** GÖKTÜRK-2 L3B 2.5 m (4 bant: R, G, B, NIR; 0 PU, e-Devlet ücretsiz) görüntüleri, Niğde'deki bilinen arkeolojik
yerleri (özellikle 30 m DEM'in kaçırdığı kazılmamış höyükleri ve gömülü Roma kenti Faustinopolis'i) eşleşmiş tarım arka
planından ayırıyor mu? 2.5 m yerel doku (High-Pass) tek başına veya 2.5 m NDVI ile birleşince ek bilgi veriyor mu?

**Veri:** Yerel GÖKTÜRK-2 L3B paketi (15 sahne, kış ayları Aralık–Şubat hariç, bulut ≤ %15), gerçek dönük KML poligonu
ve geçerli piksel kontrolü (`pipeline/gokturk.py`, bant sırası deneysel doğrulandı: R, G, B, NIR).

> **Dipnot (2026-12-03, birim hatası):** KML `cloud` alanı yüzde cinsindendir, kod ise `<= 0.15` eşiğini oran gibi
> uyguladı (fiilen bulut ≤ %0.15). Bu nedenle 15 sahneden bulutu %0.55, %0.90 ve %1.67 olan 3 temiz sahne S7 pilotunda
> dışarıda kaldı. Sonuç tablosu bu eksik alt kümeyle üretildi; düzeltme sonrası (`max_cloud_pct=10.0`) S7 yeniden
> koşulmadı, ret kararı bu çekinceyle okunmalı.

**Pozitifler (kapsama içi kırsal yerler, WorldCover yapı < 0.25):**
- Kazılmamış höyük alt kümesi (n=4): Bekçitepe Höyük, Kızıl Höyük (30 m DEM'in kaçırdığı 5.4 m), Tepebağları Höyük, Yazıhöyük.
- Ek kırsal kontrol yerleri (n=4): Kınık Höyük, Köşk Höyük, Zeyve Höyük, Faustinopolis (gömülü Roma kenti).
- Toplam pilot pozitif: n=8 (örneklem küçük olduğu için pilot etiketli; hem n=8 hem kazılmamış n=4 ayrı raporlanır).

**Arka plan (negatif):** Her pozitifin 2–5 km çevresinde, aynı GÖKTÜRK-2 sahnesinin gerçek poligonu içinde, WorldCover
tarım/otlak ≥ 0.6 ve yapı < 0.2, herhangi bir envanter kaydına ≥ 1.5 km uzaklıkta 3 rastgele nokta (tohum 2863, n=24).

**Skorlar (önceden tanımlı yön, çekirdek r ≤ 100 m, halka 250–600 m, medyan/MAD `ring_z`):**
- `S7a (NDVI)`: `-ring_z(NDVI)` (höyük/duvar = daha seyrek bitki / kuru = pozitif)
- `S7b (Doku)`: `+ring_z(HP_TEX)` (2.5 m yerel yüksek-geçiş doku enerjisi = sürülmüş tekdüze tarladan yüksek = pozitif)
- `S7c (Birleşik)`: `(S7a + S7b) / 2`

**Karar kuralı:** Pilot **umut verici** sayılır: tüm kırsal sette (n=8) AUC ≥ 0.75 VE kazılmamış alt kümede (n=4) AUC ≥ 0.70.
Değilse otomatik skorlayıcı olarak **red/belirsiz** kaydedilir ve GÖKTÜRK-2 yalnızca triage'da 2.5 m görsel doğrulama
katmanı (CORONA 1968 ile yan yana) olarak kullanılır.

### Deney S7 (Pilot): SONUÇ (8 kırsal pozitif [4 kazılmamış] vs 24 eşleşmiş tarım arka planı; 0 PU)
| Skor | Tümü (n=8 vs 24) AUC [%95 GA] | R@FPR5 | Kazılmamış (n=4) AUC [%95 GA] | R@FPR5 |
|---|---|---:|---|---:|
| S7a (2.5 m −NDVI) | 0.526 [0.276, 0.766] | 0.12 | 0.479 [0.167, 0.802] | 0.00 |
| S7b (2.5 m HP Doku) | 0.469 [0.203, 0.740] | 0.12 | 0.510 [0.187, 0.792] | 0.00 |
| S7c (Birleşik) | 0.513 [0.276, 0.742] | 0.00 | 0.464 [0.156, 0.750] | 0.00 |

**Karar (ön kayıt kuralına göre): RED (otomatik skorlayıcı olarak).** Tek tarihli 2.5 m GÖKTÜRK-2 skoru şans düzeyinde (~0.51).

**Fiziksel teşhis (görsel galeri `journal/personal/s7_gokturk_pilot_gallery.png`):**
1. **Tek-tarih fenoloji gürültüsü + SWIR eksikliği:** Tek bir Temmuz/Ekim karesinde rastgele sürülmüş/hasat edilmiş tarla
   parselleri de höyük kadar güçlü NDVI/doku kontrastı veriyor; GÖKTÜRK-2'de SWIR bandı (BSI/NDMI) yok.
2. **Kurak bozkırda işaret terslenmesi:** Kızıl Höyük (30 m DEM'in kaçırdığı 5.4 m düz ova höyüğü) 2.5 m görüntüde
   **kusursuz dairesel halka** olarak parlıyor, ancak kurak bozkırın ortasında nem tuttuğu için daha yeşil → `S7a(NDVI) = −3.83`.
3. **Operasyonel sonuç:** GÖKTÜRK-2 otomatik aday üretimi/skorlamasında **kullanılmayacak**; ancak 2.5 m görsel netliği
   (Kınık, Kızıl, Tepebağları, Faustinopolis) 10 m Sentinel-2'nin çok ötesinde olduğu için **triage'da 1968 CORONA ile
   yan yana 0-PU görsel doğrulama katmanı** olarak kullanılacak.

## 2026-12-03 — Yerel 2.5 m Çok-Epoklu Avcı (L1) — ÖN KAYIT (canlı koşudan önce)

**Soru:** `tools/local_25m_hunt.py`, GÖKTÜRK-2 L3B yığınında en az 2 bağımsız epokta aynı işaretle kalıcı, kompakt
(40–320 m) anomalileri bulup bilinen yerleri kör olarak yeniden buluyor mu?

**Sabit parametreler (koşudan önce donduruldu):**
- Sahne: kış (Ara–Şub) hariç, bulut ≤ %10 (`MAX_CLOUD_PCT`). Aynı tarihin karoları tek mozaik.
- Bağımsız epok: aynı epoğun ilk tarihinden ≥ 180 gün (`MIN_GAP_DAYS`); epok içi z-haritaları ortalanır; < 2 epok → dur.
- z-haritası: 5 m ızgara, normalize konvolüsyon arka planı σ = 30 px (150 m), kenar desteği ≥ 0.9, medyan/MAD.
- Kalıcılık: |z| ≥ 2.2, `net = |pos − neg| ≥ 2`, ortalama |z| yalnızca baskın işaretle uyuşan epoklar üzerinden ≥ 2.2.
- Geometri: çap 40–320 m, dairesellik ≥ 0.35, uzama ≤ 2.4. NDVI ve BRIGHT ayrı çıkarılır, merkezler çapın yarısı
  içindeyse birleştirilir.
- **Öncelik skoru (eleme yapmaz):** `taban = med|z| × (0.6 + 0.4 × dairesellik) × (1 + 0.25 × (epok − 1))`;
  `+ 0.5 × min(|CORONA ring_z|, 4)`; Roma yoluna ≤ 3 km ise `+ 0.6 × (1 − d/3)`; kayıp istasyon penceresi `+ 0.75`;
  en yakın bilinen yere ≥ 3 km `+ 0.35`. Tek hard filtre WorldCover (yapı ≥ 0.25, su ≥ 0.20, ağaç ≥ 0.40).

**Ölçüm:**
- Pozitif kontrol payda: ≥ 2 bağımsız epokla kapsanan VE WorldCover-temiz (120 m çekirdekte yapı < 0.25, su < 0.20,
  ağaç < 0.40; kırsal) bilinen envanter yerleri. Pay: bunlardan 350 m içinde bir blob merkezi olanlar (blob'lar
  WorldCover filtresi ve top-N kesiminden önce).
- Aday bütçesi: WorldCover filtresini geçen UNLISTED aday sayısı (top-N kesiminden önce) / ≥ 2 epokla kapsanan alan,
  100 km² başına.

**Karar kuralı (KİLİTLİ, 2026-12-03, Cemre onayı):** Dedektör otomatik aday üretimi için ancak İKİ koşul birden
sağlanırsa KABUL: (1) pozitif kontrol paydadaki yerlerin ≥ %50'sini kör bulur, (2) aday bütçesi ≤ 20 aday / 100 km².
Biri bile sağlanmazsa RED; GÖKTÜRK-2 yalnızca görsel triage katmanı olarak kalır. Bu kayıt canlı koşudan sonra
değiştirilmez.

### L1 — Çevrimdışı enjeksiyon-geri kazanım (sentetik, `benchmarks/local25_injection.py`)
2 × 2 km sentetik alan, 250 m parseller (her epokta yeniden çekilen ofset, σ = 1.5) + piksel gürültüsü (σ = 1), 3 epok,
her çap için 10–20 sahne, tohum 2863. Kontrast piksel gürültüsü birimiyle.

| Kontrast | σ arka plan | 40 m | 80 m | 120 m | 160 m | 240 m | 320 m | YP/km² |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 2 sd | 150 m | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0 |
| 3 sd | 150 m | 0.00 | 0.20 | 0.25 | 0.20 | 0.05 | 0.10 | 0 |
| 4 sd | 150 m | 0.00 | 0.60 | 0.40 | 0.70 | 0.30 | 0.10 | 0 |
| 6 sd | 150 m | 0.00 | 1.00 | 1.00 | 1.00 | 0.90 | 0.20 | 0 |
| 6 sd | 300 m | 0.00 | 1.00 | 1.00 | 1.00 | 0.90 | 0.90 | 0 |
| 8 sd | 150 m | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.50 | 0 |
| 8 sd | 300 m | 0.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0 |

**Okuma:** (1) Zincir piksel bazında eşikliyor (eşleşik filtre yok); güvenilir geri kazanım için disk kontrastı piksel
gürültüsünün ~6 katı gerekiyor. (2) 40 m, 5 m ızgarada morfolojik açma + alan alt sınırı yüzünden hiç bulunmuyor:
fiili alt sınır ~80 m. (3) σ = 150 m arka plan 320 m diskleri yutuyor (8 sd'de bile 0.50); σ = 300 m'de 0.90–1.00.
(4) Bu sentetik alanda yanlış pozitif 0 (parseller dikdörtgen ve her epokta değişiyor); gerçek alan bunu garanti etmez.
σ ve alt çap şimdilik değiştirilmedi; karar canlı pozitif kontrolden sonra verilecek.

### L1 — Canlı Sonuç (2026-12-03, 30 GÖKTÜRK-2 L3B + 16 CORONA 1968, 0 PU)

| Bölge | Mod | Epok (≥180 g) | Alan (km²) | Ham blob / 100 km² | Bütçe içi kırsal pozitif kontrol | Not |
|---|---|---:|---:|---:|---|---|
| Z01 | all-sign | 3 | — | yüksek (`NDVI+1` seli) | 1/1 (`Bekçitepe`, yan bahçe) | Üst 30 sulanan bahçe/ağaç öbeği |
| Z04 | all-sign | 3 | 677 | yüksek (`NDVI+1` seli) | 0/9 (`Gözlüpınar Çeşme` #03) | 30/30 `sign=+1` bahçe, kaynak, beyaz çatı |
| Z02 | dry-only (`NDVI-1`/`BRIGHT+1`) | 2 | 281 | 21.7 | **1/2 (%50)** @ 10.7/100 km² | **`Sıraçakıl Han`** #04 kör bulundu (`corZ=1.38`, `Tracias`) |
| Z04 | dry-only (`NDVI-1`/`BRIGHT+1`) | 3 | 700 | 48.4 | **0/9 (%0)** @ 4.3/100 km² | Ham 7/9 ama bütçe içi üst 30'u modern ahır/çatı ve kayalıklar doldurdu |

**Karar (kilitli ön kayıt kuralına göre): RED (bağımsız otomatik aday üretici olarak).** Birleşik kuru-çekirdek bütçe içi
kırsal pozitif kontrol **1/11 (%9 < %50)** ve Z04 ham yoğunluğu 48.4 / 100 km² (> 20). Görsel galeriler
(`journal/personal/local25_Z01_first_light.png`, `local25_Z04_first_light.png`, `local25_Z02_dry_first_light.png`):
1. `NDVI(+1)` kurak bozkırda neredeyse tamamen sulanan meyve/yonca bahçeleri ve dere içi kaynak ağaçları üretiyor.
2. `dry-only` (`NDVI-1` + `BRIGHT+1`) bu seli kesip `Z02`'de **`Sıraçakıl Han`**'ı 1968 CORONA (`corZ=1.38`) + `Tracias`
   Roma yolu penceresiyle birlikte #04'te yakaladı; ancak modern beyaz çiftlik/ahır çatıları ve çıplak dağ sırtları optik
   skorda hâlâ alçak höyüklerin önüne geçiyor.
3. **Operasyonel sonuç (net kazanç):** 2.5 m GÖKTÜRK-2 + 1968 CORONA yan yana görsel olarak modern ahırları (1968'de yok),
   kayalık sırtları ve gerçek 1968-öncesi yapıları 1 saniyede ayırıyor → **`triage.py` 4-panelli 2.5 m HD + 1968 CORONA
   görsel doğrulama katmanı** olarak doğrudan üretime alınıyor.

## 2026-12-14 — Heritage watch C sınıfı backtest (2021–2023 olayları) — ÖN KAYIT (canlı koşudan önce)

**Soru:** `pipeline/heritage_watch.py` bilinen yüzey değişimlerini hasarsız kontrollerden ayırıyor mu?
**Veri:** özel repodaki 15 olay (4 pozitif, 11 kontrol), Google Earth Pro geçmiş görüntülerinden. Adlar burada yazılmaz.
**Yöntem:** yıl `t = event_year`, Ağustos–Eylül, `t-1..t-5` ile; üretim kodundaki `verify_center` ve `evaluate`.
**Koşu öncesi düzeltme:** Earth Search `boa_offset_applied=True` sahnelerinde -0.1 ofset ikinci kez çıkarılıyordu
(koyu yansıma her yıl negatif). Yalnız `heritage_watch` okuma yolunda düzeltildi.
**Karar kuralı (kilitli):** `z = 3.0` (iki ayrı tarihte, aynı yönde), skora göre ilk `K=5` uyarı içinde
pozitiflerin en az %60'ı (4'te 3) ve en çok 1 kontrol. Merkezi doğrulanamayan veya verisi yetmeyen pozitif kaçırılmış sayılır.
**Eşik taraması (2.0 / 2.5 / 3.0 / 3.5):** yalnız betimsel; buradan seçilen eşik aynı 15 olaya uydurulmuş olur.
**Sınır:** 4 pozitifin her biri %25; bu büyüklükte bir PASS geri bulma oranını kanıtlamaz.

**SONUÇ (2026-12-14 canlı koşu, 0 PU): FAIL.** `z = 3.0`'da geri bulma 1/4 (%25; kural %60), kontrol uyarısı 0.
Skorlanabilenler: 3/4 pozitif (1'inde merkez doğrulanamadı), 10/11 kontrol. Kontrollerde en yüksek skor 2.07;
kaçan iki pozitif 1.52 ve 0.51, yani eşik indirmek onları gürültüden ayırmaz. 2.5 / 3.0 / 3.5 aynı sonucu verir.
Yakalanan tek olayın yönü BSI düşüşü + NDVI artışı (taze toprak imzası değil). Süre: 108 dk, doğrulanan site başına
ortalama 8.3 dk (yerel makine). **Cron açılmaz.**

**Not (aynı gün, koşudan sonra):** ofset düzeltmesi `spectral.band_scale_offset` ile bütün okuma yollarına alındı.
Bundan önceki S1, il denetimi ve bulut taraması sonuçları 0.1 düşük yansımayla hesaplandı ve yeniden koşulmadı.
