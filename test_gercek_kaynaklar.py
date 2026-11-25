import unittest
import kaynak_adaptorleri as a
import toplayici as t

AFAD = """<table><tr><td>2026-10-22 15:34:05</td><td>39.69717</td><td>39.09367</td><td>2.52</td><td>ML</td><td>1.2</td><td>Kemah (Erzincan)</td><td><a href='/event-detail/123'>Detay</a></td></tr></table>"""
KANDILLI = """<pre>2026.10.22 05:06:51 37.8213 36.0562 7.2 -.- 1.4 -.- KOVUKCINAR-FEKE (ADANA) İlksel
2026.10.16 16:32:21 36.0933 29.0392 22.1 -.- 2.6 -.- AKDENIZ REVIZE01 (2026.10.16 16:32:21)</pre>"""
MGM = """<main><h2>Meteorolojik Uyarı</h2><p>Tarih: 16 Ekim 2026 Cuma</p><h3>Beklenen Hadise</h3><p>Gökgürültülü Sağanak Yağış</p><h3>Beklendiği Yer</h3><p>Yalova ve Kocaeli çevreleri.</p><h3>Başlama-Bitiş Zamanı</h3><p>17.10.2026 10.00-18.10.2026 09.00</p><h3>Uyarı Yapan Merkez</h3><p>MGM</p></main>"""

class KurumAyristiricilari(unittest.TestCase):
    def test_afad_sutunlar(self):
        rows,_=a.afad(AFAD,'https://deprem.afad.gov.tr/sondepremler')
        self.assertEqual(rows[0]['veri']['buyukluk_turu'],'ML')
        self.assertEqual(rows[0]['veri']['buyukluk'],1.2)
        self.assertEqual(rows[0]['veri']['kurum_olay_id'],'123')
        self.assertNotIn('kapsam',rows[0])
    def test_afad_bos_hata(self):
        with self.assertRaises(ValueError):a.afad('<html>loading</html>','https://deprem.afad.gov.tr/')
    def test_afad_gecersiz_sayi(self):
        with self.assertRaises(ValueError):a.afad(AFAD.replace('39.69717','999'),'https://deprem.afad.gov.tr/')
    def test_kandilli_revize_ve_buyukluk(self):
        rows,_=a.kandilli(KANDILLI,'http://www.koeri.boun.edu.tr/scripts/lst9.asp')
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['veri']['buyuklukler'],{'ML':1.4})
        self.assertIn('REVIZE',rows[1]['veri']['cozum_niteligi'])
    def test_kandilli_bos_hata(self):
        with self.assertRaises(ValueError):a.kandilli('<html></html>','http://www.koeri.boun.edu.tr/')
    def test_mgm_yayim_olay_tarihi_ayri(self):
        row=a.mgm_detay(MGM,'https://www.mgm.gov.tr/tahmin/uyari-goster.aspx?sN=test')
        self.assertEqual(row['tarih'],'2026-10-16')
        self.assertIn('17.10.2026',row['veri']['gecerlilik_metni'])
        self.assertIsNone(row['veri']['renk'])
        self.assertEqual(row['veri']['alanlar']['Beklenen Hadise'],'Gökgürültülü Sağanak Yağış')
    def test_mgm_yayin_tahmin_edilmez(self):
        row=a.mgm_detay(MGM.replace('Tarih: 16 Ekim 2026 Cuma',''),'https://www.mgm.gov.tr/x')
        self.assertIsNone(row['tarih'])
    def test_mgm_izin_kapisi(self):
        with self.assertRaises(PermissionError):a.topla({'tur':'mgm_uyari','url':'https://www.mgm.gov.tr/x'},None)
    def test_baska_site_linki(self):
        self.assertIsNone(a.ayni_kurum('https://www.afad.gov.tr/duyurular','https://afad.gov.tr.evil.example/x'))
        self.assertIsNone(a.ayni_kurum('https://www.afad.gov.tr/duyurular','javascript:alert(1)'))
    def test_tarih(self):
        self.assertEqual(a.tarih('16 Ekim 2026'),'2026-10-16')
        self.assertIsNone(a.tarih('31.02.2026'))
    def test_bos_liste_uyari_yok_degil(self):
        class Fake:
            def al(self,url):return '<main>Güncel Meteorolojik Değerlendirme Bulunmamaktadır.</main>'
        with self.assertRaises(ValueError):
            a.liste({'tur':'mgm_uyari','url':'https://www.mgm.gov.tr/x','baglanti_deseni':'goster'},Fake())
    def test_aday_meta_korunur(self):
        class Fake:
            def al(self,url):return AFAD
        g={'ad':'AFAD','kurum':'AFAD','tur':'afad_deprem','url':'https://deprem.afad.gov.tr/sondepremler','kullanim_kosulu_kontrol_edildi':True}
        rows,_=t.topla([g],[],[],Fake())
        self.assertEqual(rows[0]['veri']['buyukluk'],1.2)
        self.assertIn('tablo_metne_donusturuldu',rows[0]['editor_kontrol'])
        again,_=t.topla([g],[],rows,Fake())
        self.assertEqual(again,[])


from datetime import datetime as _dt, timedelta as _td

# Toplayıcı "en yeni kayıt 2 günden eski" uyarısı verdiği için eşik testleri BUGÜNE göre tarih kullanır.
BUGUN = _dt.now().strftime("%Y-%m-%d")
BUGUN_NOKTA = _dt.now().strftime("%Y.%m.%d")
ESKI = (_dt.now() - _td(days=7)).strftime("%Y-%m-%d")


def _afad_tablo(*satirlar):
    """(zaman, büyüklük, yer, olay_id) satırlarından AFAD tablosu üretir."""
    govde = "".join(
        f"<tr><td>{z}</td><td>39.0</td><td>39.0</td><td>7.0</td><td>ML</td><td>{b}</td><td>{yer}</td>"
        f"<td><a href='/event-detail/{i}'>Detay</a></td></tr>" for z, b, yer, i in satirlar)
    return f"<table>{govde}</table>"

_AFAD_G = {"ad": "AFAD", "kurum": "AFAD", "tur": "afad_deprem", "url": "https://deprem.afad.gov.tr/sondepremler",
           "kullanim_kosulu_kontrol_edildi": True}


class _Sahte:
    def __init__(self, html): self.html = html
    def al(self, url): return self.html


class DepremEsigi(unittest.TestCase):
    TABLO = _afad_tablo((f"{BUGUN} 12:00:00", 1.2, "Kemah (Erzincan)", 1),
                        (f"{BUGUN} 11:00:00", 3.6, "Malatya", 2),
                        (f"{BUGUN} 10:00:00", 4.1, "Elazığ", 3))

    def test_esik_alti_elenir_esik_ustu_kalir(self):
        rapor = []
        rows, uy = t.topla([{**_AFAD_G, "en_az_buyukluk": 3.5}], [], [], _Sahte(self.TABLO), rapor=rapor)
        self.assertEqual(sorted(r["veri"]["buyukluk"] for r in rows), [3.6, 4.1])
        self.assertEqual(rapor[0]["esik_alti_atlanan"], 1)
        self.assertEqual(rapor[0]["okunan_oge"], 2)
        self.assertEqual(uy, [])

    def test_esik_sinirda_dahil(self):
        rows, _ = t.topla([{**_AFAD_G, "en_az_buyukluk": 3.6}], [], [], _Sahte(self.TABLO))
        self.assertEqual(sorted(r["veri"]["buyukluk"] for r in rows), [3.6, 4.1])

    def test_esik_yoksa_hepsi_gelir(self):
        rows, _ = t.topla([_AFAD_G], [], [], _Sahte(self.TABLO))
        self.assertEqual(len(rows), 3)

    def test_en_fazla_esik_ustu_icinden_secer(self):
        # Eski küçük depremler en_fazla penceresini doldursa bile büyük deprem kaçmamalı.
        kucukler = [(f"{BUGUN} 12:{m:02d}:00", 1.0, f"Yer{m}", 100 + m) for m in range(30)]
        tablo = _afad_tablo(*kucukler, (f"{ESKI} 09:00:00", 4.5, "Eski Büyük", 999))
        rows, _ = t.topla([{**_AFAD_G, "en_az_buyukluk": 3.5, "en_fazla": 5}], [], [], _Sahte(tablo))
        self.assertEqual([r["veri"]["yer"] for r in rows], ["Eski Büyük"])

    def test_hepsi_esik_altinda_hata_degil(self):
        tablo = _afad_tablo((f"{BUGUN} 12:00:00", 1.2, "Kemah (Erzincan)", 1))
        rapor = []
        rows, uy = t.topla([{**_AFAD_G, "en_az_buyukluk": 3.5}], [], [], _Sahte(tablo), rapor=rapor)
        self.assertEqual(rows, [])
        self.assertEqual(rapor[0]["durum"], "okundu_esik_ustu_kayit_yok")
        self.assertFalse([u for u in uy if "TAMAMLANAMADI" in u])

    def test_kandilli_en_buyuk_olcu_esas_alinir(self):
        html = f"""<pre>{BUGUN_NOKTA} 05:06:51 37.8213 36.0562 7.2 2.1 1.4 3.8 KOVUKCINAR-FEKE (ADANA) İlksel
{BUGUN_NOKTA} 05:00:00 36.0933 29.0392 22.1 -.- 1.1 -.- AKDENIZ İlksel</pre>"""
        g = {"ad": "K", "kurum": "K", "tur": "kandilli_deprem", "url": "http://www.koeri.boun.edu.tr/scripts/lst9.asp",
             "kullanim_kosulu_kontrol_edildi": True, "en_az_buyukluk": 3.5}
        rows, _ = t.topla([g], [], [], _Sahte(html))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["veri"]["buyuklukler"]["Mw"], 3.8)

    def test_gecersiz_esik_cokmez_uyari_verir(self):
        for kotu in ("3.5", -1, 11, True):
            rows, uy = t.topla([{**_AFAD_G, "en_az_buyukluk": kotu}], [], [], _Sahte(self.TABLO))
            self.assertEqual(rows, [], kotu)
            self.assertTrue(any("en_az_buyukluk" in u for u in uy), kotu)

    def test_buyukluksuz_kayit_sessizce_elenmez(self):
        oge = {"veri": {"kayit_turu": "gerceklesen_deprem"}}
        kalan, atlanan = t.esik_uygula([oge], 3.5)
        self.assertEqual((len(kalan), atlanan), (1, 0))

    def test_deprem_olmayan_oge_etkilenmez(self):
        oge = {"veri": {"kayit_turu": "kurumsal_aciklama", "buyukluk": 0.1}}
        kalan, atlanan = t.esik_uygula([oge], 3.5)
        self.assertEqual((len(kalan), atlanan), (1, 0))

    def test_gercek_yapilandirma_gecerli(self):
        """Üretim yapılandırmasının içeriği (hangi kaynak açık) kullanıcının kararıdır; burada yalnızca
        biçim doğrulanır: `en_az_buyukluk` varsa geçerli bir sayı olmalı."""
        import json
        rows = json.loads((t.VERI_DIZINI / "izlenen_kaynaklar.gercek.json").read_text(encoding="utf-8"))
        self.assertTrue(rows)
        for r in rows:
            t.esik_degeri(r)  # geçersizse ValueError

if __name__=='__main__':unittest.main()
