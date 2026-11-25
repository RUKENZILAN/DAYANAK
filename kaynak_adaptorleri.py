"""Kurum HTML ayrıştırıcıları. Ağ erişimi yalnızca toplayici.Toplayici üzerinden."""
from __future__ import annotations
import hashlib
import re
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin, urlsplit, parse_qs
from bs4 import BeautifulSoup

TURLER = {"afad_deprem", "kandilli_deprem", "mgm_uyari", "kurum_liste"}
AYLAR = {"ocak":1,"şubat":2,"mart":3,"nisan":4,"mayıs":5,"haziran":6,
         "temmuz":7,"ağustos":8,"eylül":9,"ekim":10,"kasım":11,"aralık":12}

def tarih(s):
    s = str(s).strip()
    for pattern, fmt in [(r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"),
                         (r"\d{4}\.\d{2}\.\d{2}", "%Y.%m.%d"),
                         (r"\d{2}\.\d{2}\.\d{4}", "%d.%m.%Y")]:
        m = re.search(pattern, s)
        if m:
            try: return datetime.strptime(m.group(), fmt).date().isoformat()
            except ValueError: pass
    m = re.search(r"(\d{1,2})\s+("+"|".join(AYLAR)+r")\s+(\d{4})", s.lower())
    if m:
        try: return datetime(int(m[3]), AYLAR[m[2]], int(m[1])).date().isoformat()
        except ValueError: pass
    return None

def soup(html):
    p = BeautifulSoup(html, "html.parser")
    for node in p.select("script,style,nav,header,footer,aside,noscript,svg,input,button,select,textarea"):
        node.decompose()
    return p

def ayni_kurum(base, link):
    u = urljoin(base, link)
    p, q = urlsplit(base), urlsplit(u)
    # Sadece www varyantı eşdeğer; başka alt alanlara kendiliğinden geçilmez.
    if q.scheme not in ("http", "https") or not q.hostname or not p.hostname or q.hostname.removeprefix("www.") != p.hostname.removeprefix("www."):
        return None
    if q.username or q.password or q.port not in (None,80,443): return None
    return u.split("#")[0]

def ogesi(url, baslik, metin, gun, veri=None, **extra):
    return {"url":url,"baslik":baslik,"metin":metin,"tarih":gun,
            "veri":veri or {},"provenans":{"adres":url.split("#")[0],
            "metin_sha256":hashlib.sha256(metin.encode()).hexdigest(),
            "otomatik_ayristirildi":True}, **extra}

def afad(html, url):
    p = soup(html); result=[]; bad=0
    for tr in p.select("table tr"):
        cells=[c.get_text(" ",strip=True) for c in tr.find_all("td")]
        if len(cells)<7 or not re.match(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}",cells[0]): continue
        try:
            lat,lon,depth,mag = [float(cells[i].replace(",",".")) for i in (1,2,3,5)]
            if not (-90<=lat<=90 and -180<=lon<=180 and depth>=0 and -5<=mag<=12): raise ValueError()
            dt=datetime.strptime(cells[0],"%Y-%m-%d %H:%M:%S")
        except ValueError: bad+=1; continue
        event=None
        for a in tr.find_all("a",href=True):
            mm=re.search(r"(?:eventid=|/event/|/event-detail/)(\d+)",a["href"],re.I)
            if mm: event=mm[1]; break
        key=event or hashlib.sha256((cells[0]+"|"+cells[6]).encode()).hexdigest()[:20]
        row=" | ".join(cells[:7])
        metin="AFAD tablo sütunları: Tarih(TS) | Enlem | Boylam | Derinlik(Km) | Tip | Büyüklük | Yer\n"+row
        result.append(ogesi(url+"#dayanak-event-"+key,f"Deprem kaydı · {cells[6]} · {cells[4]} {cells[5]}",metin,dt.date().isoformat(),
            {"kayit_turu":"gerceklesen_deprem","olay_zamani":cells[0],"saat_dilimi":"Europe/Istanbul",
             "enlem":lat,"boylam":lon,"derinlik_km":depth,"buyukluk":mag,"buyukluk_turu":cells[4],
             "yer":cells[6],"kurum_olay_id":event,"ham_satir":row},
            editor_ek=["tablo_metne_donusturuldu","deprem_tahmini_degil","saat_dilimini_kontrol_et"]))
    if not result: raise ValueError("AFAD deprem tablosu bulunamadı; JS/HTML değişmiş olabilir. Bu 'deprem yok' değildir.")
    return result, ([f"AFAD: {bad} geçersiz satır atlandı"] if bad else [])

KANDILLI_RE = re.compile(r"^(\d{4}\.\d{2}\.\d{2})\s+(\d{2}:\d{2}:\d{2})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+(.+?)\s+(İlksel|Ilksel|REVIZE.*|Revize.*)$")
def kandilli(html, url):
    p=BeautifulSoup(html,"html.parser"); pre=p.find("pre")
    if pre is None: raise ValueError("Kandilli PRE tablosu bulunamadı; biçim değişikliği")
    result=[]
    for line in pre.get_text("\n").splitlines():
        m=KANDILLI_RE.match(line.strip())
        if not m: continue
        day,clock,la,lo,de,md,ml,mw,place,quality=m.groups()
        try:
            dt=datetime.strptime(day+" "+clock,"%Y.%m.%d %H:%M:%S")
            lat,lon,depth=map(float,(la,lo,de))
            if not(-90<=lat<=90 and -180<=lon<=180 and depth>=0): raise ValueError()
            magnitudes={kind:float(val) for kind,val in [("MD",md),("ML",ml),("Mw",mw)] if val!="-.-"}
            if not magnitudes or any(not -5<=x<=12 for x in magnitudes.values()): raise ValueError()
        except ValueError: continue
        key=hashlib.sha256((day+clock+place).encode()).hexdigest()[:20]
        result.append(ogesi(url+"#dayanak-event-"+key,"Kandilli deprem kaydı · "+place,
            "Kandilli sütunları: Tarih Saat Enlem(N) Boylam(E) Derinlik(km) MD ML Mw Yer Çözüm Niteliği\n"+line.strip(),
            dt.date().isoformat(),{"kayit_turu":"gerceklesen_deprem","olay_zamani":day+" "+clock,
            "saat_dilimi":"kaynakta_dogrulanmadi","enlem":lat,"boylam":lon,"derinlik_km":depth,
            "buyuklukler":magnitudes,"yer":place,"cozum_niteligi":quality,"ham_satir":line.strip()},
            editor_ek=["tablo_metne_donusturuldu","kandilli_atif_zorunlu","deprem_tahmini_degil","saat_dilimini_kontrol_et"]))
    if not result: raise ValueError("Kandilli satırları ayrıştırılamadı; boş sonuç deprem yok anlamına gelmez")
    return result, []

def mgm_detay(html, url, title=""):
    p=soup(html)
    headings=p.find_all(re.compile("^h[1-6]$"))
    fields={}
    for h in headings:
        name=h.get_text(" ",strip=True)
        if name not in ("Beklenen Hadise","Beklendiği Yer","Başlama-Bitiş Zamanı","Hadisenin Şiddeti","Oluşması Muhtemel Riskler","Uyarı Yapan Merkez"): continue
        strings=[]
        for el in h.next_elements:
            if getattr(el,"name",None) and re.match(r"h[1-6]$",el.name): break
            if isinstance(el,str) and el.strip() and h not in el.parents: strings.append(el.strip())
        fields[name]=" ".join(strings)
    if not fields.get("Beklenen Hadise") or not fields.get("Beklendiği Yer"):
        raise ValueError("MGM beklenen hadise/yer alanları bulunamadı; sayfa boş veya biçimi değişmiş")
    full=p.get_text(" ",strip=True)
    published=re.search(r"Tarih\s*:\s*(\d{1,2}\s+\w+\s+\d{4}|\d{2}\.\d{2}\.\d{4})",full)
    day=tarih(published[1]) if published else None
    # Yayım gününü olayın başlangıcından türetme.
    body="\n".join(name+": "+val for name,val in fields.items())
    if published: body=published.group()+"\n"+body
    title=title or ("Meteorolojik uyarı · "+fields["Beklenen Hadise"])
    validity = fields.get("Başlama-Bitiş Zamanı", "")
    points = re.findall(r"(\d{2}\.\d{2}\.\d{4})\s+(\d{2}[.:]\d{2})", validity)
    interval = {}
    if len(points) == 2:
        try:
            start, end = [datetime.strptime(d+" "+c.replace(":", "."), "%d.%m.%Y %H.%M").replace(tzinfo=timezone(timedelta(hours=3))) for d,c in points]
            if end >= start:
                now = datetime.now(timezone(timedelta(hours=3)))
                interval = {"baslangic":start.isoformat(), "bitis":end.isoformat(),
                            "durum": "suresi_dolmus" if now>end else "henuz_baslamamis" if now<start else "zaman_araliginda"}
        except ValueError:
            pass
    return ogesi(url,title,body,day,{"kayit_turu":"meteorolojik_uyari","alanlar":fields,
                 "renk":None,"gecerlilik_metni":validity,"gecerlilik":interval},
                 editor_ek=["renk_kodu_dogrulanmadi","gecerlilik_ve_yer_kontrolu","mgm_yeniden_kullanim_izni"])

def _baslik_kokleri(s):
    s = s.replace("I", "ı").replace("İ", "i").lower()
    return set(re.findall(r"[a-zçğıöşü0-9]{3,}", s))

def _temiz_makale_metni(node, title):
    # Div/br yapısını da koru; p etiketi olmayan makaleleri kaybetme.
    clone = BeautifulSoup(str(node), "html.parser")
    for x in clone.select("[role=dialog], .modal, .breadcrumb, .breadcrumbs, .cookie-policy, .cookie-banner, #cookieConsent, .share, .social-share, script, style, nav, footer"):
        x.decompose()
    lines=[]
    for line in clone.get_text("\n", strip=True).splitlines():
        line=" ".join(line.split())
        if not line or line == title or line in ("Yazdır", "Paylaş", "Ana Sayfa"): continue
        if lines and line == lines[-1]: continue
        lines.append(line)
    return "\n".join(lines)

def makale(html,url,title):
    p=soup(html)
    title_words=_baslik_kokleri(title)
    selectors = "[itemprop='articleBody'], article, .icerik, .content-detail, .news-detail, .detail-content, #icerik, .detail-text, .icerik-metin"
    nodes=list(p.select(selectors))
    # Sadece eşleşen başlığın sınırlı yerel çevresini ekle; body/form belgesine geri düşme.
    for heading in p.find_all(re.compile("^h[1-3]$")):
        words=_baslik_kokleri(heading.get_text(" ",strip=True))
        if not title_words or len(words & title_words)/len(title_words)<0.65: continue
        current=heading.parent
        for _ in range(4):
            if current is None or current.name in ("body","html","form","[document]"): break
            if len(current.get_text(" ",strip=True))<=30000: nodes.append(current)
            current=current.parent
    unique=[]; seen=set()
    for node in nodes:
        if id(node) not in seen:
            seen.add(id(node));unique.append(node)
    scored=[]
    policy_markers=("kişisel verilerin işlenme amacı","çerez politikası","veri sorumlusuna başvuru","kişisel verilerin aktarılması")
    for node in unique:
        body=_temiz_makale_metni(node,title)
        if len(body)<80 or len(body)>30000: continue
        low=body.replace("İ","i").lower()
        if sum(x in low for x in policy_markers)>=2: continue
        visible=node.get_text(" ",strip=True)
        link_len=sum(len(x.get_text(" ",strip=True)) for x in node.find_all("a"))
        if link_len/max(1,len(visible))>0.55: continue
        heads=[_baslik_kokleri(x.get_text(" ",strip=True)) for x in node.find_all(re.compile("^h[1-3]$"))]
        match=max((len(w & title_words)/max(1,len(title_words)) for w in heads), default=0)
        body_match=len(_baslik_kokleri(body) & title_words)/max(1,len(title_words))
        # Başlığı olmayan kapsayıcılar da ancak konu sözcükleriyle desteklenirse kabul edilir.
        if match<0.65 and body_match<0.35: continue
        scored.append((match>=0.65, body_match, -len(body), node, body))
    if not scored:
        raise ValueError("Başlıkla ilişkili yeterli makale metni bulunamadı; tüm sayfa/çerez metni kaynak yapılmadı. HTML yapısı incelenmeli.")
    _,_,_,node,body=max(scored,key=lambda x:x[:3])
    day=None
    for meta in p.select('meta[property="article:published_time"], meta[name="date"], meta[itemprop="datePublished"]'):
        day=tarih(meta.get("content", ""))
        if day: break
    if day is None:
        # Yayım tarihini makale çevresindeki tarih alanından al, makalenin olay tarihinden türetme.
        date_node=node.select_one(".date, .tarih, time, [itemprop='datePublished'], .publish-date")
        if date_node:
            day=tarih(date_node.get("datetime") or date_node.get("content") or date_node.get_text(" ",strip=True))
    item=ogesi(url,title,body,day,{"kayit_turu":"kurumsal_aciklama"},
        editor_ek=["makale_kapsayicisini_kontrol_et","baslik_yerel_kapsayici_eslestirmesi"])
    item["provenans"]["ayristirici_surumu"]="makale-v2"
    item["provenans"]["html_sha256"]=hashlib.sha256(html.encode("utf-8")).hexdigest()
    return item

def liste(g,t):
    url=g["url"]; p=soup(t.al(url)); links=[]; seen=set(); warnings=[]
    pattern=g.get("baglanti_deseni")
    if not pattern: raise ValueError("Liste için baglanti_deseni zorunlu")
    for a in p.find_all("a",href=True):
        u=ayni_kurum(url,a["href"])
        title=a.get_text(" ",strip=True) or a.get("title","")
        if not u or u==url or u in seen or not re.search(pattern,u) or len(title)<8: continue
        if g.get("liste_tarihi_zorunlu"):
            dated = False
            for parent in list(a.parents)[:5]:
                nearby = parent.get_text(" ", strip=True)
                if len(nearby) <= 1800 and re.search(r"\d{1,2}(?:[. /-]|\s+[A-Za-zÇĞİÖŞÜçğıöşü]+\s+).*?20\d{2}", nearby):
                    dated = True
                    break
            if not dated: continue
        seen.add(u); links.append((u,title))
    if not links:
        plain=p.get_text(" ",strip=True)
        if g["tur"]=="mgm_uyari":
            normalized=" ".join(plain.replace("İ", "i").replace("I", "ı").lower().split())
            empty_warning=bool(re.search(r"güncel meteorolojik uyarı\s+bulunmamaktadır",normalized))
            empty_assessment=bool(re.search(r"güncel meteorolojik değerlendirme\s+bulunmamaktadır",normalized))
            probable=sum(1 for a in p.find_all("a",href=True)
                         if "uyari" in a["href"].lower() and "goster" in a["href"].lower())
            if probable:
                raise ValueError(f"MGM: {probable} olası detay bağlantısı görüldü ancak yapılandırma desenine uymadı; 'uyarı yok' sonucu çıkarılmadı.")
            if empty_warning:
                return [],["MGM: Okunan HTML'de 'Güncel Meteorolojik Uyarı Bulunmamaktadır' ifadesi algılandı ve uygun detay bağlantısı bulunamadı. Sayfanın güncelliği veya harita verisi doğrulanmadı; bu tüm bölgelerde risk olmadığı anlamına gelmez."]
            if empty_assessment:
                raise ValueError("MGM: Yalnızca değerlendirme bölümünde boşluk ifadesi algılandı. Uyarı bölümü için uygun detay bağlantısı bulunamadı; 'uyarı yok' denmedi.")
        raise ValueError("Uygun detay bağlantısı bulunamadı; 'uyarı yok' sonucu çıkarılmadı")
    result=[]
    for u,title in links[:min(50,max(1,int(g.get("en_fazla",10))))]:
        try:
            h=t.al(u)
            item=mgm_detay(h,u,title) if g["tur"]=="mgm_uyari" else makale(h,u,title)
            item["provenans"]["liste_adresi"]=url
            result.append(item)
        except (OSError,ValueError,PermissionError) as exc: warnings.append(f"{u}: {exc}")
    if not result: warnings.append("Hiçbir detay okunamadı; liste erişildi ancak toplama başarılı değil.")
    return result,warnings

def topla(g,t):
    host=(urlsplit(g["url"]).hostname or "").removeprefix("www.")
    allowed={"afad_deprem":{"deprem.afad.gov.tr"},"kandilli_deprem":{"koeri.boun.edu.tr"},
             "mgm_uyari":{"mgm.gov.tr"},"kurum_liste":{"afad.gov.tr","mgm.gov.tr"}}
    if host not in allowed[g["tur"]]: raise ValueError("Bağdaştırıcı için kurum alan adı uyuşmuyor")
    if host=="mgm.gov.tr" and g.get("yeniden_kullanim_izni_alindi") is not True:
        raise PermissionError("MGM içeriği için yeniden kullanım izni teyit edilmedi; yasal koşulları kontrol edin")
    if g["tur"] in ("mgm_uyari","kurum_liste"): return liste(g,t)
    items, warnings = (afad if g["tur"]=="afad_deprem" else kandilli)(t.al(g["url"]),g["url"])
    if items:
        newest = max(x["tarih"] for x in items)
        age = (datetime.now().date() - datetime.fromisoformat(newest).date()).days
        if age > 1:
            warnings.append(f"En yeni deprem kaydı {newest}; liste {age} takvim günü eski olabilir. Güncellik garantisi verilmez.")
    return items, warnings
