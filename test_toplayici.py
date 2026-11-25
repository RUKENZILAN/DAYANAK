"""Kaynak toplama ajanı testleri. Gerçek sitelere GİTMEZ: sahte getirici ve yerel (127.0.0.1) sunucu kullanır.

Bunlar kodun mantığını sınar (robots.txt uyumu, bekleme, ayrıştırma, tekrar önleme, onay akışı).
Gerçek kurum sitelerinin biçimlerine uyumu GÖSTERMEZ; o, gerçek adreslerle denenmelidir.
"""

import http.server
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path

import toplayici as tp
from verifier import kaynaklari_yukle


def test_kaynaklari():
    """Canlı data/sources.json dosyasından bağımsız, her çağrıda yeni test kayıtları."""
    return [
        {"id": f"K{i:03d}", "kurum": "Test Kurumu", "baslik": f"Test kaydı {i}",
         "tarih": "2026-01-01", "url": f"https://fixture.example/k{i:03d}",
         "metin": "Yalnızca birim testinde kullanılan sabit sentetik açıklama metnidir."}
        for i in range(1, 8)
    ]


RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Duyurular</title>
<item><title>Planlı kesinti</title><link>https://kurum.example/d/1</link>
<pubDate>Tue, 12 May 2026 09:00:00 +0300</pubDate>
<description><![CDATA[<p>Bakım nedeniyle <b>14 Mayıs 2026</b> günü Örnek ilçesinde planlı elektrik kesintisi yapılacaktır.</p><script>x()</script>]]></description></item>
<item><title>Kısa</title><link>https://kurum.example/d/2</link><description>kısa</description></item>
</channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom duyuru</title>
<link href="https://kurum.example/a/1"/><updated>2026-05-12T09:00:00Z</updated>
<summary>Atom akışındaki bu açıklama yeterince uzun bir duyuru metni içermektedir ve test içindir.</summary></entry></feed>"""
SAYFA = """<html><head><title>Site - Duyuru</title><meta property="article:published_time" content="2026-05-12T08:00:00+03:00"></head>
<body><nav>Ana sayfa Hakkımızda</nav><header>Menü</header>
<article><h1>Okullarda ara</h1><p>Olumsuz hava nedeniyle ilimizdeki okullarda 9 Haziran 2026 günü eğitime ara verilmiştir.</p></article>
<footer>Telif</footer><script>alert(1)</script></body></html>"""


def sahte(sayfalar, robots="User-agent: *\nAllow: /"):
    """URL -> (durum, başlıklar, gövde) sözlüğünden getirici üretir; getirilen URL'leri de sayar."""
    cagrilar = []

    def getirici(url):
        cagrilar.append(url)
        if url.endswith("/robots.txt"):
            return (200, {}, robots.encode()) if robots is not None else (404, {}, b"")
        if url in sayfalar:
            return 200, {"Content-Type": "text/html; charset=utf-8"}, sayfalar[url].encode()
        return 404, {}, b""
    getirici.cagrilar = cagrilar
    return getirici


def hizli(getirici):
    """Beklemeyi atlayan Toplayici; bekleme süreleri kaydedilir."""
    bekle = []
    t = tp.Toplayici(getirici=getirici, uyku=bekle.append, saat=lambda: 0.0)
    t.bekle = bekle
    return t


GIRDI = {"ad": "Kurum RSS", "kurum": "Örnek Kurum", "tur": "rss", "url": "https://kurum.example/rss",
         "kullanim_kosulu_kontrol_edildi": True}


class Ayristirma(unittest.TestCase):
    def test_rss(self):
        o = tp.akis_ayikla(RSS)
        self.assertEqual(o[0]["baslik"], "Planlı kesinti")
        self.assertEqual(o[0]["tarih"], "2026-05-12")
        self.assertIn("14 Mayıs 2026 günü Örnek ilçesinde", o[0]["metin"])
        self.assertNotIn("x()", o[0]["metin"])  # script metne karışmaz

    def test_atom(self):
        o = tp.akis_ayikla(ATOM)
        self.assertEqual((o[0]["url"], o[0]["tarih"]), ("https://kurum.example/a/1", "2026-05-12"))

    def test_doctype_reddedilir(self):
        with self.assertRaises(ValueError):
            tp.akis_ayikla('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss><channel/></rss>')

    def test_sayfa_makaleyi_secer_menuyu_atar(self):
        s = tp.sayfa_ayikla(SAYFA)
        self.assertEqual(s["baslik"], "Okullarda ara")
        self.assertIn("9 Haziran 2026 günü eğitime ara verilmiştir", s["metin"])
        for kirli in ("Ana sayfa", "Telif", "alert", "Menü"):
            self.assertNotIn(kirli, s["metin"])
        self.assertEqual(s["tarih"], "2026-05-12")

    def test_tarih_cozumleme(self):
        self.assertEqual(tp._iso("Tue, 12 May 2026 09:00:00 +0300"), "2026-05-12")
        self.assertEqual(tp._iso("2026-05-12T09:00:00Z"), "2026-05-12")
        self.assertIsNone(tp._iso("dün akşam"))
        self.assertIsNone(tp._iso(None))


class KibarToplama(unittest.TestCase):
    def test_robots_yasaksa_getirilmez(self):
        g = sahte({"https://kurum.example/rss": RSS}, robots="User-agent: *\nDisallow: /")
        ogeler, uy = tp.kaynak_topla(GIRDI, hizli(g))
        self.assertEqual(ogeler, [])
        self.assertTrue(any("robots.txt" in u for u in uy))
        self.assertNotIn("https://kurum.example/rss", g.cagrilar)  # yasaklı adrese istek atılmadı

    def test_robots_yoksa_serbest(self):
        g = sahte({"https://kurum.example/rss": RSS}, robots=None)
        self.assertEqual(len(tp.kaynak_topla(GIRDI, hizli(g))[0]), 2)

    def test_robots_sunucu_hatasiysa_temkinli_toplanmaz(self):
        def g(url):
            return (503, {}, b"") if url.endswith("robots.txt") else (200, {}, RSS.encode())
        ogeler, _ = tp.kaynak_topla(GIRDI, hizli(g))
        self.assertEqual(ogeler, [])

    def test_ayni_siteye_art_arda_istekte_bekler(self):
        g = sahte({"https://kurum.example/rss": RSS})
        t = hizli(g)
        tp.kaynak_topla(dict(GIRDI, tam_metin=False), t)
        tp.kaynak_topla(GIRDI, t)
        self.assertTrue(t.bekle and all(b >= tp.BEKLEME_SN - 1e-9 for b in t.bekle))

    def test_kullanim_kosulu_onaylanmamissa_atlanir(self):
        g = sahte({"https://kurum.example/rss": RSS})
        girdi = {k: v for k, v in GIRDI.items() if k != "kullanim_kosulu_kontrol_edildi"}
        ogeler, uy = tp.kaynak_topla(girdi, hizli(g))
        self.assertEqual((ogeler, g.cagrilar), ([], []))  # hiç istek atılmadı
        self.assertIn("kullanim_kosulu_kontrol_edildi", uy[0])

    def test_devre_disi_ve_bilinmeyen_tur(self):
        g = sahte({"https://kurum.example/rss": RSS})
        self.assertEqual(tp.kaynak_topla(dict(GIRDI, etkin=False), hizli(g))[0], [])
        self.assertIn("bilinmeyen tür", tp.kaynak_topla(dict(GIRDI, tur="xyz"), hizli(g))[1][0])

    def test_erisim_hatasi_cokertmez(self):
        def g(url):
            raise urllib.error.URLError("bağlantı yok")
        ogeler, uy = tp.kaynak_topla(GIRDI, hizli(g))
        self.assertEqual(ogeler, [])
        self.assertTrue(uy)

    def test_http_disi_adres_reddedilir(self):
        with self.assertRaises(ValueError):
            tp.getir("file:///etc/passwd")
        with self.assertRaises(ValueError):
            tp.getir("ftp://kurum.example/x")

    def test_tam_metin_sayfayi_da_getirir(self):
        kisa = RSS.replace("<p>Bakım nedeniyle <b>14 Mayıs 2026</b> günü Örnek ilçesinde planlı elektrik kesintisi yapılacaktır.</p>", "<p>Özet.</p>")
        g = sahte({"https://kurum.example/rss": kisa, "https://kurum.example/d/1": SAYFA})
        ogeler, _ = tp.kaynak_topla(dict(GIRDI, tam_metin=True), hizli(g))
        self.assertIn("9 Haziran 2026 günü eğitime ara verilmiştir", ogeler[0]["metin"])
        self.assertIn("https://kurum.example/d/1", g.cagrilar)


class Adaylar(unittest.TestCase):
    def topla(self, kaynaklar=(), adaylar=(), rss=RSS):
        g = sahte({"https://kurum.example/rss": rss})
        return tp.topla([GIRDI], list(kaynaklar), list(adaylar), hizli(g), zaman="2026-05-13T10:00:00")

    def test_yeni_aday_ve_kisa_oge_atlanir(self):
        yeni, uy = self.topla()
        self.assertEqual([a["baslik"] for a in yeni], ["Planlı kesinti"])
        self.assertTrue(any("çok kısa" in u for u in uy))
        a = yeni[0]
        self.assertEqual((a["durum"], a["tarih"], a["guncelleme_adayi"]), ("aday", "2026-05-12", False))
        self.assertIn("metni_kaynakla_karsilastir", a["editor_kontrol"])

    def test_ayni_aciklama_tekrar_aday_olmaz(self):
        yeni, _ = self.topla()
        self.assertEqual(self.topla(adaylar=yeni)[0], [])

    def test_havuzdaki_ayni_metin_aday_olmaz(self):
        yeni, _ = self.topla()
        k = [{"id": "K001", "url": yeni[0]["url"], "metin": yeni[0]["metin"]}]
        self.assertEqual(self.topla(kaynaklar=k)[0], [])

    def test_degismis_metin_guncelleme_adayi_olur(self):
        yeni, _ = self.topla()
        k = [{"id": "K001", "url": yeni[0]["url"], "metin": "eski metin"}]
        a = self.topla(kaynaklar=k)[0][0]
        self.assertTrue(a["guncelleme_adayi"])
        self.assertEqual(a["onceki_kaynak_id"], "K001")
        self.assertIn("mevcut_kaynagin_guncellemesi", a["editor_kontrol"])

    def test_tarihsiz_aday_isaretlenir(self):
        rss = RSS.replace("<pubDate>Tue, 12 May 2026 09:00:00 +0300</pubDate>", "")
        self.assertIn("tarih_yok", self.topla(rss=rss)[0][0]["editor_kontrol"])

    def test_uzun_metin_kisaltilir_ve_isaretlenir(self):
        uzun = RSS.replace("yapılacaktır.</p>", "yapılacaktır. " + "Ek bilgi. " * 1000 + "</p>")
        a = self.topla(rss=uzun)[0][0]
        self.assertTrue(a["kisaltildi"])
        self.assertLessEqual(len(a["metin"]), tp.EN_FAZLA_METIN)
        self.assertIn("metin_kisaltildi", a["editor_kontrol"])

    def test_kontrol_kaynak_dosyasina_dokunmaz(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            yap, aday, kay = tmp / "izlenen.json", tmp / "adaylar.json", tmp / "sources.json"
            yap.write_text(json.dumps([GIRDI]), encoding="utf-8")
            kay.write_text(json.dumps(test_kaynaklari()), encoding="utf-8")
            onceki = kay.read_text(encoding="utf-8")
            yeni, _ = tp.kontrol(yap, aday, kay, hizli(sahte({"https://kurum.example/rss": RSS})))
            self.assertEqual(len(yeni), 1)
            self.assertEqual(kay.read_text(encoding="utf-8"), onceki)
            self.assertEqual(len(tp.yukle(aday)), 1)
            # ikinci kontrol aynı adayı tekrar eklemez
            tp.kontrol(yap, aday, kay, hizli(sahte({"https://kurum.example/rss": RSS})))
            self.assertEqual(len(tp.yukle(aday)), 1)


# Onay akışı GERÇEK veri politikasına tabidir (gercek_veri.onaya_hazirla): `.example` alan adı ya da "ÖRNEK VERİ"/
# "YER TUTUCU" işareti taşıyan aday gerçek havuza onaylanamaz. Bu yüzden onay testleri örnek işareti olmayan
# bir kurum adresi kullanır; politikanın kendisi aşağıda ayrıca sınanır (test_ornek_aday_...).
GERCEK_ALAN = "https://www.testbelediyesi.gov.tr"
GIRDI_GERCEK = dict(GIRDI, kurum="Test Belediyesi", url=GERCEK_ALAN + "/rss")
RSS_GERCEK = RSS.replace("https://kurum.example", GERCEK_ALAN)


class Onay(unittest.TestCase):
    def kur(self, tmp, rss=RSS_GERCEK, girdi=GIRDI_GERCEK):
        tmp = Path(tmp)
        yap, aday, kay = tmp / "izlenen.json", tmp / "adaylar.json", tmp / "sources.json"
        yap.write_text(json.dumps([girdi]), encoding="utf-8")
        kay.write_text(json.dumps(test_kaynaklari()), encoding="utf-8")
        yeni, _ = tp.kontrol(yap, aday, kay, hizli(sahte({girdi["url"]: rss})))
        return yeni[0], aday, kay

    def test_ornek_aday_gercek_havuza_onaylanmaz(self):
        """Politika: `.example` adresli (örnek) aday onaylanamaz; havuz ve aday durumu değişmez."""
        with tempfile.TemporaryDirectory() as tmp:
            a, aday, kay = self.kur(tmp, rss=RSS, girdi=GIRDI)
            onceki = kay.read_text(encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Sentetik/örnek aday"):
                tp.onayla(a["id"], "Ayşe Editör", aday, kay)
            self.assertEqual(kay.read_text(encoding="utf-8"), onceki)
            self.assertEqual(next(x for x in tp.yukle(aday) if x["id"] == a["id"])["durum"], "aday")

    def test_onay_yeni_kaynak_id_ile_yazar(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, aday, kay = self.kur(tmp)
            sonuc = tp.onayla(a["id"], "Ayşe Editör", aday, kay, zaman="2026-05-13T11:00:00")
            yeni = next(k for k in kaynaklari_yukle(kay) if k["id"] == sonuc["kaynak_id"])
            self.assertEqual(sonuc["kaynak_id"], "K008")  # K001-K007 var
            self.assertEqual((yeni["url"], yeni["tarih"], yeni["sisteme_alinma"]),
                             (a["url"], "2026-05-12", "2026-05-13T11:00:00"))
            self.assertNotIn("kapsam", yeni)  # kapsamı kapsam çıkarma ajanı önerir
            from gercek_veri import gercek_kayit_mi
            self.assertTrue(gercek_kayit_mi(yeni))  # insan inceleme izi ve metin karması yazıldı
            self.assertEqual((yeni["veri_niteligi"], yeni["kaynak_incelemesi"]["inceleyen"]), ("gercek", "Ayşe Editör"))

    def test_onaylayan_adi_zorunlu_ve_reddet(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, aday, kay = self.kur(tmp)
            onceki = kay.read_text(encoding="utf-8")
            with self.assertRaises(ValueError):
                tp.onayla(a["id"], " ", aday, kay)
            tp.reddet(a["id"], aday)
            self.assertEqual(kay.read_text(encoding="utf-8"), onceki)
            with self.assertRaises(ValueError):
                tp.onayla(a["id"], "Editör", aday, kay)

    def test_tarihsiz_aday_icin_tarih_gerekir(self):
        rss = RSS_GERCEK.replace("<pubDate>Tue, 12 May 2026 09:00:00 +0300</pubDate>", "")
        with tempfile.TemporaryDirectory() as tmp:
            a, aday, kay = self.kur(tmp, rss)
            with self.assertRaises(ValueError):
                tp.onayla(a["id"], "Editör", aday, kay)
            with self.assertRaises(ValueError):
                tp.onayla(a["id"], "Editör", aday, kay, tarih="yarın")
            self.assertEqual(tp.onayla(a["id"], "Editör", aday, kay, tarih="2026-05-12")["durum"], "onaylandi")

    def test_ayni_baglanti_iki_kez_eklenmez(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, aday, kay = self.kur(tmp)
            tp.onayla(a["id"], "Editör", aday, kay)
            kaynaklar = kaynaklari_yukle(kay)
            tekrar = dict(a, id="zzzzzzzz", durum="aday")
            tp.kaydet(tp.yukle(aday) + [tekrar], aday)
            with self.assertRaises(ValueError):
                tp.onayla("zzzzzzzz", "Editör", aday, kay)
            self.assertEqual(len(kaynaklari_yukle(kay)), len(kaynaklar))

    def test_guncelleme_eski_kaydi_korur_ve_yerine_gecen_isaretler(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            yap, aday, kay = tmp / "izlenen.json", tmp / "adaylar.json", tmp / "sources.json"
            yap.write_text(json.dumps([GIRDI_GERCEK]), encoding="utf-8")
            kaynaklar = test_kaynaklari() + [{"id": "K008", "kurum": "x", "baslik": "eski", "tarih": "2026-05-10",
                                               "url": GERCEK_ALAN + "/d/1", "metin": "ÖRNEK VERİ: eski metin"}]
            kay.write_text(json.dumps(kaynaklar), encoding="utf-8")
            yeni, _ = tp.kontrol(yap, aday, kay, hizli(sahte({GIRDI_GERCEK["url"]: RSS_GERCEK})))
            self.assertTrue(yeni[0]["guncelleme_adayi"])
            sonuc = tp.onayla(yeni[0]["id"], "Editör", aday, kay)
            sonra = {k["id"]: k for k in kaynaklari_yukle(kay)}
            self.assertEqual(sonra["K008"]["metin"], "ÖRNEK VERİ: eski metin")  # eski kayıt silinmedi
            self.assertEqual(sonra["K008"]["yerine_gecen"], sonuc["kaynak_id"])

    def test_sonraki_kaynak_id(self):
        self.assertEqual(tp.sonraki_kaynak_id([{"id": "K009"}, {"id": "D01"}, {"id": "K002"}]), "K010")
        self.assertEqual(tp.sonraki_kaynak_id([]), "K001")


# -------------------------------------------------------------- gerçek http yolu (yerel sunucu)
class _Isleyici(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        s = self.server
        if self.path == "/robots.txt":
            return self._ver(200, "text/plain", "User-agent: *\nDisallow: /yasak\n")
        if self.path == "/rss":
            return self._ver(200, "application/rss+xml; charset=utf-8", RSS.replace("https://kurum.example", f"http://127.0.0.1:{s.server_port}"))
        if self.path == "/yasak":
            return self._ver(200, "text/html", SAYFA)
        if self.path == "/baska":  # başka bir alan adına yönlendirme: reddedilmeli
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{s.server_port}/rss")
            self.end_headers()
            return
        self._ver(404, "text/plain", "yok")

    def _ver(self, kod, tur, govde):
        b = govde.encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class YerelSunucu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sunucu = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Isleyici)
        cls.port = cls.sunucu.server_port
        threading.Thread(target=cls.sunucu.serve_forever, daemon=True).start()
        cls.eski_bekleme, tp.BEKLEME_SN = tp.BEKLEME_SN, 0.0

    @classmethod
    def tearDownClass(cls):
        cls.sunucu.shutdown()
        tp.BEKLEME_SN = cls.eski_bekleme

    def girdi(self, yol="/rss"):
        return dict(GIRDI, url=f"http://127.0.0.1:{self.port}{yol}")

    def test_gercek_http_ile_rss_toplanir(self):
        ogeler, uy = tp.kaynak_topla(self.girdi(), tp.Toplayici())
        self.assertEqual(ogeler[0]["baslik"], "Planlı kesinti")
        self.assertIn("14 Mayıs 2026", ogeler[0]["metin"])

    def test_robots_yasagi_gercek_http_ile_uygulanir(self):
        ogeler, uy = tp.kaynak_topla(dict(self.girdi("/yasak"), tur="sayfa"), tp.Toplayici())
        self.assertEqual(ogeler, [])
        self.assertTrue(any("robots.txt" in u for u in uy))

    def test_baska_siteye_yonlendirme_reddedilir(self):
        ogeler, uy = tp.kaynak_topla(self.girdi("/baska"), tp.Toplayici())
        self.assertEqual(ogeler, [])
        self.assertTrue(any("yönlendirme" in u or "HTTP" in u for u in uy), uy)

    def test_404_cokertmez(self):
        ogeler, uy = tp.kaynak_topla(self.girdi("/yok"), tp.Toplayici())
        self.assertEqual(ogeler, [])
        self.assertTrue(any("HTTP 404" in u for u in uy))


if __name__ == "__main__":
    unittest.main()
