# Araştırma 1/4 — Orta Anadolu Höyük Yerleşim Paternleri (Gemini Deep Research)

Kaynak rapor: "Central Anatolian Prehistoric Mound Patterns" (47 sayfa PDF, kullanıcının masaüstünde).
Durum: kurallar **doğrulanmadı**. Hiçbiri kaynağı açılıp kontrol edilmeden sisteme bağlanmaz.

## Sistem için en önemli 6 bulgu
1. **Kör nokta = küçük ve alçak yerler.** MBA'da 274 yerin %75'i ≤3 ha (medyan 1.5 ha ≈ 140 m çap). En yoğun
   yüzey araştırması bile ≤1 ha yerlerin "önemli bir kısmını" kaçırıyor (Baird 2004). → Hedef sınıfımız doğru.
2. **DEM yüksekliği hafife alıyor.** SRTM (90 m) höyük yüksekliğini ~2× düşük ölçüyor; gerçek yüksekliği <4–5 m
   olanlar büyük ölçüde görünmez. GLO-30 daha iyi ama medyan yer 4–5 piksel → daha ince DEM (Araştırma 4) kritik.
3. **Alan az araştırılmış.** Orta Anadolu yaygın yüzey araştırmaları 0.45–4.54 yer/100 km²; yoğun araştırılan
   Yukarı Mezopotamya ≥10/100 km². Raporun listesinde "Kuzey Tyanitis dışındaki güney Bor ovası ve vadi dışı
   yükseltiler" az araştırılmış bölge olarak geçiyor.
4. **Basit toplamalı katmanlar neredeyse işe yaramıyor.** Çorum ağırlıklı çakıştırma modeli bilinen yerlerin
   %77'sini yakalarken rastgele noktaların %72'sini de işaretlemiş → Kvamme kazancı ≈ 0.065. Dönem bazlı
   doğrusal olmayan model (Bor ovası ANN) yüksek uygunluk alanını %35'e indirmiş.
5. **Bor ovası modeli doğrudan bizim alanımız.** Bayer-Altın, Taşoğlu & Hacar 2026 (Quaternary Science Reviews
   389, 110131): 9,247 km²'de 76 Neolitik–Kalkolitik höyük; değişkenler yükseklik, eğim, bakı, dereye uzaklık,
   toprak, ana kaya. Neolitik höyükler 1,090–1,100 m'de, 1,100–1,110 m Pleistosen göl terasının hemen altında;
   Kalkolitik'te güneydeki volkanik araziye kayma.
6. **Düz gömülü yerler dönem bağımlı.** Konya fanlarında tarih öncesi–Roma yerleşimi yükseltilmiş höyüklerle
   sınırlı; düz fan yüzeyine yayılma Erken Bizans'ta (MS 5–7. yy). Düz Kalkolitik yerler 0.3 ha, 0.5 m alüvyon
   altında; "gri/benekli sürülmüş toprak izi" olarak kalıyor. Alüvyon örtüsü 0.5–4 m.

## Sayısal kurallar (rapordan, güven derecesiyle)
| Değişken | Değer | Bölge | Güven |
|---|---|---|---|
| Dereye uzaklık | %55 ≤1 km, %75 ≤3 km, %93 ≤5 km | Çorum (dışarıdan taşınmış) | orta |
| Genel en yakın komşu | ≤6 km | Anadolu geneli | orta |
| Büyük merkezler arası (>15 ha) | 7–11 km | Konya–Karaman fanları | yüksek |
| Neolitik höyük yüksekliği (rakım) | 1,090–1,100 m | Bor ovası | yüksek |
| Ova tabanı rakımı | 953–980 m | Aksaray | orta |
| Köy boyutu | 2–7 ha (Konya), <5 ha (Kayseri) | | yüksek |
| Alüvyon gömülmesi | 0.5–4.0 m | Konya fanları | yüksek |
| Höyük kenarı ötesine gömülü yayılım | ≤150 m | Çumra | orta |
| Kaçınma | göl marnı, yumuşak kireç, kum-çakıl sırtı, tuzlu bataklık, <250 mm kurak step | Konya | yüksek |

## Plana etkisi
- **Faz Ö:** Hiçbir katman Kvamme kazancı ölçülmeden girmez (kazanç = 1 − işaretlenen alan % / yakalanan yer %).
  Aday katmanlar: suya uzaklık (OSM nehirler + paleochannels.csv), "boşluk" (6 km içinde bilinen yer yok),
  Bor rakım bandı, kaçınma maskesi (sadece sıralar), az araştırılmış bölge artısı (güney Bor).
- **Faz B:** Daha ince DEM önceliği yükseldi; DEM yükseklik eşiklerini bilinen yerlerin gerçek yükseklikleriyle kalibre et.
- **Faz C:** Sonbahar çıplak toprak penceresi düz yerlerin "sürülmüş toprak izi" için şart.
- **Faz F:** Bor ovası 76 höyük (tescilli olanlar, TAY) → kalibrasyon ve ML için bölgesel pozitif set adayı.

## Doğrulanacak kaynaklar (öncelik sırasıyla)
1. ✅ **Doğrulandı (2026-11-30, özet düzeyinde):** Bayer-Altın, Taşoğlu & Hacar 2026, "Geographical factors affecting the selection of Neolithic and Chalcolithic sites in Bor Plain (Central Anatolia, Türkiye) using ANN and GIS-based analysis", Quaternary Science Reviews, ScienceDirect pii S0277379126003409. Özette: 9,247 km², 76 yer (19 Erken Neolitik, 36 Geç Neolitik–Erken Kalkolitik, 21 Kalkolitik), değişkenler yükseklik/eğim/bakı/toprak/ana kaya/suya yakınlık, ANN + GIS. **Doğrulanmayan:** %35 uygunluk alanı ve 1,090–1,100 m rakım bandı (tam metin açılmadı, büyük ihtimalle ücretli). Yer listesi erişimi bilinmiyor. İlk yazar Niğde Ömer Halisdemir Üniversitesi'nde (önceki Bor gölü teras çalışması: Environmental Earth Sciences 2021).
2. "Detection of Ancient Settlement Mounds: SRTM" çalışması — 2× hafife alma ve 4–5 m sınırı.
3. Univ. of Turin IRIS düzeltilmemiş prova (n = 274 MBA yeri, alan istatistikleri).
4. Baird 2004 ve Boyer, Roberts & Baird 2006 — gömülme derinlikleri.
5. Ozulu 2005 (Çorum) — Kvamme kazancı 0.065.
