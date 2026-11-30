# Araştırma 2/4 — Roma/Bizans Yolları, Yol İstasyonları, Kırsal Yerleşim (Gemini Deep Research)

Kaynak: kullanıcının sohbete yapıştırdığı rapor (30 Kasım 2026). Kurallar **doğrulanmadı**.

## Sistem için en önemli 5 bulgu
1. ⚡ **Çözünürlük duvarı.** Raporun en önemli bulgusu (Casana 2012/2020, Agapiou 2020): 0.5–1 m'lik taş duvarlar için
   ≤0.5 m çözünürlük gerekiyor. Sentinel-2 (10–20 m) ancak >20–30 m'lik yapıları ve paleokanalları görüyor; CORONA
   (~1.8–2.7 m) höyükleri, toprak izlerini ve eski yol izlerini görüyor.
   - Çiftlik evi 200–400 m² (~15–20 m kenar), mutatio 150–600 m² → **Sentinel-2 için görünmez**.
   - Villa 500–4,000 m², mansio kompleksi 0.35–1 ha (60–100 m) → sınırda.
   - Köy (komē) 1–18 ha (100–400 m) → **Sentinel-2'nin gerçek hedef ölçeği**.
   Sonuç: Hat A'nın "10 m NDVI'da Roma duvarı çizgisi" hedefi fiziksel sınırın altında (A3'te 30'da 1 tespitle tutarlı).
2. **Mevsimler doğrulandı.** Ekin izi Mayıs–Temmuz (hububat olgunlaşması; duvar üstünde kuruma, hendek üstünde
   yeşil kalma; kök bölgesi ≤1–1.5 m). Toprak izi Temmuz–Ekim (hasat ve sürüm sonrası). → Faz C'nin iki penceresi.
3. **Gömülme.** Bor ovasında 1–4 m alüvyon/kolüvyon (Kınık Höyük Alan D'de 1–3 m); 1.5 m'den derindeki düz yerler
   ancak jeofizikle görülür.
4. **Yeri bulunamamış istasyonlar bizim koridorlarda.** Tyana–Mazaka yolunda Scolla (Eski Andaval'ın 15 m.p. ≈ 22 km
   kuzeydoğusu), Arkhelais–Tyana yolunda Chusa (aday yerlerden biri Yazıhüyük, sistemin kör bulduğu höyüklerden),
   Caena (Altunhisar yakını?), Tracias (Kınık Höyük?), Salaberina. Mesafeler itinerarlardan (Bordeaux, Antoninus, Peutinger).
5. **Açık veri.** Itiner-e (2025, Scientific Data, CC BY 4.0, GeoJSON/GPKG): yol segmentlerinin sadece %2.74'ü
   "kesin", ~%90'ı "tahmini". AWMC Barrington (ODbL), Pleiades (CC BY), DARMC (ticari olmayan). Kültür Envanteri
   metinleri CC BY-SA ama kazıma (scraping) yasak.

## Sayısal kurallar (seçilmiş)
| Değişken | Değer | Güven |
|---|---|---|
| mutatio aralığı | 12–19.5 km | yüksek |
| mansio aralığı | 30–40 km | yüksek |
| Bordeaux itineraryi Kolonia→Tarsus ortalama durak | 19.5 km | yüksek |
| Ana yola <5 km yerleşimlerde dönem sürekliliği yüksek | Paphlagonia | orta |
| Köyler arası mesafe | 2–4 km | orta |
| Roma–Geç Roma kırsal yoğunluk (yoğun araştırma) | 0.2–1.75 yer/km² | orta |
| Geç Antik → Orta Bizans yer sayısı düşüşü | 4–5 kat | yüksek |
| Selçuklu han aralığı | 30–40 km | yüksek |

## Plana etkisi
- **Hedef sınıfı netleşti (iki rapor birlikte):**
  - DEM → tarih öncesi höyükler.
  - Sentinel-2 spektral blob (özellikle sonbahar toprak izi) → 1–18 ha Geç Roma/Erken Bizans köyleri ve düz yerleşimler.
  - Tek çiftlik, duvar, küçük istasyon binası → otomatik sistemin erişiminin dışında; sadece CORONA ile elle bakış.
- **Hat A (çizgi dedektörü) yeniden tanımlanmalı:** duvar değil, km'lerce süren yol izleri ve büyük çevre duvarları.
  Gece PU bütçesinin bu hatta ne kadar harcanacağı yeniden düşünülmeli.
- **İstasyon arama penceresi (Faz Ö):** Itiner-e yol hattı + bilinen istasyondan itinerar mesafesi ± hata payı →
  birkaç km'lik koridor dilimi. Bu dilimlerdeki DEM/spektral adaylar öncelik alır; son karar CORONA ile insanda.
- **Protokole eklenecek tehdit:** Sentinel-2 çözünürlüğü küçük Roma yapılarını fiziksel olarak dışarıda bırakıyor.

## Doğrulama (2026-11-30)
**Itiner-e — doğrulandı (kısmen).** de Soto, Pažout, Brughmans et al. 2025, *Scientific Data* 12: 1731,
DOI 10.1038/s41597-025-06140-z. Sabit sürüm Zenodo 10.5281/zenodo.17122148 (~264 MB); itiner-e.org her gece NDJSON
dışa aktarım. Lisans CC BY 4.0 (proje sitesi ve Digital Classicist wiki'de; Zenodo kaydında görülmedi).
Doğrulanmadı: Tyana–Mazaka ve Arkhelais–Tyana segmentlerinin veri setinde bulunması.

**Peutinger — rakamlar doğru, sıra kısmen yanlış.** ToposText (work 236, rota TUR7) sırası, sayı = iki istasyon arası mil:
`Mazaca Cesarea — [sayı yok] — Cibistra 9 Tetra/Aquis Calidis 22 Scolla 15 Addavalis 27 Tyana 16 Tracias 16 Caena 16 Salaberina 20 [Col. Archelais?]`
- Raporun "Scolla, Addavalis'in 15 m.p. kuzeydoğusu" ifadesi **doğru** (TP'ye göre).
- Raporun "Scolla 22 m.p. Cibistra'nın güneybatısı" ve "Tetra 9 m.p. Cibistra'nın kuzeydoğusu" ifadeleri **yanlış**:
  Tetra, Scolla ile Cibistra'nın arasında. Scolla–Tetra 22, Tetra–Cibistra 9 → Scolla–Cibistra 31 m.p.
- Mazaca–Cibistra mesafesi tabloda **yok**.
- Arkhelais–Salaberina–Caena–Tracias–Tyana (20/16/16/16) **doğru**.
- Tyana–Aquis calidis–Paduando–In monte–Tarso kolu ToposText transkripsiyonunda **yok**; raporun 39/12/12 rakamları doğrulanamadı.
- ⚠ **Çelişki:** TP'de Addavalis–Tyana 27 m.p.; Bordeaux itinerarında Andavilis–Tyana 18, Antoninus'ta Andabalis–Tyana 16.
  Eski Andaval–Kemerhisar arası gerçekte ~25 km (≈17 m.p.) → TP'deki 27 büyük ihtimalle kopya hatası (XVII→XXVII).
  Aynı tablodaki Scolla mesafesi (15 m.p., sadece TP'de var) bu yüzden düşük güvenli; arama penceresi geniş tutulmalı.

Kaynaklar: topostext.org/work/236; itiner-e.org/about; zenodo.org/records/17122148; PMC12592351.

## Kalan doğrulamalar
3. Casana / Agapiou: Sentinel-2 ile tespit edilebilen en küçük yapı boyutu.
4. Chusa için Yazıhüyük önerisi (Hild & Restle 1981, TIB 2).
