# Araştırma Protokolü — Orta Anadolu'da Kayıtsız Arkeolojik Yerleşimlerin Açık Uydu Verisiyle Uzaktan Tespiti

Sürüm 0.1 · 30 Kasım 2026 · Bu dosya yaşayan bir protokoldür; değişiklikler tarihiyle "Değişiklik kaydı"na yazılır.

## 1. Araştırma sorusu
Yalnızca ücretsiz ve açık veriyle (Sentinel-2, Copernicus GLO-30 DEM, ESA WorldCover, OSM/Wikidata/Vici),
sıfır bütçeli otomatik bir boru hattı Orta Anadolu tarım ovalarında **kayıtsız** yerleşim yerlerini
(sürülmüş alçak höyükler, gömülü duvar/yol/çiftlik) bulabilir mi? Bulabiliyorsa hangi oranda ve hangi maliyetle?

## 2. Hipotezler
- **H1 (tespit edilebilirlik):** Bilinen höyükler, yükseklik verisinde düz ova üzerinde kubbe olarak ve/veya
  5 yıllık Sentinel-2 medyanında kalıcı (≥3/5 yıl) kuru/çıplak toprak anomalisi olarak görünür.
- **H2 (kayıtsız sınıf):** Envanterde olmayan, aynı imzayı taşıyan adayların bir kısmı gerçek yerleşimdir.
- **H3 (sinyal mevsimi):** Gömülü/silik yerlerin sinyali sonbahar çıplak toprak penceresinde yaz başı
  penceresinden güçlüdür (A3: Faustinopolis, Amorium).
- **H0:** Envantere girmemiş adayların tamamı doğal veya modern nedenlidir.

## 3. Çalışma alanı
Niğde ili ovaları (Kampanya 1); ileride Aksaray, Nevşehir, Kayseri, Konya, Ankara. Alan, kodlu bir grid ve
öncelik bölgeleriyle yönetilir (koordinatlar yerelde, gitignored).

## 4. Veri
| Veri | Çözünürlük | Kullanım | Maliyet |
|---|---|---|---|
| Sentinel-2 L2A, 5 yıllık ORBIT medyan | 10–20 m | NDVI, NDRE, NDMI, BSI, NDBI; ekin/toprak/nem izi | ~41–44 PU / 2×2 km karo |
| Copernicus GLO-30 DEM | 30 m | Ova üzerindeki kubbeler | 0 PU |
| ESA WorldCover 2021 | 10 m | Çatı, ağaç, su maskesi | 0 PU |
| OSM, Wikidata, Vici | vektör | Bilinen yerler, yollar, enerji hatları | 0 PU |
| CORONA 1968, Kültür Envanteri, Google uydu | — | Sadece insan kontrolü | 0 PU |

Aylık bütçe: CDSE ücretsiz katmanı 10,000 PU.

## 5. Yöntem (boru hattı)
1. **Hat A — çizgi dedektörü (gece):** 2×2 km karo, Gauss high-pass, 5 yıl işaret-saf kalıcılık, 10 m NDVI üzerinde
   Canny + Hough, dik/paralel geometri, vetolar (OSM, yerleşim, RGB'de görünür, kadastro, tek yıllık, yankı).
2. **Hat B — höyük hunisi (V8.1):** DEM kubbe arama → 0 PU ön eleme (envanter, WorldCover, ocak, enerji direği,
   volkanik kaya) → envanterde olmayanlar için 5 yıllık S2 → spektral vetolar (ağaç örtüsü, kuru çekirdek yok,
   yapı, tek yıllık) → şifreli batch.
3. **İnsan triage'ı:** verified / flagged / rejected; Kültür Envanteri, CORONA, Google uydu ile çapraz kontrol.
4. **Bildirim:** iki bağımsız kaynakla tutarlı aday → şifreli dosya → Niğde Müzesi (2863 sayılı Kanun). Kazı yok.

## 6. Metrik tanımları (sabit; değişirse değişiklik kaydına)
| Metrik | Tanım |
|---|---|
| **Taranan alan (km²)** | DEM aşamasının çalıştığı bölgelerin birleşim alanı (örtüşme bir kez sayılır) |
| **Huni sayıları** | Her aşamada kalan aday sayısı: DEM → 0 PU vetosu → envanterde olmayan → S2 kontrol → S2 vetosu → geçen → triage |
| **Bilinen yer geri bulma (recall)** | Taranan alandaki envanter höyüklerinden, 300 m içinde bir DEM adayı üretilenlerin oranı |
| **Yanlış alarm oranı** | Triage'da reddedilen geçen aday / taranan 100 km² |
| **Kesinlik (precision)** | Onaylanan / triage'a giden aday |
| **Maliyet** | Harcanan PU; PU / 100 km²; PU / geçen aday |
| **Kvamme kazancı** | 1 − (öncelik katmanının işaretlediği alan % / yakaladığı bilinen yer %) |
| **Kanarya** | Bilinen kontrol yerlerinin her ay yeniden bulunup bulunmadığı |

## 7. Doğrulama tasarımı
- **Pozitif kontroller:** Sistemin envanteri görmeden yeniden bulduğu yerler ve A3 seti (10 yer × 3 mevsim).
- **Ayar / test ayrımı:** Eşikler Niğde'deki bilinen yerlerle ayarlanır, başarı başka illerdeki A3 yerleriyle ölçülür.
- **Eşik çapası:** En silik bilinen yer (Limnae, DEM 3.6–4.8 m), en belirgin değil.
- **Negatif kontroller:** Triage'da reddedilen adaylar ve rastgele tarla karoları.
- **Sentetik test:** Injection-recovery (gerçek tarlaya yapay yapı gömüp geri bulma).

## 8. Geçerliliği tehdit edenler
- Envanter eksik: "envanterde yok" ≠ "kayıtsız". TAY ve Kültür Envanteri sistemle henüz tam eşlenmiyor.
- DEM yüksekliği hafife alabilir; 30 m piksel tipik höyükte 4–5 piksel.
- Alüvyon gömülmesi (0.5–4 m) düz yerleri tamamen gizleyebilir.
- Kalibrasyon yerleri büyük ve belirgin; hedef sınıf küçük ve silik (dağılım kayması).
- Öncelik katmanları kendini doğrulayan kehanete dönüşebilir → bütçenin %20'si kuraldan bağımsız.
- Tek değerlendirici (kullanıcı) → ikinci görüş: haftalık reddedilenler gözden geçirmesi.
- Sentinel-2 (10–20 m) 0.5–1 m duvarları ve <30 m yapıları (çiftlik, mutatio) fiziksel olarak göremez; bu sınıf
  otomatik sistemin kapsamı dışında (Araştırma 2).

## 9. Etik ve veri güvenliği
- Koordinatlar repoda HMAC-SHA256 ile şifreli; aday görüntüleri de şifrelenecek (açık iş).
- Yayınlarda koordinat, aday kimliği–konum eşlemesi ve grid kodu yok.
- Saha kazısı yapılmaz; her güçlü aday yetkili kuruma bildirilir.

## 10. Kayıt yeri
- Sonuçlar: [results_ledger.md](results_ledger.md) (her ölçüm tarihiyle, yalnızca eklenir)
- Literatür: `01_*.md` … `04_*.md`
- Kararlar: [../week01_part4_decision_log.md](../week01_part4_decision_log.md)

## Değişiklik kaydı
- 2026-11-30 · v0.1 · İlk sürüm.
- 2026-11-30 · v0.2 · §8'e Sentinel-2 çözünürlük sınırı eklendi (Araştırma 2).
