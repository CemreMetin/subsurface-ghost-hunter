# Gemini Hakem Değerlendirmesi — Claude'un Hükümleri (30 Kasım 2026)

Girdi: [06_gemini_review_prompt.md](06_gemini_review_prompt.md). Gemini'nin tam cevabı sohbette; burada madde madde karar var.

| # | Gemini'nin iddiası / önerisi | Hüküm | Gerekçe |
|---|---|---|---|
| 1 | Sinyal kanıtlanmadan altyapıya boğulma riski; önce en riskli bilimsel varsayımı test et | ✅ Kabul | Kullanıcının CLAUDE.md'sindeki "fonksiyonel iskelet önce" ilkesiyle aynı; Claude'un daha önce önerdiği yalın yol da buydu |
| 2 | Hat A'yı (gece çizgi dedektörü) kapat | ✅ Kabul | A3'te 30'da 1; Araştırma 2 fiziksel sınırı gösterdi. Negatif sonuç olarak belgelenir |
| 3 | NASADEM − GLO-30 farkı ~3.9 m gürültü tabanı; düzleştirme dalgası 1950–95 | ✅ Kabul (plandan çıkar) | Farklı bant/mevsim/çözünürlük; 2–4 m sinyal gürültünün altında. Zaman argümanı orta güvenli ama ilk argüman yeterli |
| 4 | 5 yıllık medyan + 5/5 kalıcılık, münavebeli tarlada ekin ve toprak izini ezer; yüzey durumuna koşullu (çıplak toprak yılları / tahıl yılları) analiz | ✅ Kabul (düz yerleşim kolu için) | Höyük için kalıcılık doğru (kalıcı nesne); düz yerleşimin toprak izi ise sadece çıplak yıllarda çıkar |
| 5 | PU sınırını mimariyle aş: GEE Community veya STAC/COG | ✅ Doğrulandı | GEE noncommercial Community Tier 150 EECU-saat/ay (Nisan 2026'dan beri). Daha iyisi: AWS `sentinel-cogs` (Sentinel-2 L2A COG) hesapsız `--no-sign-request` erişim + Earth Search STAC API → PU'suz, sahne bazlı, Actions'tan çalışır |
| 6 | "En silik bilinen yere çapa" yanlış; eşiği insan triage bütçesine sabitle, Recall@Fixed-FP ölç | ✅ Kabul | Tek uç noktaya eşik bağlamak varyansı patlatır; sabit yanlış alarm bütçesi doğru tasarım |
| 7 | Faz C pencereleri %67 çakışıyor; ayrık pencereler (Ağu–Eyl / Eki–Kas / Ara–Şub), ≥25 kazılmamış bilinen yer | ✅ Kabul | Çakışan pencere ayırt etmez; 10 yer güç vermez |
| 8 | Kazılmış/çitli yerleri ayar setinden çıkar (dedektör kazı çukurunu öğrenir) | ✅ Kabul — önemli | Kınık, Kültepe, Amorium kazılı; LLM testindeki "kolay pozitifler" sorunuyla aynı |
| 9 | Komşu hücre ayrımı otokorelasyonlu; havzalar arası blok çapraz doğrulama, jeolojiye göre katmanla | ✅ Kabul | Dış testimiz kısmen buydu (18 hücre, 3 il); jeoloji katmanı eklenecek |
| 10 | Aylık canlı kanarya PU israfı; sadece kod/parametre değişiminde önbellekten CI'da | ✅ Kabul | Girdi değişmezse çıktı değişmez; amaç regresyon yakalamak |
| 11 | Telegram botu, nabız, otomatik müze maili, ağırlıklı öncelik motorunu kes; sadece sert eleme maskeleri | ✅ Büyük ölçüde kabul | Tek kişilik projede bakım yükü. **Korunan:** public repodaki aday görüntülerinin şifrelenmesi (güvenlik açığı, pazarlıksız) ve tek satırlık bildirim |
| 12 | CORONA (+ KH-9) birincil keşif verisi olsun; Esri Wayback / Google Earth tarihsel + MTA jeoloji insan triage'ına | ✅ Kabul (insan kolu) | Otomatik kullanım: CORONA Atlas CC BY-SA (doğrulandı); Esri/Google sadece göz (koşullar) |
| 13 | FABDEM (ağaç/bina arındırılmış 30 m) test et | ⏳ Test edilir | CC BY-NC-SA, ticari değil → uygun. Köy yanı höyükleri aşırı düzleştirme riski: bilinen höyüklerde geri bulma testiyle |
| 14 | Darboğaz: aday için veri, doğrulama için uzman + kapalı envanter | ✅ Kabul | Önceki analizlerle tutarlı |

## Gemini'nin hatalı/eksik noktaları
- AWS `sentinel-cogs` seçeneğini aradı ama önermedi; PU sorununun en temiz çözümü bu.
- "Kanarya bilimsel değil" doğru; ama Telegram/şifreleme kesilirken public repo aday görüntüsü açığını ayırmadı.
