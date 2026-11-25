"""Panel akışı testleri; Streamlit/tarayıcı veya gerçek dosya onayı çalıştırılmaz."""
import ast
import json
import tempfile
import types
import unittest
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

class Rerun(BaseException):
    pass

class FakeUI:

    def __init__(self, approve=False, reject=False, consent=False):
        self.session_state = {}
        self.errors = []
        self.approve, self.reject, self.consent = (approve, reject, consent)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def expander(self, *a, **k):
        return self

    def spinner(self, *a, **k):
        return self

    def form(self, *a, **k):
        return self

    def columns(self, *a, **k):
        return [self, self]

    def selectbox(self, label, options, **kwargs):
        return options[0]

    def button(self, *a, **k):
        return False

    def text_input(self, *a, **k):
        return 'Test Editörü'

    def date_input(self, *a, **k):
        return date(2026, 10, 24)

    def checkbox(self, label, **kwargs):
        return self.reject if label.startswith('Alternatif') else self.consent

    def form_submit_button(self, label, **kwargs):
        return self.approve if 'onayla' in label else self.reject

    def rerun(self):
        raise Rerun()

    def error(self, message, *a, **k):
        self.errors.append(str(message))

    def __getattr__(self, name):
        return lambda *a, **k: None

class PanelTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.candidate = {'id': 'ab12cd34', 'durum': 'aday', 'kurum': 'Test', 'baslik': 'Örnek aday', 'tarih': '2026-10-24', 'metin': 'Test metni', 'url': 'https://www.afad.gov.tr/ornek'}
        self.calls = []
        self.olaylar = []  # denetim kayıtları (olay_yaz)
        self.tp = types.ModuleType('toplayici')
        self.tp.IZLENEN_DOSYA = self.base / 'izlenen_kaynaklar.json'
        self.tp.ADAY_DOSYASI = self.base / 'toplama_adaylari.json'
        self.tp.yukle = lambda: [dict(self.candidate)]
        self.tp.onayla = lambda i, n, **kw: self.calls.append(('onayla', i, n, kw)) or {'kaynak_id': 'K008'}
        self.tp.reddet = lambda i: self.calls.append(('reddet', i))
        self.d = types.SimpleNamespace(kaynaklar=[], yenile=lambda **kw: None)

    def tearDown(self):
        self.tmp.cleanup()

    def panel(self, ui):
        tree = ast.parse((Path(__file__).parent / 'app.py').read_text(encoding='utf-8'))
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('aday_parmak_izi', 'kaynak_paneli')]
        ns = {'st': ui, 'json': json, 'datetime': datetime, 'date': date, 'urlparse': urlparse, 'yonetici_gerekli': lambda: 'Test Editörü',
              'olay_yaz': lambda eylem, hedef: self.olaylar.append((eylem, hedef))}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'panel', 'exec'), ns)
        with patch.dict('sys.modules', {'toplayici': self.tp}):
            ns['kaynak_paneli'](self.d)

    def test_acilis_yazmaz(self):
        self.panel(FakeUI())
        self.assertEqual(self.calls, [])
        self.assertEqual(self.olaylar, [])

    def test_onaysiz_onay_yazmaz(self):
        self.panel(FakeUI(approve=True, consent=False))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.olaylar, [])

    def test_onay_denetim_kaydi_yazar(self):
        with self.assertRaises(Rerun):
            self.panel(FakeUI(approve=True, consent=True))
        self.assertEqual(self.olaylar, [('aday_onayla', 'ab12cd34')])

    def test_onay_hata_verirse_rerun_ve_denetim_kaydi_olmaz(self):
        """Onay politika nedeniyle reddedilirse (ör. örnek aday) başarı kaydı yazılmaz, ekranda hata gösterilir."""
        def reddeden(i, n, **kw):
            raise ValueError('Sentetik/örnek aday gerçek havuza onaylanamaz.')
        self.tp.onayla = reddeden
        ui = FakeUI(approve=True, consent=True)
        self.panel(ui)  # Rerun fırlatılmamalı
        self.assertEqual(self.olaylar, [])
        self.assertTrue(any('İşlem tamamlanamadı' in e for e in ui.errors))

    def test_listeden_secilen_gercek_id_onaylanir(self):
        with self.assertRaises(Rerun):
            self.panel(FakeUI(approve=True, consent=True))
        self.assertEqual(self.calls[0][0:3], ('onayla', 'ab12cd34', 'Test Editörü'))

    def test_ret_gercek_id_ile_cagrilir(self):
        with self.assertRaises(Rerun):
            self.panel(FakeUI(reject=True))
        self.assertEqual(self.calls, [('reddet', 'ab12cd34')])
        self.assertEqual(self.olaylar, [('aday_reddet', 'ab12cd34')])

    def test_aday_yokken_yazmaz(self):
        self.tp.yukle = lambda: []
        self.panel(FakeUI(approve=True, consent=True))
        self.assertEqual(self.calls, [])

    def test_tarihsiz_aday_tarih_onayi_ister(self):
        self.candidate['tarih'] = None
        with self.assertRaises(Rerun):
            self.panel(FakeUI(approve=True, consent=True))
        self.assertEqual(self.calls[0][3], {'tarih': '2026-10-24'})
if __name__ == '__main__':
    unittest.main()
