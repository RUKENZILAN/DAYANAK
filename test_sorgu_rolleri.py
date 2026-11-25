"""Ortak yayın havuzu ve girişten bağımsız sorgu akışı regresyonları.
Sahte Streamlit ile çalışır; canlı model/tarayıcı testi değildir.

Politika (gerçek veri modu): sorguya YALNIZCA insan incelemesinden geçmiş, metin karması tutarlı, yayında ve
yerine geçilmemiş gerçek kayıtlar girer (`gercek_veri.sorgu_kaynaklari`). Örnek/sentetik, belirsiz, imzasız ve
sonradan değiştirilmiş kayıtlar girmez; `.gov.tr` gibi bir alan adı kaydı tek başına gerçek yapmaz.
"""
import json
import sys
import types
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import dayanak_roller as rr
from gercek_veri import onay_damgasi


def _kayit(id, kurum, baslik, url, metin, **ek):
    return {'id': id, 'kurum': kurum, 'baslik': baslik, 'tarih': '2026-10-24', 'url': url, 'metin': metin, **ek}


def _onayli(**kw):
    """İnsan incelemesi damgalı, metin karması tutarlı gerçek kayıt."""
    return onay_damgasi(_kayit(**kw), 'Test Editörü', '2026-10-24T10:00:00')


_K009 = _onayli(id='K009', kurum='Boğaziçi Üniversitesi KRDAE BDTİM', baslik='Kandilli deprem kaydı · BEGRE-DOGANSEHIR (MALATYA)',
                url='http://www.koeri.boun.edu.tr/scripts/lst9.asp#dayanak-event-9',
                metin='2026.10.24 05:19:13  38.0392  37.7110  6.1  -.-  1.0  -.-  BEGRE-DOGANSEHIR (MALATYA)')
_K010 = _onayli(id='K010', kurum='AFAD', baslik='Deprem kaydı · Bala (Ankara) · ML 1.4',
                url='https://deprem.afad.gov.tr/sondepremler#dayanak-event-10',
                metin='2026-10-24 13:26:53 | 39.5 | 33.1 | 7.0 | ML | 1.4 | Bala (Ankara)')
_KURCALANMIS = dict(_onayli(id='X5', kurum='AFAD', baslik='Sonradan değiştirilen kayıt',
                            url='https://www.afad.gov.tr/x5', metin='İncelenen özgün metin'))
_KURCALANMIS['metin'] += ' (onaydan sonra değiştirildi)'

ROWS = [
    _K009,
    _K010,
    _kayit('K005', 'Örnek Kurum YER TUTUCU', 'Planlı elektrik kesintisi', 'https://ornek.example/5', 'ÖRNEK VERİ: elektrik kesintisi'),
    _kayit('X1', 'Başka Kurum', 'Diğer kayıt', 'https://example-organization.org/1', 'Açıklama', veri_niteligi='belirsiz'),
    {**_onayli(id='X2', kurum='AFAD', baslik='Arşivlenmiş kayıt', url='https://www.afad.gov.tr/arsiv', metin='Arşiv metni'),
     'yayim_durumu': 'arsiv'},
    {**_onayli(id='X3', kurum='AFAD', baslik='Eskimiş kayıt', url='https://www.afad.gov.tr/eski', metin='Eski metin'),
     'yerine_gecen': 'K010'},
    _kayit('X4', 'AFAD', 'İmzasız ama .gov.tr', 'https://www.afad.gov.tr/duyuru', 'İnsan incelemesi olmayan metin'),
    _KURCALANMIS,
]


class Stop(BaseException):
    pass


class FakeUI(types.ModuleType):
    def __init__(self, state=None, page='İddia karşılaştır'):
        super().__init__('streamlit')
        self.session_state = {} if state is None else state
        self.sidebar = self
        self.page = page
        self.captions, self.titles, self.metrics, self.called = [], [], [], []
        self.stopped = False

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cache_resource(self, fn): return fn
    def radio(self, *a, **kw): return self.page
    def checkbox(self, *a, **kw): return False
    def button(self, *a, **kw): return False
    def text_area(self, *a, **kw): return ''
    def text_input(self, *a, **kw): return ''
    def date_input(self, *a, **kw): return kw.get('value', date.today())
    def selectbox(self, label, options, **kw): return options[0]
    def form_submit_button(self, *a, **kw): return False
    def form(self, *a, **kw): return self
    def expander(self, *a, **kw): return self

    def stop(self):
        self.stopped = True
        raise Stop()

    def caption(self, msg, *a, **kw): self.captions.append(str(msg))
    def title(self, msg, *a, **kw): self.titles.append(str(msg))
    def metric(self, label, value, *a, **kw): self.metrics.append((label, value))

    def __getattr__(self, name):
        self.called.append(name)
        return lambda *a, **kw: None


class Engine:
    def __init__(self, kaynaklar=None):
        self.kaynaklar = list(ROWS if kaynaklar is None else kaynaklar)

    def yenile(self, *a, **kw): return False


def ids(rows):
    return [k['id'] for k in rows]


class SorguRolleri(unittest.TestCase):
    def test_ortak_havuz_yalniz_onayli_gercek_kayitlar(self):
        self.assertEqual(ids(rr.sorgu_kaynaklari(ROWS)), ['K009', 'K010'])

    def test_ornek_belirsiz_imzasiz_ve_kurcalanmis_kayit_girmez(self):
        sorgu = ids(rr.sorgu_kaynaklari(ROWS))
        for dislanan in ('K005', 'X1', 'X4', 'X5'):
            self.assertNotIn(dislanan, sorgu, dislanan)

    def test_arsiv_ve_eskimis_dislanir(self):
        sorgu = ids(rr.sorgu_kaynaklari(ROWS))
        self.assertNotIn('X2', sorgu)
        self.assertNotIn('X3', sorgu)
        # Pozitif kontrol: dışlama gerçekten yayım durumu / yerine geçme yüzündendir (kayıtlar başka açıdan geçerli).
        x2 = next(r for r in ROWS if r['id'] == 'X2')
        x3 = next(r for r in ROWS if r['id'] == 'X3')
        self.assertEqual(ids(rr.sorgu_kaynaklari([dict(x2, yayim_durumu='yayinda')])), ['X2'])
        self.assertEqual(ids(rr.sorgu_kaynaklari([{k: v for k, v in x3.items() if k != 'yerine_gecen'}])), ['X3'])

    def test_girdi_degisiklik_yok(self):
        before = json.dumps(ROWS, sort_keys=True)
        rr.sorgu_kaynaklari(ROWS)
        self.assertEqual(before, json.dumps(ROWS, sort_keys=True))

    def test_eski_siniflandirma_filtresi_sorgu_filtresinden_genistir(self):
        """`kullanici_kaynaklari` alan adı/etiket sınıflandırmasıdır; insan incelemesi ve metin karmasına bakmaz.
        Sorguya giren havuz her zaman bunun alt kümesidir; imzasız (X4) ve kurcalanmış (X5) kayıt yalnızca eski filtreden geçer."""
        eski, sorgu = ids(rr.kullanici_kaynaklari(ROWS)), ids(rr.sorgu_kaynaklari(ROWS))
        self.assertEqual(eski, ['K009', 'K010', 'X4', 'X5'])
        self.assertTrue(set(sorgu) <= set(eski))
        self.assertEqual(sorted(set(eski) - set(sorgu)), ['X4', 'X5'])

    def test_bos_havuz(self):
        self.assertEqual(rr.sorgu_kaynaklari([]), [])

    def render(self, logged=False, page='İddia karşılaştır'):
        account = {'username': 'editor', 'digest': '00' * 32, 'salt': '11' * 16, 'scheme': 'scrypt-v1'}
        state = {}
        if logged:
            rr.oturum_ac(state, account)
        ui = FakeUI(state, page)
        v = types.ModuleType('verifier')
        v.Dogrulayici = Engine
        v.model_bilgisi = lambda: ('ollama', 'test')
        for name in ['NEDEN_AYRINTI', 'NEDEN_HAVUZDA_YOK', 'NEDEN_TEKNIK', 'NEDEN_TUTARSIZ']:
            setattr(v, name, name)
        v.kaynaklari_yukle = lambda *a: [dict(r) for r in ROWS]
        v.KAYNAK_DOSYASI = Path('unused.json')
        k = types.ModuleType('kapsam')
        for name in ['ayni_olay_kaynaklari', 'farklilik_nedenleri', 'karsilastirma_satirlari', 'zaman_bilgisi']:
            setattr(k, name, lambda *a: [])
        scope = {'__name__': 'app_test'}
        modules = {'streamlit': ui, 'verifier': v, 'kapsam': k, 'izle': types.ModuleType('izle')}
        with patch.dict(sys.modules, modules), patch.object(rr, 'hesap_oku', return_value=account):
            try:
                exec(compile((Path(__file__).parent / 'app.py').read_text(encoding='utf-8'), 'app.py', 'exec'), scope)
            except Stop:
                pass
        return scope, ui

    def test_anonim_sorgu_ekrani_yalniz_gercek_kayitlari_kullanir(self):
        scope, ui = self.render(False)
        self.assertEqual(ids(scope['d'].kaynaklar), ['K009', 'K010'])

    def test_giris_havuzu_degistirmez(self):
        anon, _ = self.render(False)
        admin, _ = self.render(True)
        self.assertEqual(anon['d'].kaynaklar, admin['d'].kaynaklar)

    def test_ekran_gercek_kaynak_sayisini_ve_sentetik_uyarisini_gosterir(self):
        _, ui = self.render(False)
        self.assertIn(('Yayındaki gerçek kaynak', 2), ui.metrics)
        self.assertTrue(any('Sentetik/test kayıtları veya yedek havuz kullanılmaz' in c for c in ui.captions))

    def test_arama_da_anonim_acilir(self):
        scope, _ = self.render(False, 'Kaynaklarda ara')
        self.assertEqual(ids(scope['d'].kaynaklar), ['K009', 'K010'])

    def test_anonim_yonetim_ekrani_giris_ister_ve_yonetim_icerigi_acilmaz(self):
        scope, ui = self.render(False, 'Yönetim')
        self.assertTrue(ui.stopped)
        self.assertIn('Yönetici girişi', ui.titles)
        self.assertNotIn('tabs', ui.called)  # kaynak paneli, elle kayıt, envanter ve izleme sekmeleri açılmadı


if __name__ == '__main__':
    unittest.main()
