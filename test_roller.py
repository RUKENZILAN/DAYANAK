"""Kimlik, havuz filtresi ve işlem kapısı testleri; gerçek tarayıcı testi değildir."""
import ast
from pathlib import Path
import unittest
from unittest.mock import patch
import dayanak_roller as rr

class Roller(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.account=rr.parola_kaydi('editor','Guvenli-Test-Parolasi-2026')
    def test_dogru_parola(self):self.assertTrue(rr.parola_dogrula(self.account,'editor','Guvenli-Test-Parolasi-2026'))
    def test_yanlis_parola(self):self.assertFalse(rr.parola_dogrula(self.account,'editor','yanlis'))
    def test_yanlis_kullanici(self):self.assertFalse(rr.parola_dogrula(self.account,'baska','Guvenli-Test-Parolasi-2026'))
    def test_duz_parola_saklanmaz(self):self.assertNotIn('Guvenli-Test-Parolasi-2026',str(self.account))
    def test_kisa_parola_reddedilir(self):
        with self.assertRaises(ValueError):rr.parola_kaydi('editor','123')
    def test_oturum_yokken_izin_yok(self):self.assertFalse(rr.oturum_gecerli({},self.account,now=1000))
    def test_oturum_suresi(self):
        state={};rr.oturum_ac(state,self.account,now=1000)
        self.assertTrue(rr.oturum_gecerli(state,self.account,now=1001))
        self.assertFalse(rr.oturum_gecerli(state,self.account,now=2800))
    def test_hesap_degisimi_oturumu_kapatir(self):
        state={};rr.oturum_ac(state,self.account,now=1000)
        other=dict(self.account,digest='00'*32)
        self.assertFalse(rr.oturum_gecerli(state,other,now=1001))
    def test_cikis(self):
        state={};rr.oturum_ac(state,self.account)
        rr.kapat(state);self.assertNotIn('dayanak_admin_session',state)
    def test_hesap_yokken_kapali(self):
        with patch.object(rr,'hesap_oku',return_value=None):
            with self.assertRaises(PermissionError):rr.yonetici_zorunlu({})
    def test_ornek_gercek_ayrimi(self):
        rows=[{'id':'K001','url':'https://ornek.example/1','metin':'ÖRNEK VERİ'},
              {'id':'K010','url':'https://deprem.afad.gov.tr/sondepremler','metin':'Deprem kaydı'},
              {'id':'K009','url':'http://www.koeri.boun.edu.tr/scripts/lst9.asp','metin':'Kandilli kaydı'},
              {'id':'X1','url':'https://bilinmeyen.org/1','metin':'Kaynak'}]
        self.assertEqual([k['id'] for k in rr.kullanici_kaynaklari(rows)],['K010','K009'])
    def test_arsiv_ve_eskimis_dislanir(self):
        base={'url':'https://www.afad.gov.tr/test','metin':'Kaynak'}
        rows=[dict(base,id='a',yayim_durumu='arsiv'),dict(base,id='b',yerine_gecen='c'),dict(base,id='c')]
        self.assertEqual([k['id'] for k in rr.kullanici_kaynaklari(rows)],['c'])
    def test_belirsiz_kaydi_yayinlamaz(self):
        self.assertEqual(rr.kullanici_kaynaklari([{'url':'https://www.afad.gov.tr/x','veri_niteligi':'belirsiz'}]),[])
    def test_ornek_gercek_bayragiyla_gecmez(self):
        row={'url':'https://ornek.example/1','veri_niteligi':'gercek'}
        self.assertEqual(rr.kaynak_sinifi(row),'ornek')
    def test_yonetim_sayfasi_kapisi_ilk_ifade_ve_sekmelerden_once(self):
        """`if page=="Yönetim":` bloğunun İLK ifadesi yonetici_gerekli() olmalı; sekmeler (envanter, izleme) bu kapının arkasında."""
        tree=ast.parse((Path(__file__).parent/'app.py').read_text(encoding='utf-8'))
        blok=[n for n in tree.body if isinstance(n,ast.If) and isinstance(n.test,ast.Compare)
              and isinstance(n.test.left,ast.Name) and n.test.left.id=='page'
              and [getattr(c,'value',None) for c in n.test.comparators]==['Yönetim']]
        self.assertEqual(len(blok),1)
        ilk=blok[0].body[0]
        self.assertTrue(isinstance(ilk,ast.Expr) and isinstance(ilk.value,ast.Call) and ilk.value.func.id=='yonetici_gerekli')
        # Sekmeler kapıdan SONRA açılır
        tabs=[n.lineno for n in ast.walk(blok[0]) if isinstance(n,ast.Call) and getattr(n.func,'attr','')=='tabs']
        self.assertTrue(tabs and min(tabs)>ilk.lineno)
    def test_oturumsuz_yonetici_gerekli_durdurur(self):
        """Uygulamadaki `yonetici_gerekli`: oturum yoksa hata gösterip st.stop() çağırır; işlemin devamı çalışmaz."""
        tree=ast.parse((Path(__file__).parent/'app.py').read_text(encoding='utf-8'))
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='yonetici_gerekli')
        olaylar=[]
        class UI:
            session_state={}
            def error(self,m):olaylar.append(('error',m))
            def stop(self):olaylar.append(('stop',));raise SystemExit
        scope={'st':UI(),'rr':rr}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'app','exec'),scope)
        with patch.object(rr,'hesap_oku',return_value=self.account),self.assertRaises(SystemExit):scope['yonetici_gerekli']()
        self.assertEqual([o[0] for o in olaylar],['error','stop'])
    def test_panel_dogrudan_cagrida_yetki_ister(self):
        tree=ast.parse((Path(__file__).parent/'app.py').read_text(encoding='utf-8'))
        names=['kaynak_paneli','elle_ekle']
        for name in names:
            fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
            calls=[]
            def deny():
                calls.append('checked');raise PermissionError('deny')
            scope={'yonetici_gerekli':deny}
            exec(compile(ast.Module(body=[fn],type_ignores=[]),'app','exec'),scope)
            with self.assertRaises(PermissionError):scope[name](None)
            self.assertEqual(calls,['checked'])

if __name__=='__main__':unittest.main()
