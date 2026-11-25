"""Ondalıklı/binlik sayılar tek sayı olarak aranır ("6,1" -> 6 ve 1 değil).

Neden var: "4 Kasım'da Adana'da 6,1 büyüklüğünde deprem oldu" iddiası, aday kaynaklar arasında ilgisiz bir
"6,6" (İzmir 2020) ve Adana'yı anlatan "1.10" birlikte bulunduğunda "6" ve "1" ayrı ayrı bulunup YANLIŞ ONAYLANIYORDU.
Ölçümde (geliştirme kümesi) yakalandı. Ağ ve model gerekmez."""
import json
import unittest
from datetime import date

import verifier as v
from gercek_veri import onay_damgasi


def kayit(i, kurum, baslik, tarih, metin, url):
    return onay_damgasi({"id": i, "kurum": kurum, "baslik": baslik, "tarih": tarih, "url": url, "metin": metin,
                         "veri": {"kayit_turu": "kurumsal_aciklama", "veri_niteligi": "gercek"},
                         "veri_niteligi": "gercek"}, "Test", "2026-11-04T10:00:00")


ADANA = kayit("T1", "Ntv", "4 Kasım Adana depremi", "2026-11-04", "4 Kasım 1.10 şiddetinde Adana'da deprem olmuştur.",
              "https://www.ntv.com.tr/turkiye/t1")
IZMIR = kayit("T2", "AA", "30 Ekim izmir depremi", "2026-11-04",
              "İzmir'in Seferihisar ilçesi açıklarında 30 Ekim 2020'de 6,6 büyüklüğünde deprem oldu.",
              "https://www.aa.com.tr/tr/gundem/t2")
BINA = kayit("T3", "AA", "İzmir depremi hasar", "2026-11-04",
             "30 Ekim 2020 İzmir depreminde 700'den fazla bina ağır hasar aldı. 1.034 kişi yaralandı.",
             "https://www.aa.com.tr/tr/gundem/t3")


class OndalikSayilar(unittest.TestCase):
    def eksik(self, iddia, *kaynaklar):
        return v.dogrulanamayan_ozel_ifadeler(iddia, list(kaynaklar))

    def test_ilgisiz_kaynaktaki_rakam_parcalari_ondaligi_karsilamaz(self):
        # Eski hata: "6" IZMIR'in 6,6'sında, "1" ADANA'nın 1.10'unda bulunuyordu.
        self.assertEqual(self.eksik("4 Kasım'da Adana'da 6,1 büyüklüğünde deprem oldu.", ADANA, IZMIR), ["6,1"])

    def test_ayni_sayinin_farkli_yazimi_eslesir(self):
        self.assertEqual(self.eksik("Bugün Adana'da 1,1 büyüklüğünde bir deprem oldu.", ADANA), [])  # 1,1 == 1.10
        self.assertEqual(self.eksik("İzmir depremi 6.6 büyüklüğündeydi, Seferihisar açıkları.", IZMIR), [])  # nokta/virgül

    def test_farkli_ondalik_eksik_sayilir(self):
        self.assertEqual(self.eksik("30 Ekim 2020 İzmir depremi 6,9 büyüklüğündeydi.", IZMIR), ["6,9"])

    def test_binlik_ayrac(self):
        self.assertEqual(self.eksik("30 Ekim 2020 İzmir depreminde 1.034 kişi yaralandı.", BINA), [])
        self.assertEqual(self.eksik("30 Ekim 2020 İzmir depreminde 5.000 bina yıkıldı.", BINA), ["5.000"])

    def test_saat_gibi_yazilan_sayi_eski_denetimle_kalir(self):
        saatli = kayit("T4", "AFAD", "Kağıthane 23 Ekim 2026 deprem", "2026-10-23", "23 Ekim 2026 11:52:20 | 41.1 | 28.9 | 7 | ML | 0.8 | Kağıthane (İstanbul)",
                       "https://deprem.afad.gov.tr/t4")
        self.assertEqual(self.eksik("Kağıthane'de 23 Ekim 2026 saat 11.52'de 0,8 büyüklüğünde deprem oldu.", saatli), [])

    def test_kaynaktaki_ondalik_sayinin_parcasi_tam_sayiyi_karsilamaz(self):
        # son_test H12: "1 Kasım" iddiasının "1"i, "4 Kasım 1.10 şiddetinde" metnindeki "1.10"dan bulunup YANLIŞ ONAYLANDI.
        self.assertEqual(self.eksik("1 Kasım'da Adana'da deprem oldu.", ADANA), ["1"])
        self.assertEqual(self.eksik("4 Kasım'da Adana'da deprem oldu.", ADANA), [])
        self.assertEqual(self.eksik("4 Kasım'da Adana'da 1,1 büyüklüğünde deprem oldu.", ADANA), [])

    def test_tarih_ve_tam_sayilar_etkilenmez(self):
        self.assertEqual(self.eksik("30 Ekim 2020'de İzmir açıklarında deprem oldu.", IZMIR), [])
        self.assertEqual(self.eksik("31 Ekim 2020'de İzmir açıklarında deprem oldu.", IZMIR), ["31"])


class UctanUca(unittest.TestCase):
    """Model yanlışlıkla 'uyuşuyor' dese bile kod katmanı yanlış büyüklüğü onaylamamalı."""

    @classmethod
    def setUpClass(cls):
        cls.d = v.Dogrulayici(kaynaklar=[ADANA, IZMIR], deprem_denetimi=False)

    def karar(self, iddia, parca, alinti):
        model = {"ayni_konu": True, "kullanilan_kaynaklar": ["T1"], "gerekce": "model onayladı",
                 "uyusan": [{"iddia": parca, "kaynak": alinti}], "uyusmayan": []}
        adaylar = [k for k, _ in self.d.indeks.ara(iddia, k=3)]
        return v.kanita_gore_karar(json.dumps(model, ensure_ascii=False), iddia, adaylar, date(2026, 11, 4), self.d.kok_df)

    def test_yanlis_buyukluk_onaylanmaz(self):
        r = self.karar("4 Kasım'da Adana'da 6,1 büyüklüğünde deprem oldu.", "Adana'da deprem oldu",
                       "Adana'da deprem olmuştur")
        self.assertNotEqual(r["karar"], "ortusuyor", r["gerekce"])

    def test_dogru_buyukluk_onaylanir(self):
        r = self.karar("4 Kasım'da Adana'da 1,1 büyüklüğünde deprem oldu.", "Adana'da deprem oldu",
                       "Adana'da deprem olmuştur")
        self.assertEqual(r["karar"], "ortusuyor", r["gerekce"])


if __name__ == "__main__":
    unittest.main()
