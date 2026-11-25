"""iddia_uret.py ve evaluate.py'nin yeni havuz/iddia seçeneklerinin testleri. Ağ ve model gerekmez."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import evaluate
import iddia_uret as iu
from gercek_veri import metin_imzasi, onay_damgasi, sorgu_kaynaklari
from verifier import kaynaklari_yukle

# (kurum, olay_zamani, yer, büyüklük) - gerçek AFAD/Kandilli çıktısına benzer satırlar
AFAD = [
    ("2026-10-27 12:25:32", "Battalgazi (Malatya)", 1.8), ("2026-10-27 12:07:35", "Araban (Gaziantep)", 1.8),
    ("2026-10-27 11:56:36", "Göle (Ardahan)", 0.9), ("2026-10-27 10:36:14", "Sındırgı (Balıkesir)", 1.4),
    ("2026-10-27 10:19:52", "Türkoğlu (Kahramanmaraş)", 2.4), ("2026-10-27 09:34:45", "Sındırgı (Balıkesir)", 2.5),
    ("2026-10-27 08:53:15", "Dursunbey (Balıkesir)", 1.6), ("2026-10-27 08:46:14", "Doğanşehir (Malatya)", 1.1),
    ("2026-10-27 08:40:24", "Ege Denizi - [53.68 km] Datça (Muğla)", 1.8), ("2026-10-27 08:17:33", "Bayramiç (Çanakkale)", 2.3),
    ("2026-10-27 08:15:45", "Pervari (Siirt)", 2.2), ("2026-10-27 07:23:32", "Simav (Kütahya)", 1.3),
    ("2026-10-27 05:49:11", "Merkez (Bolu)", 2.4), ("2026-10-27 05:31:18", "Gediz (Kütahya)", 1.7),
    ("2026-10-26 14:02:10", "Merkez (Sivas)", 3.2), ("2026-10-26 09:10:00", "Akdeniz - [155.33 km] Datça (Muğla)", 3.6),
    ("2026-10-25 17:45:01", "Yeşilyurt (Malatya)", 1.2), ("2026-10-25 06:30:30", "Çubuk (Ankara)", 1.4),
    ("2026-10-24 21:15:59", "Beypazarı (Ankara)", 2.0), ("2026-10-24 03:03:03", "Menteşe (Muğla)", 1.8),
]
KANDILLI = [
    ("2026.10.27 08:46:11", "BEGRE-DOGANSEHIR (MALATYA)", 1.0), ("2026.10.27 07:58:57", "SINANDEDE-SINDIRGI (BALIKESIR)", 1.8),
    ("2026.10.27 04:22:45", "TESVIKIYE-CINARCIK (YALOVA)", 0.9), ("2026.10.27 05:49:10", "PIRAHMETLER-(BOLU)", 2.6),
    ("2026.10.26 12:00:00", "KAGITHANE (ISTANBUL)", 1.5), ("2026.10.25 10:10:10", "YEMISLI-SIMAV (KUTAHYA)", 1.4),
    ("2026.10.27 05:54:24", "EGE DENIZI", 1.6),  # parantezsiz yer: iddiaya uygun değil, atlanmalı
]


def havuz_kayitlari() -> list[dict]:
    """Geçerli, onaylı gerçek kayıtlar (sorgu_kaynaklari süzgecinden geçer)."""
    kayitlar = []
    for i, (zaman, yer, m) in enumerate(AFAD, 1):
        metin = f"AFAD tablo sütunları: Tarih(TS) | Enlem | Boylam | Derinlik(Km) | Tip | Büyüklük | Yer\n{zaman} | 39.0 | 38.0 | 7.0 | ML | {m} | {yer}"
        kayitlar.append(onay_damgasi({
            "id": f"K{i:03d}", "kurum": "AFAD", "baslik": f"Deprem kaydı · {yer} · ML {m}", "tarih": zaman[:10],
            "url": f"https://deprem.afad.gov.tr/sondepremler#dayanak-event-{i}", "metin": metin,
            "veri": {"kayit_turu": "gerceklesen_deprem", "olay_zamani": zaman, "saat_dilimi": "Europe/Istanbul",
                     "buyukluk": m, "buyukluk_turu": "ML", "yer": yer}}, "Test", "2026-10-27T10:00:00"))
    for j, (zaman, yer, m) in enumerate(KANDILLI, len(AFAD) + 1):
        metin = f"Kandilli sütunları: Tarih Saat Enlem(N) Boylam(E) Derinlik(km) MD ML Mw Yer Çözüm Niteliği\n{zaman}  39.0  38.0  7.0  -.-  {m}  -.-  {yer}  İlksel"
        kayitlar.append(onay_damgasi({
            "id": f"K{j:03d}", "kurum": "Boğaziçi Üniversitesi KRDAE BDTİM", "baslik": f"Kandilli deprem kaydı · {yer}",
            "tarih": zaman[:10].replace(".", "-"), "url": f"http://www.koeri.boun.edu.tr/scripts/lst9.asp#dayanak-event-{j}",
            "metin": metin, "veri": {"kayit_turu": "gerceklesen_deprem", "olay_zamani": zaman,
                                     "saat_dilimi": "kaynakta_dogrulanmadi", "buyuklukler": {"ML": m}, "yer": yer}},
            "Test", "2026-10-27T10:00:00"))
    return kayitlar


def havuzu_yaz(klasor: Path, ad: str = "havuz.json") -> Path:
    yol = klasor / ad
    yol.write_text(json.dumps(havuz_kayitlari(), ensure_ascii=False), encoding="utf-8")
    return yol


class YerAyirma(unittest.TestCase):
    def test_kalıplar(self):
        for ham, beklenen in {
            "Simav (Kütahya)": ("Simav", "Kütahya"),
            "Ege Denizi - [53.68 km] Datça (Muğla)": ("Datça", "Muğla"),
            "Simele, Duhok (Irak) - [23.46 km] Silopi (Şırnak)": ("Silopi", "Şırnak"),
            "YEMISLI-SIMAV (KUTAHYA)": ("SIMAV", "KUTAHYA"),
            "KAGITHANE (ISTANBUL)": ("KAGITHANE", "ISTANBUL"),
            "GULUMBE-(BILECIK)": (None, "BILECIK"),
            "PIRAHMETLER-(BOLU)": (None, "BOLU"),
            "Merkez (Bayburt)": ("Merkez", "Bayburt"),
            "EGE DENIZI": None,
        }.items():
            self.assertEqual(iu.yer_ayir(ham), beklenen, ham)

    def test_katla(self):
        self.assertEqual(iu.katla("Şırnak"), iu.katla("SIRNAK"))
        self.assertEqual(iu.katla("İstanbul"), iu.katla("ISTANBUL"))
        self.assertEqual(len(iu.ILLER), 81)

    def test_kayit_okuma_uygunsuzlari_atlar(self):
        kayitlar = iu.kayitlari_oku(havuz_kayitlari())
        self.assertEqual(len(kayitlar), len(AFAD) + len(KANDILLI) - 1)  # "EGE DENIZI" atlandı
        kandilli = next(r for r in kayitlar if not r["afad"] and r["il_katla"] == "KUTAHYA")
        self.assertEqual(kandilli["yer"], "Kutahya Simav")  # aksansız yazım korunur
        afad = next(r for r in kayitlar if r["afad"] and r["il_katla"] == "BOLU")
        self.assertEqual(afad["yer"], "Bolu")  # Merkez ilçesi atlanır
        self.assertEqual(next(r for r in kayitlar if r["il_katla"] == "MUGLA" and r["m"] == 1.8)["yer"], "Muğla Datça")


class Uretim(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kayitlar = iu.kayitlari_oku(havuz_kayitlari())
        cls.iddialar, cls.uyarilar = iu.uret(cls.kayitlar, 40, 42)
        cls.kayit_idleri = {r["id"]: r for r in cls.kayitlar}

    def test_deterministik(self):
        tekrar, _ = iu.uret(self.kayitlar, 40, 42)
        self.assertEqual(tekrar, self.iddialar)
        baska, _ = iu.uret(self.kayitlar, 40, 43)
        self.assertNotEqual(baska, self.iddialar)

    def test_kimlikler_ve_dagilim(self):
        idler = [t["id"] for t in self.iddialar]
        self.assertEqual(len(idler), len(set(idler)))
        self.assertTrue(all(t["beklenen"] in {"ortusuyor", "celisiyor", "kaynak_yok"} for t in self.iddialar))
        for beklenen in ("ortusuyor", "celisiyor", "kaynak_yok"):
            self.assertGreaterEqual(sum(t["beklenen"] == beklenen for t in self.iddialar), 5, beklenen)
        self.assertGreaterEqual(len(self.iddialar), 30)

    def test_tam_iddialar_kayitla_birebir(self):
        tam = [t for t in self.iddialar if t["tur"] == "tam"]
        self.assertTrue(tam)
        for t in tam:
            r = self.kayit_idleri[t["ilgili_kaynaklar"][0]]
            self.assertTrue(f"{r['m']:.1f}" in t["iddia"] or f"{r['m']:.1f}".replace(".", ",") in t["iddia"], t["iddia"])
            self.assertIn(r["yer"], t["iddia"])
            self.assertIn(iu.tarih_metni(r["gun"]), t["iddia"])
            if not r["afad"]:
                self.assertNotIn("saat", t["iddia"], "Kandilli kaydında saat dilimi doğrulanmamış; saat yazılmamalı")

    def test_celiskiler_gercekten_celiski(self):
        celiski = [t for t in self.iddialar if t["tur"] == "yanlis_buyukluk"]
        self.assertTrue(celiski)
        for t in celiski:
            r = self.kayit_idleri[t["ilgili_kaynaklar"][0]]
            self.assertTrue(r["afad"])
            yanlis = float(next(p for p in t["iddia"].replace(",", ".").split() if p.replace(".", "", 1).isdigit() and "." in p))
            self.assertGreaterEqual(yanlis - r["m"], 1.7)
            # havuzda başka hiçbir kayıt bu yanlış değerle uyuşmamalı (etiket belirsiz kalmasın)
            self.assertFalse(iu.benzer_kayit_var(self.kayitlar, r["il_katla"], r["gun"], yanlis), t["iddia"])

    def test_yok_il_havuzda_yok(self):
        havuz_il = {r["il_katla"] for r in self.kayitlar}
        yok = [t for t in self.iddialar if t["tur"] == "yok_il"]
        self.assertTrue(yok)
        for t in yok:
            self.assertFalse(any(iu.IL_SOZLUGU[k] in t["iddia"] for k in havuz_il), t["iddia"])
            self.assertIsNone(t["ilgili_kaynaklar"])

    def test_yok_tarih_havuz_gunlerinden_once(self):
        ilk = min(r["gun"] for r in self.kayitlar)
        for t in (t for t in self.iddialar if t["tur"] == "yok_tarih"):
            self.assertLess(date.fromisoformat(t["referans_tarih"]), ilk)

    def test_ek_ayrinti_neden_etiketi(self):
        for t in (t for t in self.iddialar if t["tur"] == "ek_ayrinti"):
            self.assertEqual(t["beklenen"], "kaynak_yok")
            self.assertEqual(t["beklenen_neden"], "ayrinti_ele_alinmiyor")
            self.assertEqual(len(t["ilgili_kaynaklar"]), 1)

    def test_kume_ayrimi(self):
        turler = {t["tur"] for t in self.iddialar}
        for tur in turler:
            alt = [t for t in self.iddialar if t["tur"] == tur]
            if len(alt) >= 2:
                self.assertTrue(any(t["kume"] == "son_test" for t in alt), tur)
                self.assertTrue(any(t["kume"] == "gelistirme" for t in alt), tur)
        son = sum(t["kume"] == "son_test" for t in self.iddialar) / len(self.iddialar)
        self.assertTrue(0.2 <= son <= 0.5, son)

    def test_es_olay_notu_farkli_buyuklukte(self):
        # Fixture'da AFAD Doğanşehir 08:46:14 ML 1.1 ile Kandilli BEGRE-DOGANSEHIR 08:46:11 ML 1.0 aynı depremdir.
        afad = next(r for r in self.kayitlar if r["afad"] and r["il_katla"] == "MALATYA" and r["m"] == 1.1)
        es = iu.es_olaylar(afad, self.kayitlar)
        self.assertEqual([x["m"] for x in es], [1.0])
        self.assertIn("TOLERANS", iu.es_olay_notu(afad, self.kayitlar))
        self.assertEqual(iu.es_olay_notu(self.kayitlar[0], self.kayitlar), "")  # eşi olmayan kayıt: not yok

    def test_es_olay_ayni_kurumu_saymaz(self):
        r = self.kayitlar[0]
        self.assertTrue(all(x["afad"] != r["afad"] for x in iu.es_olaylar(r, self.kayitlar)))

    def test_kucuk_havuz_uyari_verir_cokmez(self):
        iddialar, uyarilar = iu.uret(self.kayitlar[:5], 40, 1)
        self.assertTrue(any("en az 40" in u for u in uyarilar))
        self.assertTrue(iddialar)

    def test_yazma_uzerine_yazmaz(self):
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "i.json"
            iu.yaz(self.iddialar, yol)
            self.assertEqual(json.loads(yol.read_text(encoding="utf-8")), self.iddialar)
            self.assertTrue(yol.with_suffix(".csv").exists())
            with self.assertRaises(FileExistsError):
                iu.yaz(self.iddialar, yol)
            iu.yaz(self.iddialar, yol, uzerine_yaz=True)


class EvaluateSecenekleri(unittest.TestCase):
    def test_eslestirme(self):
        self.assertEqual(evaluate.eslestir(), (evaluate.SENTETIK_HAVUZ, evaluate.ESKI_IDDIALAR))
        kaynak, iddia = evaluate.eslestir(None, "x.json")
        self.assertEqual((kaynak, iddia), (evaluate.GERCEK_HAVUZ, Path("x.json")))
        self.assertEqual(evaluate.eslestir("kopya.json", "x.json")[0], Path("kopya.json"))

    def test_gercek_havuza_uretim_suzgeci_uygulanir(self):
        with tempfile.TemporaryDirectory() as d:
            kayitlar = havuz_kayitlari()
            kayitlar[0]["kaynak_incelemesi"]["metin_sha256"] = "bozuk"       # hash tutarsız -> sorguya kapalı
            kayitlar[1]["yayim_durumu"] = "yayindan_kaldirildi"              # yayında değil
            kayitlar[2]["yerine_gecen"] = "K999"                             # yerine geçilmiş
            havuz = Path(d) / "havuz_kopya.json"
            havuz.write_text(json.dumps(kayitlar, ensure_ascii=False), encoding="utf-8")
            iddia = Path(d) / "i.json"
            iddia.write_text(json.dumps([{"id": "O01", "iddia": "x", "beklenen": "kaynak_yok", "kume": "son_test"}]), encoding="utf-8")
            dog, testler, aciklama = evaluate.hazirla(havuz, iddia, "hepsi")
            self.assertEqual(len(dog.kaynaklar), len(kayitlar) - 3)
            self.assertIn(f"{len(kayitlar) - 3}/{len(kayitlar)}", aciklama)

    def test_sentetik_havuza_suzgec_uygulanmaz(self):
        d, _, aciklama = evaluate.hazirla()  # eski sentetik çift
        self.assertEqual(len(d.kaynaklar), len(kaynaklari_yukle(evaluate.SENTETIK_HAVUZ)))

    def test_kume_secimi_ve_gecersiz_kume(self):
        with tempfile.TemporaryDirectory() as d:
            havuz = havuzu_yaz(Path(d))
            iddia = Path(d) / "i.json"
            iddia.write_text(json.dumps([
                {"id": "A", "iddia": "x", "beklenen": "kaynak_yok", "kume": "gelistirme"},
                {"id": "B", "iddia": "y", "beklenen": "kaynak_yok", "kume": "son_test"},
                {"id": "C", "iddia": "z", "beklenen": "kaynak_yok"}]), encoding="utf-8")  # kümesiz = geliştirme
            self.assertEqual([t["id"] for t in evaluate.hazirla(havuz, iddia, "gelistirme")[1]], ["A", "C"])
            self.assertEqual([t["id"] for t in evaluate.hazirla(havuz, iddia, "son_test")[1]], ["B"])
            self.assertEqual(len(evaluate.hazirla(havuz, iddia, "hepsi")[1]), 3)
            with self.assertRaises(ValueError):
                evaluate.hazirla(havuz, iddia, "baska")

    def test_arama_olcumu_uctan_uca_ve_sonuc_dosyasi(self):
        eski = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                havuz = havuzu_yaz(Path(d))
                kayitlar = iu.kayitlari_oku(sorgu_kaynaklari(kaynaklari_yukle(havuz)))
                iddialar, _ = iu.uret(kayitlar, 40, 42)
                iddia = Path(d) / "olcum.json"
                iddia.write_text(json.dumps(iddialar, ensure_ascii=False), encoding="utf-8")
                tampon = io.StringIO()
                with contextlib.redirect_stdout(tampon):
                    evaluate.calistir(True, havuz, iddia, "gelistirme")
                cikti = tampon.getvalue()
                self.assertIn("küme: gelistirme", cikti)
                self.assertIn("Arama ölçümünde atlanan", cikti)  # ilgili_kaynaklar=None olanlar
                sonuc = list(Path(d).glob("results_arama_olcum_gelistirme.json"))
                self.assertEqual(len(sonuc), 1, list(Path(d).iterdir()))
                satirlar = json.loads(sonuc[0].read_text(encoding="utf-8"))
                self.assertTrue(satirlar)
                self.assertTrue(all(s["id"] in {t["id"] for t in iddialar} for s in satirlar))
                # arama, kendi kaydını üreten iddiayı bulmalı (tam örtüşenlerde)
                tam = {t["id"] for t in iddialar if t["tur"] == "tam"}
                bulunan = [s for s in satirlar if s["id"] in tam]
                self.assertTrue(bulunan)
                self.assertGreaterEqual(sum(s["dogru"] for s in bulunan) / len(bulunan), 0.75)
            finally:
                os.chdir(eski)

    def test_son_test_uyarisi_yazdirilir(self):
        eski = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                havuz = havuzu_yaz(Path(d))
                iddia = Path(d) / "i.json"
                iddia.write_text(json.dumps([{"id": "B", "iddia": "Deprem oldu", "beklenen": "kaynak_yok",
                                              "kume": "son_test", "ilgili_kaynaklar": None}]), encoding="utf-8")
                tampon = io.StringIO()
                with contextlib.redirect_stdout(tampon):
                    evaluate.calistir(True, havuz, iddia, "son_test")
                self.assertIn("BİR KEZ", tampon.getvalue())
                self.assertIn("Ölçülecek iddia yok", tampon.getvalue())  # hepsi arama için atlandı
            finally:
                os.chdir(eski)


if __name__ == "__main__":
    unittest.main()
