# Araştırma 4/4 — Açık ve Düşük Maliyetli Veri Setleri (Gemini / Antigravity)

Kaynak: `datasets_research.md` (Antigravity çalışma alanı). Doğrulama durumu satır bazında.

## Kırılma: daha ince DEM vatandaş bilimcisine kapalı
- Rapora göre 2–3 m yükseklikte, 100 m genişlikte bir höyük için ≤10–12 m çözünürlük ve ≤0.5–1 m göreli doğruluk gerekiyor.
- TanDEM-X 12 m ve Copernicus DEM EEA-10 bu ölçütü karşılıyor, ama ikisi de **kurumsal başvuru** istiyor.
  HGM 0.3–5 m ücretli; üniversitelere %50 indirim var.
- Açık 30 m modeller (GLO-30, FABDEM, AW3D30, TDM30 EDEM) 4–6 m'lik büyük höyükleri yakalıyor, 1–3 m'liklerin çoğunu kaçırıyor.
  → Ölçtüğümüz %41'lik geri bulmayla tutarlı. İnce DEM'in tek yolu **üniversite ortağı** (Bayer Altın, NÖHÜ).

## Eylem listesi ve doğrulama
| # | Veri | Ne kazandırır | Doğrulama (2026-11-30) |
|---|---|---|---|
| 1 | **CORONA KH-4B (1967–72, ~1.8 m)** — CORONA Atlas (Arkansas CAST) + USGS EarthExplorer | 50 yıllık sürüm ve sulama öncesi höyük, toprak izi, eski yol izi | ✅ CORONA Atlas lisansı **CC BY-SA 4.0** (Gemini'nin "public domain" ifadesi atlas için yanlış; USGS taramaları ABD kamu verisi). Atıf: CAST + USGS. Orta Anadolu kapsamı doğrulanmadı. |
| 2 | **GÖKTÜRK-2 (2.5 m pan, 5 m MS)** — gezgin.gov.tr | 10 m'nin altında modern optik; höyük çevresi, sürüm izleri | ✅ e-Devlet ile **ücretsiz** (Bakanlık duyurusu). ⚠ Kullanım koşulları (otomatik işleme, yayın) okunmadı. |
| 3 | PRISMA (30 m hiperspektral + 5 m pan) | Antropojenik toprak kimyası | Doğrulanmadı; kayıt gerekli. |
| 4 | NISAR L-band (3–10 m, açık) | Kuru mevsim radar | Doğrulanmadı; park (Araştırma 3). |
| 5 | **NASADEM (2000) − GLO-30 (2011–15) farkı** + ICESat-2 ATL03 | 2000 sonrası düzleştirilmiş höyükleri yakalar; ICESat-2 ile tek tek yükseklik kontrolü | Yöntem önerisi; veriler açık. 0 PU, otomatikleştirilebilir. |

Ayrıca: Esri Wayback, HGM Atlas, TKGM Parsel Sorgu → **sadece insan kontrolü** (otomatik kullanım ve kazıma koşullarla yasak).
Planet NICFI Türkiye'yi hiç kapsamadı. Capella/ICEYE/Umbra açık verilerinde Orta Anadolu yok.

## Plana etkisi
- **Faz B:** NASADEM−GLO-30 fark katmanı (0 PU) DEM hunisine eklenir.
- **Faz D (triage/dosya):** Her adaya otomatik CORONA 1968 kesiti (CC BY-SA atfıyla) → bugün ve 1968 yan yana.
- **GÖKTÜRK-2:** Kullanım koşulları okunduktan sonra öncelikli bölgeler için elle birkaç sahne; otomasyon koşullara bağlı.
- **İnce DEM:** Üniversite ortaklığı olmadan yok → Bayer Altın teması plana resmi adım olarak girer.
- Park: PRISMA, NISAR, Sentinel-1, ECOSTRESS, EnMAP.
