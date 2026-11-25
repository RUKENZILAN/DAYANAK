"""Model sayısal bir 'çelişki' öne sürdüğünde kod, sayıların karşılaştırılabilir olup olmadığına bakar.

Ölçümde (geliştirme kümesi) görülen iki yanlış çelişki: "117 kişi öldü" iddiasına "6,6 büyüklüğünde" alıntısıyla
(farklı tür sayı), "5.000 bina yıkıldı" iddiasına "700'den fazla bina" alıntısıyla (alt sınır) 'çelişiyor' denmesi.
Ağ ve model gerekmez."""
import json
import unittest
from datetime import date

import verifier as v
from test_sayi_ondalik import ADANA, BINA, IZMIR


def dayanaksiz(iddia, alinti):
    return v._sayisal_celiski_dayanaksiz_mi({"iddia": iddia, "kaynak": alinti})


class SayisalDayanak(unittest.TestCase):
    def test_farkli_turde_sayi_celiski_degildir(self):
        self.assertTrue(dayanaksiz("117 kişi hayatını kaybetti", "Seferihisar açıklarında 6,6 büyüklüğünde deprem oldu"))

    def test_alt_sinir_celiski_degildir(self):
        self.assertTrue(dayanaksiz("5.000 bina yıkıldı", "700'den fazla bina ağır hasar aldı veya tamamen yıkıldı"))
        self.assertTrue(dayanaksiz("5000 bina yıkıldı", "en az 700 bina yıkıldı"))

    def test_sinirin_altindaki_iddia_celiskidir(self):
        self.assertFalse(dayanaksiz("100 bina yıkıldı", "700'den fazla bina ağır hasar aldı"))

    def test_ayni_turde_farkli_sayi_celiskidir(self):
        self.assertFalse(dayanaksiz("7,5 büyüklüğündeydi", "6,6 büyüklüğünde deprem oldu"))
        self.assertFalse(dayanaksiz("400 kişi hayatını kaybetti", "117 kişi hayatını kaybetti"))
        self.assertFalse(dayanaksiz("31 Ekim 2020'de deprem oldu", "30 Ekim 2020'de deprem oldu"))
        self.assertFalse(dayanaksiz("6,1 büyüklüğünde deprem oldu", "1.10 şiddetinde Adana'da deprem"))  # şiddet = büyüklük

    def test_tarihli_iddia_parcasi_miktar_karsilastirmasini_bozmaz(self):
        # H14: iddia parçasındaki "30 Ekim 2020", alıntıdaki aynı tarihle "karşılaştırılabilir" görünüp çelişkiyi geçerli
        # kılıyordu; oysa iki tarih eşit, asıl miktar ("117 kişi") için alıntıda sayı yok.
        self.assertTrue(dayanaksiz("30 Ekim 2020 İzmir depreminde 117 kişi hayatını kaybetti",
                                   "30 Ekim 2020'de 6,6 büyüklüğünde deprem oldu"))
        self.assertTrue(dayanaksiz("30 Ekim 2020 İzmir depreminde 5.000 bina yıkıldı",
                                   "700'den fazla bina ağır hasar aldı veya tamamen yıkıldı"))

    def test_miktarsiz_olumsuz_iddiaya_dokunmaz(self):
        # H08: "23 Ekim 2026'da ... hiç deprem olmadı" ile kaynaktaki "2026.10.23" biçimi farklı yazılsa da
        # tarih sayıları miktar değildir; geçerli çelişki atılmamalı.
        self.assertFalse(dayanaksiz("23 Ekim 2026'da Kağıthane'de hiç deprem olmadı",
                                    "2026.10.23 11:52:20  41.1265   28.9577  0.0  -.-  0.8  -.-   KAGITHANE (ISTANBUL)"))

    def test_gercek_tarih_celiskisi_korunur(self):
        self.assertFalse(dayanaksiz("31 Ekim 2020'de İzmir'de deprem oldu", "30 Ekim 2020'de deprem oldu"))

    def test_esit_miktara_celiski_denmez(self):
        self.assertTrue(dayanaksiz("117 kişi hayatını kaybetti", "117 kişi hayatını kaybetti"))

    def test_sayisiz_iddia_parcasina_dokunmaz(self):
        self.assertFalse(dayanaksiz("İzmir'de deprem oldu", "30 Ekim 2020'de 6,6 büyüklüğünde deprem oldu"))


class UctanUca(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = v.Dogrulayici(kaynaklar=[IZMIR, BINA, ADANA], deprem_denetimi=False)

    def karar(self, iddia, parca, alinti, kid):
        model = {"ayni_konu": True, "kullanilan_kaynaklar": [kid], "gerekce": "model çelişiyor dedi",
                 "uyusan": [], "uyusmayan": [{"iddia": parca, "kaynak": alinti}]}
        adaylar = [k for k, _ in self.d.indeks.ara(iddia, k=3)]
        return v.kanita_gore_karar(json.dumps(model, ensure_ascii=False), iddia, adaylar, date(2026, 11, 4), self.d.kok_df)

    def test_alt_sinira_celiski_denmez(self):
        r = self.karar("30 Ekim 2020 İzmir depreminde 5.000 bina yıkıldı.", "5.000 bina yıkıldı",
                       "700'den fazla bina ağır hasar aldı", "T3")
        self.assertEqual(r["karar"], "kaynak_yok", r["gerekce"])

    def test_gercek_sayisal_celiski_korunur(self):
        r = self.karar("30 Ekim 2020 İzmir depremi 7,5 büyüklüğündeydi.", "7,5 büyüklüğündeydi",
                       "6,6 büyüklüğünde deprem oldu", "T2")
        self.assertEqual(r["karar"], "celisiyor", r["gerekce"])


if __name__ == "__main__":
    unittest.main()
