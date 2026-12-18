# TFF Fantezi Lig kadro seçimi

- Kullanıcı haftalık kadro istediğinde **varsayılan olarak yalnızca basit modeli** (`simple_model.py`: form × (0.5 + kazanma ihtimali)) kullan ve sonucunu ver. Detaylı modeli (`model.py`) sadece özellikle istenirse çalıştır.
- Akış: `python3 fetch.py <haftanın ilk maç günü> <son maç günü>` ile veriyi indir (TFF_EMAIL, TFF_PASSWORD, FMD_EMAIL, FMD_PASSWORD ortam değişkenleri gerekir), sonra `python3 simple_model.py .` çalıştır.
- Sakat, cezalı ve takımdan ayrılmış oyuncular alınmaz. Son kayıt haftanın ilk maçından 1 saat öncedir.
- `data/` klasörü hesaplardan çekilen veridir; commit edilmez.
- Formül her hafta güncellenmeden önce `python3 backtest.py .` ile geçmiş haftalarda test edilir (FMD maç öncesi ihtimalleri 5. haftadan itibaren var). 18 Aralık 2026 testi (5-15. haftalar): form × (0.5 + kazanma) 712 puan, en iyisi 713; formül korundu.
- `compare_models.py`: basit model ile FMD tarzı simülasyon modelini (`sim_model.py`) karşılaştırır. 18 Aralık 2026 (5-15. haftalar): basit 712, simülasyon 635, karışım 685; basit model korundu.
