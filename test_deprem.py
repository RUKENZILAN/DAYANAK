
"""deprem.py (modelsiz deprem karşılaştırıcısı) testleri. Ağ ve model gerekmez."""
import os
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import deprem
import kapsam
import verifier
from deprem import DepremIndeksi, ayristir
from test_olcum_araclari import AFAD, havuz_kayitlari
from verifier import Dogrulayici, NEDEN_AYRINTI, NEDEN_HAVUZDA_YOK, kaynaklari_yukle

REF = date(2026, 10, 28)
NEDENLER = {"havuzda_yok": NEDEN_HAVUZDA_YOK, "ayrinti": NEDEN_AYRINTI}


def karar(iddia, referans=REF, indeks=None):
    return deprem.deprem_karari(iddia, indeks or INDEKS, referans, verifier.sonuc_olustur, NEDENLER)


INDEKS = DepremIndeksi(havuz_kayitlari())


class Ayristirma(unittest.TestCase):
    def p(self, iddia, referans=REF):
        return ayristir(iddia, INDEKS, referans)

    def test_tam_iddia(self):
        p = self.p("27 Ekim 2026 saat 12:25 sıralarında Malatya Battalgazi merkezli 1,8 büyüklüğünde bir deprem oldu.")
        self.assertEqual((p["tarih"], p["saat"], p["buyukluk"]), (date(2026, 10, 27), (12, 25), (1.8, False)))
        self.assertEqual((p["iller"], p["ilceler"]), ({"MALATYA"}, {"BATTALGAZI"}))

    def test_tarih_bicimleri(self):
        for metin, beklenen in [("27 Ekim'de Bolu'da deprem oldu", date(2026, 10, 27)),     # yıl: referanstan
                                ("27 EKİM 2026 tarihinde Bolu'da deprem oldu", date(2026, 10, 27)),
                                ("2026-10-27 Bolu'da deprem oldu", date(2026, 10, 27)),
                                ("27.10.2026 Bolu'da deprem oldu", date(2026, 10, 27)),
                                ("27/10/2026 Bolu'da deprem oldu", date(2026, 10, 27))]:
            self.assertEqual(self.p(metin)["tarih"], beklenen, metin)

    def test_goreli_tarih(self):
        self.assertEqual(self.p("Bugün Bolu'da deprem oldu")["tarih"], REF)
        self.assertEqual(self.p("Dün Bolu'da deprem oldu mu?")["tarih"], REF - timedelta(days=1))

    def test_saat_bicimleri(self):
        for metin in ("27 Ekim 2026 saat 12:25 Bolu deprem", "27 Ekim 2026 12:25'te Bolu deprem",
                      "27 Ekim 2026 saat 12.25'te Bolu deprem", "27 Ekim 2026 saat 12:25 civarında Bolu deprem"):
            self.assertEqual(self.p(metin)["saat"], (12, 25), metin)

    def test_buyukluk_bicimleri(self):
        for metin, beklenen in [("27 Ekim 2026 Bolu 2,4 büyüklüğünde deprem", (2.4, False)),
                                ("27 Ekim 2026 Bolu 2.4 büyüklüğünde deprem", (2.4, False)),
                                ("27 Ekim 2026 Bolu büyüklüğü 2,4 olan deprem", (2.4, False)),
                                ("27 Ekim 2026 Bolu ML 2,4 deprem", (2.4, False)),
                                ("27 Ekim 2026 Bolu'da 2,4'lük deprem", (2.4, False)),
                                ("27 Ekim 2026 Bolu 2,4 şiddetinde deprem", (2.4, False)),
                                ("27 Ekim 2026 Bolu 5 büyüklüğünde deprem", (5.0, True)),
                                ("27 Ekim 2026 Bolu'da 5'lik deprem", (5.0, True))]:
            self.assertEqual(self.p(metin)["buyukluk"], beklenen, metin)

    def test_aksansiz_ve_ek_yazimlar(self):
        p = self.p("27 Ekim 2026 Kutahya Simav merkezli 1.4 buyuklugunde deprem oldu")
        self.assertEqual((p["iller"], p["ilceler"]), ({"KUTAHYA"}, {"SIMAV"}))
        p = self.p("27 Ekim 2026 Sindirgide deprem oldu")  # apostrofsuz ek
        self.assertEqual(p["ilceler"], {"SINDIRGI"})

    def test_soru_ve_noktalama(self):
        self.assertIsNotNone(self.p("27 Ekim 2026'da Malatya Yeşilyurt'ta deprem mi oldu?") or self.p("27 Ekim 2026 Malatya Yeşilyurt'ta deprem oldu mu?"))

    def test_devretmesi_gerekenler(self):
        for metin in [
            "27 Ekim 2026 Malatya Battalgazi'de deprem olmadı.",                       # olumsuz
            "27 Ekim 2026 saat 12:25 Battalgazi 1,8 büyüklüğünde depremde 2 kişi yaralandı.",  # ek ayrıntı
            "27 Ekim 2026 Ankara Kızılcahamam merkezli 3,1 büyüklüğünde deprem",       # tanınmayan yer sözcüğü
            "Malatya Battalgazi'de 1,8 büyüklüğünde deprem oldu.",                      # tarih yok
            "27 Ekim 2026 saat 12:25'te 1,8 büyüklüğünde deprem oldu.",                 # yer yok
            "Dün gece Malatya'da deprem oldu.",                                         # gün içi zaman
            "AFAD'a göre 27 Ekim 2026 Battalgazi'de deprem oldu.",                      # atıf
            "Yarın Malatya'da deprem olacak.",                                          # gelecek
            "Bugün Türkiye'de 7,2 büyüklüğünde deprem oldu.",                           # yer tanınmıyor
            "27 Ekim 2026 Malatya Battalgazi'de elektrik kesintisi oldu.",              # deprem değil
            "27 Ekim ve 28 Ekim 2026 Malatya'da deprem oldu.",                          # iki tarih
            "27 Ekim 2026 Bolu'da 2,4 ve 3,1 büyüklüğünde deprem oldu.",                # iki büyüklük
            "27 Ekim 2026 Bolu'da yaklaşık 2,4 büyüklüğünde deprem oldu.",              # belirsizlik sözcüğü
            "27 Ekim 2026 Bolu'da 3 kişi öldü, deprem oldu.",                           # tanınmayan sayı/sözcük
            "27 Ekim 2026 Bolu ve Sivas'ta deprem oldu.",                               # 've' birleştirici
        ]:
            self.assertIsNone(self.p(metin), metin)

    def test_haber_dili_ilcesinde_ilinde(self):
        p = self.p("Kütahya'nın Simav ilçesinde 25 Ekim 2026 günü 1,4 büyüklüğünde deprem meydana geldi.")
        self.assertEqual((p["iller"], p["ilceler"]), ({"KUTAHYA"}, {"SIMAV"}))
        self.assertEqual(self.p("Malatya ilinde 27 Ekim 2026 saat 12:25'te deprem oldu.")["iller"], {"MALATYA"})
        # 'açıklarında' yer anlamını değiştirir: kural karar vermez
        self.assertIsNone(self.p("Muğla Datça açıklarında 24 Ekim 2026 saat 20:34'te 3,6 büyüklüğünde deprem oldu."))

    def test_gunluk_konusma_kaliplari(self):
        for metin, alan, beklenen in [
            ("sindirgide 27 ekimde 4.2 lik deprem olmus", "buyukluk", (4.2, False)),
            ("Merhaba, 27 Ekim 2026 günü Bayburt'ta saat 14:41'de deprem oldu mu acaba?", "saat", (14, 41)),
            ("SON DAKİKA! Malatya Battalgazi'de 27 Ekim 12:25'te 4.5 büyüklüğünde deprem!!!", "buyukluk", (4.5, False)),
            ("27.10.2026 12:25 Battalgazi ML 1.8", "buyukluk", (1.8, False)),          # 'deprem' sözcüğü yok, ML notasyonu yeter
            ("malatya battalgazi 27 ekim 12:25 deprem 1.8", "buyukluk", (1.8, False)),  # çıplak sayı 'deprem'den sonra
            ("Kütahya Gediz'de 27/10 05:31'de deprem oldu.", "tarih", date(2026, 10, 27)),   # yılsız tarih
        ]:
            p = self.p(metin)
            self.assertIsNotNone(p, metin)
            self.assertEqual(p[alan], beklenen, metin)

    def test_gunluk_kaliplarin_sinirlari(self):
        for metin in ["son 24 saatte Simav'da deprem oldu",                     # zaman penceresi; tarih yok: devreder
                      "27 Ekim 2026 Bolu M 2.4",                                # çıplak 'M' ve 'deprem' yok
                      "Simav 27/13 deprem oldu",                                # geçersiz ay
                      "27 Ekim 2026 Simav'da deprem oldu 1/2 oranında",         # ikinci 'tarih' benzeri
                      "Merhaba Simav'da deprem oldu mu?",                       # tarihsiz
                      "Sındırgı'da 27 Ekim'de 4,2 deprem olmadı",               # olumsuzlama
                      "SON DAKİKA 27 Ekim 2026 Bolu'da deprem oldu ve 3 kişi öldü"]:  # ek ayrıntı: dolgu sözcük bunu gizlemez
            self.assertIsNone(self.p(metin), metin)

    def test_gunluk_kalip_kararlari(self):
        self.assertEqual(karar("SON DAKİKA! Malatya Battalgazi'de 27 Ekim 12:25'te 4.5 büyüklüğünde deprem!!!")["karar"], "celisiyor")
        self.assertEqual(karar("27.10.2026 12:25 Battalgazi ML 1.8")["karar"], "ortusuyor")
        self.assertEqual(karar("malatya battalgazi 27 ekim 12:25 deprem 1.8")["karar"], "ortusuyor")
        self.assertEqual(karar("Merhaba, 27 Ekim 2026 saat 12:25'te Battalgazi'de deprem oldu mu acaba?")["karar"], "ortusuyor")
        self.assertEqual(karar("Kütahya Gediz'de 27/10 05:31'de deprem oldu.")["karar"], "ortusuyor")
        self.assertEqual(karar("Kütahya Gediz'de 26/10 05:31'de deprem oldu.")["kaynak_yok_nedeni"], NEDEN_HAVUZDA_YOK)

    def test_bugun_dun_yarin_referans_tarihe_gore_cozulur(self):
        for metin, ifade, fark in [("Bugün Bolu'da deprem oldu", "bugün", 0),
                                   ("BUGÜN BOLU'DA DEPREM OLDU", "bugün", 0),
                                   ("Dün Bolu'da deprem oldu mu?", "dün", -1),
                                   ("Yarın Bolu'da deprem oldu mu?", "yarın", 1)]:
            p = self.p(metin)
            self.assertEqual((p["goreli"], p["tarih"]), (ifade, REF + timedelta(days=fark)), metin)

    def test_fark_ortak_tablodan_okunur_deprem_kodunda_ayri_sayi_yok(self):
        """Göreli günün farkı yalnızca kapsam.GORELI_GUN'da tanımlıdır (genel hat ve diğer afetler de aynısını kullanır)."""
        for ifade in deprem.GUN_DUZEYI_IFADELER:
            self.assertIn(ifade, kapsam.GORELI_GUN)
        with mock.patch.dict(kapsam.GORELI_GUN, {"yarın": 2, "bugün": 5}):
            self.assertEqual(self.p("Yarın Bolu'da deprem oldu")["tarih"], REF + timedelta(days=2))
            self.assertEqual(self.p("Bugün Bolu'da deprem oldu")["tarih"], REF + timedelta(days=5))

    def test_goreli_gun_ay_ve_yil_sinirini_asar(self):
        self.assertEqual(ayristir("Dün Bolu'da deprem oldu", INDEKS, date(2026, 11, 1))["tarih"], date(2026, 10, 31))
        self.assertEqual(ayristir("Yarın Bolu'da deprem oldu mu", INDEKS, date(2026, 10, 31))["tarih"], date(2026, 11, 1))
        self.assertEqual(ayristir("Dün Bolu'da deprem oldu", INDEKS, date(2027, 1, 1))["tarih"], date(2026, 12, 31))
        self.assertEqual(ayristir("Yarın Bolu'da deprem oldu", INDEKS, date(2026, 12, 31))["tarih"], date(2027, 1, 1))
        self.assertEqual(ayristir("Bugün Bolu'da deprem oldu", INDEKS, date(2028, 2, 29))["tarih"], date(2028, 2, 29))

    def test_gun_ici_belirtecli_ve_belirsiz_ifadeler_devreder(self):
        for metin in ["Bu sabah Bolu'da deprem oldu", "Bu akşam Bolu'da deprem oldu", "Bu gece Bolu'da deprem oldu",
                      "Dün akşam Bolu'da deprem oldu", "Dün gece Bolu'da deprem oldu",
                      "Şu an Bolu'da deprem oldu", "Şimdi Bolu'da deprem oldu",         # gün düzeyinde kesin değil
                      "Bugün 27 Ekim'de Bolu'da deprem oldu",                         # hem açık tarih hem göreli ifade
                      "Dün bugün Bolu'da deprem oldu", "Bugün ve yarın Bolu'da deprem oldu",   # iki göreli ifade
                      "yarınki Bolu depremi", "dünkü Bolu depremi", "Bugünkü deprem Bolu"]:
            self.assertIsNone(self.p(metin), metin)

    def test_acik_tarihli_iddiada_goreli_alan_bos(self):
        self.assertIsNone(self.p("27 Ekim 2026 Bolu'da deprem oldu")["goreli"])

    def test_gecersiz_tarih_devreder(self):
        self.assertIsNone(self.p("31 Kasım 2026 Bolu'da deprem oldu"))
        self.assertIsNone(self.p("30 Şubat 2026 Bolu'da deprem oldu"))

    def test_bos_havuzda_devreder(self):
        self.assertIsNone(deprem.deprem_karari("27 Ekim 2026 Bolu'da deprem oldu", DepremIndeksi([]), REF,
                                               verifier.sonuc_olustur, NEDENLER))

    def test_indeks_ilce_gorunumu_afad_adini_tercih_eder(self):
        self.assertEqual(INDEKS.ilceler["DOGANSEHIR"], "Doğanşehir")   # Kandilli'nin aksansız adı değil


class Kararlar(unittest.TestCase):
    def test_tam_eslesme(self):
        r = karar("27 Ekim 2026 saat 12:25 sıralarında Malatya Battalgazi merkezli 1,8 büyüklüğünde bir deprem oldu.")
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertIn("K001", r["kullanilan_kaynaklar"])
        self.assertEqual({m["unsur"] for m in r["uyusan"]}, {"Yer", "Tarih", "Saat", "Büyüklük"})
        self.assertTrue(all(m["kural"] for m in r["uyusan"]))
        self.assertEqual(r["katman"], "deprem_kurali")
        self.assertIn("model kullanılmadan", r["model_notu"])

    def test_aksansiz_kandilli_kaydi(self):
        r = karar("25 Ekim 2026 günü Kutahya Simav merkezli 1,4 büyüklüğünde deprem meydana geldi.")
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertIn("K026", r["kullanilan_kaynaklar"])

    def test_iki_kurum_farkli_buyukluk_birinden_uyusmasi_yeter(self):
        # K013 AFAD 2,4; K024 Kandilli 2,6 (aynı olay)
        for m in ("2,4", "2,5", "2,6"):
            self.assertEqual(karar(f"27 Ekim 2026 saat 05:49 Bolu merkezli {m} büyüklüğünde deprem oldu.")["karar"],
                             "ortusuyor", m)

    def test_tolerans_siniri_ve_kayan_nokta(self):
        # K006 Sındırgı AFAD 2,5 (09:34): fark 0,2 uyuşur (|2,7-2,5| kayan noktada 0,2000000000000002),
        # 0,3 uyuşmaz ve çelişki de değildir
        self.assertEqual(karar("27 Ekim 2026 saat 09:34 Sındırgı'da 2,7 büyüklüğünde deprem oldu.")["karar"], "ortusuyor")
        r = karar("27 Ekim 2026 saat 09:34 Sındırgı'da 2,8 büyüklüğünde deprem oldu.")
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"] if "kaynak_yok_nedeni" in r else None), ("kaynak_yok", NEDEN_AYRINTI))

    def test_tam_sayi_iddia_daha_genis_tolerans(self):
        self.assertEqual(karar("27 Ekim 2026 saat 12:07 Gaziantep Araban 2 büyüklüğünde deprem oldu.")["karar"], "ortusuyor")

    def test_bagil_tarih_ve_genel_iddia(self):
        self.assertEqual(karar("Dün Malatya Battalgazi'de deprem oldu.")["karar"], "ortusuyor")
        self.assertEqual(karar("Bugün Malatya Yeşilyurt çevresinde deprem oldu mu?", date(2026, 10, 25))["karar"], "ortusuyor")

    def test_celiski_saatle_sabitlenmis_olay(self):
        r = karar("27 Ekim 2026 saat 12:25 Malatya Battalgazi merkezli 4,8 büyüklüğünde deprem oldu.")
        self.assertEqual(r["karar"], "celisiyor")
        self.assertEqual(r["uyusmayan"][0]["unsur"], "Büyüklük")
        self.assertEqual(karar("27 Ekim 2026 saat 08:46 Malatya Doğanşehir 3,0 büyüklüğünde deprem oldu.")["karar"], "celisiyor")
        # eşik: fark 1,0 -> çelişki; 0,7 -> çelişki değil
        self.assertEqual(karar("27 Ekim 2026 saat 12:25 Battalgazi 2,8 büyüklüğünde deprem oldu.")["karar"], "celisiyor")
        self.assertEqual(karar("27 Ekim 2026 saat 12:25 Battalgazi 2,5 büyüklüğünde deprem oldu.")["karar"], "kaynak_yok")

    def test_saatsiz_iddia_asla_celismez(self):
        r = karar("27 Ekim 2026 Malatya Battalgazi merkezli 4,8 büyüklüğünde deprem oldu.")
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", NEDEN_AYRINTI))
        self.assertIn("başka bir deprem", r["gerekce"])

    def test_yalnizca_kandilli_kaydiyla_celismez(self):
        # K026 yalnızca Kandilli (saat dilimi doğrulanmamış): çelişki verilmez
        r = karar("25 Ekim 2026 saat 10:10 Kutahya Simav 4,0 büyüklüğünde deprem oldu.")
        self.assertEqual(r["karar"], "kaynak_yok")
        self.assertIn("doğrulanmamış", r["gerekce"])

    def test_havuzda_yok_durumlari(self):
        for iddia, parca in [("27 Ekim 2026 Van merkezli 4,1 büyüklüğünde deprem oldu.", "Van için hiç deprem kaydı"),
                             ("26 Ekim 2026 saat 12:25 Malatya Battalgazi merkezli 1,8 büyüklüğünde deprem oldu.", "tarihli deprem kaydı yok"),
                             ("27 Ekim 2026 saat 18:00 Malatya Battalgazi merkezli 1,8 büyüklüğünde deprem oldu.", "civarında kayıt yok"),
                             ("27 Ekim 2026 Ankara Simav merkezli 1,4 büyüklüğünde deprem oldu.", "hiç deprem kaydı"),
                             ("9 Ekim 2026 Malatya Battalgazi merkezli 1,8 büyüklüğünde deprem oldu.", "kapsıyor")]:
            r = karar(iddia)
            self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", NEDEN_HAVUZDA_YOK), iddia)
            self.assertIn(parca, r["gerekce"], iddia)
            self.assertIn("olmadığı anlamına gelmez", r["gerekce"])

    def test_tahmin_iddialari_kesin_kaynak_yok(self):
        for iddia in ["Önümüzdeki günlerde Malatya'da büyük bir deprem bekleniyor.",
                      "Yarın İstanbul'da büyük bir deprem olacak.",
                      "Önümüzdeki hafta İstanbul'da büyük bir deprem olacak.",
                      "Uzmanlar Marmara'da 7 büyüklüğünde bir deprem olacağını söyledi.",
                      "Deprem tahmini: 30 Ekim 2026 Malatya Battalgazi'de 5 büyüklüğünde deprem",
                      "Haftaya Van'da deprem olabilir."]:
            r = karar(iddia)
            self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", NEDEN_HAVUZDA_YOK), iddia)
            self.assertIn("doğru ya da yanlış olduğu anlamına gelmez", r["gerekce"])
            self.assertEqual(r["katman"], "deprem_kurali")

    def test_tahmin_olmayanlar_etkilenmez(self):
        self.assertFalse(deprem.tahmin_mi("27 Ekim 2026 saat 12:25 Battalgazi'de 1,8 büyüklüğünde deprem oldu."))
        self.assertFalse(deprem.tahmin_mi("Dün gece Balıkesir'de büyük bir deprem oldu."))
        self.assertIsNone(karar("Yarın okullar tatil olacak."))          # deprem değil: kural karışmaz
        self.assertIsNone(karar("Bugün Türkiye'de 7,2 büyüklüğünde deprem oldu."))  # tahmin değil, kapsam dışı: devredilir

    def test_yarin_bir_gun_sonrasina_bakar(self):
        # 26 Ekim'de "yarın" = 27 Ekim: Battalgazi'de o gün kayıt var
        r = karar("Yarın Malatya Battalgazi'de deprem oldu mu?", date(2026, 10, 26))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertEqual(r["zaman_notlari"], ["“yarın” ifadesi 27 Ekim 2026 olarak anlaşıldı."])
        # 27 Ekim'de "yarın" = 28 Ekim: o gün kayıt yok
        r = karar("Yarın Malatya Battalgazi'de deprem oldu mu?", date(2026, 10, 27))
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", NEDEN_HAVUZDA_YOK))
        self.assertIn("28 Ekim 2026 tarihli deprem kaydı yok", r["gerekce"])
        self.assertEqual(r["zaman_notlari"], ["“yarın” ifadesi 28 Ekim 2026 olarak anlaşıldı."])

    def test_bugun_o_gune_bakar(self):
        r = karar("Bugün Malatya Battalgazi'de deprem oldu.", date(2026, 10, 27))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertEqual(r["zaman_notlari"], ["“bugün” ifadesi 27 Ekim 2026 olarak anlaşıldı."])
        r = karar("Bugün Malatya Battalgazi'de deprem oldu.", date(2026, 10, 28))
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", NEDEN_HAVUZDA_YOK))
        self.assertEqual(r["zaman_notlari"], ["“bugün” ifadesi 28 Ekim 2026 olarak anlaşıldı."])

    def test_dun_bir_gun_oncesine_bakar(self):
        self.assertEqual(karar("Dün Malatya Battalgazi'de deprem oldu.", date(2026, 10, 28))["karar"], "ortusuyor")
        r = karar("Dün Malatya Battalgazi'de deprem oldu.", date(2026, 10, 27))   # dün = 26 Ekim: kayıt yok
        self.assertEqual(r["karar"], "kaynak_yok")
        self.assertIn("26 Ekim 2026 tarihli deprem kaydı yok", r["gerekce"])

    def test_goreli_tarih_saat_ve_buyuklukle_birlikte(self):
        r = karar("Bugün Malatya Battalgazi'de saat 12:25'te 1,8 büyüklüğünde deprem oldu.", date(2026, 10, 27))
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertIn("“bugün” ifadesi 27 Ekim 2026 olarak anlaşıldı.", r["zaman_notlari"])
        r = karar("Dün Battalgazi'de saat 12:25'te 4,8 büyüklüğünde deprem oldu", date(2026, 10, 28))
        self.assertEqual(r["karar"], "celisiyor")
        self.assertIn("“dün” ifadesi 27 Ekim 2026 olarak anlaşıldı.", r["zaman_notlari"])
        r = karar("Bugün Malatya Battalgazi'de saat 18:00'de deprem oldu", date(2026, 10, 27))   # saat tutmuyor
        self.assertEqual(r["karar"], "kaynak_yok")
        self.assertEqual(r["zaman_notlari"], ["“bugün” ifadesi 27 Ekim 2026 olarak anlaşıldı."])

    def test_yarin_tahmin_degil_ama_olacak_hala_tahmin(self):
        self.assertFalse(deprem.tahmin_mi("Yarın Bolu'da deprem oldu mu?"))
        for iddia in ("Yarın Bolu'da deprem olacak", "Yarın Malatya'da deprem bekleniyor"):
            r = karar(iddia, REF)
            self.assertIn("doğru ya da yanlış olduğu anlamına gelmez", r["gerekce"], iddia)

    def test_buyukluk_belirtilmemis_olay_var(self):
        r = karar("27 Ekim 2026 saat 12:25 Battalgazi'de deprem oldu.")
        self.assertEqual(r["karar"], "ortusuyor")
        self.assertEqual({m["unsur"] for m in r["uyusan"]}, {"Yer", "Tarih", "Saat"})

    def test_il_ilce_uyumsuzlugu(self):
        # Simav Kütahya ilçesi; iddia Ankara diyor
        self.assertEqual(karar("25 Ekim 2026 Ankara Simav'da deprem oldu.")["kaynak_yok_nedeni"], NEDEN_HAVUZDA_YOK)


class YanlisOnayGuvenligi(unittest.TestCase):
    """Doğru iddiadan TEK bir bileşeni bozulan her iddia 'ortusuyor' dönmemeli (en tehlikeli hata)."""

    @classmethod
    def setUpClass(cls):
        cls.kayitlar = [r for r in INDEKS.kayitlar if r["afad"] and r["ilce"]]
        assert len(cls.kayitlar) >= 10

    def iddia(self, r, gun=None, dakika=0, buyukluk=None, il=None, ilce=None, saatli=True):
        z = r["zaman"] + timedelta(minutes=dakika)
        g = gun or r["gun"]
        b = f"{(buyukluk if buyukluk is not None else r['buyukluklar'][0]):.1f}".replace(".", ",")
        saat = f" saat {z:%H:%M} sıralarında" if saatli else ""
        return (f"{g.day} {deprem.AYLAR[g.month - 1]} {g.year}{saat} {il or r['il_ad']} "
                f"{ilce or r['ilce_ad']} merkezli {b} büyüklüğünde bir deprem oldu.")

    def test_dogru_iddialar_onaylanir(self):
        for r in self.kayitlar:
            self.assertEqual(karar(self.iddia(r), r["gun"])["karar"], "ortusuyor", r["id"])

    def test_bozulmus_bilesen_onaylanmaz(self):
        for r in self.kayitlar:
            kendi_saatler = [(x["zaman"] - r["zaman"]).total_seconds() for x in INDEKS.kayitlar
                             if x["il"] == r["il"] and x["ilce"] == r["ilce"] and x["gun"] == r["gun"]]
            yer_kayit = [x for x in INDEKS.kayitlar if x["il"] == r["il"] and x["ilce"] == r["ilce"]]
            bozuklar = {
                "gün +3": self.iddia(r, gun=r["gun"] + timedelta(days=3)),
                "gün -9": self.iddia(r, gun=r["gun"] - timedelta(days=9)),
                "büyüklük +2,5": self.iddia(r, buyukluk=r["buyukluklar"][0] + 2.5),
                "büyüklük +0,6": self.iddia(r, buyukluk=r["buyukluklar"][0] + 0.6),
                "yer: Van": self.iddia(r, il="Van", ilce=""),
                # saatsiz iddialarda tarih tek koruma: farklı günün kaydı onay olmamalı
                "saatsiz gün +3": self.iddia(r, gun=r["gun"] + timedelta(days=3), saatli=False),
                "saatsiz gün -9": self.iddia(r, gun=r["gun"] - timedelta(days=9), saatli=False),
                "saatsiz büyüklük +2,5": self.iddia(r, buyukluk=r["buyukluklar"][0] + 2.5, saatli=False),
            }
            if not any(abs(s - 17 * 60) <= 120 for s in kendi_saatler) and len(yer_kayit) >= 1:
                bozuklar["saat +17 dk"] = self.iddia(r, dakika=17)
            for ad, iddia in bozuklar.items():
                sonuc = karar(iddia, r["gun"])
                if sonuc is None:  # devredilmesi de güvenli (onay değil)
                    continue
                self.assertNotEqual(sonuc["karar"], "ortusuyor", f"{r['id']} {ad}: {iddia}")


class GoreliTarihGuvenligi(unittest.TestCase):
    """"Bugün/dün/yarın" ile söylenen iddia yalnızca ilgili GÜNÜN kaydıyla onaylanmalı."""

    def test_goreli_ifade_yalniz_dogru_gunun_kaydiyla_onaylanir(self):
        kayitlar = [r for r in INDEKS.kayitlar if r["afad"] and r["ilce"]]
        self.assertGreaterEqual(len(kayitlar), 10)
        for r in kayitlar:
            for ifade, fark in (("Bugün", 0), ("Dün", -1), ("Yarın", 1)):
                iddia = f"{ifade} {r['il_ad']} {r['ilce_ad']} merkezli deprem oldu."
                dogru_referans = r["gun"] - timedelta(days=fark)
                self.assertEqual(karar(iddia, dogru_referans)["karar"], "ortusuyor", (r["id"], ifade))
                for kayma in (-3, -1, 1, 3):
                    referans = dogru_referans + timedelta(days=kayma)
                    hedef = referans + timedelta(days=fark)
                    if any(x["il"] == r["il"] and x["ilce"] == r["ilce"] and x["gun"] == hedef for x in INDEKS.kayitlar):
                        continue  # o gün aynı yerde başka bir kayıt var: onay doğru olurdu
                    self.assertNotEqual(karar(iddia, referans)["karar"], "ortusuyor", (r["id"], ifade, referans))


class DogrulayiciEntegrasyonu(unittest.TestCase):
    IDDIA = "27 Ekim 2026 saat 12:25 sıralarında Malatya Battalgazi merkezli 1,8 büyüklüğünde bir deprem oldu."

    def test_model_cagrilmadan_karar(self):
        d = Dogrulayici(kaynaklar=havuz_kayitlari(), deprem_denetimi=True)
        with mock.patch.object(verifier, "llm_cagir", side_effect=AssertionError("model çağrılmamalıydı")):
            r = d.dogrula(self.IDDIA, referans_tarih=REF)
        self.assertEqual((r["karar"], r["katman"]), ("ortusuyor", "deprem_kurali"))
        self.assertIsNone(r["kaynak_yok_nedeni"])
        self.assertTrue(r["adaylar"] and {"id", "skor"} <= set(r["adaylar"][0]))
        for anahtar in ("uyusan", "uyusmayan", "zaman_notlari", "kullanilan_kaynaklar", "gerekce"):
            self.assertIn(anahtar, r)

    def test_yarin_model_cagrilmadan_bir_gun_sonraya_bakar(self):
        d = Dogrulayici(kaynaklar=havuz_kayitlari(), deprem_denetimi=True)
        with mock.patch.object(verifier, "llm_cagir", side_effect=AssertionError("model çağrılmamalıydı")):
            r = d.dogrula("Yarın Malatya Battalgazi'de deprem oldu mu?", referans_tarih=date(2026, 10, 26))
        self.assertEqual((r["karar"], r["katman"]), ("ortusuyor", "deprem_kurali"))

    def test_referans_verilmezse_bugunun_tarihi_kullanilir(self):
        d = Dogrulayici(kaynaklar=havuz_kayitlari(), deprem_denetimi=True)
        with mock.patch.object(verifier, "llm_cagir", side_effect=AssertionError("model çağrılmamalıydı")):
            r = d.dogrula("Bugün Malatya Battalgazi'de deprem oldu.")
            y = d.dogrula("Yarın Malatya Battalgazi'de deprem oldu.")
        bugun = date.today()
        self.assertIn(f"“bugün” ifadesi {deprem._tr_tarih(bugun)} olarak anlaşıldı.", r["zaman_notlari"])
        self.assertIn(f"“yarın” ifadesi {deprem._tr_tarih(bugun + timedelta(days=1))} olarak anlaşıldı.", y["zaman_notlari"])

    def test_kaynak_yok_nedeni_korunur(self):
        d = Dogrulayici(kaynaklar=havuz_kayitlari(), deprem_denetimi=True)
        r = d.dogrula("27 Ekim 2026 Van merkezli 4,1 büyüklüğünde deprem oldu.", referans_tarih=REF)
        self.assertEqual((r["karar"], r["kaynak_yok_nedeni"]), ("kaynak_yok", NEDEN_HAVUZDA_YOK))

    def test_devredilen_iddia_modele_gider(self):
        d = Dogrulayici(kaynaklar=havuz_kayitlari(), deprem_denetimi=True)
        sahte = verifier.sonuc_olustur("kaynak_yok", "model yolu", NEDEN_AYRINTI)
        with mock.patch.object(verifier, "llm_cagir", return_value=sahte) as cagri:
            r = d.dogrula(self.IDDIA + " Depremde 2 kişi yaralandı.", referans_tarih=REF)
        cagri.assert_called_once()
        self.assertNotIn("katman", r)

    def test_kapatilinca_model_yolu(self):
        sahte = verifier.sonuc_olustur("kaynak_yok", "model yolu", NEDEN_AYRINTI)
        for d in (Dogrulayici(kaynaklar=havuz_kayitlari(), deprem_denetimi=False),):
            with mock.patch.object(verifier, "llm_cagir", return_value=sahte) as cagri:
                d.dogrula(self.IDDIA, referans_tarih=REF)
            cagri.assert_called_once()

    def test_ortam_degiskeni(self):
        sahte = verifier.sonuc_olustur("kaynak_yok", "model yolu", NEDEN_AYRINTI)
        for deger, model_cagrilir in (("0", True), ("false", True), ("1", False)):
            with mock.patch.dict(os.environ, {"DAYANAK_DEPREM_DENETIMI": deger}):
                d = Dogrulayici(kaynaklar=havuz_kayitlari())
            with mock.patch.object(verifier, "llm_cagir", return_value=sahte) as cagri:
                d.dogrula(self.IDDIA, referans_tarih=REF)
            self.assertEqual(cagri.called, model_cagrilir, deger)

    def test_sentetik_havuz_etkilenmez(self):
        # sources.json'un K001-K007 kayıtları sentetik duyurulardır (K008+ gerçek deprem kayıtlarıdır, onlar hariç)
        sentetik = [k for k in kaynaklari_yukle(verifier.VERI_DIZINI / "sources.json") if k["id"] <= "K007"]
        d = Dogrulayici(kaynaklar=sentetik, deprem_denetimi=True)
        self.assertTrue(d.deprem.bos)
        r = d.dogrula(self.IDDIA, referans_tarih=REF)
        self.assertNotIn("katman", r)  # deprem kural katmanı devreye girmedi (havuzda aday da yok: havuzda_yok)
        self.assertEqual(r["kaynak_yok_nedeni"], NEDEN_HAVUZDA_YOK)


class YerEkiDuzeltmeTesti(unittest.TestCase):
    """Kesme işaretsiz yazım ("Adanada") ile işaretli yazım ("Adana'da") aynı girdiye indirgenmeli."""

    def test_il_adi_kesmesiz_ek(self):
        for yazim in ("Adanada deprem", "adanada deprem", "ADANADA DEPREM"):
            self.assertEqual(deprem.yer_eklerini_duzelt(yazim).lower().replace("i̇", "i"), "adana'da deprem")

    def test_cesitli_ekler(self):
        self.assertEqual(deprem.yer_eklerini_duzelt("Hatayda dün deprem oldu"), "Hatay'da dün deprem oldu")
        self.assertEqual(deprem.yer_eklerini_duzelt("Adanadan haber"), "Adana'dan haber")
        self.assertEqual(deprem.yer_eklerini_duzelt("Adanaya gitti"), "Adana'ya gitti")

    def test_zaten_dogru_yazim_degismez(self):
        self.assertEqual(deprem.yer_eklerini_duzelt("Adana'da deprem"), "Adana'da deprem")
        self.assertEqual(deprem.yer_eklerini_duzelt("Adana da deprem"), "Adana da deprem")

    def test_yanlis_eslesme_yok(self):
        # "Muş" + "a" = "Musa" gibi belirsiz ekler ve özel adlar dokunulmaz
        self.assertEqual(deprem.yer_eklerini_duzelt("Musa Kazım geldi"), "Musa Kazım geldi")
        self.assertEqual(deprem.yer_eklerini_duzelt("Muşa deprem"), "Muşa deprem")

    def test_dogrulayici_iki_yazimda_ayni_karari_verir(self):
        d = Dogrulayici(kaynaklari_yukle(), deprem_denetimi=True)
        ref = date(2026, 11, 9)
        a = d.dogrula("Adana'da dün deprem oldu", referans_tarih=ref)
        b = d.dogrula("Adanada dün deprem oldu", referans_tarih=ref)
        self.assertEqual((a["karar"], a["kaynak_yok_nedeni"]), (b["karar"], b["kaynak_yok_nedeni"]))


if __name__ == "__main__":
    unittest.main()
