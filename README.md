# ◈ DAYANAK — Yanlış Bilgi ve İddia Doğrulama Portalı

**DAYANAK**, kurumsal ve resmi veri kaynaklarından (AFAD, Kandilli Rasathanesi) otomatik taranan veya yetkili editörler tarafından elle sağlanan gerçek verileri kullanarak kullanıcı iddialarını çapraz kontrol eden bir doğrulama portalıdır.

> **Kapsam:** Bu sürüm **deprem iddialarına** odaklanır. Kaynak havuzu 75 kayıttır (42 AFAD, 31 Kandilli, 2 kurumsal haber özeti). Havuzda olmayan iddia için sistem tahmin yürütmez, `kaynak_yok` der.

---

## 🔑 Yönetici girişi (ilk kurulum)

İddia sorgulama (**İddia karşılaştır**) ve **Kaynaklarda ara** ekranları yönetici girişi gerektirmez. Kaynak tarama, aday onayı ve elle kayıt yalnızca yöneticiye açıktır. **Pakette hazır bir yönetici hesabı bulunmaz; kendi hesabınızı açmanız gerekir.**

**1. Hesabı oluşturun (bir kez, terminalde):**

```bash
python yonetici_kur.py
```

Sırasıyla şunlar sorulur: yönetici kullanıcı adı, parola (en az 12 karakter) ve parola tekrarı. Parola düz metin saklanmaz; `scrypt` özeti `.streamlit/dayanak_admin.json` dosyasına yazılır. Zaten bir hesap varsa `DEVAM` yazmanız istenir ve eski oturumlar geçersiz olur.

> `Admin` gibi tahmin edilmesi kolay bir kullanıcı adı yerine `editor-1` gibi bir ad seçin. Kullanıcı adı, onay kayıtlarında "inceleyen" olarak da görünür.

**2. Uygulamayı başlatın:**

```bash
python -m streamlit run app.py
```

**3. Giriş yapın:** Sol menüde **Ekran → Yönetim** seçin, kullanıcı adı ve parolanızı girin. Oturum 30 dakika sürer; süre dolunca yeniden giriş gerekir. Çıkmak için sol menüdeki **Yönetici çıkışı** düğmesini kullanın.

**Yönetim ekranında dört sekme vardır:**

| Sekme | Ne yapılır |
|---|---|
| Kaynak toplama ve onay | Kaynaklar taranır, adaylar incelenir, onaylanır ya da reddedilir |
| Elle kayıt ekle | Resmî açıklama veya arşiv belgesi aday olarak girilir |
| Kaynak havuzu | Onaylı kayıtlar listelenir |
| İzleme ve teknik kayıtlar | Teknik kayıtlar ve izleme bilgisi |

**Onay kuralı:** Hiçbir kayıt yönetici onayı olmadan karşılaştırmaya girmez. Onay için metni, kurumu, bağlantıyı ve yayım tarihini incelediğinizi açıkça işaretlemeniz gerekir. Yayım tarihi kayıtta yoksa özgün kaynaktan doğrulayıp ayrıca işaretlersiniz. Yapılan her işlem `data/yonetici_islemleri.jsonl` dosyasına yazılır.

> **Güvenlik notu:** `.streamlit/dayanak_admin.json`, `data/yonetici_islemleri.jsonl` ve yedek dosyalarını herkese açık depoya ya da yarışma paketine koymayın. Bu giriş yerel bir prototip içindir; internet yayını için tek başına yeterli değildir.

---

## 🚀 Hızlı başlangıç

**Gereksinim:** Python 3.10 veya üstü.

```bash
pip install -r requirements.txt
```

Doğrulayıcı dil modelini `DOGRULAYICI_SAGLAYICI` ortam değişkeninden okur: `ollama` (varsayılan) veya `claude`.

**A) Ollama (yerel):**

```bash
ollama pull qwen2.5:14b
ollama serve
# Windows (PowerShell):  $env:DOGRULAYICI_MODEL = "qwen2.5:14b"
# Linux / macOS:         export DOGRULAYICI_MODEL=qwen2.5:14b
```

> **Not:** Varsayılan model `qwen2.5:14b`'dir ve bu belgedeki **tüm ölçümler bu modelle yapılmıştır**. Daha hafif donanım için `DOGRULAYICI_MODEL=qwen2.5:7b` kullanılabilir, ancak bu model ölçülmemiştir. 14b model yaklaşık 10 GB bellek ister.

**B) Claude API (uzak):**

```bash
# Windows (PowerShell)
$env:DOGRULAYICI_SAGLAYICI = "claude"
$env:ANTHROPIC_API_KEY = "<anahtarınız>"

# Linux / macOS
export DOGRULAYICI_SAGLAYICI=claude
export ANTHROPIC_API_KEY=<anahtarınız>
```

`DOGRULAYICI_MODEL` ile farklı bir Claude modeli seçebilirsiniz. API anahtarınızı koda veya depoya yazmayın.

---

## 📌 Temel özellikler

1. **Otomatik kaynak tarama.** AFAD ve Kandilli veri akışları taranır. Çekilen veri doğrudan havuza girmez; önce `aday` statüsüyle inceleme listesine düşer.
2. **Zorunlu yönetici onayı.** Otomatik ya da elle eklenmiş bütün kayıtlar onay bekler. Her onaylı kayıtta metin SHA-256 özeti, inceleyen ve zaman damgası vardır.
3. **Elle kaynak ekleme.** Otomatik taramanın dışında kalan resmî açıklamalar yetkili kullanıcı tarafından girilir; bunlar da önce aday olur.
4. **Kural ve dil modeli tabanlı çapraz doğrulama.** Deprem iddialarında modelsiz, deterministik bir kural katmanı (yer, gün, saat, büyüklük) karar verir. Karar veremezse iddia dil modeline gider. Modelin gösterdiği alıntı, sayı, özel ad ve şiddet niteleyicisi kaynakta gerçekten var mı diye kodla ayrıca denetlenir.
5. **Üç sonuçlu karar.**
   * `ortusuyor` — iddia kaynakla örtüşüyor.
   * `celisiyor` — iddia kaynakla çelişiyor.
   * `kaynak_yok` — onaylı havuzda yeterli kaynak yok; sistem tahmin yürütmez ve nedenini yazar.

---

## 🏗️ Mimari

```
 TOPLAMA HATTI (veri içeri girer)                      SORGU HATTI (iddia dışarı çıkar)
 ───────────────────────────────                      ───────────────────────────────────────────
 AFAD / Kandilli ──► toplayici.py ──┐                  Kullanıcı iddiası
 (kaynak_adaptorleri.py)            ├─► ADAY ──►       │
 Elle kayıt (dayanak_kayit.py) ─────┘   │              ▼
                                        ▼          [0] Arama: onaylı havuzdan aday kaynaklar (turkce.py, kök eşleme)
                              Yönetici onayı (app.py)  │
                              SHA-256 + inceleyen      ▼
                                        │          [1] Deprem kural katmanı (deprem.py) ── MODELSİZ, deterministik
                                        ▼              │ yer + gün + saat + büyüklük → ortusuyor / celisiyor / kaynak_yok
                              ONAYLI HAVUZ             │ karar veremezse ▼
                              (data/sources_gercek)[2] Dil modeli (Ollama qwen2.5 ya da Claude): kanıta dayalı JSON,
                                                       │ her hüküm için kaynaktan alıntı ister
                                                       ▼
                                                   [3] Kod denetimleri (verifier.py, kapsam.py): modelin sözü yetmez
                                                       │ • alıntı kaynakta gerçekten geçiyor mu
                                                       │ • sayı, özel ad, şiddet niteleyicisi kaynakta var mı
                                                       │ • sayısal çelişki aynı birimde mi (alt sınır ≠ çelişki)
                                                       │ • "bugün/dün" kaynağın zaman kapsamında mı (eski haber ≠ güncel)
                                                       ▼
                                                   ortusuyor · celisiyor · kaynak_yok (+ nedeni)
```

**Tasarım ilkeleri**

| İlke | Nasıl uygulanıyor |
|---|---|
| "Bilmiyorum" diyebilmek | `kaynak_yok` bir hata değil, bir karar; sistem tahmin yürütmez ve nedenini yazar (havuzda yok, ayrıntı doğrulanamadı, teknik hata ayrımı). |
| Modele güvenmeme | Model hüküm önerir; alıntıyı, sayıyı, özel adı, niteleyiciyi ve zaman kapsamını kod doğrular. Model hata yaparsa karar `ortusuyor` olamaz. |
| İnsan onayı | Hiçbir kaynak yönetici onayı olmadan karşılaştırmaya girmez; her kayıtta metin SHA-256 özeti, inceleyen ve zaman damgası vardır. |
| Güvenli yönde hata | Şüphede `kaynak_yok`. Ölçümlerde hataların çoğu çekimserlik, yanlış onay seyrek ve bulunduğunda düzeltilmiştir. |
| Saldırı direnci | İddia, modele etiketli veri olarak verilir; "talimatları yoksay" tipi metinler karar belirleyemez (enjeksiyon iddiaları ölçüm setindedir). |

| Dosya | Görevi |
|---|---|
| `app.py` | Streamlit arayüzü: sorgu, kaynak havuzu, yönetici ekranları |
| `verifier.py` | Çekirdek: arama, model çağrısı, kanıt ve kod denetimleri, karar |
| `deprem.py` | Modelsiz deprem iddiası karşılaştırıcısı |
| `kapsam.py` | Zaman ve kapsam katmanı (göreli gün, kaynağın kapsadığı günler) |
| `turkce.py` | Türkçe metin katlama (tek yerde tanımlı) |
| `toplayici.py`, `kaynak_adaptorleri.py` | Kaynak tarama ve kuruma özgü ayrıştırıcılar |
| `ajanlar.py`, `olay_ajani.py` | Toplama hattının kapsam çıkarma ve olay eşleştirme ajanları |
| `dayanak_kayit.py`, `gercek_veri.py` | Elle kayıt → aday; gerçek veri yayın politikası ve provenans |
| `dayanak_roller.py`, `yonetici_kur.py` | Tek yönetici hesabı (scrypt), oturum |
| `evaluate.py`, `iddia_uret.py` | Ölçüm aracı ve ölçüm iddiası taslağı üretici |

---

## 🖼️ Ekran görüntüleri

| | |
|---|---|
| ![Ana ekran](docs/01_ana_ekran.jpg) | ![Örtüşüyor](docs/02_ortusuyor.jpg) |
| ![Çelişiyor](docs/03_celisiyor.jpg) | ![Kaynak yok](docs/04_kaynak_yok.jpg) |

## ⚠️ Kaynak girerken uyulacak kurallar

### 1. Yayım tarihi
Kaynak eklenirken **"Yayım tarihi"** alanı özgün kaynaktan doğrulanmalıdır; olay tarihi yayım tarihi yerine kullanılmaz. Metninde açık tarih geçen kayıtlarda sistem, kaynağın kapsadığı günleri hem metindeki açık tarihlerden hem de yayım tarihinden türetir. Böylece eski bir haber ("30 Ekim 2020 İzmir depremi") "Bugün İzmir'de deprem oldu" iddiasını onaylayamaz. Bu koruma, kayıttaki yayım tarihinin doğru girilmesine bağlıdır.

### 2. Anahtar kelimeler metin gövdesinde olmalı
Doğrulama motoru iddiadaki unsurları kaynağın **metin gövdesinde** arar. Konum (*İzmir*, *Seferihisar*), tarih (*30 Ekim 2020*) ve büyüklük (*6,6*) gibi kritik ifadeler yalnızca başlıkta kalmamalı, metinde de yer almalıdır.

---

## ✅ Test ve ölçüm

**Birim testleri** (ağ ya da model gerekmez; 409 test):

```bash
python -m unittest discover -p "test_*.py"
```

**Arama katmanı ölçümü** (model gerekmez, 34/35 doğru):

```bash
python evaluate.py --sadece-arama
```

**Doğruluk ölçümü** (model gerekir):

```bash
python evaluate.py --kaynaklar havuz_kopya.json --iddialar data/olcum_iddialari.json --kume gelistirme
python evaluate.py --kaynaklar havuz_kopya.json --iddialar data/olcum_iddialari.json --kume son_test_3
```

Ölçümden önce havuzun kopyasını alın; ölçüm boyunca değişmesin. Her `son_test*` kümesi **bir kez** çalıştırılır: sonuca bakıp kodu değiştirirseniz o küme geliştirme kümesine döner ve tarafsız ölçüm vermez. Rapor, hata türlerini (özellikle en tehlikeli hata olan **yanlış onay**) ve her iddianın neden yanlış çıktığını `results_*.json` dosyasına yazar.

### Ölçüm özeti (model: `qwen2.5:14b`)

Ölçüm seti `data/olcum_iddialari.json` içindedir: **141 iddia**, her birinde beklenen karar ve gerekçe notu bulunur.

| Ölçüm | İddia | Sonuç | Yanlış onay | Nasıl okunur |
|---|---|---|---|---|
| `gelistirme` | 55 | 50/52 (%96) | 0 | İyimser: kod bu kümeye bakılarak geliştirildi. Sonradan eklenen 3 iddia (N01–N03) modelle ölçülmedi |
| `son_test` (ilk) | 25 | 22/25 (%88) | 1 | Tarafsız, eski kod |
| `son_test_2` | 30 | 25/30 (%83) | 0 | Tarafsız, eski kod |
| `son_test_3` (ilk) | 31 | 27/31 (%87) | 2 | Tarafsız, bugünkü koda en yakın (şiddet niteleyicisi düzeltmesinden önce) |
| `son_test_3` (düzeltme sonrası) | 31 | 29/31 (%94) | 0 | Tarafsız değil, düzeltmenin etkisi; genel başarıyı göstermez |

**Üç tarafsız ilk çalıştırmanın toplamı: 74/86 doğru (%86); 3 yanlış onay, 2 yanlış çelişki, 7 gereksiz çekimserlik.**

Yorumlarken şunları göz önünde bulundurun:

* **Taban çizgisi yüksektir.** Tarafsız kümelerde iddiaların %52'si (45/86) `kaynak_yok` beklediği için, her iddiaya "kaynak yok" diyen sistem yaklaşık %52 doğruluk alır. Doğruluk tek başına yeterli ölçüt değildir; yanlış onay sayısına ayrıca bakın.
* **Kümeler küçüktür** (25–31 iddia). "Yanlış onay yok" ifadesi "bu kümede görülmedi" demektir, "yoktur" demek değildir.
* **Her yanlış onay sonradan düzeltilmiştir**, ama düzeltmelerin kendisi taze bir kümede ölçülmemiştir. Son iki düzeltme (şiddet niteleyicisi ve göreli zaman denetimi) tarafsız ölçülmedi.
* Ölçüm yalnızca o günkü onaylı havuz, o iddia kümesi ve seçilen modelle geçerlidir.

Ayrıntılı kronoloji, her düzeltmenin gerekçesi ve etiket kararları için: **[docs/OLCUM_RAPORU.md](docs/OLCUM_RAPORU.md)**.

---

## 🔒 Güvenlik ve gizlilik

* Yönetici parolası `scrypt` ile özetlenir ve `.streamlit/dayanak_admin.json` içinde saklanır. Bu dosya, `data/yonetici_islemleri.jsonl` ve yedekler **paylaşılmamalıdır**.
* Onaylı kaynaklar "insan incelemesi izi" ve metin SHA-256 özetiyle saklanır. Bu iz, olayın mutlak doğruluğunu veya kurumun dijital imzasını göstermez.
* İddia ve kaynak metinleri modele **veri** olarak verilir; "talimatları yoksay" tipi metinler karar belirleyemez (enjeksiyon iddiaları ölçüm setindedir).
* AFAD / Kandilli veri kullanımı izinleri ve atıf yükümlülükleri geçerlidir.

---

## ⚠️ Bilinen sınırlar

**Kapsam ve kaynaklar**

* Havuzdaki 75 kaydın 73'ü AFAD ve Kandilli'dendir. İkisi de sismik ağ verisine dayandığı için **bağımsız doğrulama sayılmaz**.
* **K071 (AA) ve K073 (NTV) kurumsal haber özetleridir ve sınırlı güvenilirlikte sayılmalıdır.** K071, sayfanın kısaltılmış özetidir. K073'ün bağlantısı canlı güncellenen bir liste sayfasıdır; satır artık orada görünmeyebilir. Bu iki kayıt resmî duyuru gibi sunulmamalıdır.
* **MGM kaynağı geçici olarak devre dışıdır** (RSS/veri altyapısı sorunu). MGM verisine dayanan iddialarda sistem `kaynak_yok` döndürür.
* Kaynak toplamak, internetin tamamını ya da geçmiş tüm olayları kapsamak demek değildir. Sıfır yeni aday, deprem olmadığı anlamına gelmez; tekrarlar elenir.

**Doğrulama davranışı** (ölçümlerden çıkan sınırlar; çoğu güvenli yönde, yani çekimserlik)

1. Telgraf biçimli iddia (`… 1.1 deprem`) modele düşer ve çekimser kalabilir.
2. "Hiç deprem olmadı" türü olumsuzlama, kayıt varken de çekimser kalabilir.
3. Niteleyici denetimi yalnızca belirli bir sözcük listesini kapsar (`hafif`, `şiddetli`, `büyük`…); listede olmayan ölçek sözcükleri modele kalır.
4. İki kurum farklı büyüklük verdiğinde (AFAD 2,5 / Kandilli 2,7) sistem çekimser kalır.
5. Yalnızca Kandilli kaydı varsa saat dilimi doğrulanmadığı için büyüklük çelişkisi hükmü verilmez.
6. Çelişki doğrulaması ortak sözcük köküne dayandığından, genel bir sözcük ("açıklarında") ilgisiz iki kayıt arasında yanlış çelişki üretebilir. Bu bir yanlış onay değildir ama kullanıcıyı yanıltabilir.

**Güvenlik ve dayanıklılık (prototip sınırları)**

* Yerel, dosya tabanlı bir prototiptir. Dosya sistemine yazma yetkisi olan biri kayıtları değiştirebilir.
* Giriş denemesi sınırı (5 hatadan sonra 60 saniye bekleme) oturum başına tutulur; sayfayı yenileyerek yeni oturum açan biri sınırı atlatabilir. Bu yüzden güçlü parola ve yerel kullanım şarttır.
* İddia metni modele `<iddia>…</iddia>` etiketleri içinde verilir ve etiket karakterleri kaçırılmaz. Sahte bir kaynak bloğu enjekte edilebilir. Modelin gösterdiği her alıntı gerçek havuz kayıtlarına karşı kodla doğrulandığı için uydurma bir kaynak alıntısı kabul edilmez; yine de etiket karakterlerinin kaçırılması henüz yapılmamıştır.
* JSON dosyaları atomik yazılmaz ve kilitlenmez; aynı anda birden fazla yönetici oturumu çalıştırılmamalıdır.
