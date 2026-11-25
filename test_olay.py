"""Olay eşleştirme ajanı testleri (model gerektirmez; model yanıtları elle yazılmış sahte JSON'dur).

Bunlar KODUN denetimini sınar: model ne derse desin, yanlış birleştirme engellenmeli ve havuza
yalnızca onayla girmeli. Modelin gerçekten doğru eşleştirip eşleştirmediğini göstermezler.
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

import olay_ajani as oa
from verifier import kaynaklari_yukle

KAYNAKLAR = kaynaklari_yukle(oa.OLAY_DENEME_KAYNAKLARI)
K = {k["id"]: k for k in KAYNAKLAR}
BEKLENEN = json.loads(oa.OLAY_DENEME_BEKLENEN.read_text(encoding="utf-8"))["gruplar"]

E01_PARCA = "14 Mayıs 2026 günü 09.00 ile 13.00 saatleri arasında planlı elektrik kesintisi"
E02_PARCA = "14 Mayıs 2026 günü Örnek ilçesindeki kuzey mahallelerde planlı elektrik kesintisi yapılacaktır"
E03_PARCA = "21 Mayıs 2026 günü 09.00 ile 13.00 saatleri arasında planlı elektrik kesintisi"
YANITLAR = {
    "E01": {"ayni_olay": ["E02"], "olay_adi": "planlı elektrik kesintisi", "dayanak": {"E01": E01_PARCA, "E02": E02_PARCA}},
    "E02": {"ayni_olay": ["E01"], "olay_adi": "planlı elektrik kesintisi", "dayanak": {"E02": E02_PARCA, "E01": E01_PARCA}},
    # Aşağıdakiler MODELİN YANLIŞ BİRLEŞTİRMEYE KALKTIĞI durumlardır; kod hepsini engellemeli.
    "E03": {"ayni_olay": ["E01"], "olay_adi": "planlı elektrik kesintisi", "dayanak": {"E03": E03_PARCA, "E01": E01_PARCA}},
    "E04": {"ayni_olay": ["E01", "E02"], "olay_adi": "elektrik kesintisi",
            "dayanak": {"E04": "14 Mayıs 2026 günü 09.00 ile 13.00 saatleri arasında su verilemeyecektir",
                        "E01": E01_PARCA, "E02": E02_PARCA}},
    "E08": {"ayni_olay": ["E01"], "olay_adi": "bakım çalışmaları",
            "dayanak": {"E08": "14 Mayıs 2026 günü Örnek ilçesinde yapılacaktır", "E01": "Bakım çalışmaları nedeniyle"}},
    # Gerçek eşleşme ama sözcükleri farklı: olay adı her metinde geçmediği için güvenli tarafta kaçırılır.
    "E05": {"ayni_olay": ["E06"], "olay_adi": "okullarda eğitime ara",
            "dayanak": {"E05": "9 Haziran 2026 günü eğitime ara verilmiştir", "E06": "9 Haziran 2026 günü okullar kapalı olacaktır"}},
    "E06": {"ayni_olay": ["E05"], "olay_adi": "okullar kapalı",
            "dayanak": {"E06": "9 Haziran 2026 günü okullar kapalı olacaktır", "E05": "9 Haziran 2026 günü eğitime ara verilmiştir"}},
}


def sahte_model(kullanici, sistem):
    hedef = re.search(r"HEDEF \[(E\d+)\]", kullanici).group(1)
    return json.dumps(YANITLAR.get(hedef, {"ayni_olay": []}))


def tek(yanit):
    return lambda kullanici, sistem: json.dumps(yanit)


class Dogrulama(unittest.TestCase):
    def test_dogru_eslesme_ve_kod_koddan_gelir(self):
        a = oa.olay_oner(K["E01"], KAYNAKLAR, model=sahte_model)
        self.assertEqual(a["kaynaklar"], ["E01", "E02"])
        self.assertEqual(a["olay_kodu"], "planli-elektrik-kesintisi-2026-05-14")  # model değil, kod kurdu
        self.assertIn("ayni_olay_yargisi", a["editor_kontrol"])

    def test_farkli_gun_ayni_olay_sayilmaz(self):
        self.assertIsNone(oa.olay_oner(K["E03"], KAYNAKLAR, model=sahte_model))

    def test_ayni_gun_yer_saat_ama_farkli_tur_birlesmez(self):
        """E04 su kesintisi; model 'elektrik kesintisi' dese bile E04'ün metninde 'elektrik' yok."""
        self.assertIsNone(oa.olay_oner(K["E04"], KAYNAKLAR, model=sahte_model))

    def test_ayni_gun_ilce_farkli_konu_birlesmez(self):
        self.assertIsNone(oa.olay_oner(K["E08"], KAYNAKLAR, model=sahte_model))

    def test_ayni_olay_farkli_sozcukler_guvenli_tarafta_kacirilir(self):
        self.assertIsNone(oa.olay_oner(K["E05"], KAYNAKLAR, model=sahte_model))
        self.assertIsNone(oa.olay_oner(K["E06"], KAYNAKLAR, model=sahte_model))

    def test_model_eslesme_yok_derse_aday_yok(self):
        self.assertIsNone(oa.olay_oner(K["E07"], KAYNAKLAR, model=tek({"ayni_olay": []})))

    def test_uydurma_dayanak_uyeyi_atar(self):
        y = json.loads(sahte_model("HEDEF [E01]", ""))
        y["dayanak"]["E02"] = "bu cümle metinde yok"
        a, red = oa.olay_dogrula(K["E01"], {"E02": K["E02"]}, y)
        self.assertIsNone(a)
        self.assertTrue(any(r["alan"] == "dayanak.E02" for r in red))

    def test_modele_gosterilmeyen_kaynak_atilir(self):
        y = dict(YANITLAR["E01"], ayni_olay=["E02", "E99"])
        a, red = oa.olay_dogrula(K["E01"], {"E02": K["E02"]}, y)
        self.assertEqual(a["kaynaklar"], ["E01", "E02"])
        self.assertTrue(any(r["alan"] == "uye.E99" for r in red))

    def test_gecersiz_olay_adi(self):
        a, red = oa.olay_dogrula(K["E01"], {"E02": K["E02"]}, dict(YANITLAR["E01"], olay_adi="x"))
        self.assertIsNone(a)

    def test_bozuk_model_yaniti(self):
        with self.assertRaises(ValueError):
            oa.olay_oner(K["E01"], KAYNAKLAR, model=lambda k, s: "json değil")

    def test_istemdeki_ornek_kendi_dogrulamamizdan_gecer(self):
        h = {"id": "A", "kurum": "x", "baslik": "x", "tarih": "2025-10-01", "metin": oa.ORNEK_HEDEF}
        b = {"id": "B", "kurum": "y", "baslik": "y", "tarih": "2025-10-01", "metin": oa.ORNEK_ADAY}
        a, red = oa.olay_dogrula(h, {"B": b}, oa.ORNEK_CIKTI)
        self.assertEqual(red, [])
        self.assertEqual(a["kaynaklar"], ["A", "B"])
        self.assertEqual(a["olay_kodu"], "kopru-bakimi-2025-10-03")


class OlayKodu(unittest.TestCase):
    def kopya(self, **kodlar):
        return {i: dict(K[i], **({"olay_kodu": kodlar[i]} if i in kodlar else {})) for i in ("E01", "E02")}

    def test_farkli_mevcut_kodlar_cakisir(self):
        k = self.kopya(E01="a-1", E02="b-2")
        a, red = oa.olay_dogrula(k["E01"], {"E02": k["E02"]}, YANITLAR["E01"])
        self.assertIsNone(a)
        self.assertTrue(any(r["alan"] == "olay_kodu" for r in red))

    def test_zaten_eslesikse_aday_yok(self):
        k = self.kopya(E01="ortak-kod", E02="ortak-kod")
        self.assertIsNone(oa.olay_dogrula(k["E01"], {"E02": k["E02"]}, YANITLAR["E01"])[0])

    def test_bir_uyede_kod_varsa_o_kullanilir(self):
        k = self.kopya(E01="mevcut-kod")
        a, _ = oa.olay_dogrula(k["E01"], {"E02": k["E02"]}, YANITLAR["E01"])
        self.assertEqual(a["olay_kodu"], "mevcut-kod")

    def test_tarihsiz_aciklamalar_isaretlenir(self):
        h = {"id": "A", "kurum": "x", "baslik": "Su kesintisi", "tarih": "2026-01-05", "metin": "Şebeke bakımı nedeniyle su verilemeyecektir."}
        b = {"id": "B", "kurum": "y", "baslik": "Su kesintisi", "tarih": "2026-01-05", "metin": "Bakım sırasında su kesintisi uygulanacaktır."}
        y = {"ayni_olay": ["B"], "olay_adi": "su kesintisi",
             "dayanak": {"A": "su verilemeyecektir", "B": "su kesintisi uygulanacaktır"}}
        a, _ = oa.olay_dogrula(h, {"B": b}, y)
        self.assertIn("tarih_dogrulanamadi", a["editor_kontrol"])
        self.assertIn("kod_tarihi_yayimdan_alindi", a["editor_kontrol"])
        self.assertEqual(a["olay_kodu"], "su-kesintisi-2026-01-05")


class OnayAkisi(unittest.TestCase):
    def kur(self, tmp):
        kaynak_yolu, aday_yolu = Path(tmp) / "sources.json", Path(tmp) / "olay_adaylari.json"
        kaynak_yolu.write_text(json.dumps(KAYNAKLAR, ensure_ascii=False), encoding="utf-8")
        return kaynak_yolu, aday_yolu

    def aday(self, aday_yolu):
        return oa.aday_ekle(oa.olay_oner(K["E01"], KAYNAKLAR, model=sahte_model), aday_yolu)

    def test_onaydan_once_kaynak_degismez(self):
        with tempfile.TemporaryDirectory() as tmp:
            kaynak_yolu, aday_yolu = self.kur(tmp)
            onceki = kaynak_yolu.read_text(encoding="utf-8")
            self.aday(aday_yolu)
            self.assertEqual(kaynak_yolu.read_text(encoding="utf-8"), onceki)

    def test_onay_kodu_uyelere_yazar_ve_arayuz_gruplar(self):
        from kapsam import ayni_olay_kaynaklari
        with tempfile.TemporaryDirectory() as tmp:
            kaynak_yolu, aday_yolu = self.kur(tmp)
            a = self.aday(aday_yolu)
            oa.onayla(a["id"], "Ayşe Editör", aday_yolu, kaynak_yolu)
            yeni = kaynaklari_yukle(kaynak_yolu)
            kodlar = {k["id"]: k.get("olay_kodu") for k in yeni}
            self.assertEqual(kodlar["E01"], kodlar["E02"])
            self.assertIsNone(kodlar["E04"])  # su duyurusu gruba girmedi
            self.assertEqual({k["id"] for k in ayni_olay_kaynaklari(yeni, ["E01"])}, {"E01", "E02"})
            self.assertEqual(oa.yukle(aday_yolu)[0]["onaylayan"], "Ayşe Editör")

    def test_onaylayan_adi_zorunlu(self):
        with tempfile.TemporaryDirectory() as tmp:
            kaynak_yolu, aday_yolu = self.kur(tmp)
            a = self.aday(aday_yolu)
            with self.assertRaises(ValueError):
                oa.onayla(a["id"], " ", aday_yolu, kaynak_yolu)

    def test_reddedilen_yazilmaz_ve_tekrar_onaylanamaz(self):
        with tempfile.TemporaryDirectory() as tmp:
            kaynak_yolu, aday_yolu = self.kur(tmp)
            onceki = kaynak_yolu.read_text(encoding="utf-8")
            a = self.aday(aday_yolu)
            oa.reddet(a["id"], aday_yolu)
            self.assertEqual(kaynak_yolu.read_text(encoding="utf-8"), onceki)
            with self.assertRaises(ValueError):
                oa.onayla(a["id"], "Editör", aday_yolu, kaynak_yolu)

    def test_onay_sirasinda_cakisan_kod_yazilmaz(self):
        with tempfile.TemporaryDirectory() as tmp:
            kaynak_yolu, aday_yolu = self.kur(tmp)
            a = self.aday(aday_yolu)
            kaynaklar = kaynaklari_yukle(kaynak_yolu)
            next(k for k in kaynaklar if k["id"] == "E02")["olay_kodu"] = "baska-kod"  # araya biri girdi
            kaynak_yolu.write_text(json.dumps(kaynaklar, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError):
                oa.onayla(a["id"], "Editör", aday_yolu, kaynak_yolu)

    def test_ayni_uye_kumesi_icin_yeni_aday_eskisinin_yerine_gecer(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, aday_yolu = self.kur(tmp)
            a1, _a2 = self.aday(aday_yolu), self.aday(aday_yolu)
            durumlar = {a["id"]: a["durum"] for a in oa.yukle(aday_yolu)}
            self.assertEqual(durumlar[a1["id"]], "yerine_gecildi")


class Karar(unittest.TestCase):
    def test_imza_kodun_reddettiklerindeki_farki_gorur(self):
        """5 tekrarlı ölçümde 1. çalıştırmada kod bir üyeyi reddetti, diğerlerinde etmedi: bu 'fark' sayılmalı."""
        r1 = oa.degerlendir(KAYNAKLAR, BEKLENEN, model=sahte_model)
        r2 = oa.degerlendir(KAYNAKLAR, BEKLENEN, model=sahte_model)
        self.assertEqual(oa.calistirma_imzasi(r1), oa.calistirma_imzasi(r2))  # aynı model yanıtı = aynı imza
        r2["ayrinti"]["reddedilen"] = [x for x in r2["ayrinti"]["reddedilen"] if x["hedef"] != "E03"]
        self.assertNotEqual(oa.calistirma_imzasi(r1), oa.calistirma_imzasi(r2))

    def test_imza_ayni_eslesmede_bile_model_onerisi_farkini_gorur(self):
        r1 = oa.degerlendir(KAYNAKLAR, BEKLENEN, model=sahte_model)
        r2 = json.loads(json.dumps(r1, default=list))
        r2["ayrinti"]["model_onerdi"] = ["E01", "E02"]
        self.assertNotEqual(oa.calistirma_imzasi(r1), oa.calistirma_imzasi(r2))


class Olcum(unittest.TestCase):
    def test_olcum_yanlis_birlestirme_sifir_kacirilan_bir(self):
        r = oa.degerlendir(KAYNAKLAR, BEKLENEN, model=sahte_model)
        self.assertEqual(r["sayac"], {"dogru": 1, "yanlis_birlestirme": 0, "kacirilan": 1})
        self.assertEqual(r["kacirilan"], [("E05", "E06")])

    def test_olcum_yanlis_birlestirmeyi_sayar(self):
        """Beklenen listede olmayan bir çift önerilirse ölçüm bunu 'yanlış birleştirme' saymalı."""
        r = oa.degerlendir(KAYNAKLAR, [["E05", "E06"]], model=sahte_model)  # E01+E02 artık beklenmiyor
        self.assertEqual(r["yanlis_birlestirme"], [("E01", "E02")])
        self.assertEqual(r["sayac"]["yanlis_birlestirme"], 1)

    def test_olcum_kodun_reddettiklerini_aday_cikmasa_bile_raporlar(self):
        """E05/E06 neden kaçırıldı? Model önerdi, kod mu engelledi? Rapor bunu göstermeli."""
        r = oa.degerlendir(KAYNAKLAR, BEKLENEN, model=sahte_model)
        ay = r["ayrinti"]
        self.assertEqual(set(ay["model_onerdi"]), {"E01", "E02", "E03", "E04", "E05", "E06", "E08"})  # E07 önermedi
        reddedilen_hedefler = {x["hedef"] for x in ay["reddedilen"]}
        self.assertTrue({"E03", "E04", "E05", "E06", "E08"} <= reddedilen_hedefler)
        e05 = [x for x in ay["reddedilen"] if x["hedef"] == "E05"]
        self.assertTrue(any("olay adındaki sözcük" in x["neden"] for x in e05))

    def test_olcum_aday_dosyasina_yazmaz(self):
        onceki = oa.yukle()
        oa.degerlendir(KAYNAKLAR, BEKLENEN, model=sahte_model)
        self.assertEqual(oa.yukle(), onceki)


if __name__ == "__main__":
    unittest.main()
