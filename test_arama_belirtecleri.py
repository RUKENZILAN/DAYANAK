"""Arama indeksinin aksan katlama, saat ve büyüklük belirteçleri ile eşdeğer kaynak sayımının testleri.
Bu davranışlar gerçek havuzda (Kandilli'nin büyük harfli aksansız adları, aynı yerde aynı gün çok sayıda
küçük deprem) ölçümle bulunan arama hatalarından doğdu. Ağ ve model gerekmez."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import evaluate
import iddia_uret as iu
import verifier
from gercek_veri import onay_damgasi
from test_olcum_araclari import havuz_kayitlari, havuzu_yaz
from verifier import Dogrulayici, kokler, kokler_arama


def _afad(i, zaman, yer, m):
    metin = (f"AFAD tablo sütunları: Tarih(TS) | Enlem | Boylam | Derinlik(Km) | Tip | Büyüklük | Yer\n"
             f"{zaman} | 39.21183 | 28.29517 | 11.05 | ML | {m} | {yer}")
    return onay_damgasi({
        "id": f"S{i:03d}", "kurum": "AFAD", "baslik": f"Deprem kaydı · {yer} · ML {m}", "tarih": zaman[:10],
        "url": f"https://deprem.afad.gov.tr/sondepremler#dayanak-event-s{i}", "metin": metin,
        "veri": {"kayit_turu": "gerceklesen_deprem", "olay_zamani": zaman, "saat_dilimi": "Europe/Istanbul",
                 "buyukluk": m, "buyukluk_turu": "ML", "yer": yer}}, "Test", "2026-10-27T10:00:00")


class Kokler(unittest.TestCase):
    def test_aksan_katlama_iki_yone(self):
        for a, b in [("SIMAV", "Simav"), ("KUTAHYA", "Kütahya"), ("SINDIRGI", "Sındırgı"),
                     ("PINARBASI", "Pınarbaşı"), ("SIRNAK", "Şırnak"), ("IGDIR", "Iğdır")]:
            self.assertEqual(kokler_arama(a), kokler_arama(b), (a, b))

    def test_durak_sozcukler_katlamadan_once_elenir(self):
        stems = kokler_arama("tüm bütün için nasıl önce Malatya")
        self.assertEqual(stems, ["malat"])

    def test_saat_belirteci(self):
        self.assertIn("s0950", kokler_arama("27 Ekim 2026 saat 09:50 sıralarında"))
        self.assertIn("s0950", kokler_arama("2026-10-23 09:50:11 | 39.2 | 28.3"))
        self.assertIn("s0705", kokler_arama("saat 7:05"))
        self.assertFalse([k for k in kokler_arama("saat 25:61 ve 12.65 derinlik") if k.startswith("s") and k[1:].isdigit()])

    def test_ondalik_belirteci(self):
        self.assertIn("d18", kokler_arama("1,8 büyüklüğünde"))
        self.assertIn("d18", kokler_arama("| ML | 1.8 |"))
        for karisan in ("39.2490 28.9835", "2026.10.23 05:19:13", "derinlik 12.65"):
            self.assertFalse([k for k in kokler_arama(karisan) if k.startswith("d") and k[1:].isdigit()], karisan)

    def test_kokler_de_aksanlari_katlar(self):
        """kokler (alıntı denetimi, özel ad denetimi, çelişki kuralları) da katlar: Kandilli'nin 'SIMAV' adı Türkçe 'Simav' ile
        aynı kökü vermeli (daha önce yalnızca arama indeksi katlıyordu; bu, genel hatta Kandilli iddialarını reddettiriyordu)."""
        self.assertEqual(kokler("SIMAV"), ["simav"])
        self.assertEqual(kokler("SIMAV"), kokler("Simav"))
        self.assertEqual(kokler("KUTAHYA"), kokler("Kütahya"))


class AramaDavranisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seri = [_afad(i, z, "Sındırgı (Balıkesir)", m) for i, (z, m) in enumerate([
            ("2026-10-23 05:10:00", 1.1), ("2026-10-23 06:20:00", 1.3), ("2026-10-23 07:30:00", 1.5),
            ("2026-10-23 08:40:00", 1.7), ("2026-10-23 09:50:11", 2.2), ("2026-10-23 10:15:00", 2.8),
            ("2026-10-23 11:25:00", 0.9), ("2026-10-23 12:35:00", 1.4)], 1)]
        cls.d = Dogrulayici(kaynaklar=havuz_kayitlari() + seri)
        cls.seri = {r["id"]: r for r in seri}

    def ilk3(self, iddia):
        return [k["id"] for k, _ in self.d.indeks.ara(iddia, k=3)]

    def test_ayni_yer_ayni_gun_saatle_ayirt_eder(self):
        # 9 benzer kayıt arasında yalnızca saat ayırt edici: S005 (09:50)
        self.assertIn("S005", self.ilk3("23 Ekim 2026 günü saat 09:50 civarında Balıkesir Sındırgı merkezli 4,2 büyüklüğünde deprem meydana geldi."))

    def test_saatsiz_iddiada_buyuklukle_ayirt_eder(self):
        self.assertIn("S006", self.ilk3("23 Ekim 2026: Balikesir Sindirgi merkezli 2,8 büyüklüğünde bir deprem kaydedildi."))

    def test_aksansiz_kandilli_kaydini_bulur(self):
        kandilli = next(r for r in havuz_kayitlari() if "YEMISLI-SIMAV" in r["baslik"])
        self.assertIn(kandilli["id"], self.ilk3("25 Ekim 2026 günü Kutahya Simav merkezli 1,4 büyüklüğünde deprem meydana geldi."))


class EsdegerKaynaklar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kayitlar = iu.kayitlari_oku(havuz_kayitlari())

    def test_esdegerler_buyukluk_ve_saat(self):
        afad = next(r for r in self.kayitlar if r["afad"] and r["il_katla"] == "MALATYA" and r["m"] == 1.1)
        # Kandilli eşi büyüklükte 0,1 farklı: büyüklük belirtilirse eşdeğer sayılmaz, belirtilmezse sayılır
        self.assertEqual(iu.esdegerler(afad, self.kayitlar, afad["m"], True), [])
        self.assertEqual(len(iu.esdegerler(afad, self.kayitlar)), 1)

    def test_saatsiz_iddiada_ayni_buyuklukteki_butun_kayitlar_esdeger(self):
        tum = iu.kayitlari_oku(havuz_kayitlari() + [_afad(90, "2026-10-27 03:00:00", "Araban (Gaziantep)", 1.8),
                                                    _afad(91, "2026-10-27 20:00:00", "Araban (Gaziantep)", 1.8)])
        r = next(x for x in tum if x["id"] == "S090")
        self.assertEqual(sorted(iu.esdegerler(r, tum, r["m"], saatli=False)), sorted(
            [x["id"] for x in tum if x["id"] != "S090" and x["il_katla"] == "GAZIANTEP" and x["gun"] == r["gun"] and abs(x["m"] - 1.8) <= 0.05]))
        self.assertNotIn("S091", iu.esdegerler(r, tum, r["m"], saatli=True))  # saatli iddiada 17 saat uzak kayıt değil

    def test_uretilen_esdeger_alani_ve_kendisini_icermez(self):
        iddialar, _ = iu.uret(self.kayitlar, 40, 42)
        for t in iddialar:
            for e in t.get("esdeger_kaynaklar", []):
                self.assertNotIn(e, t["ilgili_kaynaklar"] or [])

    def test_evaluate_esdeger_kaydi_dogru_sayar(self):
        eski = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                havuz = havuzu_yaz(Path(d))
                kayitlar = havuz_kayitlari()
                hedef = kayitlar[0]["id"]  # Battalgazi (Malatya) 1.8
                iddia_metni = "27 Ekim 2026 günü saat 12:25 civarında Malatya Battalgazi merkezli 1,8 büyüklüğünde deprem meydana geldi."
                temel = {"iddia": iddia_metni, "beklenen": "ortusuyor", "referans_tarih": "2026-10-27", "kume": "gelistirme"}
                dosya = Path(d) / "i.json"
                dosya.write_text(json.dumps([
                    {**temel, "id": "A", "ilgili_kaynaklar": ["YOK999"]},                                  # yalnızca var olmayan kayıt
                    {**temel, "id": "B", "ilgili_kaynaklar": ["YOK999"], "esdeger_kaynaklar": [hedef]},    # eşdeğer bulunur
                ]), encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()):
                    evaluate.calistir(True, havuz, dosya, "gelistirme")
                sonuc = {s["id"]: s["dogru"] for s in json.loads(next(Path(d).glob("results_arama_i_gelistirme.json")).read_text(encoding="utf-8"))}
                self.assertEqual(sonuc, {"A": False, "B": True})
            finally:
                os.chdir(eski)


if __name__ == "__main__":
    unittest.main()
