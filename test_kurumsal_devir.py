"""Kural katmanı, yapılandırılmamış (kurumsal/haber) kaynağın anıp geçtiği yer için 'havuzda kayıt yok' dememeli.
Ağ ve model gerekmez (model sahtelenir)."""
import unittest
from datetime import date
from unittest import mock

import verifier
from gercek_veri import onay_damgasi
from test_olcum_araclari import havuz_kayitlari
from verifier import Dogrulayici, NEDEN_AYRINTI, NEDEN_HAVUZDA_YOK

REF = date(2026, 11, 4)


def kurumsal(i, kurum, baslik, tarih, metin):
    return onay_damgasi({
        "id": i, "kurum": kurum, "baslik": baslik, "tarih": tarih,
        "url": f"https://www.aa.com.tr/tr/gundem/{i}", "metin": metin,
        "veri": {"kayit_turu": "kurumsal_aciklama", "veri_niteligi": "gercek"}, "veri_niteligi": "gercek",
    }, "Test", "2026-11-04T10:00:00")


def havuz():
    return havuz_kayitlari() + [
        kurumsal("K901", "Ntv", "4 Kasım Adana depremi", "2026-11-04", "4 Kasım 1.10 şiddetinde Adana'da deprem olmuştur."),
        kurumsal("K902", "AA", "30 Ekim 2020 İzmir Depremi", "2020-10-30",
                 "30 Ekim 2020'de İzmir açıklarında 6,9 büyüklüğünde deprem oldu. 117 kişi öldü."),
    ]


class KurumsalDevir(unittest.TestCase):
    def setUp(self):
        self.d = Dogrulayici(kaynaklar=havuz(), deprem_denetimi=True)
        self.sahte = verifier.sonuc_olustur("kaynak_yok", "model yolu", NEDEN_AYRINTI)

    def test_havuz_hazirligi(self):
        # Yapılandırılmış kayıtlarda Adana ve Hakkari yok; aksi halde bu testler anlamsız olurdu.
        yerler = {r["il"] for r in self.d.deprem.kayitlar}
        self.assertNotIn("ADANA", yerler)
        self.assertNotIn("HAKKARI", yerler)

    def test_adana_iddiasi_modele_gider(self):
        with mock.patch.object(verifier, "llm_cagir", return_value=self.sahte) as cagri:
            r = self.d.dogrula("Bugün Adana'da 1,1 büyüklüğünde bir deprem oldu.", referans_tarih=REF)
        cagri.assert_called_once()
        self.assertNotIn("katman", r)
        self.assertNotIn("hiç deprem kaydı yok", r["gerekce"])

    def test_izmir_2020_iddiasi_modele_gider(self):
        with mock.patch.object(verifier, "llm_cagir", return_value=self.sahte) as cagri:
            self.d.dogrula("30 Ekim 2020 İzmir depremi 7,5 büyüklüğündeydi.", referans_tarih=REF)
        cagri.assert_called_once()

    def test_kurumsal_kaynakta_gecmeyen_yer_kuralda_kalir(self):
        with mock.patch.object(verifier, "llm_cagir", side_effect=AssertionError("model çağrılmamalıydı")):
            r = self.d.dogrula("Bugün Hakkari'de 3,0 büyüklüğünde deprem oldu.", referans_tarih=REF)
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"], r["katman"]), ("kaynak_yok", NEDEN_HAVUZDA_YOK, "deprem_kurali"))

    def test_tahmin_iddiasi_kuralda_kalir(self):
        with mock.patch.object(verifier, "llm_cagir", side_effect=AssertionError("model çağrılmamalıydı")):
            r = self.d.dogrula("Önümüzdeki hafta Adana'da büyük bir deprem olacak.", referans_tarih=REF)
        self.assertEqual(r["katman"], "deprem_kurali")

    def test_model_yokken_durust_teknik_hata(self):
        with mock.patch.object(verifier, "llm_cagir", side_effect=ConnectionError("kapalı")):
            r = self.d.dogrula("Bugün Adana'da 1,1 büyüklüğünde bir deprem oldu.", referans_tarih=REF)
        self.assertEqual(r["kaynak_yok_nedeni"], verifier.NEDEN_TEKNIK)


if __name__ == "__main__":
    unittest.main()
