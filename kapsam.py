"""Dayanak - zaman ve kapsam katmanı.

Bu modül metinsel benzerliğin ötesinde şunu sorar: "Bu açıklama, iddiadaki tarihi,
süreyi ve yeri gerçekten kapsıyor mu?"

Kural tabanlıdır ve bilerek basit tutulmuştur:
  - Yalnızca kaynağın `kapsam` alanı elle girilmişse ve `kapsam.dayanak` metinleri
    kaynak metninde kelimesi kelimesine geçiyorsa çalışır.
  - Olumsuz cümlelerde ("kesinti yok", "tatil edilmedi") devre dışı kalır; o durumda
    karar yalnızca kanıt/LLM katmanına bırakılır.
  - Yalnızca belirli tarih, süre ve yer kalıplarını tanır (aşağıdaki düzenli ifadeler).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

AYLAR = {
    "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
    "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12,
}
AY_ADLARI = {v: k.capitalize() for k, v in AYLAR.items()}

SAYI_SOZCUKLERI = {
    "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6,
    "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
}
BIRIM_GUN = {"gün": 1, "hafta": 7, "ay": 30, "yıl": 365}

OLUMSUZ_RE = re.compile(
    r"\b(değil|değildir|yok|yoktur|olmayacak|olmadı|olmamıştır|edilmedi|edilmemiştir|"
    r"yapılmadı|yapılmayacak|yapılmamıştır|uygulanmayacak|uygulanmadı)\b"
)
TARIH_RE = re.compile(
    r"(?<!\d)(\d{1,2})\s+(" + "|".join(AYLAR) + r")\w*(?:\s+(\d{4}))?"
)
SURE_RE = re.compile(
    r"(?<!\w)(" + "|".join(SAYI_SOZCUKLERI) + r"|\d{1,3})\s+(gün|hafta|ay|yıl)\w*"
    r"(?=\s+(?:boyunca|süreyle|süresince|tatil|kapalı|kesil|kesinti|sürecek|devam|ara)\w*)"
)
TUM_GUN_RE = re.compile(r"(?:bütün|tüm)\s+gün\b|gün\s+boyu(?:nca)?\b|\b24\s+saat\b")
ULKE_RE = re.compile(
    r"ülke\s+(?:genelinde|geneli|çapında)|(?:tüm|bütün)\s+ülke\w*|"
    r"türkiye\s+(?:genelinde|geneli|çapında)|ülkenin\s+(?:her|tüm|bütün)\w*"
)
TUM_BIRIM_RE = re.compile(r"(?:tüm|bütün|her)\s+(?:ilçe|mahalle|ilde|şehir)\w*")


# Göreli zaman ifadeleri: değeri, ifadenin "referans günden" kaç gün ötede olduğu.
# None = tam gün çözülemiyor (örn. "bu hafta").
GORELI_GUN = {
    "bugün": 0, "bu sabah": 0, "bu akşam": 0, "bu gece": 0, "şu an": 0, "şimdi": 0,
    "dün": -1, "dün akşam": -1, "yarın": 1,
}
GORELI_RE = re.compile(
    r"(?<!\w)(" + "|".join(sorted(GORELI_GUN, key=len, reverse=True))
    + r"|bu hafta|geçen hafta|haftaya|bu ay|geçen ay|az önce|önümüzdeki\s+\w+)\w*"
)


# Tarihsiz hafta günü ("pazartesi günü"): konuşulan güne yakın (±7 gün) bir güne işaret eder.
HAFTA_GUNLERI = {"pazartesi": 0, "salı": 1, "çarşamba": 2, "perşembe": 3, "cuma": 4, "cumartesi": 5, "pazar": 6}
HAFTA_GUNU_RE = re.compile(
    r"(?<!\w)(pazartesi|salı|çarşamba|perşembe|cumartesi|cuma|pazar(?=\s+(?:günü|akşamı|sabahı)))"
    r"\w*(?:\s+(?:günü|gün|akşamı|sabahı))?"
)


def tr_kucult(metin: str) -> str:
    """Türkçe harflere duyarlı küçük harfe çevirme (İ->i, I->ı)."""
    return metin.replace("İ", "i").replace("I", "ı").lower()


# --------------------------------------------------------------- tarih yardımcıları
def iso_tarih(deger: str | None) -> date | None:
    if not deger:
        return None
    try:
        return datetime.fromisoformat(deger).date()
    except ValueError:
        return None


def tr_tarih(deger: str | date | None) -> str:
    d = deger if isinstance(deger, date) else iso_tarih(deger)
    return f"{d.day} {AY_ADLARI[d.month]} {d.year}" if d else "-"


def iddiadaki_tarihler(iddia: str) -> list[tuple[int, int, int | None, str]]:
    """(gün, ay, yıl|None, eşleşen metin) listesi."""
    sonuc = []
    for m in TARIH_RE.finditer(tr_kucult(iddia)):
        yil = int(m.group(3)) if m.group(3) else None
        sonuc.append((int(m.group(1)), AYLAR[m.group(2)], yil, m.group(0).strip()))
    return sonuc


def goreli_zaman(iddia: str) -> tuple[str, int | None, int | None] | None:
    """İddia açık tarih vermeden "bugün/yarın/pazartesi günü..." diyorsa
    (ifade, gün farkı | None, hafta günü | None) döndürür."""
    if iddiadaki_tarihler(iddia):
        return None  # açık tarih varsa o esas alınır
    k = tr_kucult(iddia)
    m = GORELI_RE.search(k)
    if m:
        return m.group(0).strip(), GORELI_GUN.get(re.sub(r"\s+", " ", m.group(1))), None
    h = HAFTA_GUNU_RE.search(k)
    if h:
        return h.group(0).strip(), None, HAFTA_GUNLERI[h.group(1)]
    return None


def goreli_parca_mi(parca: str) -> bool:
    """Parça yalnızca bir göreli zaman / hafta günü ifadesinden mi oluşuyor? (metinsel karşılaştırılamaz)"""
    k = tr_kucult(parca).strip(" .,;:")
    return bool(GORELI_RE.fullmatch(k) or HAFTA_GUNU_RE.fullmatch(k))


def kapsanan_tarihler_metni(kaynak: dict) -> str:
    kp = kaynak.get("kapsam") or {}
    tarihler = [tr_tarih(t) for t in kp.get("tarihler", [])]
    if len(kp.get("tarih_araligi", [])) == 2:
        tarihler.append(f"{tr_tarih(kp['tarih_araligi'][0])} – {tr_tarih(kp['tarih_araligi'][1])} arası")
    if tarihler:
        return ", ".join(tarihler)
    return tr_tarih(kaynak.get("gecerlilik_bitis"))


def kapsam_gunleri(kp: dict) -> list[date]:
    """`kapsam.tarihler` ile `kapsam.tarih_araligi` (başlangıç-bitiş dahil) içindeki tüm günler."""
    gunler = [g for g in (iso_tarih(t) for t in kp.get("tarihler", [])) if g]
    aralik = [iso_tarih(t) for t in kp.get("tarih_araligi", [])]
    if len(aralik) == 2 and all(aralik) and aralik[0] <= aralik[1]:
        gunler += [aralik[0] + timedelta(days=i) for i in range(min((aralik[1] - aralik[0]).days + 1, 400))]
    return sorted(set(gunler))


def _kapsanan_gunler(kaynak: dict) -> list[date]:
    kp = kaynak.get("kapsam") or {}
    gunler = kapsam_gunleri(kp)
    if gunler:
        return gunler
    bitis = iso_tarih(kaynak.get("gecerlilik_bitis"))
    if not bitis:
        return []
    ilk = iso_tarih(kaynak.get("tarih")) or bitis
    return [ilk + timedelta(days=i) for i in range(min((bitis - ilk).days + 1, 400))]


def _turetilmis_gunler(kaynak: dict) -> set[date]:
    """`kapsam` olmayan kaynak için: metindeki açık tarihler + yayım tarihi (yılsız tarih yayım yılına varsayılır).
    Metinde açık tarih yoksa (zamandan bağımsız rehber/duyuru) boş döner: bilinmeyen 'dışında' sayılmaz."""
    yayim = iso_tarih(kaynak.get("tarih"))
    acik: set[date] = set()
    for gun, ay, yil, _ in iddiadaki_tarihler(kaynak.get("metin") or ""):
        yil = yil or (yayim.year if yayim else None)
        if yil:
            try:
                acik.add(date(yil, ay, gun))
            except ValueError:
                pass
    if not acik:
        return set()
    return acik | ({yayim} if yayim else set())


def zaman_kapsami_disinda(kaynak: dict, gun_farki: int | None, referans: date,
                          hafta_gunu: int | None = None) -> bool:
    """Göreli ifadenin ("bugün", "pazartesi günü") gösterdiği gün, açıklamanın kapsadığı
    günlerin dışında mı?  Kapsam bilgisi yoksa False döner (bilinmeyen 'dışında' sayılmaz).
    """
    gunler = _kapsanan_gunler(kaynak)
    if not gunler:
        # Elle girilmiş kurumsal kayıtlarda kapsam bilgisi yoktur. Kaynağın günleri yayım tarihi ve metindeki açık
        # tarihlerdir (kesikli kümedir, aralık değil): 2020 tarihli bir haber "bugün" iddiasını onaylayamaz.
        turetilmis = _turetilmis_gunler(kaynak)
        if not turetilmis:
            return False
        if hafta_gunu is not None:
            return not any(g.weekday() == hafta_gunu and abs((g - referans).days) <= 7 for g in turetilmis)
        if gun_farki is not None:
            return (referans + timedelta(days=gun_farki)) not in turetilmis
        return all(abs((referans - g).days) > 31 for g in turetilmis)
    if hafta_gunu is not None:  # tarihsiz hafta günü: referansa ±7 gün yakın, aynı hafta günü olmalı
        return not any(g.weekday() == hafta_gunu and abs((g - referans).days) <= 7 for g in gunler)
    if gun_farki is not None:
        return not (min(gunler) <= referans + timedelta(days=gun_farki) <= max(gunler))
    # "bu hafta" gibi tam gün çözülemeyen ifade: referanstan 31 günden uzaksa kapsam dışı say.
    return (referans - max(gunler)).days > 31 or (min(gunler) - referans).days > 31


def kaynak_sorunlari(kaynak: dict) -> list[str]:
    """Kaynak kaydındaki şema sorunlarını listeler (boşsa kayıt geçerli)."""
    sorunlar = []
    for alan in ("id", "kurum", "baslik", "tarih", "url", "metin"):
        if not kaynak.get(alan):
            sorunlar.append(f"'{alan}' alanı eksik")
    for alan in ("tarih", "gecerlilik_bitis"):
        if kaynak.get(alan) and iso_tarih(kaynak[alan]) is None:
            sorunlar.append(f"'{alan}' ISO biçiminde (YYYY-AA-GG) olmalı")
    kapsam = kaynak.get("kapsam") or {}
    for t in kapsam.get("tarihler", []):
        if iso_tarih(t) is None:
            sorunlar.append(f"kapsam.tarihler içinde geçersiz tarih: {t}")
    aralik = kapsam.get("tarih_araligi")
    if aralik is not None:
        d = [iso_tarih(x) for x in aralik] if isinstance(aralik, list) and len(aralik) == 2 else []
        if len(d) != 2 or not all(d) or d[0] > d[1]:
            sorunlar.append("kapsam.tarih_araligi [başlangıç, bitiş] biçiminde geçerli ISO tarihler olmalı")
    for ad, parca in (kapsam.get("dayanak") or {}).items():
        if parca not in kaynak.get("metin", ""):
            sorunlar.append(f"kapsam.dayanak.{ad} kaynak metninde kelimesi kelimesine geçmiyor")
    return sorunlar


# ------------------------------------------------------------------ kural bulguları
def _madde(unsur: str, iddia_parcasi: str, dayanak: str, kaynak: dict, durum: str) -> dict:
    ek = {"celisiyor": "çelişkisi", "ortusuyor": "örtüşmesi"}[durum]
    return {
        "unsur": unsur, "iddia": iddia_parcasi, "kaynak": dayanak,
        "kaynak_id": kaynak["id"], "durum": durum, "sonuc": f"{unsur} {ek}", "kural": True,
    }


def _saat_suresi(aralik: list[str]) -> float | None:
    try:
        (s1, d1), (s2, d2) = [map(int, x.split(":")) for x in aralik]
        dakika = s2 * 60 + d2 - s1 * 60 - d1
        return (dakika + 24 * 60 if dakika <= 0 else dakika) / 60  # gece aşan aralık: ertesi güne sarar
    except (ValueError, TypeError):
        return None


def kapsam_bulgulari(iddia: str, kaynak: dict, referans: date | None = None) -> list[dict]:
    """İddiayı kaynağın tarih/süre/yer kapsamıyla kuralla karşılaştırır.

    Her madde, kaynaktaki kelimesi kelimesine bir `dayanak` alıntısına bağlıdır;
    dayanak yoksa o unsur için bulgu üretilmez.
    """
    kapsam = kaynak.get("kapsam")
    if not kapsam:
        return []
    kucuk = tr_kucult(iddia)
    if OLUMSUZ_RE.search(kucuk):
        return []  # olumsuz cümlede kural katmanı çalışmaz (yanlış alarm riski)
    dayanak = kapsam.get("dayanak") or {}
    bulgular: list[dict] = []

    # Tarih
    tarihler = iddiadaki_tarihler(iddia)
    kaynak_tarihleri = kapsam_gunleri(kapsam)
    if tarihler and kaynak_tarihleri and dayanak.get("tarih"):
        kapsanmayan = []
        for gun, ay, yil, metin in tarihler:
            if not any(
                kt and kt.day == gun and kt.month == ay and (yil is None or kt.year == yil)
                for kt in kaynak_tarihleri
            ):
                kapsanmayan.append(metin)
        if kapsanmayan:
            bulgular.append(_madde("Tarih", kapsanmayan[0], dayanak["tarih"], kaynak, "celisiyor"))
        else:
            bulgular.append(_madde("Tarih", tarihler[0][3], dayanak["tarih"], kaynak, "ortusuyor"))

    # Göreli zaman ("bugün", "yarın"): yalnızca açıklamanın kapsadığı güne denk geliyorsa örtüşme sayılır.
    # Denk gelmiyorsa burada çelişki ÜRETİLMEZ; kaynak karşılaştırmadan çıkarılır (bkz. verifier).
    goreli = goreli_zaman(iddia)
    if (goreli and (goreli[1] is not None or goreli[2] is not None)
            and kaynak_tarihleri and dayanak.get("tarih")
            and not zaman_kapsami_disinda(kaynak, goreli[1], referans or date.today(), goreli[2])):
        bulgular.append(_madde("Tarih", goreli[0], dayanak["tarih"], kaynak, "ortusuyor"))

    # Süre (gün/hafta/ay)
    m = SURE_RE.search(kucuk)
    if m and kapsam.get("azami_gun") and dayanak.get("sure"):
        sayi = SAYI_SOZCUKLERI.get(m.group(1)) or int(m.group(1))
        gun = sayi * BIRIM_GUN[m.group(2)]
        durum = "celisiyor" if gun > kapsam["azami_gun"] else "ortusuyor"
        bulgular.append(_madde("Süre", m.group(0).strip(), dayanak["sure"], kaynak, durum))

    # Süre ("bütün gün" ↔ saat aralığı)
    m = TUM_GUN_RE.search(kucuk)
    if m and kapsam.get("saat_araligi") and dayanak.get("saat"):
        saat = _saat_suresi(kapsam["saat_araligi"])
        if saat is not None and saat < 24:
            bulgular.append(_madde("Süre", m.group(0).strip(), dayanak["saat"], kaynak, "celisiyor"))

    # Yer
    m = ULKE_RE.search(kucuk)
    ulke_dayanagi = dayanak.get("yer_ulke") or dayanak.get("yer")  # yer_ulke yoksa yer alıntısı da kanıttır
    if m and ulke_dayanagi:
        sinirli = kapsam.get("yer_sinirli") or kapsam.get("yer_duzeyi", "ulke") != "ulke"
        if sinirli:
            bulgular.append(_madde("Yer", m.group(0).strip(), ulke_dayanagi, kaynak, "celisiyor"))
    else:
        m = TUM_BIRIM_RE.search(kucuk)
        if m and kapsam.get("yer_sinirli") and dayanak.get("yer"):
            bulgular.append(_madde("Yer", m.group(0).strip(), dayanak["yer"], kaynak, "celisiyor"))
    return bulgular


def kapsam_ozeti(kaynak: dict, celiski_maddeleri: list[dict]) -> str | None:
    """Örn: 'Bu açıklama yalnızca 6 Şubat 2026 ... kapsıyor. İddiadaki "bir hafta" (süre) ...'"""
    ozet = (kaynak.get("kapsam") or {}).get("ozet")
    if not ozet or not celiski_maddeleri:
        return None
    parcalar = [
        f'İddiadaki "{m["iddia"]}" ({m["unsur"].lower()}) bu kapsamın dışında kalıyor.'
        for m in celiski_maddeleri
    ]
    return f"Bu açıklama {ozet}. " + " ".join(parcalar)


# --------------------------------------------------------------------- zaman bilgisi
def zaman_bilgisi(kaynak: dict) -> dict[str, str]:
    """Kaynağın yayımlanma, sisteme alınma, geçerlilik ve güncelleme bilgisi."""
    bilgi = {"Yayımlanma": tr_tarih(kaynak.get("tarih"))}
    if kaynak.get("sisteme_alinma"):
        bilgi["Sisteme alınma"] = kaynak["sisteme_alinma"].replace("T", " ")
    bilgi["Geçerlilik sonu"] = tr_tarih(kaynak["gecerlilik_bitis"]) if kaynak.get("gecerlilik_bitis") else "belirtilmemiş"
    guncellemeler = kaynak.get("guncelleme") or []
    bilgi["Güncelleme"] = (
        "; ".join(f"{tr_tarih(g.get('tarih'))}: {g.get('not', '')}" for g in guncellemeler)
        if guncellemeler else "kayıtlı güncelleme yok"
    )
    return bilgi


def zaman_notlari(kaynak: dict, iddia: str, referans: date | None = None) -> list[str]:
    """Eski bir açıklamanın yeni bir olay için kullanılıp kullanılmadığını işaretleyen notlar."""
    referans = referans or date.today()
    notlar = []
    bitis = iso_tarih(kaynak.get("gecerlilik_bitis"))
    tarihler = iddiadaki_tarihler(iddia)
    if bitis:
        if tarihler:
            disarida = [
                metin for gun, ay, yil, metin in tarihler
                if (yil or bitis.year, ay, gun) > (bitis.year, bitis.month, bitis.day)
            ]
            if disarida:
                notlar.append(
                    f"[{kaynak['id']}] Açıklama {tr_tarih(bitis)} tarihine kadar geçerli; "
                    f'iddiadaki "{disarida[0]}" bu sürenin dışında.'
                )
        elif bitis < referans:
            notlar.append(
                f"[{kaynak['id']}] Bu açıklama {tr_tarih(bitis)} tarihine kadar geçerliydi; "
                "iddiada tarih yok, bu yüzden daha yeni bir olaya ilişkin olabilir ve bu açıklama "
                "o olayı kapsamayabilir."
            )
    if kaynak.get("yerine_gecen"):
        notlar.append(f"[{kaynak['id']}] Bu açıklamanın yerine {kaynak['yerine_gecen']} numaralı açıklama geçmiş.")
    return notlar


# -------------------------------------------------- aynı olay, farklı kurum açıklamaları
def ayni_olay_kaynaklari(kaynaklar: list[dict], idler: list[str]) -> list[dict]:
    """Verilen kaynaklarla aynı `olay_kodu`nu paylaşan tüm kaynaklar (en az 2 ise döner)."""
    kodlar = {k["olay_kodu"] for k in kaynaklar if k["id"] in idler and k.get("olay_kodu")}
    bulunan = [k for k in kaynaklar if k.get("olay_kodu") in kodlar]
    return bulunan if len(bulunan) >= 2 else []


def karsilastirma_satirlari(kaynaklar: list[dict]) -> list[dict]:
    satirlar = []
    for k in kaynaklar:
        kp = k.get("kapsam") or {}
        saat = kp.get("saat_araligi")
        satirlar.append({
            "Kaynak": k["id"],
            "Kurum": k["kurum"],
            "Yayım": tr_tarih(k.get("tarih")),
            "Bölge": kp.get("yer", "-"),
            "Saat": f"{saat[0]}–{saat[1]}" if saat else "-",
            "Yetki kapsamı": kp.get("yetki", "-"),
        })
    return satirlar


def farklilik_nedenleri(kaynaklar: list[dict]) -> list[str]:
    """Açıklamalar arasında nelerin farklı olduğunu listeler; tek bir sonuca zorlamaz."""
    if len(kaynaklar) < 2:
        return []
    satirlar = karsilastirma_satirlari(kaynaklar)
    nedenler = []
    for alan, ad in (("Bölge", "Bölge kapsamı"), ("Saat", "Saat aralığı"),
                     ("Yetki kapsamı", "Yetki kapsamı"), ("Yayım", "Yayım tarihi"),
                     ("Kurum", "Yayımlayan kurum")):
        degerler = {s[alan] for s in satirlar}
        if len(degerler) > 1:
            ayrinti = "; ".join(f"{s['Kaynak']}: {s[alan]}" for s in satirlar)
            nedenler.append(f"{ad} farklı ({ayrinti}).")
    return nedenler


# --------------------------------------------------------------- kanıt kartı unsurları
_YER_KELIMELERI = re.compile(r"\b(ilçe\w*|ülke\w*|ilimiz\w*|il|bölge\w*|mahalle\w*|şehir\w*|geneli\w*|genelinde)\b")
_SURE_KELIMELERI = re.compile(r"\b(saat\w*|hafta\w*|ay|gün\w*|boyunca|süre\w*)\b|\d{1,2}[.:]\d{2}")


def unsur_belirle(parca: str) -> str:
    """İddia parçasını Tarih / Süre / Yer / Sayı / Olay olarak kabaca sınıflar."""
    k = tr_kucult(parca)
    if TARIH_RE.search(k) or goreli_parca_mi(parca):
        return "Tarih"
    if _SURE_KELIMELERI.search(k):
        return "Süre"
    if _YER_KELIMELERI.search(k):
        return "Yer"
    if re.search(r"\d", k):
        return "Sayı"
    return "Olay"


def kanit_karti_satirlari(uyusan: list[dict], uyusmayan: list[dict]) -> list[dict]:
    """Arayüzdeki kanıt kartı: unsur / iddia / resmî açıklama / sonuç."""
    satirlar = []
    for m in uyusmayan + uyusan:
        unsur = m.get("unsur", "Olay")
        ad = "Konu" if unsur == "Olay" else unsur
        ek = "çelişkisi" if m.get("durum") == "celisiyor" else "örtüşmesi"
        satirlar.append({
            "Karşılaştırılan unsur": unsur,
            "İddia": m["iddia"],
            "Resmî açıklama": f"{m['kaynak']} ({m['kaynak_id']})",
            "Sonuç": f"{ad} {ek}",
        })
    return satirlar
