
"""Dayanak - deprem iddiası karşılaştırıcısı (model kullanmaz).

Deprem kayıtları (AFAD/Kandilli) yapılandırılmış alanlar taşır: `veri.olay_zamani`, `veri.yer`,
`veri.buyukluk(ler)`. Yer, tarih, saat ve büyüklük gibi olguları bir dil modeline sormak yerine bu alanlarla
KOD karşılaştırır. Ölçümde model kusursuz varsayıldığında bile genel kuralların bu iddiaları reddettiği görüldü
(ay adı "özel ad" sayılıyor, sayısal çelişki "kuşkulu" sayılıyor); bu modül o boşluğu kapatır.

TASARIM: yalnızca "saf" deprem iddialarına karar verir. İddiada yer, tarih ve "deprem" dışında tanınmayan
herhangi bir sözcük, sayı, olumsuzlama ya da ek ayrıntı (yaralı, hasar, "gece", "AFAD'a göre"...) varsa
`None` döner ve karar mevcut hatta (model + genel kurallar) bırakılır. Yani bu modül asla bilmediği bir
ayrıntıyı onaylamaz.

POLİTİKA (belgelenmiş varsayımlar; `iddia_uret.py` etiketleriyle tutarlı):
- Büyüklük uyuşması: iddia ile kayıt farkı <= 0,2 (tam sayı iddiada <= 0,5). AFAD ve Kandilli aynı depremi
  0,1-0,4 farklı verebildiği için kayıtlardan HERHANGİ BİRİYLE (ve Kandilli'nin ML/MD/Mw ölçülerinden biriyle)
  uyuşması yeter.
- Aynı olay: aynı yer + aynı gün (+ saat verilmişse kayıt saatine en çok 2 dakika).
- ÇELİŞKİ yalnızca olay saatle sabitlenmişse (saat verilmiş) ve o olaydaki bütün kayıtlar büyüklükte >= 1,0
  (tam sayı iddiada >= 1,5) farklıysa verilir ve en az biri AFAD kaydıdır (Kandilli saat dilimi doğrulanmamış).
  Saat yoksa aynı gün aynı yerde başka bir deprem olabileceğinden çelişki denmez.
- Farklı gün, farklı saat ya da havuzda hiç kaydı olmayan yer: `kaynak_yok` (farklı kayıt = farklı olay;
  "kaynak yok" depremin olmadığı anlamına gelmez).
- Tarihi olmayan iddia karara bağlanmaz (devredilir).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from turkce import katla, nfc  # ortak Türkçe katlama (Kandilli: büyük harfli, aksansız); bu adla dışa da açıktır
import kapsam  # ortak göreli gün tablosu: kapsam.GORELI_GUN ("bugün": 0, "dün": -1, "yarın": 1 ...)

BUYUKLUK_TOL = 0.2
BUYUKLUK_TOL_TAM = 0.5
CELISKI_ESIK = 1.0
CELISKI_ESIK_TAM = 1.5
SAAT_TOL_SN = 120

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

ILLER = (
    "Adana Adıyaman Afyonkarahisar Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman "
    "Bayburt Bilecik Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ "
    "Erzincan Erzurum Eskişehir Gaziantep Giresun Gümüşhane Hakkari Hatay Iğdır Isparta İstanbul İzmir Kahramanmaraş "
    "Karabük Karaman Kars Kastamonu Kayseri Kilis Kırıkkale Kırklareli Kırşehir Kocaeli Konya Kütahya Malatya Manisa "
    "Mardin Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye Rize Sakarya Samsun Siirt Sinop Sivas Şanlıurfa Şırnak "
    "Tekirdağ Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak"
).split()

IL_SOZLUGU = {katla(i): i for i in ILLER}
AY_NO = {katla(a): i + 1 for i, a in enumerate(AYLAR)}

BOILERPLATE = {
    "DEPREM", "SARSINTI", "OLDU", "MEYDANA", "GELDI", "GERCEKLESTI", "KAYDEDILDI", "MERKEZLI", "BUYUKLUGUNDE",
    "BUYUKLUKTE", "BUYUKLUK", "BUYUKLUGU", "SIDDETINDE", "SIDDETI", "BIR", "SAAT", "SIRALARINDA", "CIVARINDA",
    "GUNU", "TARIHINDE", "CEVRESINDE", "BOLGESINDE", "ILCESINDE", "ILCESI", "ILINDE", "ILI", "MERKEZ", "ML", "MW", "MD",
    "M", "MI", "MU", "DE", "DA", "OLAN", "OLMUS", "OLMUSTU", "MERHABA", "SELAM", "ACABA", "LUTFEN",
}
SUFFIXES = {"DA", "DE", "TA", "TE", "DAN", "DEN", "TAN", "TEN", "NIN", "NUN", "IN", "UN", "DAKI", "DEKI", "TAKI",
            "TEKI", "A", "E", "YA", "YE", "NDA", "NDE", "SI", "I"}

_AY_DESENI = "|".join(sorted(AY_NO, key=len, reverse=True))
TARIH_RE = re.compile(rf"(?<!\d)(\d{{1,2}})\s+({_AY_DESENI})(?:['’]?(?:DE|DA|TE|TA|DEN|DAN))?(?:\s+(\d{{4}}))?(?!\d)")
ISO_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
NOKTALI_RE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)")
_SAAT_EK = r"(?:['’](?:TE|TA|DE|DA))?"
SAAT_RE = re.compile(r"(?:\bSAAT\s*)?(?<![\d.,:])([01]?\d|2[0-3]):([0-5]\d)(?!\d)" + _SAAT_EK)
SAAT_NOKTA_RE = re.compile(r"\bSAAT\s*([01]?\d|2[0-3])\.([0-5]\d)(?!\d)" + _SAAT_EK)
_BUY = r"(?:BUYUKLUG\w*|BUYUKLUK\w*|SIDDET\w*)"
BUYUKLUK_RES = [  # (desen, tam_sayi_mi, deprem_ima_eder_mi)
    (re.compile(rf"(?<![\d.,])(\d{{1,2}})[.,](\d)(?![\d])\s*{_BUY}"), False, False),
    (re.compile(r"(?:BUYUKLUGU|SIDDETI)\s*(\d{1,2})[.,](\d)(?![\d])"), False, False),
    (re.compile(r"(?<![\d.,])(\d{1,2})[.,](\d)(?![\d])\s*['’]?\s*(?:LIK|LUK)\b"), False, False),
    (re.compile(r"\b(?:ML|MW|MD)\s*(\d{1,2})[.,](\d)(?![\d])"), False, True),   # "ML 1.8": deprem ölçeği
    (re.compile(r"\bM\s*(\d{1,2})[.,](\d)(?![\d])"), False, False),             # çıplak "M 2.4" depremi tek başına belirtmez
    (re.compile(rf"(?<![\d.,])(\d{{1,2}})(?![\d.,])\s*{_BUY}"), True, False),
    (re.compile(r"(?<![\d.,])(\d)(?![\d.,])\s*['’]?\s*(?:LIK|LUK)\b"), True, False),
    (re.compile(r"\bDEPREM\w*\s+(\d{1,2})[.,](\d)(?![\d.,])"), False, True),     # "deprem 1.0" (kısa sorgu)
]
DM_RE = re.compile(r"(?<![\d./:])(\d{1,2})/(\d{1,2})(?![\d/:.])")  # yılsız "23/10" (yalnızca eğik çizgi)
SON_DAKIKA_RE = re.compile(r"\bSON\s+DAKIKA\b")
TOKEN_RE = re.compile(r"[A-Z0-9]+(?:['’][A-Z0-9]+)?")

# Göreli gün: "bugün/dün/yarın = referans tarih + fark". Fark TEK yerde, ortak tabloda (kapsam.GORELI_GUN) tanımlıdır; genel hat
# ve diğer afet türleri de aynısını kullanır. Deprem katmanı tablodan yalnızca GÜN düzeyinde kesin ifadeleri alır: gün içi belirteçli
# olanlar ("bu gece", "dün akşam", "şimdi") hangi olayı kastettiğini kesinleştirmediği için karar verilmez, devredilir.
GUN_DUZEYI_IFADELER = ("bugün", "dün", "yarın")
GORELI_BELIRTEC = {katla(k): k for k in GUN_DUZEYI_IFADELER}

# Gelecek/tahmin göstergeleri (katlanmış sözcük gövdeleri). Havuz YALNIZCA gerçekleşmiş depremleri içerir;
# gelecekteki ya da beklenen bir depremle ilgili iddia bu kayıtlarla ne doğrulanabilir ne de çürütülebilir.
TAHMIN_SOZCUKLERI = {
    "OLACAK", "OLACAGI", "OLACAGINI", "OLACAGINA", "OLURSA", "OLABILIR", "OLMASI", "OLMASINI", "BEKLENIYOR", "BEKLENEN",
    "BEKLENIR", "BEKLENMEKTE", "BEKLENTI", "ONUMUZDEKI", "GELECEK", "HAFTAYA", "YAKINDA", "ILERIDE",
}


# ------------------------------------------------------------------ kayıt okuma (iddia_uret ile ortak)
def zaman_oku(s: str) -> datetime | None:
    for bicim in ("%Y-%m-%d %H:%M:%S", "%Y.%m.%d %H:%M:%S"):
        try:
            return datetime.strptime((s or "").strip(), bicim)
        except ValueError:
            pass
    return None


def _sayi(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def buyukluklar(veri: dict) -> list[float]:
    """Kaydın bildirdiği bütün büyüklükler (AFAD tek değer; Kandilli MD/ML/Mw)."""
    if _sayi(veri.get("buyukluk")):
        return [float(veri["buyukluk"])]
    ham = veri.get("buyuklukler")
    return [float(v) for v in ham.values() if _sayi(v)] if isinstance(ham, dict) else []


def buyukluk_oku(veri: dict) -> float | None:
    """Tek değer gerektiğinde en büyük bildirilen ölçü."""
    b = buyukluklar(veri)
    return max(b) if b else None


def yer_ayir(yer: str) -> tuple[str | None, str] | None:
    """'Simav (Kütahya)' -> ('Simav', 'Kütahya'); Kandilli 'YEMISLI-SIMAV (KUTAHYA)' -> ('SIMAV', 'KUTAHYA');
    'GULUMBE-(BILECIK)' -> (None, 'BILECIK') (yalnızca mahalle var); parantezsiz yer -> None."""
    yer = (yer or "").strip()
    m = re.search(r"([^()\[\]]*?)\s*-?\s*\(([^()]+)\)\s*$", yer)
    if not m:
        return None
    onek, il = m.group(1).strip(" -,"), m.group(2).strip()
    if not onek or re.search(r"-\s*\(", yer):
        return None, il
    ilce = onek.split("-")[-1].strip() if onek.isupper() else onek
    return ilce or None, il


def kayitlari_hazirla(kaynaklar: list[dict]) -> list[dict]:
    """Yalnızca il düzeyinde çözülebilen gerçekleşmiş deprem kayıtları (deniz/yabancı yer elenir)."""
    sonuc = []
    for k in kaynaklar:
        veri = k.get("veri") or {}
        if veri.get("kayit_turu") != "gerceklesen_deprem":
            continue
        zaman, ayrim, b = zaman_oku(veri.get("olay_zamani", "")), yer_ayir(veri.get("yer", "")), buyukluklar(veri)
        if not zaman or not ayrim or not b:
            continue
        ilce, il_ham = ayrim
        il_ad = IL_SOZLUGU.get(katla(il_ham))
        if not il_ad:
            continue
        ilce_katla = katla(ilce) if ilce else None
        if ilce_katla == "MERKEZ":
            ilce, ilce_katla = None, None
        afad = "AFAD" in (k.get("kurum") or "")
        satir = next((s.strip() for s in (k.get("metin") or "").split("\n") if re.search(r"\d{4}[-.]\d\d[-.]\d\d", s)),
                     k.get("baslik", ""))
        sonuc.append({"id": k["id"], "afad": afad, "kurum": "AFAD" if afad else "Kandilli", "zaman": zaman,
                      "gun": zaman.date(), "buyukluklar": b, "il": katla(il_ham), "il_ad": il_ad,
                      "ilce": ilce_katla, "ilce_ad": (ilce.title() if ilce and ilce.isupper() else ilce),
                      "yer": veri.get("yer", ""), "satir": satir})
    return sonuc


class DepremIndeksi:
    def __init__(self, kaynaklar: list[dict]):
        self.kayitlar = kayitlari_hazirla(kaynaklar)
        # AFAD adları (aksanlı) Kandilli adlarının (aksansız) üzerine yazılır: gerekçe metinleri düzgün görünsün
        self.ilceler = {r["ilce"]: r["ilce_ad"] for r in sorted(self.kayitlar, key=lambda r: r["afad"]) if r["ilce"]}
        self.bos = not self.kayitlar


# ------------------------------------------------------------------ iddiayı ayrıştırma
def _isim_esle(govde: str, isim: str) -> bool:
    return govde == isim or (govde.startswith(isim) and govde[len(isim):] in SUFFIXES)


# "Adanada" / "adanada" / "Hatayda" gibi kesme işaretsiz yazılan il-ilçe + ek biçimlerini "Adana'da" biçimine çevirir.
# Neden: Kullanıcılar kesme işaretini çoğu zaman yazmaz; model ve alıntı denetimi ise "adanada"yı tek ve bilinmeyen bir
# sözcük gibi görebilir. Belirsiz ekler (a/e, in/un) bilerek dışarıda: "Muş" + "a" = "Musa" gibi yanlış eşleşmeler olmasın.
_YER_EKLERI = {"DA", "DE", "TA", "TE", "DAN", "DEN", "TAN", "TEN", "DAKI", "DEKI", "TAKI", "TEKI", "YA", "YE", "NIN", "NUN"}
_SOZCUK_RE = re.compile(r"(?<![\w'’])([^\W\d_]+)(?![\w'’])")


def yer_eklerini_duzelt(iddia: str, indeks: "DepremIndeksi | None" = None) -> str:
    """Kesme işaretsiz 'Adanada' -> \"Adana'da\". İl adları her yazımda; ilçe adları yalnız büyük harfle başlıyorsa düzeltilir."""
    iller = sorted(IL_SOZLUGU, key=len, reverse=True)
    ilceler = sorted(indeks.ilceler, key=len, reverse=True) if indeks is not None else []

    def duzelt(m):
        sozcuk = nfc(m.group(1))
        k = katla(sozcuk)
        if len(k) != len(sozcuk):
            return m.group(1)
        adaylar = iller + [i for i in ilceler if sozcuk[:1].isupper() and len(i) >= 4]
        for ad in adaylar:
            if k.startswith(ad) and k[len(ad):] in _YER_EKLERI:
                return f"{sozcuk[:len(ad)]}'{sozcuk[len(ad):]}"
        return m.group(1)

    return _SOZCUK_RE.sub(duzelt, iddia)


def _bosalt(metin: str, aralik: tuple[int, int]) -> str:
    return metin[:aralik[0]] + " " * (aralik[1] - aralik[0]) + metin[aralik[1]:]


def ayristir(iddia: str, indeks: DepremIndeksi, referans: date) -> dict | None:
    """Saf deprem iddiasından {tarih, saat, buyukluk, iller, ilceler}; tanınmayan her şeyde None (devret)."""
    metin = katla(iddia)

    # tarih (yalnızca bir tane; birden fazlaysa devret)
    tarihler = []
    for m in TARIH_RE.finditer(metin):
        gun, ay, yil = int(m.group(1)), AY_NO[m.group(2)], int(m.group(3)) if m.group(3) else referans.year
        tarihler.append((m.span(), (yil, ay, gun)))
    for m in ISO_RE.finditer(metin):
        tarihler.append((m.span(), (int(m.group(1)), int(m.group(2)), int(m.group(3)))))
    for m in NOKTALI_RE.finditer(metin):
        tarihler.append((m.span(), (int(m.group(3)), int(m.group(2)), int(m.group(1)))))
    for m in DM_RE.finditer(metin):
        gun, ay = int(m.group(1)), int(m.group(2))
        if 1 <= ay <= 12 and 1 <= gun <= 31:
            tarihler.append((m.span(), (referans.year, ay, gun)))
    if len({t for _, t in tarihler}) > 1:
        return None
    tarih = None
    if tarihler:
        try:
            tarih = date(*tarihler[0][1])
        except ValueError:
            return None
        for aralik, _ in tarihler:
            metin = _bosalt(metin, aralik)

    # saat
    saatler = [(m.span(), (int(m.group(1)), int(m.group(2)))) for m in SAAT_RE.finditer(metin)]
    saatler += [(m.span(), (int(m.group(1)), int(m.group(2)))) for m in SAAT_NOKTA_RE.finditer(metin)]
    if len({s for _, s in saatler}) > 1:
        return None
    saat = saatler[0][1] if saatler else None
    for aralik, _ in saatler:
        metin = _bosalt(metin, aralik)

    # büyüklük
    bulunan, ima = [], False
    for desen, tam, ima_eder in BUYUKLUK_RES:
        for m in desen.finditer(metin):
            if any(not (m.end() <= a or m.start() >= b) for (a, b), _, _ in bulunan):
                continue  # aynı sayıyı başka bir desen zaten almış
            deger = float(m.group(1)) if tam else float(f"{m.group(1)}.{m.group(2)}")
            bulunan.append((m.span(), deger, tam))
            ima = ima or ima_eder
    if len({(d, t) for _, d, t in bulunan}) > 1:
        return None
    buyukluk = (bulunan[0][1], bulunan[0][2]) if bulunan else None
    for aralik, _, _ in bulunan:
        metin = _bosalt(metin, aralik)
    metin = SON_DAKIKA_RE.sub(" ", metin)  # haber başlığı kalıbı: iddia taşımaz ("son 24 saatte" gibi tek "son" devreder)

    # sözcükler: tanınmayan her şey iddiayı devrettirir
    belirtecler = TOKEN_RE.findall(metin)
    goreli = [b for b in belirtecler if re.split(r"['’]", b)[0] in GORELI_BELIRTEC]
    goreli_ad = None
    if goreli:
        if tarih is not None or len(goreli) > 1:
            return None  # hem açık tarih hem göreli ifade ya da iki göreli ifade: belirsiz, devret
        goreli_ad = GORELI_BELIRTEC[re.split(r"['’]", goreli[0])[0]]
        tarih = referans + timedelta(days=kapsam.GORELI_GUN[goreli_ad])
        belirtecler = [b for b in belirtecler if b not in goreli]
    iller, ilceler, deprem_var = set(), set(), ima
    for b in belirtecler:
        govde = re.split(r"['’]", b)[0]
        if govde.startswith(("DEPREM", "SARSINTI")):
            deprem_var = True
            continue
        if govde in BOILERPLATE:
            continue
        il = next((i for i in IL_SOZLUGU if _isim_esle(govde, i)), None)
        if il:
            iller.add(il)
            continue
        ilce = next((i for i in indeks.ilceler if _isim_esle(govde, i)), None)
        if ilce:
            ilceler.add(ilce)
            continue
        return None  # tanınmayan sözcük/sayı/olumsuzlama/ayrıntı
    if not deprem_var or tarih is None or not (iller or ilceler):
        return None
    return {"tarih": tarih, "saat": saat, "buyukluk": buyukluk, "iller": iller, "ilceler": ilceler, "goreli": goreli_ad}


# ------------------------------------------------------------------ karar
def _tr_tarih(d: date) -> str:
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}"


def _fark(a: float, b: float) -> float:
    """Ondalık sayı farkı; kayan nokta artığı eşik karşılaştırmasını bozmasın (|2,7-2,5| = 0,2000000000000002)."""
    return round(abs(a - b), 6)


def _b(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _yer_metni(p: dict, indeks: DepremIndeksi) -> str:
    parcalar = [IL_SOZLUGU[i] for i in sorted(p["iller"])] + [indeks.ilceler[i] for i in sorted(p["ilceler"])]
    return " ".join(parcalar)


def _yer_uyar(r: dict, p: dict) -> bool:
    if p["ilceler"]:
        return r["ilce"] in p["ilceler"] and (not p["iller"] or r["il"] in p["iller"])
    return r["il"] in p["iller"]


def _madde(unsur, kaynak_id, iddia, kaynak, durum, sonuc):
    return {"unsur": unsur, "kaynak_id": kaynak_id, "iddia": iddia, "kaynak": kaynak, "durum": durum,
            "sonuc": sonuc, "kural": True}


MODEL_NOTU = ("Bu sonuç model kullanılmadan, kayıtların yapılandırılmış alanlarıyla (yer, tarih, saat, büyüklük) "
              "kural katmanında verildi.")


def tahmin_mi(iddia: str) -> bool:
    """Deprem sözcüğü ve gelecek/tahmin göstergesi birlikte geçiyorsa True ("yarın deprem olacak", "bekleniyor")."""
    govdeler = [re.split(r"['’]", t)[0] for t in TOKEN_RE.findall(katla(iddia))]
    return any(g.startswith(("DEPREM", "SARSINTI")) for g in govdeler) and any(
        g in TAHMIN_SOZCUKLERI or g.startswith("TAHMIN") for g in govdeler)


def _baska_kayit_yeri_anar(p: dict, indeks: DepremIndeksi, diger_kaynaklar) -> bool:
    """Yapılandırılmış deprem kaydı olmayan (kurumsal açıklama, haber vb.) bir kaynak iddianın yerini anıyor mu?
    Öyleyse 'havuzda kayıt yok' kararı yanlış olurdu: kural katmanı yalnızca yapılandırılmış kayıtları görür."""
    isimler = [i for i in p["iller"]] + [i for i in p["ilceler"]]
    if not diger_kaynaklar or not isimler:
        return False
    for k in diger_kaynaklar:
        belirtecler = {re.split(r"['’]", b)[0] for b in TOKEN_RE.findall(katla(f"{k.get('baslik', '')} {k.get('metin', '')}"))}
        if any(_isim_esle(b, i) for b in belirtecler for i in isimler):
            return True
    return False


def deprem_karari(iddia: str, indeks: DepremIndeksi, referans: date, sonuc_olustur, nedenler: dict,
                  diger_kaynaklar=None) -> dict | None:
    """Saf deprem iddiasına kararı kodla verir; devretmesi gerekiyorsa None. `sonuc_olustur` ve `nedenler`
    (havuzda_yok / ayrinti) verifier'dan verilir (döngüsel içe aktarmayı önlemek için).
    `diger_kaynaklar`: aranan adaylar arasındaki yapılandırılmamış kayıtlar. İddianın yerini anan biri varsa
    kayıt YOKLUĞUNA dayanan karar (havuzda_yok) verilmez, iddia model yoluna devredilir."""
    if indeks.bos:
        return None
    if tahmin_mi(iddia):
        return sonuc_olustur(
            "kaynak_yok", "Havuzdaki deprem kayıtları gerçekleşmiş depremlerdir. Gelecekte olacağı ya da beklendiği "
            "söylenen bir depremle ilgili iddia bu kayıtlarla doğrulanamaz ya da çürütülemez. Bu, tahminin doğru ya da "
            "yanlış olduğu anlamına gelmez.", nedenler["havuzda_yok"], model_notu=MODEL_NOTU, katman="deprem_kurali")
    p = ayristir(iddia, indeks, referans)
    if not p:
        return None
    yer = _yer_metni(p, indeks)
    tarih_s = _tr_tarih(p["tarih"])
    ortak = {"model_notu": MODEL_NOTU, "katman": "deprem_kurali"}
    goreli_not = [f"“{p['goreli']}” ifadesi {tarih_s} olarak anlaşıldı."] if p.get("goreli") else []
    gunler = sorted({r["gun"] for r in indeks.kayitlar})
    aralik = f"Havuzdaki deprem kayıtları {_tr_tarih(gunler[0])} – {_tr_tarih(gunler[-1])} arasını kapsıyor."

    yer_kayitlari = [r for r in indeks.kayitlar if _yer_uyar(r, p)]
    devret = _baska_kayit_yeri_anar(p, indeks, diger_kaynaklar)
    if not yer_kayitlari:
        if devret:
            return None
        return sonuc_olustur("kaynak_yok", f"Havuzda {yer} için hiç deprem kaydı yok. Bu, orada deprem olmadığı "
                             "anlamına gelmez; yalnızca havuzdaki kayıtlarla karşılaştırma yapılabildi.",
                             nedenler["havuzda_yok"], zaman_notlari=list(goreli_not), **ortak)
    gun_kayitlari = [r for r in yer_kayitlari if r["gun"] == p["tarih"]]
    if not gun_kayitlari:
        if devret:
            return None
        tarihler = ", ".join(_tr_tarih(g) for g in sorted({r["gun"] for r in yer_kayitlari})[:5])
        return sonuc_olustur("kaynak_yok", f"Havuzda {yer} için {tarih_s} tarihli deprem kaydı yok (bu yer için kayıtlı "
                             f"günler: {tarihler}). Farklı tarihli bir kayıt başka bir olaydır. {aralik} Bu, depremin "
                             "olmadığı anlamına gelmez.", nedenler["havuzda_yok"], zaman_notlari=list(goreli_not), **ortak)
    adaylar = gun_kayitlari
    if p["saat"]:
        hedef = datetime.combine(p["tarih"], datetime.min.time()) + timedelta(hours=p["saat"][0], minutes=p["saat"][1])
        adaylar = [r for r in gun_kayitlari if abs((r["zaman"] - hedef).total_seconds()) <= SAAT_TOL_SN]
        if not adaylar:
            if devret:
                return None
            saatler = ", ".join(sorted({r["zaman"].strftime("%H:%M") for r in gun_kayitlari})[:6])
            return sonuc_olustur("kaynak_yok", f"Havuzda {yer} için {tarih_s} günü saat {p['saat'][0]:02d}:{p['saat'][1]:02d} "
                                 f"civarında kayıt yok (o günkü kayıt saatleri: {saatler}). Farklı saatli kayıt başka bir "
                                 "olaydır; bu, depremin olmadığı anlamına gelmez.", nedenler["havuzda_yok"],
                                 zaman_notlari=list(goreli_not), **ortak)
    kimlikler = sorted(r["id"] for r in adaylar)
    notlar = list(goreli_not)
    if any(not r["afad"] for r in adaylar):
        notlar.append("Kandilli kayıtlarında saat diliminin Türkiye saati olduğu kaynakta doğrulanmamıştır.")
    farkli = sorted({b for r in adaylar for b in r["buyukluklar"]})
    if len(farkli) > 1:
        notlar.append("Aynı olayın kayıtları büyüklükte farklı: " + ", ".join(
            f"{r['id']} ({r['kurum']}) " + "/".join(_b(b) for b in r["buyukluklar"]) for r in adaylar) + ".")

    def yer_tarih_maddeleri(r):
        m = [_madde("Yer", r["id"], yer, r["yer"], "ortusuyor", "yer uyuşuyor"),
             _madde("Tarih", r["id"], tarih_s, r["zaman"].strftime("%Y-%m-%d"), "ortusuyor", "tarih uyuşuyor")]
        if p["saat"]:
            m.append(_madde("Saat", r["id"], f"{p['saat'][0]:02d}:{p['saat'][1]:02d}", r["zaman"].strftime("%H:%M:%S"),
                            "ortusuyor", "saat uyuşuyor (en çok 2 dk fark)"))
        return m

    if not p["buyukluk"]:
        r = adaylar[0]
        return sonuc_olustur("ortusuyor", f"Havuzda {yer} için {tarih_s}" + (f" günü saat {p['saat'][0]:02d}:{p['saat'][1]:02d} civarında"
                             if p["saat"] else " tarihli") + f" deprem kaydı var ({r['id']}, {r['kurum']}): {r['satir']}",
                             guven="orta", kullanilan_kaynaklar=kimlikler, uyusan=yer_tarih_maddeleri(r), uyusmayan=[],
                             zaman_notlari=notlar, kuskulu_celiskiler=[], kapsam_ozeti=None, **ortak)

    deger, tam = p["buyukluk"]
    tol, esik = (BUYUKLUK_TOL_TAM, CELISKI_ESIK_TAM) if tam else (BUYUKLUK_TOL, CELISKI_ESIK)
    iddia_b = f"{_b(deger)} büyüklüğünde" if not tam else f"{int(deger)} büyüklüğünde"
    destek = sorted((r for r in adaylar if any(_fark(x, deger) <= tol for x in r["buyukluklar"])),
                    key=lambda r: min(_fark(x, deger) for x in r["buyukluklar"]))
    if destek:
        r = destek[0]
        kayit_b = min(r["buyukluklar"], key=lambda x: _fark(x, deger))
        maddeler = yer_tarih_maddeleri(r) + [_madde("Büyüklük", r["id"], iddia_b, r["satir"], "ortusuyor",
                                                    f"büyüklük uyuşuyor (kayıt {_b(kayit_b)})")]
        return sonuc_olustur("ortusuyor", f"{r['kurum']} kaydı {r['id']}: {r['satir']} — iddiadaki yer, tarih"
                             + (", saat" if p["saat"] else "") + f" ve büyüklük ({_b(deger)}) kayıtla uyuşuyor.",
                             guven="orta", kullanilan_kaynaklar=sorted({r["id"] for r in destek} | set(kimlikler)),
                             uyusan=maddeler, uyusmayan=[], zaman_notlari=notlar, kuskulu_celiskiler=[],
                             kapsam_ozeti=None, **ortak)

    hepsi_cok_farkli = all(_fark(x, deger) >= esik for r in adaylar for x in r["buyukluklar"])
    if p["saat"] and hepsi_cok_farkli and any(r["afad"] for r in adaylar):
        r = next(r for r in adaylar if r["afad"])
        kayit = _b(r["buyukluklar"][0])
        celiski = [_madde("Büyüklük", x["id"], iddia_b, x["satir"], "celisiyor",
                          "büyüklük uyuşmuyor (kayıt " + "/".join(_b(b) for b in x["buyukluklar"]) + ")") for x in adaylar[:3]]
        return sonuc_olustur("celisiyor", f"{tarih_s} günü saat {p['saat'][0]:02d}:{p['saat'][1]:02d} civarında {yer} için "
                             f"kayıtlı deprem {kayit} büyüklüğünde ({r['id']}, {r['kurum']}); iddiadaki {_b(deger)} büyüklüğüyle "
                             f"uyuşmuyor. Kayıt: {r['satir']}", guven="orta", kullanilan_kaynaklar=kimlikler,
                             uyusan=yer_tarih_maddeleri(r), uyusmayan=celiski, zaman_notlari=notlar,
                             kuskulu_celiskiler=[], kapsam_ozeti=None, **ortak)

    kayitli = ", ".join(_b(x) for x in sorted({x for r in adaylar for x in r["buyukluklar"]}))
    neden = ("saat belirtilmediği için aynı gün aynı yerde başka bir deprem olabilir" if not p["saat"] else
             "fark çelişki sayılacak kadar büyük değil" if not hepsi_cok_farkli else
             "yalnızca Kandilli kaydı var ve saat dilimi doğrulanmamış")
    return sonuc_olustur("kaynak_yok", f"Havuzda {yer} için {tarih_s} tarihli kayıt var (büyüklük: {kayitli}) ancak "
                         f"iddiadaki {_b(deger)} büyüklüğüyle uyuşmuyor; çelişki de sayılmadı ({neden}). Bu, iddianın "
                         "doğru ya da yanlış olduğu anlamına gelmez.", nedenler["ayrinti"], guven="dusuk",
                         kullanilan_kaynaklar=kimlikler, uyusan=[], uyusmayan=[], zaman_notlari=notlar,
                         kuskulu_celiskiler=[], kapsam_ozeti=None, **ortak)
