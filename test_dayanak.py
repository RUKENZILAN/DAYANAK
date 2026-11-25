"""Model gerektirmeyen testler.  Çalıştırma:  python -m unittest -v

LLM yanıtları sahte (elle yazılmış) JSON'lardır; bu testler yalnızca kodun kendi mantığını
sınar. Modelin gerçek doğruluğu için `python evaluate.py` kullanılmalıdır.
"""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import izle
import kapsam
import verifier
from verifier import Dogrulayici as _Dogrulayici, kaynaklari_yukle as _kaynaklari_yukle

# Bu testler sentetik K001–K007 kayıtlarına göre yazıldı; etkin havuz artık gerçek kaynaklar olduğundan
# (verifier.KAYNAK_DOSYASI = sources_gercek.json) sentetik dosyayı AÇIKÇA veriyoruz. Gerçek havuz
# bu testlerde kullanılmaz.
SENTETIK_HAVUZ = verifier.VERI_DIZINI / "sources.json"


def Dogrulayici(kaynaklar=None, kaynak_dosyasi=SENTETIK_HAVUZ):
    return _Dogrulayici(kaynaklar, kaynak_dosyasi) if kaynaklar is None else _Dogrulayici(kaynaklar)


def kaynaklari_yukle(yol=SENTETIK_HAVUZ):
    return _kaynaklari_yukle(yol)

K = {k["id"]: k for k in kaynaklari_yukle()}


def sahte_llm(**yanit):
    """LLM çağrısını verilen JSON ile değiştirir."""
    return mock.patch.object(verifier, "_ollama_cagir", return_value=json.dumps(yanit))


class KapsamKurallari(unittest.TestCase):
    def tur(self, iddia, kid):
        return {(m["unsur"], m["durum"]) for m in kapsam.kapsam_bulgulari(iddia, K[kid])}

    def test_bir_haftalik_tatil_tek_gunluk_karari_asiyor(self):
        self.assertIn(("Süre", "celisiyor"), self.tur("Okullar bir hafta boyunca tatil edildi.", "K004"))

    def test_baska_tarih(self):
        self.assertIn(("Tarih", "celisiyor"), self.tur("Okullar 7 Şubat 2026'da da tatil edildi.", "K004"))

    def test_dogru_tarih(self):
        self.assertIn(("Tarih", "ortusuyor"), self.tur("6 Şubat'ta okullar tatil edildi.", "K004"))

    def test_ulke_geneli_ve_butun_gun(self):
        t = self.tur("Ülke genelinde bütün gün elektrik kesilecek.", "K005")
        self.assertIn(("Yer", "celisiyor"), t)
        self.assertIn(("Süre", "celisiyor"), t)

    def test_yer_ulke_dayanagi_yoksa_yer_alintisi_kullanilir(self):
        """Ajan yer_ulke alıntısını vermese de 'belirli ilçelerde' alıntısı ülke geneli iddiasını çürütür."""
        k = dict(K["K005"])
        k["kapsam"] = dict(k["kapsam"], dayanak={x: y for x, y in k["kapsam"]["dayanak"].items() if x != "yer_ulke"})
        b = kapsam.kapsam_bulgulari("Ülke genelinde bütün gün elektrik kesilecek.", k)
        yer = [m for m in b if m["unsur"] == "Yer"]
        self.assertEqual([(m["durum"], m["kaynak"]) for m in yer], [("celisiyor", "belirli ilçelerde")])

    def test_bazi_ilcelerde_celiski_degil(self):
        self.assertFalse(self.tur("3 Mart günü bazı ilçelerde planlı elektrik kesintisi olacak.", "K005") & {("Yer", "celisiyor")})

    def test_olumsuz_cumlede_kural_calismaz(self):
        self.assertEqual(kapsam.kapsam_bulgulari("Okullar 7 Şubat'ta tatil edilmedi.", K["K004"]), [])

    def test_kapsami_olmayan_kaynakta_bos(self):
        self.assertEqual(kapsam.kapsam_bulgulari("Okullar bir hafta boyunca tatil edildi.", K["K001"]), [])

    def test_ozet_cumlesi(self):
        m = kapsam.kapsam_bulgulari("Okullar bir hafta boyunca tatil edildi.", K["K004"])
        ozet = kapsam.kapsam_ozeti(K["K004"], [x for x in m if x["durum"] == "celisiyor"])
        self.assertIn("yalnızca 6 Şubat 2026 tarihindeki eğitim arası kararını kapsıyor", ozet)
        self.assertIn("bir hafta", ozet)

    def test_zaman_notu_tarihsiz_iddia_eski_aciklama(self):
        notlar = kapsam.zaman_notlari(K["K004"], "Okullar tatil edildi.", date(2026, 10, 10))
        self.assertTrue(any("daha yeni bir olaya" in n for n in notlar))

    def test_zaman_notu_gecerlilik_disi_tarih(self):
        notlar = kapsam.zaman_notlari(K["K004"], "Okullar 9 Şubat'ta tatil.", date(2026, 10, 10))
        self.assertTrue(any("bu sürenin dışında" in n for n in notlar))

    def test_dayanak_metinde_gecmeli(self):
        bozuk = dict(K["K004"], kapsam=dict(K["K004"]["kapsam"], dayanak={"sure": "metinde yok"}))
        self.assertTrue(kapsam.kaynak_sorunlari(bozuk))

    def test_unsur_siniflama(self):
        self.assertEqual(kapsam.unsur_belirle("3 Mart günü"), "Tarih")
        self.assertEqual(kapsam.unsur_belirle("bütün gün"), "Süre")
        self.assertEqual(kapsam.unsur_belirle("Ülke genelinde"), "Yer")
        self.assertEqual(kapsam.unsur_belirle("elektrik kesintisi"), "Olay")


class Boru(unittest.TestCase):
    """Sahte LLM yanıtıyla uçtan uca akış."""

    def setUp(self):
        self.d = Dogrulayici()

    def test_kural_llm_kacirsa_bile_celiski_yakalar(self):
        iddia = "Okullar bir hafta boyunca tatil edildi."
        with sahte_llm(ayni_konu=True, uyusan=[], uyusmayan=[], kullanilan_kaynaklar=["K004"], gerekce="x"):
            r = self.d.dogrula(iddia)
        self.assertEqual(r["karar"], "celisiyor")
        self.assertIn("yalnızca 6 Şubat 2026", r["kapsam_ozeti"])
        self.assertTrue(any(m["kural"] and m["unsur"] == "Süre" for m in r["uyusmayan"]))

    def test_kanit_karti_satirlari(self):
        with sahte_llm(ayni_konu=True,
                       uyusan=[{"iddia": "elektrik kesilecek", "kaynak": "planlı elektrik kesintisi uygulanacaktır"}],
                       uyusmayan=[], kullanilan_kaynaklar=["K005"], gerekce="x"):
            r = self.d.dogrula("Ülke genelinde bütün gün elektrik kesilecek.")
        satirlar = kapsam.kanit_karti_satirlari(r["uyusan"], r["uyusmayan"])
        sonuclar = {(s["Karşılaştırılan unsur"], s["Sonuç"]) for s in satirlar}
        self.assertIn(("Yer", "Yer çelişkisi"), sonuclar)
        self.assertIn(("Süre", "Süre çelişkisi"), sonuclar)
        self.assertTrue(any(s[1] == "Konu örtüşmesi" for s in sonuclar))

    def test_ayni_konu_ama_ayrinti_yok(self):
        with sahte_llm(ayni_konu=True, uyusan=[], uyusmayan=[], kullanilan_kaynaklar=["K001"], gerekce="x"):
            r = self.d.dogrula("Deprem sonrası toplanma alanlarında çadır kenti kurulacak.")
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_AYRINTI))

    def test_havuzda_yok(self):
        r = self.d.dogrula("Bir ünlü futbolcu dün akşam transfer oldu.")
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_HAVUZDA_YOK))

    def test_teknik_hata(self):
        with mock.patch.object(verifier, "_ollama_cagir", side_effect=RuntimeError("Ollama'ya ulaşılamadı")):
            r = self.d.dogrula("Okullar bir hafta boyunca tatil edildi.")
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_TEKNIK))
        self.assertIn("Ollama", r["hata"])

    def test_bozuk_model_yaniti_teknik(self):
        with mock.patch.object(verifier, "_ollama_cagir", return_value="bu json değil"):
            r = self.d.dogrula("Okullar bir hafta boyunca tatil edildi.")
        self.assertEqual(r["kaynak_yok_nedeni"], verifier.NEDEN_TEKNIK)

    def test_kurumlar_arasi_tutarsizlik_tek_sonuca_zorlanmaz(self):
        with sahte_llm(
            ayni_konu=True,
            uyusan=[{"iddia": "elektrik kesintisi", "kaynak": "planlı elektrik kesintisi uygulanacaktır"}],
            uyusmayan=[{"iddia": "elektrik kesintisi", "kaynak": "planlı elektrik kesintisi yapılacaktır"}],
            kullanilan_kaynaklar=["K005", "K007"], gerekce="x",
        ), mock.patch.object(verifier, "kaynak_bul", side_effect=["K005", "K007"]):
            r = self.d.dogrula("3 Mart'ta elektrik kesintisi olacak, planlı elektrik kesintisi.")
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_TUTARSIZ))

    def test_ayni_olay_farkliliklari(self):
        grup = kapsam.ayni_olay_kaynaklari(self.d.kaynaklar, ["K005"])
        self.assertEqual({k["id"] for k in grup}, {"K005", "K007"})
        metin = " ".join(kapsam.farklilik_nedenleri(grup))
        self.assertIn("Bölge kapsamı farklı", metin)
        self.assertIn("Saat aralığı farklı", metin)

    def test_olay_kodu_olmayan_kaynak_icin_bos(self):
        self.assertEqual(kapsam.ayni_olay_kaynaklari(self.d.kaynaklar, ["K001"]), [])


class GoreliZaman(unittest.TestCase):
    """'bugün okullar tatil edildi' + Şubat tarihli karar: çelişki değil, kapsam dışı."""

    IDDIA = "bugün okullar tatil edildi."
    # Gerçek bir çalıştırmada modelin verdiği yanıtın aynısı (yanlış çelişki dahil).
    YANIT = dict(
        ayni_konu=True,
        uyusan=[{"iddia": "bugün okullar tatil edildi.",
                 "kaynak": "ilimizdeki okullarda 6 Şubat 2026 tarihinde eğitime ara verilmiştir."}],
        uyusmayan=[{"iddia": "bugün", "kaynak": "6 Şubat 2026 tarihinde"},
                   {"iddia": "tatil edildi", "kaynak": "eğitime ara verilmiştir."}],
        kullanilan_kaynaklar=["K004"], gerekce="x",
    )

    def test_bugun_ekim_te_subat_kararini_kapsamaz(self):
        with sahte_llm(**self.YANIT):
            r = Dogrulayici().dogrula(self.IDDIA, referans_tarih=date(2026, 10, 10))
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_AYRINTI))
        self.assertIn("yeniden deneyin", r["gerekce"])
        self.assertEqual(r["kullanilan_kaynaklar"], ["K004"])
        self.assertEqual((r["uyusan"], r["uyusmayan"]), ([], []))
        self.assertTrue(any("karşılaştırmadan çıkarıldı" in n for n in r["zaman_notlari"]))

    def test_bugun_kararin_gunuyse_tarih_orusur_ve_bugun_celiski_sayilmaz(self):
        yanit = dict(self.YANIT, uyusan=[], uyusmayan=[{"iddia": "bugün", "kaynak": "6 Şubat 2026 tarihinde"}])
        with sahte_llm(**yanit):
            r = Dogrulayici().dogrula("bugün okullar tatil edilmiştir.", referans_tarih=date(2026, 2, 6))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertFalse(any(m["iddia"] == "bugün" and m["durum"] == "celisiyor" for m in r["uyusmayan"]))
        self.assertTrue(any(m["unsur"] == "Tarih" and m["durum"] == "ortusuyor" for m in r["uyusan"]))

    def test_dun_ve_yarin_gun_farki(self):
        self.assertEqual(kapsam.goreli_zaman("dün okullar tatildi")[1], -1)
        self.assertEqual(kapsam.goreli_zaman("yarın kesinti var")[1], 1)
        self.assertIsNone(kapsam.goreli_zaman("6 Şubat'ta bugün gibi tatil"))  # açık tarih önceliklidir

    def test_yarin_ile_bir_gun_oncesi_kararin_gunune_denk_gelir(self):
        self.assertFalse(kapsam.zaman_kapsami_disinda(K["K004"], 1, date(2026, 2, 5)))
        self.assertTrue(kapsam.zaman_kapsami_disinda(K["K004"], 1, date(2026, 2, 6)))

    def test_kapsami_olmayan_kaynak_dislanmaz(self):
        self.assertFalse(kapsam.zaman_kapsami_disinda(K["K001"], 0, date(2026, 10, 10)))

    def test_acik_tarihli_iddia_etkilenmez(self):
        with sahte_llm(ayni_konu=True, uyusan=[], uyusmayan=[], kullanilan_kaynaklar=["K004"], gerekce="x"):
            r = Dogrulayici().dogrula("Okullar 7 Şubat 2026'da da tatil edildi.", referans_tarih=date(2026, 10, 10))
        self.assertEqual(r["karar"], "celisiyor")


class HaftaGunu(unittest.TestCase):
    """'pazartesi günü okullar tatil' + 6 Şubat 2026 (cuma) kararı."""

    YANIT = dict(
        ayni_konu=True,
        uyusan=[{"iddia": "pazartesi günü okullar tatil",
                 "kaynak": "ilimizdeki okullarda 6 Şubat 2026 tarihinde eğitime ara verilmiştir"}],
        uyusmayan=[{"iddia": "pazartesi günü", "kaynak": "Karar yalnızca bu tarih için geçerlidir"}],
        kullanilan_kaynaklar=["K004"], gerekce="x",
    )

    def test_6_subat_2026_cuma(self):
        self.assertEqual(date(2026, 2, 6).weekday(), 4)

    def test_pazartesi_ekimde_subat_kararini_kapsamaz(self):
        with sahte_llm(**self.YANIT):
            r = Dogrulayici().dogrula("pazartesi günü okullar tatil", referans_tarih=date(2026, 10, 10))
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_AYRINTI))
        self.assertEqual((r["uyusan"], r["uyusmayan"]), ([], []))
        self.assertIn("pazartesi günü", r["gerekce"])

    def test_pazartesi_cuma_kararini_kapsamaz_yakin_tarihte_de(self):
        with sahte_llm(**self.YANIT):
            r = Dogrulayici().dogrula("pazartesi günü okullar tatil", referans_tarih=date(2026, 2, 5))
        self.assertEqual(r["kaynak_yok_nedeni"], verifier.NEDEN_AYRINTI)

    def test_cuma_gunu_karar_gunuyle_ayni_hafta_ise_orusur(self):
        yanit = dict(self.YANIT, uyusan=[], uyusmayan=[{"iddia": "cuma günü", "kaynak": "6 Şubat 2026 tarihinde"}])
        with sahte_llm(**yanit):
            r = Dogrulayici().dogrula("cuma günü okullar tatil edilmiştir", referans_tarih=date(2026, 2, 5))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertTrue(any(m["unsur"] == "Tarih" and m["durum"] == "ortusuyor" for m in r["uyusan"]))

    def test_ifade_tanima(self):
        self.assertEqual(kapsam.goreli_zaman("pazartesi günü okullar tatil")[2], 0)
        self.assertEqual(kapsam.goreli_zaman("cumartesi mağaza açık")[2], 5)
        self.assertEqual(kapsam.goreli_zaman("Cuma'ya kadar kapalı")[2], 4)
        self.assertIsNone(kapsam.goreli_zaman("pazarlama kampanyası başladı"))
        self.assertIsNone(kapsam.goreli_zaman("pazartesi 9 Şubat'ta tatil"))  # açık tarih önceliklidir
        self.assertTrue(kapsam.goreli_parca_mi("pazartesi günü"))
        self.assertEqual(kapsam.unsur_belirle("pazartesi günü"), "Tarih")


class GercekModelCiktilari(unittest.TestCase):
    """qwen2.5:14b ile alınan ilk ölçümde (29/33) yanlış çıkan testlerin GERÇEK model yanıtları.

    Yanıtlar `evaluate.py --detay` çıktısından birebir alınmıştır. Amaç: model aynı hatayı tekrar
    yaptığında kodun doğru davranması (yanlış çelişki YOK; yanlış onay da YOK).
    """

    T08 = {"ayni_konu": True, "uyusan": [{"iddia": "3 Mart günü bazı ilçelerde", "kaynak": "3 Mart 2026 günü"}],
           "uyusmayan": [{"iddia": "planlı elektrik kesintisi olacak", "kaynak": "yalnızca Örnek ilçesinin kuzey mahallelerinde"}],
           "kullanilan_kaynaklar": ["K005", "K007"], "gerekce": "Tarih uyuşuyor ancak kesintinin kapsamı daha kısıtlı."}
    T26 = {"ayni_konu": True,
           "uyusan": [{"iddia": "Bugün okullar tatil edilmiştir.", "kaynak": "ilimizdeki okullarda 6 Şubat 2026 tarihinde eğitime ara verilmiştir."}],
           "uyusmayan": [{"iddia": "Bugün okullar tatil edilmiştir.", "kaynak": "Karar yalnızca bu tarih için geçerlidir."}],
           "kullanilan_kaynaklar": ["K004"], "gerekce": "Iddia genel bir ifade kullanırken kaynak belirli bir tarihi veriyor."}
    T27 = {"ayni_konu": True, "uyusan": [],
           "uyusmayan": [{"iddia": "yarın planlı elektrik kesintisi uygulanacak", "kaynak": "yalnızca Örnek ilçesinin kuzey mahallelerinde"}],
           "kullanilan_kaynaklar": ["K005", "K007"], "gerekce": "Kaynaklar kesintinin sadece belirli mahallelerde olduğunu belirtirken..."}

    def sor(self, iddia, yanit, referans=None):
        with sahte_llm(**yanit):
            return Dogrulayici().dogrula(iddia, referans_tarih=referans)

    def test_t08_yer_dayanagi_genel_iddiayi_curutmez(self):
        r = self.sor("3 Mart günü bazı ilçelerde planlı elektrik kesintisi olacak.", self.T08)
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("ortusuyor", None))
        self.assertEqual(len(r["kuskulu_celiskiler"]), 0)
        self.assertEqual(r["uyusmayan"], [])

    def test_t26_kapsam_cumlesi_kurala_devredilir_ve_ortusuyor(self):
        """T26: model 'Karar yalnızca bu tarih için geçerlidir' cümlesini çelişki saydı; iddia karar gününe ait ve
        süreyi uzatmıyor, kural katmanı 'Tarih örtüşmesi' dedi -> örtüşüyor."""
        r = self.sor("Bugün okullar tatil edilmiştir.", self.T26, date(2026, 2, 6))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertEqual((r["uyusmayan"], r["kuskulu_celiskiler"]), ([], []))
        self.assertTrue(any("kural katmanına bırakıldı" in n for n in r["zaman_notlari"]))

    def test_t26_sureyi_uzatan_iddia_devredilmez(self):
        """Aynı model yanıtı, iddia süreyi uzatıyorsa ('itibaren', 'uzatıldı', 'günlük') çekimser kalmalı."""
        for iddia in ("6 Şubat'tan itibaren okullar tatil edilmiştir.", "Bugün okullar tatil edilmiştir ve karar uzatıldı.",
                      "Bugün okullar için iki günlük tatil edilmiştir."):
            yanit = dict(self.T26, uyusan=[{"iddia": iddia, "kaynak": self.T26["uyusan"][0]["kaynak"]}],
                         uyusmayan=[{"iddia": iddia, "kaynak": "Karar yalnızca bu tarih için geçerlidir."}])
            r = self.sor(iddia, yanit, date(2026, 2, 6))
            self.assertNotEqual(r["karar"], "ortusuyor", iddia)

    def test_t26_kapsam_cumlesi_olmayan_alinti_devredilmez(self):
        """Devir yalnızca kapsam kaydındaki zaman cümlesi için geçerli; başka bir cümle çelişki olarak kuşkulu kalır."""
        yanit = dict(self.T26, uyusmayan=[{"iddia": "Bugün okullar tatil edilmiştir.",
                                           "kaynak": "Olumsuz hava koşulları nedeniyle ilimizdeki okullarda"}])
        r = self.sor("Bugün okullar tatil edilmiştir.", yanit, date(2026, 2, 6))
        self.assertNotEqual(r["karar"], "ortusuyor")

    def test_t27_tarih_ve_olay_ortusuyor(self):
        r = self.sor("Yarın planlı elektrik kesintisi uygulanacak.", self.T27, date(2026, 3, 2))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertNotEqual(r["karar"], "celisiyor")

    def test_kuskulu_celiski_ortusuyor_denmesini_engeller(self):
        """EN ÖNEMLİSİ: iddianın bir kısmı eşleşip gerçek bir çelişki 'ilgisiz' görünürse 'örtüşüyor' denmemeli."""
        yanit = {"ayni_konu": True,
                 "uyusan": [{"iddia": "Okullar", "kaynak": "ilimizdeki okullarda"}],
                 "uyusmayan": [{"iddia": "bir sonraki yıla kadar sürecek", "kaynak": "Karar yalnızca bu tarih için geçerlidir"}],
                 "kullanilan_kaynaklar": ["K004"], "gerekce": "x"}
        r = self.sor("Okullar bir sonraki yıla kadar sürecek.", yanit)
        self.assertNotEqual(r["karar"], "ortusuyor")

    def test_gercek_celiski_korunur(self):
        """Parça ve alıntı aynı şeyden söz ediyorsa (ortak köklerle) çelişki hâlâ çelişkidir."""
        yanit = {"ayni_konu": True, "uyusan": [],
                 "uyusmayan": [{"iddia": "herkesin hasarlı binalara girip eşyalarını almasına izin verildi",
                                "kaynak": "hasarlı binalara girmemesi önerilmektedir"}],
                 "kullanilan_kaynaklar": ["K001"], "gerekce": "x"}
        r = self.sor("Deprem sonrası herkesin hasarlı binalara girip eşyalarını almasına izin verildi.", yanit)
        self.assertEqual(r["karar"], "celisiyor")
        self.assertEqual(r["kuskulu_celiskiler"], [])

    def test_kural_celiskisi_kuskulu_model_maddesinden_etkilenmez(self):
        """T07'de model ilgisiz bir çelişki de eklese, kural (tek günlük karar, bir hafta) çelişkiyi yine yakalar."""
        yanit = {"ayni_konu": True, "uyusan": [],
                 "uyusmayan": [{"iddia": "bir hafta boyunca tatil", "kaynak": "Karar yalnızca bu tarih için geçerlidir"}],
                 "kullanilan_kaynaklar": ["K004"], "gerekce": "x"}
        r = self.sor("Okullar bir hafta boyunca tatil edildi.", yanit)
        self.assertEqual(r["karar"], "celisiyor")

    T10 = {"ayni_konu": True, "uyusan": [],
           "uyusmayan": [{"iddia": "gelen ve bağlantıya tıklamamı isteyen mesaj gerçek, tıklamalıyım",
                          "kaynak": "sahtedir. Kurum, vatandaşlardan kısa mesajla kişisel bilgi veya ödeme istememektedir"}],
           "kullanilan_kaynaklar": ["K006"], "gerekce": "Kaynak, bağlantıya tıklatmayı isteyen mesajların sahte olduğunu belirtiyor."}

    def test_t10_gercek_celiski_nadir_ortak_kok_sayesinde_korunur(self):
        """T10: parça ile alıntı yalnızca 'mesaj' kökünü paylaşıyor; 'mesaj' havuzda nadir olduğu için çelişki geçerli."""
        r = self.sor("Kurum adına gelen ve bağlantıya tıklamamı isteyen mesaj gerçek, tıklamalıyım.", self.T10)
        self.assertEqual(r["karar"], "celisiyor")
        self.assertEqual(r["kuskulu_celiskiler"], [])

    def test_yaygin_tek_ortak_kok_baglamaz(self):
        """Diğer klasörün T35 çıktısı: sosyal medya/IBAN iddiası ile K006 alıntısı yalnızca 'kurum' kökünü paylaşıyor;
        'kurum' havuzun yarısından fazlasında geçtiği için bu bir bağ değildir."""
        yanit = {"ayni_konu": True, "uyusan": [],
                 "uyusmayan": [{"iddia": "Sosyal medyada paylaşılan farklı IBAN numaraları kuruma ait değildir",
                                "kaynak": "Kurum adına gönderildiği iddia edilen ve bağlantıya tıklanmasını isteyen kısa mesajlar sahtedir"}],
                 "kullanilan_kaynaklar": ["K006"], "gerekce": "x"}
        r = self.sor("Sosyal medyada paylaşılan farklı IBAN numaraları kuruma ait değildir. "
                     "Vatandaşlar bağış yapmadan önce resmi internet sitesini kontrol etmelidir.", yanit)
        self.assertIn("K006", [a["id"] for a in r["adaylar"]])  # K006 aday olmalı ki alıntı doğrulansın
        self.assertNotEqual(r["karar"], "celisiyor")
        self.assertEqual(len(r["kuskulu_celiskiler"]), 1)

    def test_nadir_kok_esigi_havuz_buyudukce_olcekler(self):
        d = {"mesaj": 1, "kurum": 4, "mart": 2}
        m = lambda i, k: {"iddia": i, "kaynak": k}
        self.assertTrue(verifier._celiski_bagli_mi(m("mesaj gerçek mi? evet gerçek", "mesajlar sahtedir ve yalan"), (d, 7)))
        self.assertFalse(verifier._celiski_bagli_mi(m("sosyal medya ibanı kurum", "kısa mesaj sahte gönderen şirket kurum"), (d, 7)))
        self.assertFalse(verifier._celiski_bagli_mi(m("mesaj gerçek mi? evet gerçek", "mesajlar sahtedir ve yalan"), None))  # df yoksa eski sıkı kural

    def test_t03_model_yapisal_alanlari_bos_birakirsa_degismez(self):
        """T03: modelin serbest gerekçesi doğru ama maddeler boş. Kod yalnızca maddelere güvenir (bilinen sınır)."""
        yanit = {"ayni_konu": False, "uyusan": [], "uyusmayan": [], "kullanilan_kaynaklar": ["K002"],
                 "gerekce": "Kaynak, IBAN numaralarının resmi olmayabileceğini belirtirken iddia tersini söylüyor."}
        r = self.sor("Afet kurumu bağışları sosyal medyada paylaşılan IBAN numaralarına yapılmasını istiyor.", yanit)
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_HAVUZDA_YOK))


class OzelAyrinti(unittest.TestCase):
    """Bilinmeyen yer adı / sayı içeren iddia, kelime örtüşme oranı yüksek olsa bile onaylanmamalı."""

    BOS = {"ayni_konu": True, "uyusan": [], "uyusmayan": [], "kullanilan_kaynaklar": ["K005", "K007"], "gerekce": "x"}

    def sor(self, iddia):
        with sahte_llm(**self.BOS):
            return Dogrulayici().dogrula(iddia, referans_tarih=date(2026, 3, 2))

    def test_kaynakta_olmayan_yer_adi_onaylanmaz(self):
        for yer in ("Kadıköy'de", "İstanbul'da", "Ankara'nın bazı ilçelerinde"):
            r = self.sor(f"Yarın {yer} planlı elektrik kesintisi uygulanacak.")
            self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", verifier.NEDEN_AYRINTI), yer)
            self.assertIn("kaynaklarda geçmiyor", r["gerekce"])

    def test_kaynakta_olmayan_sayi_onaylanmaz(self):
        r = self.sor("Yarın 5 mahallede planlı elektrik kesintisi uygulanacak.")
        self.assertEqual(r["karar"], "kaynak_yok")
        self.assertIn('"5"', r["gerekce"])

    def test_yer_adi_olmayan_iddia_etkilenmez(self):
        self.assertEqual(self.sor("Yarın planlı elektrik kesintisi uygulanacak.")["karar"], "ortusuyor")

    def test_kaynakta_gecen_ozel_ad_ve_sayilar_sorun_degil(self):
        # "Mart", "Örnek" ve "3" kaynaklarda var
        self.assertEqual(dogrulanamayan(self, "Örnek ilçesinde 3 Mart günü kesinti olacak."), [])

    def test_cumle_basindaki_buyuk_harf_ozel_ad_sayilmaz(self):
        self.assertEqual(dogrulanamayan(self, "Planlı kesinti olacak. Bakım nedeniyle yapılacak."), [])

    def test_buyuk_harfli_kisaltma_kaynakta_varsa_sorun_degil(self):
        k = [{"baslik": "x", "metin": "IBAN numaraları kuruma ait değildir"}]
        self.assertEqual(verifier.dogrulanamayan_ozel_ifadeler("Sosyal medyadaki IBAN numaraları", k), [])


def dogrulanamayan(test, iddia):
    return verifier.dogrulanamayan_ozel_ifadeler(iddia, Dogrulayici().kaynaklar)


class YenidenDegerlendirme(unittest.TestCase):
    def test_yeni_aciklama_gelince_sonuc_degisir(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            kaynak_yolu, bekleyen_yolu = tmp / "sources.json", tmp / "bekleyen.json"
            eldekiler = [k for k in kaynaklari_yukle() if k["id"] != "K005"]
            kaynak_yolu.write_text(json.dumps(eldekiler, ensure_ascii=False), encoding="utf-8")
            d = Dogrulayici(kaynak_dosyasi=kaynak_yolu)
            iddia = "Ülke genelinde bütün gün elektrik kesilecek."

            ilk = d.dogrula(iddia)
            self.assertEqual(ilk["kaynak_yok_nedeni"], verifier.NEDEN_HAVUZDA_YOK)
            izle.ekle(iddia, ilk, bekleyen_yolu, zaman="2026-03-01T08:00:00")

            # Yeni kaynak yokken kontrol hiçbir şeyi değiştirmez ve modeli çağırmaz.
            with mock.patch.object(verifier, "_ollama_cagir") as cagri:
                self.assertEqual(izle.yeniden_degerlendir(d, bekleyen_yolu, "2026-03-01T08:30:00"), [])
                cagri.assert_not_called()

            izle.kaynak_ekle(K["K005"] | {"sisteme_alinma": "2026-03-01T09:00:00"}, kaynak_yolu)
            with sahte_llm(ayni_konu=True, uyusan=[], uyusmayan=[], kullanilan_kaynaklar=["K005"], gerekce="x"):
                degisimler = izle.yeniden_degerlendir(d, bekleyen_yolu, "2026-03-01T10:00:00")

            self.assertEqual(len(degisimler), 1)
            self.assertEqual(degisimler[0]["onceki"]["neden"], verifier.NEDEN_HAVUZDA_YOK)
            self.assertEqual(degisimler[0]["yeni"]["karar"], "celisiyor")
            self.assertEqual(izle.yukle(bekleyen_yolu)[0]["durum"], "sonuc_olustu")

    def test_ayni_iddia_iki_kez_izlenmez(self):
        with tempfile.TemporaryDirectory() as tmp:
            yol = Path(tmp) / "b.json"
            s = verifier.sonuc_olustur("kaynak_yok", "x", verifier.NEDEN_HAVUZDA_YOK)
            izle.ekle("bir iddia", s, yol)
            izle.ekle("bir iddia", s, yol)
            self.assertEqual(len(izle.yukle(yol)), 1)

    def test_gecersiz_kaynak_eklenmez(self):
        with tempfile.TemporaryDirectory() as tmp:
            yol = Path(tmp) / "s.json"
            yol.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                izle.kaynak_ekle({"id": "X1", "kurum": "k"}, yol)


if __name__ == "__main__":
    unittest.main()
