"""DAYANAK: tek yönetici hesabı ve kullanıcı havuzu seçimi (yerel prototip)."""
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

BASE=Path(__file__).resolve().parent
AUTH_FILE=BASE/'.streamlit'/'dayanak_admin.json'
SESSION_SECONDS=1800

def parola_kaydi(username,password):
    if not username.strip() or len(password)<12:
        raise ValueError('Kullanıcı adı boş olamaz; parola en az 12 karakter olmalı.')
    salt=secrets.token_hex(16)
    digest=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32).hex()
    return {'username':username.strip(),'salt':salt,'digest':digest,'scheme':'scrypt-v1'}

def hesap_oku(path=AUTH_FILE):
    try:
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('scheme')!='scrypt-v1' or not data.get('username'):return None
        if len(bytes.fromhex(data['salt']))!=16 or len(bytes.fromhex(data['digest']))!=32:return None
        return data
    except (OSError,ValueError,KeyError,TypeError):return None

def hesap_imzasi(account):
    return hashlib.sha256(json.dumps(account,sort_keys=True).encode()).hexdigest()

def parola_dogrula(account,username,password):
    if not account or len(password)>1024:return False
    try:
        digest=hashlib.scrypt(password.encode(),salt=bytes.fromhex(account['salt']),n=16384,r=8,p=1,dklen=32)
        return hmac.compare_digest(digest,bytes.fromhex(account['digest'])) and hmac.compare_digest(username.encode(),account['username'].encode())
    except (ValueError,TypeError,KeyError):return False

def oturum_ac(state,account,now=None):
    state['dayanak_admin_session']={'username':account['username'],'issued':time.time() if now is None else now,'account_signature':hesap_imzasi(account)}

def oturum_gecerli(state,account,now=None):
    session=state.get('dayanak_admin_session') or {}
    current=time.time() if now is None else now
    return bool(account and session.get('username')==account['username'] and
        session.get('account_signature')==hesap_imzasi(account) and
        0 <= current-session.get('issued',-1e30) < SESSION_SECONDS)

def yonetici_zorunlu(state,account=None):
    account=hesap_oku() if account is None else account
    if not oturum_gecerli(state,account):raise PermissionError('Yönetici oturumu gerekli veya süresi dolmuş.')
    return account['username']

def kapat(state):
    state.pop('dayanak_admin_session',None)

def kaynak_sinifi(k):
    # Açık belirsiz etiketi alan adı nedeniyle gerçek sınıfına yükseltilmez.
    if k.get('veri_niteligi') == 'belirsiz':
        return 'belirsiz'
    host=(urlsplit(str(k.get('url',''))).hostname or '').lower()
    text=(str(k.get('kurum',''))+' '+str(k.get('metin',''))).replace('i','İ').upper()
    if (k.get('veri_niteligi') in ('ornek','sentetik','demo') or k.get('demo') is True or
        'YER TUTUCU' in text or 'ÖRNEK VERİ' in text or 'SENTETİK TEST' in text or
        host.endswith(('.example','.invalid','.test')) or host in ('example.com','example.org','example.net') or
        host.endswith(('.example.com','.example.org','.example.net'))):return 'ornek'
    if k.get('veri_niteligi')=='gercek':return 'gercek'
    # Eski onay kayıtları için geçiş kuralı. Alan adı içerik doğruluğu garantisi değildir.
    if host.endswith('.gov.tr') or host in ('koeri.boun.edu.tr','www.koeri.boun.edu.tr','bdtim.koeri.boun.edu.tr'):
        return 'gercek'
    return 'belirsiz'

def kullanici_kaynaklari(records):
    return [k for k in records if kaynak_sinifi(k)=='gercek' and
            k.get('yayim_durumu','yayinda')=='yayinda' and not k.get('yerine_gecen')]


def sorgu_kaynaklari(records):
    from gercek_veri import sorgu_kaynaklari as sec
    return sec(records)


def islem_kaydi(actor,action,target,path=None):
    path=Path(path or BASE/'data'/'yonetici_islemleri.jsonl')
    path.parent.mkdir(parents=True,exist_ok=True)
    record={'zaman':time.strftime('%Y-%m-%dT%H:%M:%S%z'),'yonetici':actor,'islem':action,'hedef':target}
    with path.open('a',encoding='utf-8') as file:file.write(json.dumps(record,ensure_ascii=False)+'\n')
