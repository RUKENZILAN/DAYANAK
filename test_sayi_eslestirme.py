"""İddiadaki sayıların kaynakta aranması: baştaki sıfır önemsizdir ("1 Ekim" = "01 Ekim"), gerçek farklar korunur.

Neden var: gerçek AFAD duyurusu "01 Ekim 2026 günü saat 14 sularında" yazıyordu; "1 Ekim 2026" diyen doğru bir iddia,
"1" sayısı kaynakta tam bu yazımla aranıp bulunamadığı için "şu ayrıntı kaynaklarda geçmiyor: 1" gerekçesiyle reddediliyordu.
Bu, deprem dışı (serbest metinli) duyurular için genel hattın ilk gerçek-benzeri denemesinde bulunan bir hataydı. Ağ ve model gerekmez."""
import json
import unittest
from datetime import date

import verifier as v
from gercek_veri import onay_damgasi

SOMA = onay_damgasi({
    "id": "A002", "kurum": "AFAD", "baslik": "Manisa’nın Soma İlçesindeki Bir Maden İşletmesinde Meydana Gelen Göçük Hk.",
    "tarih": "2026-10-27", "url": "https://www.afad.gov.tr/manisanin-soma-ilcesindeki-bir-maden-isletmesinde-meydana-gelen-gocuk-hk",
    "metin": "Manisa’nın Soma İlçesinde faaliyet gösteren bir maden işletmesinde 01 Ekim 2026 günü saat 14 sularında göçük meydana"},
    "Test", "2026-10-29T10:00:00")
REF = date(2026, 10, 28)


class SayiVar(unittest.TestCase):
    def test_bastaki_sifir_onemsiz(self):
        for sayi, metin in [("1", "01 Ekim 2026"), ("01", "1 Ekim 2026"), ("9", "saat 09:05"), ("09", "saat 9:05"),
                            ("5", "saat 9:05"), ("05", "saat 9:5"), ("007", "7"), ("14", "01 Ekim 2026 günü saat 14 sularında"),
                            ("2026", "01 Ekim 2026")]:
            self.assertTrue(v.sayi_var(sayi, metin), (sayi, metin))

    def test_gercek_farklar_korunur(self):
        for sayi, metin in [("2", "01 Ekim"), ("11", "1"), ("1", "101"), ("1", "21"), ("1", "2026"), ("0", "1"),
                            ("0", "10"), ("22", "saat 14"), ("12", "2026-10-21")]:
            self.assertFalse(v.sayi_var(sayi, metin), (sayi, metin))

    def test_ondalik_ve_sifirin_kendisi(self):
        self.assertTrue(v.sayi_var("1", "ML 1.8"))
        self.assertTrue(v.sayi_var("8", "ML 1.8"))
        self.assertTrue(v.sayi_var("0", "0"))
        self.assertTrue(v.sayi_var("00", "0"))
        self.assertFalse(v.sayi_var("0", "ML 1.8"))


class OzelIfadeler(unittest.TestCase):
    def eksik(self, iddia):
        return v.dogrulanamayan_ozel_ifadeler(iddia, [SOMA])

    def test_1_ekim_ve_01_ekim_ayni_tarih(self):
        self.assertEqual(self.eksik("Soma'da 1 Ekim 2026 günü saat 14 sularında maden göçüğü meydana geldi."), [])
        self.assertEqual(self.eksik("Soma'da 01 Ekim 2026 günü saat 14 sularında maden göçüğü meydana geldi."), [])

    def test_yanlis_gun_ve_saat_hala_eksik_sayilir(self):
        self.assertEqual(self.eksik("Soma'da 2 Ekim 2026 günü maden göçüğü meydana geldi."), ["2"])
        self.assertEqual(self.eksik("Soma'da 1 Ekim 2026 günü saat 22 sularında maden göçüğü meydana geldi."), ["22"])
        self.assertEqual(self.eksik("Soma'da 11 Ekim 2026 günü maden göçüğü meydana geldi."), ["11"])


class UctanUca(unittest.TestCase):
    """Kusursuz model varsayımıyla (kayıttan doğru alıntılar) kod katmanının kararı."""

    @classmethod
    def setUpClass(cls):
        cls.d = v.Dogrulayici(kaynaklar=[SOMA], deprem_denetimi=True)

    def karar(self, iddia, uyusan, uyusmayan=()):
        model = {"ayni_konu": True, "kullanilan_kaynaklar": ["A002"], "gerekce": "ideal",
                 "uyusan": [{"iddia": a, "kaynak": b} for a, b in uyusan],
                 "uyusmayan": [{"iddia": a, "kaynak": b} for a, b in uyusmayan]}
        adaylar = [k for k, _ in self.d.indeks.ara(iddia, k=3)]
        return v.kanita_gore_karar(json.dumps(model, ensure_ascii=False), iddia, adaylar, REF, self.d.kok_df)["karar"]

    YER = ("Soma'da maden göçüğü", "Soma İlçesinde faaliyet gösteren bir maden işletmesinde")

    def test_1_ekim_iddiasi_01_ekim_kaydiyla_onaylanir(self):
        self.assertEqual(self.karar("Soma'da 1 Ekim 2026 günü saat 14 sularında maden göçüğü meydana geldi.",
                                    [self.YER, ("1 Ekim 2026 günü saat 14 sularında", "01 Ekim 2026 günü saat 14 sularında göçük meydana")]),
                         "ortusuyor")

    def test_yanlis_saat_celisir(self):
        self.assertEqual(self.karar("Soma'da 1 Ekim 2026'da saat 22'de maden göçüğü oldu.", [self.YER],
                                    [("saat 22", "saat 14 sularında")]), "celisiyor")

    def test_kayitta_olmayan_ayrinti_onaylanmaz(self):
        self.assertEqual(self.karar("Soma'da maden göçüğünde 3 işçi hayatını kaybetti.", [self.YER]), "kaynak_yok")


if __name__ == "__main__":
    unittest.main()
