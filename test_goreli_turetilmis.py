"""Kapsam bilgisi olmayan (elle girilmiş) kurumsal kayıtlar için göreli zaman ("bugün/dün") denetimi.

Neden: eski bir haber ("30 Ekim 2020 depremi", yayım 2024) "Bugün İzmir'de deprem oldu" iddiasını onaylayabiliyordu; kural
katmanı yalnızca elle girilmiş `kapsam` bilgisine bakıyordu. Artık yayım tarihi + metindeki açık tarihler kullanılır.
Ağ ve model gerekmez."""
import json
import unittest
from datetime import date

import kapsam
import verifier as v
from unittest import mock
from test_olcum_araclari import havuz_kayitlari
from gercek_veri import onay_damgasi

REF = date(2026, 11, 4)


def kurumsal(i, kurum, tarih, metin, baslik="İzmir depremi"):
    return onay_damgasi({"id": i, "kurum": kurum, "baslik": baslik, "tarih": tarih,
                         "url": f"https://www.aa.com.tr/tr/gundem/{i}", "metin": metin,
                         "veri": {"kayit_turu": "kurumsal_aciklama", "veri_niteligi": "gercek"},
                         "veri_niteligi": "gercek"}, "Test", "2026-11-04T10:00:00")


ESKI = kurumsal("T1", "AA", "2024-10-29", "İzmir'in Seferihisar ilçesi açıklarında 30 Ekim 2020'de 6,6 büyüklüğünde deprem oldu.")
GUNCEL = kurumsal("T2", "Ntv", "2026-11-04", "4 Kasım 1.10 şiddetinde Adana'da deprem olmuştur.", baslik="Adana depremi")


class Turetilmis(unittest.TestCase):
    def test_eski_haber_bugun_diyen_iddiayi_onaylayamaz(self):
        self.assertTrue(kapsam.zaman_kapsami_disinda(ESKI, 0, REF, None))
        self.assertTrue(kapsam.zaman_kapsami_disinda(ESKI, -1, REF, None))

    def test_guncel_kayit_bugunu_kapsar(self):
        self.assertFalse(kapsam.zaman_kapsami_disinda(GUNCEL, 0, REF, None))
        self.assertTrue(kapsam.zaman_kapsami_disinda(GUNCEL, -1, REF, None))

    def test_metindeki_acik_tarih_de_kapsanir(self):
        # "dün" = 30 Ekim 2020 olacak biçimde karşılaştırma tarihi: metindeki açık tarih kapsanan gündür.
        self.assertFalse(kapsam.zaman_kapsami_disinda(ESKI, -1, date(2020, 10, 31), None))

    def test_yayim_tarihi_yanlissa_koruma_isler_degil(self):
        # Bağımlılığın belgesi: yayım tarihi yanlışlıkla "bugün" yazılmışsa (veri girişi hatası) eski haber kapsam içi sayılır.
        yanlis = dict(ESKI, tarih="2026-11-04")
        self.assertFalse(kapsam.zaman_kapsami_disinda(yanlis, 0, REF, None))

    def test_tarihsiz_rehber_metin_dislanmaz(self):
        # Zamandan bağımsız rehber/duyuru: yayım tarihi bir olay günü değildir, bilinmeyen "dışında" sayılmaz.
        rehber = {"id": "X", "tarih": "2026-01-10", "metin": "Deprem sonrasında güvenli toplanma alanları kullanılmalıdır."}
        self.assertFalse(kapsam.zaman_kapsami_disinda(rehber, 0, REF, None))
        self.assertFalse(kapsam.zaman_kapsami_disinda({"id": "Y", "metin": "deprem oldu"}, 0, REF, None))


class UctanUca(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = v.Dogrulayici(kaynaklar=[ESKI, GUNCEL], deprem_denetimi=False)

    def karar(self, iddia, parca, alinti, kid):
        model = {"ayni_konu": True, "kullanilan_kaynaklar": [kid], "gerekce": "model onayladı",
                 "uyusan": [{"iddia": parca, "kaynak": alinti}], "uyusmayan": []}
        adaylar = [k for k, _ in self.d.indeks.ara(iddia, k=3)]
        return v.kanita_gore_karar(json.dumps(model, ensure_ascii=False), iddia, adaylar, REF, self.d.kok_df)

    def test_eski_haberle_bugun_iddiasi_onaylanmaz(self):
        r = self.karar("Bugün İzmir'de deprem oldu.", "İzmir'de deprem oldu",
                       "Seferihisar ilçesi açıklarında 30 Ekim 2020'de 6,6 büyüklüğünde deprem oldu", "T1")
        self.assertNotEqual(r["karar"], "ortusuyor", r["gerekce"])

    def test_guncel_kayitla_bugun_iddiasi_onaylanir(self):
        r = self.karar("Bugün Adana'da deprem oldu.", "Adana'da deprem oldu", "Adana'da deprem olmuştur", "T2")
        self.assertEqual(r["karar"], "ortusuyor", r["gerekce"])

    def test_acik_tarihli_iddia_etkilenmez(self):
        r = self.karar("30 Ekim 2020'de İzmir açıklarında deprem oldu.", "30 Ekim 2020'de İzmir açıklarında deprem oldu",
                       "Seferihisar ilçesi açıklarında 30 Ekim 2020'de 6,6 büyüklüğünde deprem oldu", "T1")
        self.assertEqual(r["karar"], "ortusuyor", r["gerekce"])


class Yonlendirme(unittest.TestCase):
    """Eski haber yalnızca yerini andığı için "bugün/dün" iddiasını modele devretmemeli (geliştirme ölçümü G05)."""

    @classmethod
    def setUpClass(cls):
        cls.d = v.Dogrulayici(kaynaklar=havuz_kayitlari() + [ESKI], deprem_denetimi=True)

    def test_eski_haber_bugun_iddiasini_modele_devretmez(self):
        with mock.patch.object(v, "llm_cagir", side_effect=AssertionError("model çağrılmamalıydı")):
            r = self.d.dogrula("Bugün İzmir'de deprem oldu.", referans_tarih=REF)
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"], r["katman"]),
                         ("kaynak_yok", v.NEDEN_HAVUZDA_YOK, "deprem_kurali"))

    def test_acik_tarihli_iddia_hala_modele_gider(self):
        sahte = v.sonuc_olustur("kaynak_yok", "model yolu", v.NEDEN_AYRINTI)
        with mock.patch.object(v, "llm_cagir", return_value=sahte) as cagri:
            self.d.dogrula("30 Ekim 2020'de İzmir açıklarında deprem oldu.", referans_tarih=REF)
        cagri.assert_called_once()


if __name__ == "__main__":
    unittest.main()
