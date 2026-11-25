"""Şiddet niteleyicisi ("çok şiddetli", "hafif", "büyük") kaynakta geçmiyorsa iddia onaylanmaz.

Ölçümde (son_test_3, Z23) 1,0 büyüklüğündeki bir kayıt "Urla'da çok şiddetli bir deprem oldu" iddiasını onaylatabildi.
Ağ ve model gerekmez (model sahtelenir)."""
import json
import unittest
from datetime import date

import verifier as v
from test_olcum_araclari import havuz_kayitlari


def eksik(iddia, kaynaklar):
    return v.dogrulanamayan_ozel_ifadeler(iddia, kaynaklar)


class Niteleyici(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = havuz_kayitlari()
        cls.d = v.Dogrulayici(kaynaklar=cls.pool, deprem_denetimi=False)

    def test_kaynakta_olmayan_niteleyici_eksik_sayilir(self):
        self.assertEqual(eksik("Dün gece çok büyük bir deprem oldu.", self.pool[:2]), ["büyük"])
        self.assertEqual(eksik("Urla'da çok şiddetli bir deprem oldu.", self.pool[:2]), ["şiddetli"])

    def test_buyukluk_sozcugu_niteleyici_degildir(self):
        self.assertEqual(eksik("Bozkır'da 2,2 büyüklüğünde deprem oldu.", [dict(self.pool[0], metin="2,2 büyüklüğünde")]), [])

    def test_kaynakta_gecen_niteleyici_kabul_edilir(self):
        k = dict(self.pool[0], metin="Hafif bir deprem kaydedildi.", baslik="deprem")
        self.assertEqual(eksik("Hafif bir deprem oldu.", [k]), [])

    def test_modelin_onayi_niteleyiciyi_asamaz(self):
        iddia = "23 Ekim 2026'da Urla'da çok şiddetli bir deprem oldu."
        k = self.pool[0]
        model = {"ayni_konu": True, "kullanilan_kaynaklar": [k["id"]], "gerekce": "model onayladı",
                 "uyusan": [{"iddia": "Urla'da deprem oldu", "kaynak": k["metin"].split("\n")[-1][:60]}], "uyusmayan": []}
        r = v.kanita_gore_karar(json.dumps(model, ensure_ascii=False), iddia, [k], date(2026, 10, 24), self.d.kok_df)
        self.assertNotEqual(r["karar"], "ortusuyor", r["gerekce"])


if __name__ == "__main__":
    unittest.main()
