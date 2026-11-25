"""DAYANAK gerçek kaynak yayın politikası. Ağ isteği veya otomatik doğruluk iddiası yok."""
import hashlib
import json
import re
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

REAL_FILE='sources_gercek.json'

def metin_imzasi(text):
    return hashlib.sha256(str(text).encode('utf-8')).hexdigest()

def url_gecerli(url):
    try:
        p=urlsplit(str(url))
        return p.scheme in ('http','https') and bool(p.hostname) and not p.username and not p.password
    except ValueError:return False

def ornek_isaretleri(record):
    flags=[]
    nested=record.get('veri') if isinstance(record.get('veri'),dict) else {}
    if record.get('veri_niteligi') in ('ornek','sentetik','demo') or nested.get('veri_niteligi') in ('ornek','sentetik','demo') or record.get('demo') is True:
        flags.append('ornek_etiketi')
    text=(str(record.get('kurum',''))+' '+str(record.get('baslik',''))+' '+str(record.get('metin','')))
    text=text.replace('I','ı').replace('İ','i').lower()
    if re.search(r'yer tutucu|örnek veri|sentetik test|sentetik veri',text):flags.append('ornek_metin_isareti')
    try:host=(urlsplit(str(record.get('url',''))).hostname or '').lower()
    except ValueError:host=''
    if host.endswith(('.example','.invalid','.test')) or any(host==h or host.endswith('.'+h) for h in ('example.com','example.org','example.net')):
        flags.append('ornek_alan_adi')
    return flags

def temel_sorunlar(record):
    errors=[]
    for key in ('kurum','baslik','metin'):
        if not isinstance(record.get(key),str) or not record[key].strip():errors.append(key+'_eksik')
    if not url_gecerli(record.get('url')):errors.append('gecersiz_kaynak_url')
    try:date.fromisoformat(record.get('tarih',''))
    except (TypeError,ValueError):errors.append('gecersiz_yayim_tarihi')
    return errors+ornek_isaretleri(record)

def onay_damgasi(record,actor,zaman=None):
    errors=temel_sorunlar(record)
    if errors:raise ValueError('Gerçek kaynak havuzuna alınamaz: '+', '.join(errors))
    if not str(actor).strip():raise ValueError('İnceleyen hesabı/adı gerekli.')
    result=dict(record)
    result['veri_niteligi']='gercek'
    result['kaynak_incelemesi']={'durum':'onaylandi','inceleyen':str(actor).strip(),
        'zaman':zaman or datetime.now(timezone.utc).isoformat(),
        'kaynak_url':record['url'],'metin_sha256':metin_imzasi(record['metin']),
        'aciklama':'Kaynak/metin insan incelemesiyle havuza kabul edildi; olayın mutlak doğruluğu garantisi değildir.'}
    return result

def onaya_hazirla(record,aday,actor,zaman=None):
    if ornek_isaretleri(aday):raise ValueError('Sentetik/örnek aday gerçek havuza onaylanamaz.')
    if aday.get('url')!=record.get('url') or aday.get('metin')!=record.get('metin'):
        raise ValueError('Aday ile yayımlanacak kaynak metni/bağlantısı eşleşmiyor.')
    return onay_damgasi(record,actor,zaman)

def gercek_kayit_mi(record):
    if temel_sorunlar(record) or record.get('veri_niteligi')!='gercek':return False
    review=record.get('kaynak_incelemesi') or {}
    return isinstance(review,dict) and review.get('durum')=='onaylandi' and bool(review.get('inceleyen')) and bool(review.get('zaman')) and review.get('kaynak_url')==record.get('url') and review.get('metin_sha256')==metin_imzasi(record.get('metin',''))

def sorgu_kaynaklari(records):
    return [r for r in records if gercek_kayit_mi(r) and
            r.get('yayim_durumu','yayinda')=='yayinda' and not r.get('yerine_gecen')]

def adaydan_gecis(record,candidates):
    """Eski kaydı yalnız aynı metin/URL için insan onay izi varsa taşımaya hazırla."""
    if record.get('veri_niteligi')=='belirsiz':return None,'veri_niteligi_acikca_belirsiz'
    if temel_sorunlar(record):return None,';'.join(temel_sorunlar(record))
    if gercek_kayit_mi(record):return dict(record),'mevcut_dogrulanmis_kayit'
    matches=[a for a in candidates if a.get('kaynak_id')==record.get('id') and a.get('durum')=='onaylandi' and
        a.get('url')==record.get('url') and a.get('metin')==record.get('metin') and
        a.get('onaylayan') and a.get('onay_zamani') and not ornek_isaretleri(a)]
    if not matches:return None,'ayni_metin_url_icin_insan_onay_izi_yok'
    a=matches[-1]
    return onay_damgasi(record,a['onaylayan'],a['onay_zamani']),'eski_aday_onayi_eslestirildi'
