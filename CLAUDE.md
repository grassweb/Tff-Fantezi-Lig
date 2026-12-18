# TFF Fantezi Lig kadro seçimi

- Kullanıcı haftalık kadro istediğinde **varsayılan olarak yalnızca basit modeli** (`simple_model.py`: maç başına puan × (1 + kazanma ihtimali)^1.5 × (0.3 + 0.7 × son 3 haftada 60+ dk oranı)) kullan ve sonucunu ver. Detaylı modeli (`model.py`) sadece özellikle istenirse çalıştır.
- Akış: `python3 fetch.py <haftanın ilk maç günü> <son maç günü>` ile veriyi indir (TFF_EMAIL, TFF_PASSWORD, FMD_EMAIL, FMD_PASSWORD ortam değişkenleri gerekir), sonra `python3 simple_model.py .` çalıştır.
- Sakat, cezalı ve takımdan ayrılmış oyuncular alınmaz. Son kayıt haftanın ilk maçından 1 saat öncedir.
- `data/` klasörü hesaplardan çekilen veridir; commit edilmez.
- Formül her hafta güncellenmeden önce `python3 backtest.py .` ile geçmiş haftalarda test edilir (FMD maç öncesi ihtimalleri 5. haftadan itibaren var). 18 Aralık 2026 testi (5-15. haftalar): form × (0.5 + kazanma) 712 puan, en iyisi 713; formül korundu.
- `compare_models.py`: basit model ile FMD tarzı simülasyon modelini (`sim_model.py`) karşılaştırır. 18 Aralık 2026 (5-15. haftalar): basit 712, simülasyon 635, karışım 685; basit model korundu.
- 18 Aralık 2026 formül araması (`formula_search.py`, TFF + FMD tüm verileri, 648 yöntem, 6-15. haftalar): en iyi maç başına puan × (1+kazanma)^1.5 × süre (732); eski form × (0.5+kazanma) 678; öğrenen modeller, simülasyon ve bileşen modeli daha kötü. Basit model bu formüle geçirildi.
- Haftalık akış: veriyi çek → `python3 formula_search.py .` ile testi biten haftayı da ekleyerek yeniden çalıştır → kullanılan formülün sırasını kullanıcıya bildir → kadroyu `simple_model.py` ile ver.
- Formül değiştirme kuralı: başka bir formül tüm test haftalarında en az ~20 puan önde olmalı, haftalar yeniden örneklendiğinde %90'dan fazla öne geçmeli ve aynı aileden formüller de önde olmalı. Aksi halde formül korunur (her hafta "en iyiye geçmek" testte 642'ye karşı 732 ile kaybetti).
- 18 Aralık 2026 katsayı taraması (`coef_search.py`, 525 kombinasyon): şimdiki c=1, e=1.5, a=0.3, n=3 → 732 (21.); en iyi 740 (+8, yeniden örneklemede %63) — fark gürültü, katsayılar korundu. c ve e birlikte bir 'sırt' oluşturuyor: (1, 1.5), (1.5, 2), (2, 2–2.5), (3, 2.5–3) hepsi ~730.
- Nostradamus = FMD Prediction Challenge (doğru tahmin 100 − FMD yüzdesi puan). 18 Aralık 2026 testi (`nostradamus.py`, 506 maç, 34 hafta, tüm ligler 15.718 maç eğitim): FMD favorisi 11962, keskinleştirme 11975 (+13, gürültü), lojistik 11754, gradient boosting 11757. Kural: her maçta beklenen puanı (q × (100 − 100q)) en yüksek seçenek = pratikte FMD favorisi.
