"""Elle kaynak kaydı -> insan incelemesini bekleyen aday. Ağ isteği yapmaz."""
import hashlib
import ipaddress
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path
from datetime import date

def dogrula(kurum,baslik,url,metin,tarih):
    kurum,baslik,metin=kurum.strip(),baslik.strip(),metin.strip()
    if len(kurum)<2 or len(baslik)<5:raise ValueError('Kurum ve açıklayıcı başlık zorunludur.')
    if len(kurum)>200 or len(baslik)>500:raise ValueError('Kurum veya başlık çok uzun.')
    p=urlsplit(url.strip())
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:
        raise ValueError('Geçerli bir http/https kaynak bağlantısı girin; kullanıcı/parola içeren URL kullanmayın.')
    try:
        if p.port not in (None,80,443):raise ValueError('Standart dışı bağlantı portu kabul edilmez.')
        private=not ipaddress.ip_address(p.hostname).is_global
    except ValueError as exc:
        if 'portu' in str(exc) or 'Port' in str(exc):raise
        private=False
    if private or p.hostname.lower() in ('localhost','localhost.localdomain') or p.hostname.lower().endswith('.local'):
        raise ValueError('Özgün kaynak bağlantısı yerel ağ adresi olamaz.')
    if not 40<=len(metin)<=6000:raise ValueError('Kaynak metni 40–6000 karakter olmalı. Metin sessizce kısaltılmaz.')
    gun=tarih.isoformat() if isinstance(tarih,date) else str(tarih)
    try:date.fromisoformat(gun)
    except ValueError:raise ValueError('Doğrulanmış yayım tarihi YYYY-AA-GG biçiminde olmalı.')
    return {'kurum':kurum,'baslik':baslik,'url':urlunsplit((p.scheme,p.netloc,p.path,p.query,'')),
            'metin':metin,'tarih':gun}

def aday_ekle(kurum,baslik,url,metin,tarih,veri_niteligi,yetki_kontrolu,aday_yolu=None,kaynak_yolu=None):
    # Uygulama yetki denetimi, dosya okumadan ve yazmadan önce yapılır.
    actor=yetki_kontrolu()
    if not actor:raise PermissionError('Geçerli yönetici hesabı gerekli.')
    data=dogrula(kurum,baslik,url,metin,tarih)
    if veri_niteligi != 'gercek':raise ValueError('Bu uygulamada yalnız gerçek kaynak metni aday olarak eklenebilir.')
    import toplayici as tp
    aday_yolu=Path(aday_yolu or tp.ADAY_DOSYASI)
    kaynak_yolu=Path(kaynak_yolu or tp.KAYNAK_DOSYASI)
    candidates=tp.yukle(aday_yolu)
    sources=tp.kaynaklari_yukle(kaynak_yolu)
    digest=tp.metin_ozeti(data['metin'])
    if any(a.get('url')==data['url'] and a.get('metin_ozeti')==digest for a in candidates):
        raise ValueError('Aynı bağlantı/metin aday dosyasında zaten var. Aday inceleme veya işlenmiş kayıtlar bölümüne bakın.')
    previous=next((k for k in reversed(sources) if k.get('url')==data['url'] and not k.get('yerine_gecen')),None)
    if previous and tp.metin_ozeti(previous['metin'])==digest:
        raise ValueError('Bu bağlantı ve metin kaynak havuzunda zaten bulunuyor.')
    key=hashlib.sha1((data['url']+'|'+digest).encode()).hexdigest()[:8]
    if any(a.get('id')==key for a in candidates):raise ValueError('Aday kimliği çakıştı; kayıt yapılmadı.')
    candidate=dict(data,id=key,durum='aday',ad='Elle girilen kaynak',metin_ozeti=digest,
        getirme_zamani=tp.simdi(),kisaltildi=False,guncelleme_adayi=bool(previous),
        onceki_kaynak_id=previous['id'] if previous else None,
        veri={'kayit_turu':'elle_girilen_aciklama','veri_niteligi':veri_niteligi},
        provenans={'adres':data['url'],'giris_yontemi':'yonetici_elle','giren_hesap':actor,
                   'url_otomatik_okundu':False,'metin_sha256':hashlib.sha256(data['metin'].encode()).hexdigest()},
        editor_kontrol=['metni_kaynakla_karsilastir','yayim_tarihini_dogrula','elle_girilen_metin',
                        'veri_niteligi_'+veri_niteligi])
    # Seçilen örnek niteliğini onay sonrasında da koruyacak veri alanında tut.
    yetki_kontrolu()
    aday_yolu.parent.mkdir(parents=True,exist_ok=True)
    tp.kaydet(candidates+[candidate],aday_yolu)
    return candidate
