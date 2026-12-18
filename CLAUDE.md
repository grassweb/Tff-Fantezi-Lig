# TFF Fantezi Lig kadro seçimi

- Kullanıcı haftalık kadro istediğinde **varsayılan olarak yalnızca basit modeli** (`simple_model.py`: form × (0.5 + kazanma ihtimali)) kullan ve sonucunu ver. Detaylı modeli (`model.py`) sadece özellikle istenirse çalıştır.
- Akış: `python3 fetch.py <haftanın ilk maç günü> <son maç günü>` ile veriyi indir (TFF_EMAIL, TFF_PASSWORD, FMD_EMAIL, FMD_PASSWORD ortam değişkenleri gerekir), sonra `python3 simple_model.py .` çalıştır.
- Sakat, cezalı ve takımdan ayrılmış oyuncular alınmaz. Son kayıt haftanın ilk maçından 1 saat öncedir.
- `data/` klasörü hesaplardan çekilen veridir; commit edilmez.
- Formül her hafta güncellenmeden önce `python3 backtest.py .` ile geçmiş haftalarda test edilir. 18 Aralık 2026 testi (2-15. haftalar): form × (0.5 + kazanma) 26 formül içinde 2. (873 puan, en iyisinden 3 puan geride); formül korundu.
