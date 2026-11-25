"""Türkçe karakter eşleştirme testleri.

Kandilli kayıtları BÜYÜK HARFLİ ve AKSANSIZdır (SIMAV, KUTAHYA, SINDIRGI, CINARCIK, KAGITHANE); kullanıcılar ve AFAD Türkçe
karakterle yazar (Simav, Kütahya, Sındırgı, Çınarcık, Kağıthane). I/ı/i/İ, S/Ş, O/Ö, C/Ç, U/Ü, G/Ğ farkı her katmanda kaçmamalı:
ortak katlama modülü, kök çıkarma (alıntı/özel ad/çelişki denetimleri), arama indeksi ve arayüzdeki "Kaynaklarda ara".
Ağ ve model gerekmez."""
import ast
import json
import types
import unittest
from datetime import date
from pathlib import Path

import turkce
import verifier as v
from deprem import ILLER
from gercek_veri import onay_damgasi
from test_olcum_araclari import havuz_kayitlari

# (Kandilli yazımı, Türkçe yazım)
CIFTLER = [("SIMAV", "Simav"), ("KUTAHYA", "Kütahya"), ("SINDIRGI", "Sındırgı"), ("CINARCIK", "Çınarcık"),
           ("PINARBASI", "Pınarbaşı"), ("KAGITHANE", "Kağıthane"), ("DOGANSEHIR", "Doğanşehir"), ("GORDES", "Gördes"),
           ("AKOREN", "Akören"), ("ISTANBUL", "İstanbul"), ("MUGLA", "Muğla"), ("SIRNAK", "Şırnak"), ("USAK", "Uşak"),
           ("IGDIR", "Iğdır"), ("ISPARTA", "Isparta"), ("USKUDAR", "Üsküdar"), ("OZALP", "Özalp"), ("CORUM", "Çorum")]


def kandilli_yazimi(s: str) -> str:
    """Bağımsız türetim (turkce.py'den ayrı): Kandilli'nin yaptığı gibi Türkçe harfleri ASCII büyük harfe çevir."""
    for a, b in {"ç": "C", "Ç": "C", "ğ": "G", "Ğ": "G", "ı": "I", "İ": "I", "ö": "O", "Ö": "O", "ş": "S", "Ş": "S",
                 "ü": "U", "Ü": "U"}.items():
        s = s.replace(a, b)
    return s.upper()


class Katlama(unittest.TestCase):
    def test_ciftler_her_iki_yonde_ve_her_yazim_biciminde_ayni_anahtar(self):
        for kandilli, turkce_yazim in CIFTLER:
            anahtarlar = {turkce.katla(x) for x in (kandilli, turkce_yazim, turkce_yazim.upper(), turkce_yazim.lower(), kandilli.title())}
            self.assertEqual(len(anahtarlar), 1, (kandilli, turkce_yazim))
            kucukler = {turkce.ascii_kucuk(x) for x in (kandilli, turkce_yazim, turkce_yazim.upper(), turkce_yazim.lower())}
            self.assertEqual(len(kucukler), 1, (kandilli, turkce_yazim))

    def test_buyuk_I_ve_noktali_I_ayni_katlanir(self):
        for x in ("ISPARTA", "Isparta", "ısparta", "İSPARTA", "İsparta", "isparta"):
            self.assertEqual(turkce.ascii_kucuk(x), "isparta", x)
        self.assertEqual(turkce.ascii_kucuk("İSTANBUL"), "istanbul")  # str.lower() 'İ'yi bileşik karaktere çevirirdi

    def test_81_il_kandilli_yazimiyla_eslesir(self):
        self.assertEqual(len(ILLER), 81)
        for il in ILLER:
            self.assertEqual(turkce.katla(il), turkce.katla(kandilli_yazimi(il)), il)

    def test_ayrik_unicode_ve_lower_artigi_ayni_anahtar(self):
        """Ayrik (NFD) yazim ve Python'un 'İ'.lower() artigi (i + ayri nokta isareti) ayni anahtari vermeli."""
        import unicodedata
        for kandilli, turkce_yazim in CIFTLER:
            for varyant in (unicodedata.normalize("NFD", turkce_yazim), unicodedata.normalize("NFD", turkce_yazim.upper()),
                            turkce_yazim.lower(), turkce_yazim.upper()):
                self.assertEqual(turkce.katla(varyant), turkce.katla(kandilli), (kandilli, repr(varyant)))
                self.assertEqual(turkce.ascii_kucuk(varyant), turkce.ascii_kucuk(kandilli), (kandilli, repr(varyant)))
        self.assertIn("\u0307", "İstanbul".lower())               # artik gercekten var (Python davranisi)
        self.assertEqual(turkce.ascii_kucuk("İstanbul".lower()), "istanbul")

    def test_nfc_turkce_harfleri_korur_artiklari_atar(self):
        import unicodedata
        self.assertEqual(turkce.nfc("Kütahya"), "Kütahya")
        self.assertEqual(turkce.nfc(unicodedata.normalize("NFD", "Şırnak Çınarcık Kağıthane")), "Şırnak Çınarcık Kağıthane")
        self.assertEqual(turkce.nfc("İstanbul".lower()), "istanbul")

    def test_farkli_sozcukler_birlesmez(self):
        for a, b in [("Simav", "Sivas"), ("Ordu", "Urfa"), ("Bala", "Bolu"), ("Kars", "Kırşehir"), ("Van", "Yan")]:
            self.assertNotEqual(turkce.katla(a), turkce.katla(b), (a, b))

    def test_ascii_ve_diger_metin_degismez(self):
        self.assertEqual(turkce.ascii_kucuk("Deprem 1.8 ML 12:25"), "deprem 1.8 ml 12:25")
        self.assertEqual(turkce.katla("  abc  "), "ABC")
        self.assertEqual(turkce.ascii_kucuk(turkce.ascii_kucuk("Çınarcık")), "cinarcik")  # tekrar katlamak zararsız
        self.assertEqual(turkce.ascii_kucuk(123), "123")


class Kokler(unittest.TestCase):
    """`kokler`: alıntı denetimi, özel ad denetimi ve çelişki kuralları bunu kullanır."""

    def test_kandilli_ve_turkce_yazim_ayni_kok(self):
        for kandilli, turkce_yazim in CIFTLER:
            self.assertEqual(v.kokler(kandilli), v.kokler(turkce_yazim), (kandilli, turkce_yazim))
            self.assertEqual(v.kokler_arama(kandilli), v.kokler_arama(turkce_yazim), (kandilli, turkce_yazim))

    def test_durak_sozcukler_katlamadan_once_elenir(self):
        self.assertEqual(v.kokler("tüm bütün için nasıl önce Malatya"), ["malat"])

    def test_ayrik_unicode_yazim_ayni_kok(self):
        import unicodedata
        for kandilli, turkce_yazim in CIFTLER:
            self.assertEqual(v.kokler(unicodedata.normalize("NFD", turkce_yazim)), v.kokler(kandilli), turkce_yazim)
            self.assertEqual(v.kokler(turkce_yazim.lower()), v.kokler(kandilli), turkce_yazim)
        # durak sözcük, ayrik yazimda da elenir ("için" = "i" + "c" + cengel + ...)
        self.assertEqual(v.kokler(unicodedata.normalize("NFD", "tüm bütün için Malatya")), ["malat"])

    def test_farkli_yerler_ayri_kalir(self):
        self.assertNotEqual(v.kokler("Simav"), v.kokler("Sivas"))
        self.assertNotEqual(v.kokler("Sındırgı"), v.kokler("Sinop"))


def _kandilli(kayitlar=None):
    return [k for k in (kayitlar or havuz_kayitlari()) if 'KRDAE' in k.get('kurum', '')]


class OzelAdDenetimi(unittest.TestCase):
    """İddiadaki özel ad kaynakta aranır; Kandilli'nin aksansız büyük harfli adı Türkçe yazımı doğrulamalı."""

    @classmethod
    def setUpClass(cls):
        cls.kay = {r['baslik'].split('·')[-1].strip(): r for r in _kandilli()}

    def eksik(self, iddia, yer):
        return v.dogrulanamayan_ozel_ifadeler(iddia, [next(r for ad, r in self.kay.items() if yer in ad)])

    def test_turkce_ve_aksansiz_yazim_kandilli_kaydini_dogrular(self):
        for iddia, yer in [("Kütahya Simav'da deprem oldu.", "SIMAV"), ("Kutahya Simav'da deprem oldu.", "SIMAV"),
                           ("Yalova Çınarcık'ta deprem oldu.", "CINARCIK"), ("Balıkesir Sındırgı'da deprem oldu.", "SINDIRGI"),
                           ("İstanbul Kağıthane'de deprem oldu.", "KAGITHANE"), ("Malatya Doğanşehir'de deprem oldu.", "DOGANSEHIR")]:
            self.assertEqual(self.eksik(iddia, yer), [], iddia)

    def test_kayitta_olmayan_ozel_ad_hala_eksik_sayilir(self):
        self.assertTrue(self.eksik("Kütahya Çınarcık'ta deprem oldu.", "SIMAV"))   # Çınarcık, Simav kaydında yok
        self.assertTrue(self.eksik("Yalova Simav'da deprem oldu.", "CINARCIK"))     # Simav, Çınarcık kaydında yok


class ArayuzAramasi(unittest.TestCase):
    """app.py'deki `kaynaklarda_ara` (Kaynaklarda ara ekranı), gerçek koduyla çalıştırılır."""

    class FakeUI:
        def __init__(self, sorgu):
            self.sorgu, self.acilan, self.captions = sorgu, [], []

        def title(self, *a, **k): pass
        def caption(self, m, *a, **k): self.captions.append(str(m))
        def text_input(self, *a, **k): return self.sorgu
        def selectbox(self, label, options, **k): return options[0]
        def write(self, *a, **k): pass
        def link_button(self, *a, **k): pass
        def info(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def expander(self, etiket, *a, **k):
            self.acilan.append(etiket)
            return self

    @classmethod
    def setUpClass(cls):
        agac = ast.parse((Path(__file__).parent / 'app.py').read_text(encoding='utf-8'))
        cls.fn = next(n for n in agac.body if isinstance(n, ast.FunctionDef) and n.name == 'kaynaklarda_ara')
        cls.kayitlar = havuz_kayitlari()

    def ara(self, sorgu, kayitlar=None):
        import gercek_veri
        ui = self.FakeUI(sorgu)
        ns = {'st': ui, 'gv': gercek_veri, 'turkce': turkce}
        exec(compile(ast.Module(body=[self.fn], type_ignores=[]), 'app', 'exec'), ns)
        ns['kaynaklarda_ara'](types.SimpleNamespace(kaynaklar=kayitlar or self.kayitlar))
        return ui.acilan

    def kandilli_bulundu(self, sorgu, yer):
        return any(yer in etiket for etiket in self.ara(sorgu) if 'Kandilli' in etiket)

    def test_turkce_ve_aksansiz_sorgu_kandilli_kaydini_bulur(self):
        for sorgu, yer in [("Simav", "YEMISLI-SIMAV"), ("simav", "YEMISLI-SIMAV"), ("SİMAV", "YEMISLI-SIMAV"),
                           ("Kütahya", "(KUTAHYA)"), ("kutahya", "(KUTAHYA)"), ("KÜTAHYA", "(KUTAHYA)"),
                           ("Sındırgı", "SINDIRGI"), ("sindirgi", "SINDIRGI"), ("Çınarcık", "CINARCIK"), ("cinarcik", "CINARCIK"),
                           ("Kağıthane", "KAGITHANE"), ("İstanbul", "(ISTANBUL)"), ("istanbul", "(ISTANBUL)"),
                           ("Doğanşehir", "DOGANSEHIR"), ("doganşehir", "DOGANSEHIR")]:
            self.assertTrue(self.kandilli_bulundu(sorgu, yer), (sorgu, yer))

    def test_birden_cok_sozcuk_ve_afad_kaydi_da_bulunur(self):
        etiketler = self.ara("Kütahya Simav")
        self.assertTrue(any('YEMISLI-SIMAV' in e for e in etiketler))            # Kandilli (aksansız)
        self.assertTrue(any('Simav (Kütahya)' in e for e in etiketler))           # AFAD (Türkçe)

    def test_farkli_yer_bulunmaz(self):
        for sorgu in ("Sivas", "Van", "Şırnak"):
            self.assertFalse(any('KRDAE' in e or 'Kandilli' in e for e in self.ara(sorgu)), sorgu)

    def test_ekran_notu_aksan_toleransini_belirtir(self):
        ui = self.FakeUI("Simav")
        ns = {'st': ui, 'gv': __import__('gercek_veri'), 'turkce': turkce}
        exec(compile(ast.Module(body=[self.fn], type_ignores=[]), 'app', 'exec'), ns)
        ns['kaynaklarda_ara'](types.SimpleNamespace(kaynaklar=self.kayitlar))
        self.assertTrue(any('Aksan ve büyük/küçük harf farkı gözetilmez' in c for c in ui.captions))
        self.assertFalse(any('karakter toleranslı arama bu sürümde yoktur' in c for c in ui.captions))


class UctanUca(unittest.TestCase):
    """Genel hat: kusursuz model varsayımıyla (kayıttan doğru alıntı) Türkçe yazımlı iddia, aksansız Kandilli kaydıyla onaylanmalı."""

    def test_turkce_iddia_aksansiz_kandilli_kaydi(self):
        kayit = next(r for r in havuz_kayitlari() if 'YEMISLI-SIMAV' in r['baslik'])
        d = v.Dogrulayici(kaynaklar=[kayit], deprem_denetimi=False)
        for iddia in ("Kütahya Simav'da deprem oldu.", "Kutahya Simav'da deprem oldu."):
            model = {"ayni_konu": True, "kullanilan_kaynaklar": [kayit['id']], "gerekce": "ideal",
                     "uyusan": [{"iddia": "Kütahya Simav'da deprem", "kaynak": "YEMISLI-SIMAV (KUTAHYA)"}], "uyusmayan": []}
            adaylar = [k for k, _ in d.indeks.ara(iddia, k=3)]
            sonuc = v.kanita_gore_karar(json.dumps(model, ensure_ascii=False), iddia, adaylar, date(2026, 10, 28), d.kok_df)
            self.assertEqual(sonuc['karar'], 'ortusuyor', (iddia, sonuc['gerekce']))


if __name__ == "__main__":
    unittest.main()
