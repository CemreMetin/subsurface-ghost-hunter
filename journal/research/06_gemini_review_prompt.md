Sen uzaktan algılama arkeolojisi ve veri hattı mühendisliği konusunda deneyimli, eleştirel bir hakemsin. Aşağıdaki projenin planını gözden geçirmeni istiyorum. Övgüye ihtiyacım yok; zayıf noktaları, yanlış varsayımları ve daha iyi alternatifleri bul.

## 1. Proje
- **Ne:** Orta Anadolu'da (önce Niğde ovaları) kayıtsız arkeolojik yerleşimleri bulmaya çalışan, sıfır bütçeli, açık veriyle çalışan bir hobi projesi. Sonunda CV/LinkedIn'de yayımlanacak; bu yüzden bilimsel disiplin (ön kayıt, sonuç defteri, negatif sonuçların yayımlanması) önemli.
- **Etik:** Koordinatlar repoda şifreli. Kazı yok. Güçlü bir aday çıkarsa müzeye bildirilir (2863 sayılı Kanun).
- **Mevcut veri:** Sentinel-2 L2A (5 yıllık medyan, 10–20 m), Copernicus GLO-30 DEM (30 m), ESA WorldCover 10 m, OSM/Wikidata/Vici envanteri. Ayda 10,000 ücretsiz Copernicus işlem birimi (PU); 2×2 km'lik 5 yıllık bir karo ≈ 41–44 PU.
- **Altyapı:** Public GitHub repo, her gece GitHub Actions ile tarama, haftalık insan kontrolü (triage). Tek kişi.

## 2. Mevcut sistem
- **Hat A (gece, çizgi dedektörü):** 10 m NDVI'da high-pass + 5 yıl kalıcılık + Canny/Hough; gömülü duvar/yol çizgisi arar. Vetolar: OSM yolları, yerleşim, normal renkli görüntüde görünür olma, kadastro, tek yıllık iz.
- **Hat B (höyük hunisi):** DEM'de düz ova üzerindeki kubbeler → 0 PU ön eleme (envanter, WorldCover, enerji direği, volkanik kaya) → envanterde olmayanlar için 5 yıllık Sentinel-2 (NDMI/BSI kuru-çıplak çekirdek, kalıcılık) → triage.

## 3. Ölçülmüş sonuçlar (gerçek veri)
- DEM ile 4,987 km² tarandı: 170 aday → 83 Sentinel-2 kontrolü → 9 geçti → triage'da 9'u da reddedildi (0 onay).
- Bilinen höyük geri bulma: Niğde'de 4/9 (%44); Niğde dışında 18 hücrede 11/27 (%41).
- Kaçan höyüklerin teşhisi: çoğu engebeli/ova kenarı arazide; biri (5.4 m, düz ova) kubbe şekil filtresine takıldı; aday listesi kesimi (top 60) bir bölgede 37 adayı gizlemişti.
- Eşik gevşetme denemesi Niğde'de +22 puan gösterdi, ama **önceden kayıtlı dış-bölge testinde** sadece +3.7 puan verdi → reddedildi (aşırı uyum).
- Hat A, 10 bilinen yerin 3 mevsimi üzerinde (30 yer-mevsim) sadece 1 tespit yaptı.
- LLM kör testi (6 bilinen yer + 8 reddedilmiş aday, isimsiz paneller): Claude Opus 4/6 + 1 yanlış alarm; Haiku 3/6; Gemini Flash Lite 5/6 ama 8 negatifin 5'ine de "var" dedi. Hiçbiri gömülü/silik yerleri (Faustinopolis, Amorium) yakalamadı → sistemde API LLM'i yok.
- Bilinen yerlerde en güçlü sinyal: yaz sonu penceresinde NDMI/BSI kuru-çıplak leke (ör. Kınık, Kültepe robust z ≈ −2.2 / −2.5, 5/5 yıl); Faustinopolis ve Amorium sinyali sonbahar penceresinde.

## 4. Literatürden çıkardığımız sonuçlar (dört derin araştırma, kısmen doğrulandı)
- Orta Anadolu yüzey araştırması zayıf (0.45–4.5 yer/100 km²; yoğun araştırılan bölgelerde ≥10). Yerlerin %75'i ≤3 ha.
- Basit ağırlıklı öncelik katmanları neredeyse işe yaramıyor (bir çalışmada Kvamme kazancı ≈ 0.065); dönem bazlı ANN modeli uygun alanı %35'e indirmiş (Bor ovası, 2026).
- Sentinel-2 0.5–1 m duvarları ve <20–30 m yapıları göremez; Geç Roma/Bizans köyleri (1–18 ha) görülebilir ölçekte.
- Düz tarlaya yerleşim büyük ölçüde Erken Bizans'ta; tarih öncesi yerleşim höyüklerde.
- Dolan yelpazelerde düz yerler 1.5–8 m altında; stabil yüzeylerde birikim ~0. Pulluk 20–30 cm.
- 2–3 m'lik höyük için ≤10–12 m DEM gerekiyor; TanDEM-X 12 m, Copernicus EEA-10 ve HGM vatandaşa kapalı/ücretli.
- CORONA KH-4B (1967–72, ~1.8 m) CC BY-SA ile otomatik kullanılabilir; GÖKTÜRK-2 (2.5 m) e-Devlet ile ücretsiz (kullanım koşulları okunmadı).
- Toprak izi mevsimi konusunda kaynaklar çelişiyor (Temmuz–Ekim vs Kasım–Nisan).

## 5. Plan v2
| Faz | İçerik |
|---|---|
| A. İskelet | Şifreli durum dosyası, bekleyenler kuyruğu (aynı DEM tepesi 30 m içinde birleşir, reddedilen adayın yakınındaki yeni aday gizlenmez), haftalık Telegram nabzı, aylık "kanarya" (bilinen yerleri yeniden bulamazsa alarm), aday görüntülerinin şifrelenmesi |
| B. Höyük hattı buluta | DEM hunisi Actions'ta hücre hücre; aday listesi kesimi kaldırılır; NASADEM(2000)−GLO-30(2011–15) farkıyla düzleştirilmiş höyük katmanı |
| C. Toprak izi penceresi | Bilinen yerlerde ön kayıtlı test: Eylül–Kasım vs Ekim–Aralık |
| D. "Buna bak" kapısı | Eşik en silik bilinen yere göre kalibre edilir, başka bölgede test edilir; her adaya otomatik CORONA 1968 kesiti; Telegram butonları |
| E. Dosya + mail | Onaylanan adaya dosya, müzeye bildirim taslağı (gönderen insan) |
| Ö. Öncelik katmanları | Roma yolu koridorları (Itiner-e), rakım bandı, stabil/dolan yüzey, az araştırılmış bölge; her katman Kvamme kazancı ölçülmeden girmez; bütçenin %20'si kuraldan bağımsız |
| Park | ML sıralayıcı, radar (Sentinel-1/NISAR), hiperspektral, diğer iller |

**Bütçe önerisi:** Gece çizgi dedektörünün PU payını toprak izine ve höyük doğrulamasına kaydırmak.
**Elle yapılacak:** GÖKTÜRK-2 kullanım koşullarını okumak; Bor ovası çalışmasının yazarıyla (yerel üniversite) iletişim — ince DEM, TAY kontrolü ve uzman doğrulaması için.

## 6. Senden istediklerim
1. **En büyük 3 risk:** Bu plan neden hiçbir şey bulamayabilir? Her biri için somut önlem.
2. **Fazların sırası:** Bulma ihtimalini en hızlı artıracak sıra bu mu? Değiştirirsen gerekçesiyle.
3. **Kaçırdığımız yöntem veya veri:** Sıfır bütçeyle, Türkiye'de vatandaş olarak erişilebilen, bizim 30 m DEM / 10 m Sentinel-2 sınırımızı aşacak bir şey var mı? (Varsa erişim yolu ve lisansıyla; uydurma, emin değilsen "doğrulanmadı" yaz.)
4. **Ölçüm tasarımı:** Kalibrasyon (en silik bilinen yere çapa, ayar/test bölgesi ayrımı, kanarya) ve önceden kayıt yaklaşımımızda hata var mı?
5. **Kesilecek şey:** Tek kişilik bir hobi projesi için bu plandan neyi tamamen çıkarırdın?
6. **Gerçekçi beklenti:** Bu yöntemle "doğrulanmış yeni yer" bulmanın önündeki asıl darboğaz ne: veri, yöntem, yoksa uzman doğrulaması?

Cevap biçimi: her soru için kısa başlık, madde madde gerekçe, sonunda "Bu planda değiştireceğim 5 şey" listesi (öncelik sırasıyla). Kaynak gösterdiğin her iddia için güven derecesi (yüksek/orta/düşük) yaz.
