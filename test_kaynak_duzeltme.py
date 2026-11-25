"""Kaynak düzeltmesi regresyonları; canlı ağ veya kurum HTML snapshot'ı değildir."""
import unittest
from unittest.mock import patch
import kaynak_adaptorleri as a
import toplayici as t

TITLE='UDAP Ulusal Deprem Araştırmaları Programı Ortak Çağrısı Açılıyor'
BODY='UDAP Ulusal Deprem Araştırmaları Programı kapsamında araştırma projeleri için ortak çağrı açılmıştır. Başvurular değerlendirme sürecine alınacak ve araştırma alanlarına göre incelenecektir.'
URL='https://www.afad.gov.tr/ornek-cagri'
class FixTests(unittest.TestCase):
    def test_form_icindeki_makale_silinmez(self):
        html=f'<form id="aspnetForm"><input name="hidden"><article><h1>{TITLE}</h1><div>{BODY}</div><time datetime="2026-07-27">27.07.2026</time></article></form>'
        item=a.makale(html,URL,TITLE)
        self.assertIn('ortak çağrı',item['metin'])
        self.assertEqual(item['tarih'],'2026-07-27')
    def test_ilk_bos_kapsayici_secimi_engellemez(self):
        html=f'<div class="icerik"><p>Kısa metin</p></div><article><h1>{TITLE}</h1><p>{BODY}</p></article>'
        self.assertIn(BODY,a.makale(html,URL,TITLE)['metin'])
    def test_div_ve_br_makale(self):
        html=f'<main><div><h1>{TITLE}</h1><div>{BODY}<br>İlgili açıklamalar kurumdan takip edilebilir.</div></div></main>'
        self.assertIn(BODY,a.makale(html,URL,TITLE)['metin'])
    def test_cookie_alinmaz(self):
        html=f'<div role="dialog">Çerez politikası Kişisel verilerin işlenme amacı</div><article><h1>{TITLE}</h1><p>{BODY}</p></article>'
        self.assertNotIn('Çerez',a.makale(html,URL,TITLE)['metin'])
    def test_yalniz_cookie_reddedilir(self):
        html='<div class="icerik">Kişisel verilerin işlenme amacı ve çerez politikası. '+('Kişisel verilerin aktarılması. '*20)+'</div>'
        with self.assertRaises(ValueError):a.makale(html,URL,TITLE)
    def test_ilgisiz_yazi_reddedilir(self):
        html='<article><h1>Farklı Bir Konu</h1><p>'+('Bu içerik yalnızca bir menü ve başka bir konu ile ilgilidir. '*5)+'</p></article>'
        with self.assertRaises(ValueError):a.makale(html,URL,TITLE)
    def test_yayin_tarihi_olaydan_turetilmez(self):
        html=f'<article><h1>{TITLE}</h1><p>{BODY} Toplantı 17.10.2026 tarihinde yapılacaktır.</p></article>'
        self.assertIsNone(a.makale(html,URL,TITLE)['tarih'])
    def fake(self,html):
        class Fake:
            def al(self,url):return html
        return Fake()
    def config(self):return {'url':'https://www.mgm.gov.tr/mobile/tahmin-uyari-liste.aspx','tur':'mgm_uyari','baglanti_deseni':r'uyari-goster\.aspx'}
    def test_bos_uyari_temkinli(self):
        rows,warnings=a.liste(self.config(),self.fake('<form><p>Güncel Meteorolojik Uyarı Bulunmamaktadır</p></form>'))
        self.assertEqual(rows,[])
        self.assertIn('güncelliği',warnings[0])
    def test_degerlendirme_uyari_degil(self):
        with self.assertRaisesRegex(ValueError,'Yalnızca değerlendirme'):
            a.liste(self.config(),self.fake('<p>Güncel Meteorolojik Değerlendirme Bulunmamaktadır</p>'))
    def test_desene_uymayan_link_bos_sayilmaz(self):
        g=self.config();g['baglanti_deseni']='^NEVER_MATCH$'
        html='<p>Güncel Meteorolojik Uyarı Bulunmamaktadır</p><a href="/mobile/tahmin-uyari-goster.aspx?u=1">Fırtına uyarısı</a>'
        with self.assertRaisesRegex(ValueError,'desenine uymadı'):a.liste(g,self.fake(html))
    def test_tekrar_sayaci(self):
        o={'url':'https://kurum.example/1','baslik':'Yeni Açıklama','metin':'Yeterince uzun olan bir kurum açıklamasının metni ve önemli ayrıntıları.','tarih':'2026-10-24'}
        report=[]
        with patch.object(t,'kaynak_topla',return_value=([o,o],[])):
            rows,_=t.topla([{'ad':'Kurum'}],[],[],rapor=report)
        self.assertEqual(len(rows),1)
        self.assertEqual(report[0]['yeni_aday'],1)
        self.assertEqual(report[0]['adaylarda_zaten_var'],1)
    def test_havuz_sayaci(self):
        o={'url':'https://kurum.example/1','baslik':'Yeni Açıklama','metin':'Yeterince uzun olan bir kurum açıklamasının metni ve önemli ayrıntıları.','tarih':'2026-10-24'}
        report=[]
        with patch.object(t,'kaynak_topla',return_value=([o],[])):
            rows,_=t.topla([{'ad':'Kurum'}],[dict(o,id='K001')],[],rapor=report)
        self.assertEqual(rows,[])
        self.assertEqual(report[0]['havuzda_zaten_var'],1)
if __name__=='__main__':unittest.main()
