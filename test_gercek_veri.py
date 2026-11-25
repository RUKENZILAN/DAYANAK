"""Gerçek havuz politikası ve yedekli geçiş testleri; canlı site/model testi değildir."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
import gercek_veri as gv

# Geçiş betiği GercekVeriyeGecis/ klasöründedir; PYTHONPATH ayarı gerekmesin diye yolu burada ekleriz.
_GECIS = Path(__file__).resolve().parent / 'GercekVeriyeGecis'
if _GECIS.is_dir() and str(_GECIS) not in sys.path:
    sys.path.insert(0, str(_GECIS))
import gercek_veriye_gec as migration

class RealPolicy(unittest.TestCase):
 def setUp(self):
  self.record={'id':'K010','kurum':'AFAD','baslik':'Bala deprem kaydı','tarih':'2026-10-24','url':'https://deprem.afad.gov.tr/sondepremler#event-1','metin':'Bala Ankara ML 1.4 büyüklüğünde kaydedilmiş sarsıntı bilgisi.'}
  self.approved=gv.onay_damgasi(self.record,'editor','2026-10-24T12:00:00')
 def test_domain_tek_basina_yetmez(self):self.assertFalse(gv.gercek_kayit_mi(self.record))
 def test_onayli_kayit(self):self.assertTrue(gv.gercek_kayit_mi(self.approved))
 def test_sahte_gercek_bayragi_yetmez(self):self.assertFalse(gv.gercek_kayit_mi(dict(self.record,veri_niteligi='gercek')))
 def test_metin_degismisse_yeniden_inceleme(self):self.assertFalse(gv.gercek_kayit_mi(dict(self.approved,metin='Farklı metin')))
 def test_url_degismisse_yeniden_inceleme(self):self.assertFalse(gv.gercek_kayit_mi(dict(self.approved,url='https://www.afad.gov.tr/baska')))
 def test_ornek_onaylanamaz(self):
  with self.assertRaises(ValueError):gv.onay_damgasi(dict(self.record,metin='ÖRNEK VERİ: '+self.record['metin']),'editor')
 def test_alan_adi_ornek(self):
  with self.assertRaises(ValueError):gv.onay_damgasi(dict(self.record,url='https://ornek.example/1'),'editor')
 def test_nested_ornek_aday_reddedilir(self):
  candidate=dict(self.record,veri={'veri_niteligi':'ornek'})
  with self.assertRaises(ValueError):gv.onaya_hazirla(self.record,candidate,'editor')
 def test_yayin_ve_arsiv(self):
  self.assertEqual(gv.sorgu_kaynaklari([self.approved]),[self.approved])
  self.assertEqual(gv.sorgu_kaynaklari([dict(self.approved,yayim_durumu='arsiv')]),[])
  self.assertEqual(gv.sorgu_kaynaklari([dict(self.approved,yerine_gecen='K011')]),[])
 def test_bos_havuz_test_verisine_donmez(self):self.assertEqual(gv.sorgu_kaynaklari([]),[])
 def candidate(self):return dict(self.record,id='abc12345',kaynak_id='K010',durum='onaylandi',onaylayan='editor',onay_zamani='2026-10-24T12:00:00')
 def test_onay_izli_gecis(self):
  migrated,_=gv.adaydan_gecis(self.record,[self.candidate()]);self.assertTrue(gv.gercek_kayit_mi(migrated))
 def test_onay_izi_yoksa_tasinmaz(self):self.assertIsNone(gv.adaydan_gecis(self.record,[])[0])
 def test_farkli_metin_onayi_kabul_edilmez(self):
  self.assertIsNone(gv.adaydan_gecis(self.record,[dict(self.candidate(),metin='Eski metin')])[0])
 def test_acik_belirsiz_tasinmaz(self):
  self.assertIsNone(gv.adaydan_gecis(dict(self.record,veri_niteligi='belirsiz'),[self.candidate()])[0])

class MigrationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name);(self.base/'data').mkdir()
  self.sources=[{'id':'K001','kurum':'Örnek YER TUTUCU','baslik':'Örnek test','tarih':'2026-01-01','url':'https://ornek.example/1','metin':'ÖRNEK VERİ'},
                {'id':'K010','kurum':'AFAD','baslik':'Bala deprem kaydı','tarih':'2026-10-24','url':'https://deprem.afad.gov.tr/sondepremler','metin':'Bala Ankara deprem kaydı ML 1.4.'}]
  candidate=dict(self.sources[1],id='abc12345',kaynak_id='K010',durum='onaylandi',onaylayan='editor',onay_zamani='2026-10-24T12:00:00')
  (self.base/'data'/'sources.json').write_text(json.dumps(self.sources),encoding='utf-8')
  (self.base/'data'/'toplama_adaylari.json').write_text(json.dumps([candidate]),encoding='utf-8')
  samples={
   'app.py':"import dayanak_roller as rr\ndef dogrulayici_getir():\n    return Dogrulayici()\npublic=rr.sorgu_kaynaklari(full_d.kaynaklar)\n# ELLE_KAYIT_EKRANI_KORUNSUN\n",
   'dayanak_roller.py':"def sorgu_kaynaklari(records):\n    return records\n",
   'verifier.py':"KAYNAK_DOSYASI = VERI_DIZINI / 'sources.json'\nclass Engine:\n    def _kur(self,kaynaklar):\n        self.kaynaklar = kaynaklar\n",
   'toplayici.py':"ADAY_DOSYASI = VERI_DIZINI / 'toplama_adaylari.json'\ndef onayla(aday,onaylayan,zaman):\n    kaynaklar=[]\n    yeni={}\n    kaynaklar.append(yeni)\n"}
  for name,text in samples.items():(self.base/name).write_text(text,encoding='utf-8')
 def tearDown(self):self.tmp.cleanup()
 def test_onizleme_hicbir_seyi_yazmaz(self):
  before={p.relative_to(self.base):p.read_bytes() for p in self.base.rglob('*') if p.is_file()}
  rows,_,report,_=migration.prepare(self.base)
  self.assertEqual([r['id'] for r in rows],['K010']);self.assertEqual(len(report['test_isaretli']),1)
  self.assertEqual(before,{p.relative_to(self.base):p.read_bytes() for p in self.base.rglob('*') if p.is_file()})
 def test_uygulama_ve_yedek(self):
  original=(self.base/'data'/'sources.json').read_bytes()
  data=migration.prepare(self.base);backup=migration.apply(self.base,*data)
  self.assertTrue(backup.is_dir())
  self.assertEqual((self.base/'data'/'sources.json').read_bytes(),original)
  rows=json.loads((self.base/'data'/'sources_gercek.json').read_text(encoding='utf-8'))
  self.assertEqual([r['id'] for r in rows],['K010'])
  self.assertIn('ELLE_KAYIT_EKRANI_KORUNSUN',(self.base/'app.py').read_text(encoding='utf-8'))
 def test_ikinci_gecis_arsivi_yeniden_yayinlamaz(self):
  data=migration.prepare(self.base);migration.apply(self.base,*data)
  path=self.base/'data'/'sources_gercek.json';rows=json.loads(path.read_text(encoding='utf-8'));rows[0]['yayim_durumu']='arsiv';path.write_text(json.dumps(rows),encoding='utf-8')
  rows,_,_,_=migration.prepare(self.base);self.assertEqual(rows[0]['yayim_durumu'],'arsiv')
 def test_kod_yamasi_tekrarlanabilir(self):
  _,_,_,changes=migration.prepare(self.base)
  for name,text in changes.items():self.assertEqual(migration.patch_code(name,text),text)
 def test_yazim_hatasinda_geri_alir(self):
  data=migration.prepare(self.base)
  before=(self.base/'app.py').read_bytes()
  real_replace=migration.os.replace;calls=[]
  def fail_once(a,b):
   calls.append(1)
   if len(calls)==2:raise OSError('Test yazma hatası')
   return real_replace(a,b)
  with patch.object(migration.os,'replace',side_effect=fail_once):
   with self.assertRaises(OSError):migration.apply(self.base,*data)
  self.assertEqual((self.base/'app.py').read_bytes(),before)
if __name__=='__main__':unittest.main()
