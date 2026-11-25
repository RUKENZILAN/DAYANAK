"""Yerel terminalden yönetici oluşturur. Düz metin parola saklamaz."""
import getpass
import json
import os
from dayanak_roller import AUTH_FILE, parola_kaydi

def main():
    print('DAYANAK — yerel yönetici hesabı')
    if AUTH_FILE.exists():
        if input('Mevcut hesap değişecek ve eski oturumlar geçersiz olacak. DEVAM yazın: ').strip()!='DEVAM':return
    user=input('Yönetici kullanıcı adı: ').strip()
    password=getpass.getpass('Parola (en az 12 karakter): ')
    repeat=getpass.getpass('Parola tekrar: ')
    if password!=repeat:raise SystemExit('Parolalar uyuşmuyor; hiçbir değişiklik yapılmadı.')
    try:record=parola_kaydi(user,password)
    except ValueError as exc:raise SystemExit(str(exc))
    AUTH_FILE.parent.mkdir(parents=True,exist_ok=True)
    tmp=AUTH_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    try:os.chmod(tmp,0o600)
    except OSError:pass
    os.replace(tmp,AUTH_FILE)
    print('Hesap oluşturuldu. Parola geri gösterilmez. Hesap dosyasını ve yedeklerini paylaşmayın.')
    print('Başlatma: python -m streamlit run app.py')

if __name__=='__main__':main()
