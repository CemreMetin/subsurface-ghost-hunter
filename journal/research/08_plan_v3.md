# Plan v3 — Önce Sinyal, Sonra Otomasyon

30 Kasım 2026 · Kullanıcı yetkisiyle sıra değişti ("ne gerekirse yap"). Gerekçe: [07_gemini_review_verdicts.md](07_gemini_review_verdicts.md).
Önceki: [05_plan_v2.md](05_plan_v2.md) (otomasyon önce).

## İlke
Sistemin hiçbir kolu henüz bilinmeyen bir yer bulmadı (çizgi: 30'da 1; höyük hunisi: 9'da 0 onay).
Çalıştığı kanıtlanmayan bir hattı otomatikleştirmek teknik borçtur. Önce sinyal ön kayıtlı deneyle kanıtlanır,
sonra sadece kanıtlanan hat yalın biçimde otomatikleştirilir.

## Adımlar
| # | Adım | Durum |
|---|---|---|
| 0a | Gece çizgi taraması (Hat A) durduruldu — `gh workflow disable` (geri: `gh workflow enable "Nightly Subsurface Ghost Hunter"`) | ✅ 30 Kas |
| 0b | Bor ovası yazarına (NÖHÜ) koordinatsız tanıtım maili — taslak `journal/research/09_mail_draft_bayer_altin.md`; **gönderen kullanıcı** | Taslak hazır |
| 1 | **Sinyal deneyi (S1):** AWS `sentinel-cogs` ile PU'suz, sahne bazlı; ayrık pencereler; yüzey durumuna koşullu kompozit; kazılmamış bilinen höyükler vs arka plan; ön kayıt deftere | Devam ediyor |
| 2 | Höyük hattı iyileştirmesi: ~~ova kenarı modu (S5)~~ red, ~~FABDEM (S4, S6)~~ red, ~~spektral üretim/sıralama (S2, S3)~~ red/belirsiz; triage'da CORONA 1968 tek tuş ✅; kalan: `top_n` kaldır, jeoloji (MTA) maskesi | Kısmen |
| 3 | Kalibrasyon: sabit yanlış-alarm bütçesi (≤1 aday / 100 km²) ile Recall@Fixed-FP; havzalar arası blok doğrulama | Sırada |
| 4 | Yalın otomasyon: sadece kanıtlanan hat; şifreli kuyruk + aday görüntülerinin şifrelenmesi (güvenlik, pazarlıksız) + tek satırlık bildirim | 3 geçerse |
| 5 | İlk güçlü aday çıkınca dosya ve müze bildirimi elle | Aday çıkınca |

## Plandan çıkanlar
NASADEM − GLO-30 farkı (gürültü ~3.9 m), Telegram butonları/nabız, otomatik mail, ağırlıklı öncelik motoru
(yerine sadece sert eleme maskeleri), aylık canlı kanarya (yerine kod değişiminde önbellekten CI kontrolü),
"en silik yere çapa" eşik kuralı.

## Park
ML sıralayıcı, radar, hiperspektral, diğer iller, Şanlıurfa, API'de LLM, GÖKTÜRK-2 (koşullar okununca elle).
