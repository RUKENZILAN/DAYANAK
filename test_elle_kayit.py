"""Elle kayıt ve yönetim geçişi regresyonları. Gerçek ağ/tarayıcı testi değildir.

Politika (gerçek veri modu): elle girilen kaynak yalnızca `veri_niteligi='gercek'` ise ADAY olabilir; örnek, sentetik ya da
belirsiz nitelikli kayıt reddedilir ve hiçbir dosyaya yazılmaz. Aday kendiliğinden onaylanmaz (onay ayrı, insan incelemeli bir adım).
Uygulama yapısına ilişkin denetimler dize aramasıyla değil AST ile yapılır; böylece tırnak/boşluk biçimi değişince kırılmazlar.
"""
import ast
import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import dayanak_kayit as m

MENU = ["İddia karşılaştır", "Kaynaklarda ara", "Yönetim"]


def app_agaci():
    return ast.parse((Path(__file__).parent / 'app.py').read_text(encoding='utf-8'))


def yonetim_blogu(tree):
    """Modül düzeyindeki `if page=="Yönetim":` bloğu (tek olmalı)."""
    bloklar = [n for n in tree.body if isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
               and isinstance(n.test.left, ast.Name) and n.test.left.id == 'page'
               and [getattr(c, 'value', None) for c in n.test.comparators] == ['Yönetim']]
    assert len(bloklar) == 1, 'Yönetim bloğu tek olmalı'
    return bloklar[0]


class ManualTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'adaylar.json'
        self.rows, self.writes, self.sources = [], [], []
        self.tp = types.ModuleType('toplayici')
        self.tp.ADAY_DOSYASI = self.path
        self.tp.KAYNAK_DOSYASI = self.path.parent / 'sources.json'
        self.tp.yukle = lambda p: list(self.rows)
        self.tp.kaynaklari_yukle = lambda p: list(self.sources)
        self.tp.simdi = lambda: '2026-10-24T22:16:00'
        self.tp.metin_ozeti = lambda s: hashlib.sha256(' '.join(s.split()).encode()).hexdigest()[:16]

        def save(rows, p):
            self.writes.append(rows)
            self.rows = list(rows)
        self.tp.kaydet = save
        self.tp.onayla = lambda *a, **k: self.fail('Aday oluşturmak kaynak onayı yapmamalı')

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, **kwargs):
        args = dict(kurum='Örnek Kurum', baslik='Gerçek sayfadan açıklama başlığı', url='https://www.afad.gov.tr/ornek',
                    metin='Kurum sayfasından aktarılmış açıklama metninin tamamı bu alanda tutulmaktadır.',
                    tarih='2026-10-24', veri_niteligi='gercek', yetki_kontrolu=lambda: 'editor')
        args.update(kwargs)
        with patch.dict(sys.modules, {'toplayici': self.tp}):
            return m.aday_ekle(**args)

    # ------------------------------------------------------------------ kayıt davranışı
    def test_yetkisiz_yazilmaz(self):
        def deny():
            raise PermissionError('giriş gerekli')
        with self.assertRaises(PermissionError):
            self.add(yetki_kontrolu=deny)
        self.assertEqual(self.writes, [])

    def test_yalniz_aday_olusturulur(self):
        row = self.add()
        self.assertEqual(row['durum'], 'aday')
        self.assertNotIn('kaynak_id', row)
        self.assertEqual(row['provenans']['giren_hesap'], 'editor')
        self.assertFalse(row['provenans']['url_otomatik_okundu'])

    def test_gercek_nitelik_aday_kaydina_islenir(self):
        row = self.add()
        self.assertEqual(row['veri']['veri_niteligi'], 'gercek')
        self.assertIn('veri_niteligi_gercek', row['editor_kontrol'])
        self.assertEqual(len(self.writes), 1)

    def test_tekrar_aday_yok(self):
        self.add()
        with self.assertRaises(ValueError):
            self.add()
        self.assertEqual(len(self.writes), 1)

    def test_havuzdaki_metin_tekrar_yok(self):
        row = self.add()
        self.rows, self.writes, self.sources = [], [], [dict(row, id='K010')]
        with self.assertRaises(ValueError):
            self.add()
        self.assertEqual(self.writes, [])

    def test_guncelleme_isaretlenir(self):
        self.sources = [{'id': 'K010', 'url': 'https://www.afad.gov.tr/ornek', 'metin': 'Eski metin'}]
        row = self.add()
        self.assertTrue(row['guncelleme_adayi'])
        self.assertEqual(row['onceki_kaynak_id'], 'K010')

    def test_gecersiz_url(self):
        for url in ['javascript:alert(1)', 'file:///data/sources.json', 'https://user:pass@site.org/x', 'http://127.0.0.1/x']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.add(url=url)

    def test_gecersiz_tarih(self):
        with self.assertRaises(ValueError):
            self.add(tarih='2026-02-31')

    def test_uzun_metin_sessizce_kisaltilmaz(self):
        with self.assertRaises(ValueError):
            self.add(metin='a' * 6001)

    def test_son_yetki_kontrolu_yazmadan_once(self):
        calls = []

        def auth():
            calls.append(1)
            if len(calls) > 1:
                raise PermissionError('oturum bitti')
            return 'editor'
        with self.assertRaises(PermissionError):
            self.add(yetki_kontrolu=auth)
        self.assertEqual(self.writes, [])

    # ------------------------------------------------------------------ gerçek veri politikası
    def test_gercek_olmayan_nitelik_reddedilir_ve_hicbir_sey_yazilmaz(self):
        """Eskiden örnek nitelik korunarak aday olabiliyordu; artık reddedilir (politika)."""
        for nitelik in ('ornek', 'sentetik', 'belirsiz', '', None):
            with self.subTest(nitelik=nitelik), self.assertRaisesRegex(ValueError, 'gerçek kaynak'):
                self.add(veri_niteligi=nitelik)
        self.assertEqual(self.writes, [])
        self.assertEqual(self.rows, [])

    def test_yetkisiz_kullanici_icin_yetki_hatasi_nitelik_hatasindan_once_gelir(self):
        def deny():
            raise PermissionError('giriş gerekli')
        with self.assertRaises(PermissionError):
            self.add(veri_niteligi='ornek', yetki_kontrolu=deny)
        self.assertEqual(self.writes, [])

    def test_elle_kayit_hicbir_zaman_onaylamaz(self):
        # tp.onayla çağrılırsa setUp'taki sahte self.fail(...) çalışır; gerçek niteliklilerde de örnekte de çağrılmamalı
        self.add()
        with self.assertRaises(ValueError):
            self.add(veri_niteligi='ornek', url='https://www.afad.gov.tr/baska')

    # ------------------------------------------------------------------ uygulama yapısı (AST)
    def test_elle_kayit_islevi_yetki_ister(self):
        fn = next(n for n in app_agaci().body if isinstance(n, ast.FunctionDef) and n.name == 'elle_ekle')

        def deny():
            raise PermissionError('denied')
        ns = {'yonetici_gerekli': deny}  # başka ad tanımlı değil: kapıdan önce başka bir şey çalışırsa NameError olur
        exec(compile(ast.Module(body=[fn], type_ignores=[]), 'app', 'exec'), ns)
        with self.assertRaises(PermissionError):
            ns['elle_ekle'](None)

    def test_sabit_menu(self):
        radyolar = [n for n in ast.walk(app_agaci()) if isinstance(n, ast.Call) and getattr(n.func, 'attr', '') == 'radio']
        secenekler = [[e.value for e in c.args[1].elts] for c in radyolar if len(c.args) > 1 and isinstance(c.args[1], ast.List)]
        self.assertIn(MENU, secenekler)

    def test_kullanici_motoru_yalniz_suzulmus_havuzdan_kurulur(self):
        """Anonim sorgu motoru, yönetici envanterinden değil süzülmüş (`sorgu_kaynaklari`) ortak havuzdan kurulur."""
        atamalar = {t.id: n.value for n in app_agaci().body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        public, d = atamalar['public'], atamalar['d']
        self.assertTrue(isinstance(public, ast.Call) and public.func.attr == 'sorgu_kaynaklari')
        self.assertEqual(ast.unparse(public.args[0]), 'full_d.kaynaklar')
        self.assertTrue(isinstance(d, ast.Call) and d.func.id == 'kullanici_motoru')
        self.assertTrue(ast.unparse(d.args[0]).startswith('json.dumps(public'))

    def test_elle_kayit_sekmesi_yonetim_kapisinin_arkasinda_ve_ekran_sorguya_dusmez(self):
        blok = yonetim_blogu(app_agaci())
        ilk = blok.body[0]
        self.assertTrue(isinstance(ilk, ast.Expr) and ast.unparse(ilk.value) == 'yonetici_gerekli()')
        cagrilar = [ast.unparse(n.value) for n in ast.walk(blok) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)]
        self.assertIn('elle_ekle(full_d)', cagrilar)
        self.assertGreater(cagrilar.index('elle_ekle(full_d)'), cagrilar.index('yonetici_gerekli()'))
        self.assertEqual(ast.unparse(blok.body[-1]), 'st.stop()')  # yönetim ekranı, sorgu ekranına düşmez


if __name__ == '__main__':
    unittest.main()
