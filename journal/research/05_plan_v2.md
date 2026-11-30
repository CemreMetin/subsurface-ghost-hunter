# Plan v2 — Otonom Höyük ve Yerleşim Avı (dört araştırma sonrası)

30 Kasım 2026 · Sıra: araştırmalar ✅ → **otomasyon** → tarama.
Dayanak: [00_protocol.md](00_protocol.md), [results_ledger.md](results_ledger.md), araştırma notları 01–04.

## Neyi arıyoruz (ölçüm + literatür sonrası netleşti)
| Hedef | Araç | Neden |
|---|---|---|
| Tarih öncesi höyük (≥4–5 m) | GLO-30 DEM + NASADEM farkı | Ölçülen geri bulma ~%41; ince DEM yalnızca üniversite ortağıyla |
| Düzleştirilmiş höyük (2000 sonrası) | NASADEM (2000) − GLO-30 (2011–15) | 0 PU, yeni katman |
| Geç Roma/Bizans köyü (1–18 ha, stabil yüzey) | Sentinel-2 toprak izi (sonbahar/kış) | Sentinel-2'nin görebildiği tek düz yerleşim ölçeği |
| Tek bina, duvar, yol istasyonu | **Kapsam dışı** (otomatik); CORONA ile insan gözü | 10 m çözünürlük fiziksel olarak yetmiyor |

## Fazlar
| Faz | İçerik | Bitti sayılır |
|---|---|---|
| **A. İskelet** | Şifreli durum dosyası (`COORD_SECRET`), bekleyenler kuyruğu (30 m birleştirme, yakında reddedilen notu), haftalık Telegram nabzı, kanarya (bilinen yerler ayda bir), aday görüntülerinin şifrelenmesi | Telegram'a ilk nabız geldi; kanarya Limnae'yi buldu |
| **B. Höyük hattı buluta** | DEM hunisi Actions'ta hücre hücre; `top_n` kesimi kaldırılır; NASADEM−GLO-30 fark katmanı; ön eleme; uydu doğrulaması | Bir hücre insansız baştan sona tarandı |
| **C. Toprak izi penceresi** | A3'te ön kayıtlı test: Eylül–Kasım vs Ekim–Aralık; kazanan pencere üretime | Defterde ön kayıt + sonuç + karar |
| **D. "Buna bak" kapısı** | Eşik: en silik bilinen yere (Limnae) göre kalibre, dış bölgede test; her adaya otomatik **CORONA 1968 kesiti** (CC BY-SA atıf); ✅❌🚩 butonları | Test adayıyla ✅ akışı çalıştı |
| **E. Dosya + mail taslağı** | Onaylanan adaya çok kaynaklı dosya; müze bildirimi taslağı (gönderen kullanıcı) | Taslak oluştu |
| **Ö. Öncelik katmanları** | Itiner-e yol koridorları, Bor rakım bandı, stabil/dolan yüzey, az araştırılmış bölge. **Her katman Kvamme kazancı ölçülmeden girmez**; bütçenin %20'si kuraldan bağımsız | Katman başına defter kaydı |

## Bütçe kararı
Gece çizgi dedektörü (Hat A) Roma duvarını fiziksel olarak göremiyor (A3: 30'da 1). **Öneri:** Hat A'nın gece
PU payı toprak izi (Faz C) ve höyük doğrulamasına (Faz B) kaydırılır; Hat A sadece yol izi ve büyük çevre duvarı
için düşük öncelikte kalır.

## Elle yapılacaklar (kullanıcı)
1. gezgin.gov.tr kullanım koşullarını oku (GÖKTÜRK-2 otomatik işlenebilir mi, sonuç yayımlanabilir mi?).
2. Bayer Altın'a (NÖHÜ) koordinatsız tanıtım maili: yöntem, ölçümler, ince DEM/TAY desteği, uzman doğrulaması.

## Park
ML sıralayıcı (Faz F), radar (Sentinel-1, NISAR, ALOS-2), PRISMA/EnMAP/ECOSTRESS, diğer il kampanyaları,
Şanlıurfa, API'de LLM.

## Faz A ilk mikro adımlar (her biri 20–30 dk)
1. Şifreli durum dosyası biçimi + okuma/yazma (`core/crypto.py` yeniden kullanılır) + test.
2. Bekleyenler kuyruğu: tüm batch'leri tara, kararı verilmişleri ve aynı DEM tepesini (30 m) atla + test.
3. Telegram nabzı: `core/notifier.py` üzerine "bu hafta N km², M aday, K bekleyen" mesajı.
4. Kanarya: bilinen 6 yerin DEM aşamasını ayda bir koş, kaçarsa alarm.
5. Gece batch'lerindeki aday görüntülerini şifrele (public repo açığı).
