"""Dayanak - kaynak toplama ajanı (üçüncü ajan).

İzlenen kurum adreslerinden (RSS/Atom akışı ya da tek sayfa) yeni resmî açıklamaları toplayıp
havuza girecek ADAY olarak saklar. Diğer iki ajanla aynı düzen geçerlidir:

  1. Toplayıcı yalnızca ADAY üretir (`data/toplama_adaylari.json`). `sources.json` yalnızca bir
     insan `onayla` dediğinde değişir.
  2. Bu ajanda model YOKTUR: akış ayrıştırma ve metin çıkarma kuralla yapılır. Bu bilerek yapıldı;
     toplanan metnin içeriğini bir model yorumlamasın. (Onaylanan kaynağın kapsamını sonradan
     `ajanlar.py kapsam-oner` çıkarır.)
  3. Kibar ve temkinli toplar: robots.txt'e uyar, aynı siteye art arda istek atmadan bekler,
     boyut ve süre sınırı koyar, farklı siteye yönlenen yönlendirmeleri reddeder, JavaScript
     çalıştırmaz. Yapılandırmada `kullanim_kosulu_kontrol_edildi: true` yazmayan adres ATLANIR.

Ek kurum bağdaştırıcıları: kaynak_adaptorleri.py (AFAD/Kandilli deprem, MGM uyarı, kurum liste).

Eski genel ayrıştırıcı sınırları: RSS 2.0 / Atom ve tek sayfa. Çok sayfalı site gezme, JavaScript ile yüklenen
içerik, giriş gerektiren sayfalar, PDF yok. Otomatik zamanlama ve bildirim yok (komutu elle ya da
işletim sistemi zamanlayıcısıyla çalıştırın). Gerçek sitelerde denenmemiştir; birim testleri yerel
sahte sunucu ve sahte getirici kullanır. Bir sayfadaki ana metni yanlış seçebilir: onaydan önce
editör metni kaynakla karşılaştırmalıdır.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.robotparser import RobotFileParser

from kapsam import iso_tarih, kaynak_sorunlari
from verifier import KAYNAK_DOSYASI, VERI_DIZINI, kaynaklari_yukle

IZLENEN_DOSYA = VERI_DIZINI / "izlenen_kaynaklar.json"
ADAY_DOSYASI = VERI_DIZINI / "toplama_adaylari_gercek.json"
ILETISIM = os.environ.get("DAYANAK_TOPLAYICI_ILETISIM", "iletisim-bilgisi-girilmedi")
KULLANICI_AJANI = f"DayanakToplayici/0.1 (arastirma prototipi; iletisim: {ILETISIM})"
ZAMAN_ASIMI = 15
BEKLEME_SN = 2.0          # aynı siteye art arda istekler arası en az bekleme
EN_FAZLA_BAYT = 2_000_000
EN_FAZLA_METIN = 6000
EN_AZ_METIN = 40
EN_FAZLA_OGE = 20


# ------------------------------------------------------------------------ ağ katmanı
class _AyniSiteYonlendirme(urllib.request.HTTPRedirectHandler):
    """Yalnızca aynı siteye (aynı alan adı) yönlenmeye izin verir; robots.txt kontrolü o siteye aittir."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            raise urllib.error.URLError(f"başka bir siteye yönlendirme reddedildi: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def getir(url: str) -> tuple[int, dict, bytes]:
    """(durum kodu, başlıklar, içerik). Ağ hatasında URLError/OSError yükseltir; testlerde değiştirilir."""
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        raise ValueError(f"yalnızca http/https adresleri toplanır: {url}")
    istek = urllib.request.Request(url, headers={"User-Agent": KULLANICI_AJANI, "Accept": "*/*"})
    acik = urllib.request.build_opener(_AyniSiteYonlendirme)
    try:
        with acik.open(istek, timeout=ZAMAN_ASIMI) as y:
            veri = y.read(EN_FAZLA_BAYT + 1)
            if len(veri) > EN_FAZLA_BAYT:
                raise ValueError(f"içerik {EN_FAZLA_BAYT} baytı aşıyor: {url}")
            return y.status, dict(y.headers.items()), veri
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()) if e.headers else {}, b""


class Toplayici:
    """robots.txt uyumlu, bekleme yapan getirici. `getirici` ve `uyku` testlerde değiştirilir."""

    def __init__(self, getirici=getir, uyku=time.sleep, saat=time.monotonic):
        self.getirici, self.uyku, self.saat = getirici, uyku, saat
        self._robots: dict[str, RobotFileParser | bool] = {}
        self._son_istek: dict[str, float] = {}

    def _bekle(self, host: str) -> None:
        simdi = self.saat()
        gecen = simdi - self._son_istek.get(host, -1e9)
        if gecen < BEKLEME_SN:
            self.uyku(BEKLEME_SN - gecen)
        self._son_istek[host] = self.saat()

    def _robots_izin(self, url: str) -> bool:
        p = urllib.parse.urlsplit(url)
        anahtar = f"{p.scheme}://{p.netloc}"
        if anahtar not in self._robots:
            self._bekle(p.netloc)
            try:
                durum, _b, icerik = self.getirici(f"{anahtar}/robots.txt")
            except (OSError, ValueError):
                durum, icerik = 599, b""
            if durum == 200:
                rp = RobotFileParser()
                rp.parse(icerik.decode("utf-8", errors="replace").splitlines())
                self._robots[anahtar] = rp
            elif 400 <= durum < 500:
                self._robots[anahtar] = True      # robots.txt yok: kısıtlama yok (RFC 9309)
            else:
                self._robots[anahtar] = False     # ulaşılamıyor/5xx: temkinli davran, toplama
        r = self._robots[anahtar]
        return r if isinstance(r, bool) else r.can_fetch(KULLANICI_AJANI, url)

    def al(self, url: str) -> str:
        """İzin varsa içeriği METİN olarak getirir. İzin yoksa/hata varsa PermissionError/OSError/ValueError."""
        if not self._robots_izin(url):
            raise PermissionError(f"robots.txt izin vermiyor ya da okunamadı: {url}")
        self._bekle(urllib.parse.urlsplit(url).netloc)
        durum, basliklar, icerik = self.getirici(url)
        if durum != 200:
            raise OSError(f"HTTP {durum}: {url}")
        return metne_cevir(icerik, basliklar)


def metne_cevir(icerik: bytes, basliklar: dict | None = None) -> str:
    kume = "utf-8"
    ct = (basliklar or {}).get("Content-Type", "") or (basliklar or {}).get("content-type", "")
    m = re.search(r"charset=([\w\-]+)", ct, re.I)
    if m:
        kume = m.group(1)
    else:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", icerik[:2048], re.I)
        if m:
            kume = m.group(1).decode("ascii", "ignore")
    try:
        return icerik.decode(kume, errors="replace")
    except LookupError:
        return icerik.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ metin çıkarma
class _SayfaMetni(HTMLParser):
    ATLA = {"script", "style", "nav", "header", "footer", "aside", "noscript", "form", "svg", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.atla_derinlik = 0
        self.makale_derinlik = 0
        self.tum, self.makale = [], []
        self.baslik, self.h1, self.tarih = "", "", None
        self._etiket_yigini: list[str] = []
        self._yakala: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._etiket_yigini.append(tag)
        if tag in self.ATLA:
            self.atla_derinlik += 1
        if tag in ("article", "main"):
            self.makale_derinlik += 1
        if tag in ("title", "h1") and not (self.baslik if tag == "title" else self.h1):
            self._yakala = tag
        if tag == "meta" and a.get("property") in ("article:published_time", "og:published_time"):
            self.tarih = self.tarih or a.get("content")
        if tag == "time" and a.get("datetime"):
            self.tarih = self.tarih or a["datetime"]

    def handle_endtag(self, tag):
        if tag in self.ATLA and self.atla_derinlik:
            self.atla_derinlik -= 1
        if tag in ("article", "main") and self.makale_derinlik:
            self.makale_derinlik -= 1
        if self._yakala == tag:
            self._yakala = None
        if self._etiket_yigini:
            self._etiket_yigini.pop()

    def handle_data(self, veri):
        s = " ".join(veri.split())
        if not s:
            return
        if self._yakala == "title":
            self.baslik += s
        elif self._yakala == "h1":
            self.h1 += s
        if self.atla_derinlik:
            return
        self.tum.append(s)
        if self.makale_derinlik:
            self.makale.append(s)


def sayfa_ayikla(html: str) -> dict:
    """{'baslik', 'metin', 'tarih'}: <article>/<main> varsa yalnızca onu, yoksa sayfa gövdesini alır."""
    p = _SayfaMetni()
    p.feed(html)
    makale = " ".join(p.makale)
    metin = makale if len(makale) >= EN_AZ_METIN else " ".join(p.tum)
    return {"baslik": (p.h1 or p.baslik).strip(), "metin": metin.strip(), "tarih": _iso(p.tarih)}


def _iso(deger: str | None) -> str | None:
    """RSS (RFC 822) ya da ISO tarihini 'YYYY-AA-GG'ye çevirir; çözülemezse None."""
    if not deger:
        return None
    try:
        return parsedate_to_datetime(deger).date().isoformat()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(deger.strip().replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def _html_metni(parca: str) -> str:
    return sayfa_ayikla(f"<main>{parca}</main>")["metin"]


def akis_ayikla(xml: str) -> list[dict]:
    """RSS 2.0 ya da Atom akışından [{'baslik','url','tarih','metin'}] çıkarır."""
    if "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
        raise ValueError("DOCTYPE/ENTITY içeren akış güvenlik nedeniyle reddedildi")
    xml = re.sub(r"^\s*<\?xml[^>]*\?>", "", xml)  # metin zaten çözüldü; bildirimdeki karakter kümesi çakışmasın
    kok = ET.fromstring(xml)
    yerel = lambda e: e.tag.rsplit("}", 1)[-1]
    ogeler = [e for e in kok.iter() if yerel(e) in ("item", "entry")]
    sonuc = []
    for e in ogeler:
        alan = {}
        for c in e:
            ad = yerel(c)
            if ad == "link":
                alan.setdefault("link", c.get("href") or (c.text or "").strip())
            else:
                alan.setdefault(ad, (c.text or "").strip())
        govde = alan.get("encoded") or alan.get("content") or alan.get("description") or alan.get("summary") or ""
        sonuc.append({
            "baslik": alan.get("title", ""), "url": alan.get("link", ""),
            "tarih": _iso(alan.get("pubDate") or alan.get("published") or alan.get("updated") or alan.get("date")),
            "metin": _html_metni(govde),
        })
    return sonuc


# ------------------------------------------------------------------ adaylar
def metin_ozeti(metin: str) -> str:
    return hashlib.sha256(" ".join(metin.split()).encode("utf-8")).hexdigest()[:16]


def yapilandirma_yukle(yol: Path = IZLENEN_DOSYA) -> list[dict]:
    return json.loads(Path(yol).read_text(encoding="utf-8")) if Path(yol).exists() else []


def yukle(yol: Path = ADAY_DOSYASI) -> list[dict]:
    return json.loads(Path(yol).read_text(encoding="utf-8")) if Path(yol).exists() else []


def kaydet(liste: list[dict], yol: Path = ADAY_DOSYASI) -> None:
    Path(yol).write_text(json.dumps(liste, ensure_ascii=False, indent=2), encoding="utf-8")


def simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _buyukluk(oge: dict) -> float | None:
    """Deprem öğesinin büyüklüğü: AFAD tek değer, Kandilli MD/ML/Mw içinden en büyüğü."""
    veri = oge.get("veri") or {}
    deger = veri.get("buyukluk")
    if isinstance(deger, (int, float)) and not isinstance(deger, bool):
        return float(deger)
    ham = veri.get("buyuklukler")
    if isinstance(ham, dict):
        sayilar = [float(v) for v in ham.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if sayilar:
            return max(sayilar)
    return None


def esik_degeri(girdi: dict) -> float | None:
    """`en_az_buyukluk` ayarını doğrular; yoksa None (süzme yok)."""
    ham = girdi.get("en_az_buyukluk")
    if ham is None:
        return None
    if isinstance(ham, bool) or not isinstance(ham, (int, float)) or not 0 <= ham <= 10:
        raise ValueError(f"en_az_buyukluk 0 ile 10 arasında bir sayı olmalı, bulunan: {ham!r}")
    return float(ham)


def esik_uygula(ogeler: list[dict], esik: float) -> tuple[list[dict], int]:
    """Eşiğin altındaki GERÇEKLEŞEN DEPREM kayıtlarını eler. Büyüklüğü okunamayan kayıt elenmez
    (sessizce kaybolmasın, editör görsün); deprem olmayan öğelere dokunulmaz."""
    kalan, atlanan = [], 0
    for oge in ogeler:
        deprem = (oge.get("veri") or {}).get("kayit_turu") == "gerceklesen_deprem"
        buyukluk = _buyukluk(oge) if deprem else None
        if deprem and buyukluk is not None and buyukluk < esik:
            atlanan += 1
            continue
        kalan.append(oge)
    return kalan, atlanan


def kaynak_topla(girdi: dict, t: Toplayici, istatistik: dict | None = None) -> tuple[list[dict], list[str]]:
    """Bir izlenen adresten ham öğeler toplar. (öğeler, uyarılar). Erişilemeyen adres uyarı olur, çökmez."""
    uyarilar: list[str] = []
    if not girdi.get("etkin", True):
        return [], [f"{girdi.get('ad', '?')}: devre dışı"]
    if girdi.get("kullanim_kosulu_kontrol_edildi") is not True:
        return [], [f"{girdi.get('ad', '?')}: ATLANDI — kullanim_kosulu_kontrol_edildi: true yazılmamış "
                    "(sitenin kullanım koşullarını kontrol edin)"]
    if girdi.get("tur") in {"afad_deprem", "kandilli_deprem", "mgm_uyari", "kurum_liste"}:
        try:
            from kaynak_adaptorleri import topla as kurumdan_topla
            ogeler, notlar = kurumdan_topla(girdi, t)
            esik = esik_degeri(girdi)
            if esik is not None:
                # Kesmeden ÖNCE uygulanır: en_fazla, eşik üstü kayıtlar içinden en yenileri seçer.
                ogeler, atlanan = esik_uygula(ogeler, esik)
                if istatistik is not None:
                    istatistik["esik_alti_atlanan"] = atlanan
            return ogeler[:min(500, max(1, int(girdi.get("en_fazla", 20))))], notlar
        except (OSError, ValueError, PermissionError, ImportError) as exc:
            return [], [f"{girdi.get('ad', '?')}: TOPLAMA TAMAMLANAMADI — {exc}"]
    url = girdi["url"]
    try:
        govde = t.al(url)
    except (PermissionError, OSError, ValueError) as e:
        return [], [f"{girdi['ad']}: {e}"]
    if girdi.get("tur") == "rss":
        try:
            ogeler = akis_ayikla(govde)
        except (ET.ParseError, ValueError) as e:
            return [], [f"{girdi['ad']}: akış ayrıştırılamadı: {e}"]
        ogeler = ogeler[: int(girdi.get("en_fazla", EN_FAZLA_OGE))]
        if girdi.get("tam_metin"):  # akıştaki özet yetmezse her öğenin sayfasını da getir
            for o in ogeler:
                if o["url"] and len(o["metin"]) < 400:
                    try:
                        s = sayfa_ayikla(t.al(o["url"]))
                        o["metin"] = s["metin"] or o["metin"]
                        o["tarih"] = o["tarih"] or s["tarih"]
                        o["baslik"] = o["baslik"] or s["baslik"]
                    except (PermissionError, OSError, ValueError) as e:
                        uyarilar.append(f"{girdi['ad']}: tam metin alınamadı ({o['url']}): {e}")
        return ogeler, uyarilar
    if girdi.get("tur") == "sayfa":
        s = sayfa_ayikla(govde)
        return [{"baslik": s["baslik"], "url": url, "tarih": s["tarih"], "metin": s["metin"]}], uyarilar
    return [], [f"{girdi['ad']}: bilinmeyen tür {girdi.get('tur')!r} ('rss' ya da 'sayfa' olmalı)"]


def topla(girdiler: list[dict], mevcut_kaynaklar: list[dict], mevcut_adaylar: list[dict],
          t: Toplayici | None = None, zaman: str | None = None, rapor: list | None = None) -> tuple[list[dict], list[str]]:
    """Tüm izlenen adresleri tarar; yeni ya da değişmiş açıklamalar için aday döndürür (kaydetmez)."""
    t = t or Toplayici()
    zaman = zaman or simdi()
    kaynak_url = {k["url"]: k for k in mevcut_kaynaklar}
    gorulen = {(a["url"], a["metin_ozeti"]) for a in mevcut_adaylar}
    yeni, uyarilar = [], []
    for g in girdiler:
        ist = {}
        ogeler, uy = kaynak_topla(g, t, ist)
        esik_alti = ist.get("esik_alti_atlanan", 0)
        if ogeler:
            durum = "okundu" if not uy else "kismi_veya_uyarili"
        elif esik_alti and not uy:
            durum = "okundu_esik_ustu_kayit_yok"  # sayfa okundu; hepsi en_az_buyukluk altında
        else:
            durum = "oge_yok_ayrintiyi_incele"
        entry={"ad": g.get("ad"), "url": g.get("url"), "tur": g.get("tur"),
               "okunan_oge":len(ogeler), "uyarilar":list(uy), "durum":durum,
               "en_az_buyukluk":g.get("en_az_buyukluk"), "esik_alti_atlanan":esik_alti,
               "yeni_aday":0,"adaylarda_zaten_var":0,"havuzda_zaten_var":0,"gecersiz_oge":0}
        if rapor is not None:
            rapor.append(entry)
        uyarilar += uy
        for o in ogeler:
            metin = o["metin"][:EN_FAZLA_METIN]
            if len(metin) < EN_AZ_METIN or not o["url"] or not o["baslik"]:
                entry["gecersiz_oge"] += 1
                uyarilar.append(f"{g['ad']}: atlandı (metin/başlık/bağlantı eksik ya da çok kısa): {o['url'] or o['baslik']!r}")
                continue
            ozet = metin_ozeti(metin)
            if (o["url"], ozet) in gorulen:
                entry["adaylarda_zaten_var"] += 1
                continue
            onceki = kaynak_url.get(o["url"])
            if onceki and metin_ozeti(onceki["metin"]) == ozet:
                entry["havuzda_zaten_var"] += 1
                continue
            gorulen.add((o["url"], ozet))
            entry["yeni_aday"] += 1
            yeni.append({
                "id": hashlib.sha1(f"{o['url']}|{ozet}".encode()).hexdigest()[:8], "durum": "aday",
                "ad": g["ad"], "kurum": g.get("kurum", g["ad"]), "baslik": o["baslik"], "url": o["url"],
                "tarih": o["tarih"], "metin": metin, "metin_ozeti": ozet, "getirme_zamani": zaman,
                "veri": o.get("veri", {}), "provenans": o.get("provenans", {}),
                "kisaltildi": len(o["metin"]) > EN_FAZLA_METIN,
                "guncelleme_adayi": bool(onceki), "onceki_kaynak_id": onceki["id"] if onceki else None,
                "editor_kontrol": sorted(
                    {"metni_kaynakla_karsilastir"} | set(o.get("editor_ek", []))
                    | ({"tarih_yok"} if not o["tarih"] else set())
                    | ({"metin_kisaltildi"} if len(o["metin"]) > EN_FAZLA_METIN else set())
                    | ({"mevcut_kaynagin_guncellemesi"} if onceki else set())),
            })
    return yeni, uyarilar


def kontrol(yapilandirma: Path = IZLENEN_DOSYA, aday_yolu: Path = ADAY_DOSYASI,
            kaynak_yolu: Path = KAYNAK_DOSYASI, t: Toplayici | None = None) -> tuple[list[dict], list[str]]:
    """Yapılandırmadaki adresleri tarar ve yeni adayları kaydeder. sources.json'a DOKUNMAZ."""
    mevcut = yukle(aday_yolu)
    kaynak_raporu = []
    yeni, uyarilar = topla(yapilandirma_yukle(yapilandirma), kaynaklari_yukle(kaynak_yolu), mevcut, t, rapor=kaynak_raporu)
    if yeni:
        kaydet(mevcut + yeni, aday_yolu)
    rapor = {"kontrol_zamani": simdi(), "yapilandirma": str(yapilandirma),
             "yeni_aday_sayisi": len(yeni), "uyarilar": uyarilar, "kaynaklar": kaynak_raporu,
             "not": "Sıfır yeni aday, uyarı/deprem olmadığı anlamına gelmez; tekrarlar da elenir."}
    rapor_yolu = Path(aday_yolu).with_name("toplama_son_kontrol.json")
    rapor_yolu.parent.mkdir(parents=True, exist_ok=True)
    rapor_yolu.write_text(json.dumps(rapor, ensure_ascii=False, indent=2), encoding="utf-8")
    return yeni, uyarilar


# ---------------------------------------------------------------------- onay
def _bul(liste: list[dict], aday_id: str) -> dict:
    for a in liste:
        if a["id"] == aday_id:
            if a["durum"] != "aday":
                raise ValueError(f"{aday_id} numaralı aday zaten '{a['durum']}' durumunda.")
            return a
    raise ValueError(f"{aday_id} numaralı aday bulunamadı.")


def sonraki_kaynak_id(kaynaklar: list[dict]) -> str:
    sayilar = [int(m.group(1)) for k in kaynaklar if (m := re.fullmatch(r"K(\d+)", k["id"]))]
    return f"K{(max(sayilar) if sayilar else 0) + 1:03d}"


def onayla(aday_id: str, onaylayan: str, aday_yolu: Path = ADAY_DOSYASI, kaynak_yolu: Path = KAYNAK_DOSYASI,
           tarih: str | None = None, zaman: str | None = None) -> dict:
    """Editör onayı: adayı kaynak havuzuna yeni kayıt olarak yazar. Yalnızca burada sources.json değişir.

    Güncelleme adayı mevcut kaydı DEĞİŞTİRMEZ; yeni bir kayıt ekler (eski açıklama ve `yerine_gecen`
    bilgisi korunur). Tarihsiz adayda `tarih` (YYYY-AA-GG) verilmelidir.
    """
    if not onaylayan.strip():
        raise ValueError("Onaylayan adı boş olamaz.")
    adaylar = yukle(aday_yolu)
    aday = _bul(adaylar, aday_id)
    gun = tarih or aday["tarih"]
    if not gun or iso_tarih(gun) is None:
        raise ValueError("Adayın tarihi yok ya da geçersiz; --tarih YYYY-AA-GG ile verin.")
    kaynaklar = kaynaklari_yukle(kaynak_yolu)
    if not aday["guncelleme_adayi"] and any(k["url"] == aday["url"] for k in kaynaklar):
        raise ValueError("Bu bağlantı havuzda zaten var.")
    yeni = {
        "id": sonraki_kaynak_id(kaynaklar), "kurum": aday["kurum"], "baslik": aday["baslik"], "tarih": gun,
        "sisteme_alinma": zaman or simdi(), "url": aday["url"], "metin": aday["metin"],
    }
    for alan in ("veri", "provenans"):
        if aday.get(alan):
            yeni[alan] = aday[alan]
    if aday["onceki_kaynak_id"]:
        # Eski kaydın yerine geçildiğini YENİ kayda değil, eski kayda işleriz (zaman_notlari bunu kullanır).
        for k in kaynaklar:
            if k["id"] == aday["onceki_kaynak_id"]:
                k["yerine_gecen"] = yeni["id"]
    sorunlar = kaynak_sorunlari(yeni)
    if sorunlar:
        raise ValueError("Aday kaynağa yazılamadı: " + "; ".join(sorunlar))
    # REAL_ONLY_APPROVAL
    from gercek_veri import onaya_hazirla
    yeni = onaya_hazirla(yeni, aday, onaylayan, zaman)
    kaynaklar.append(yeni)
    Path(kaynak_yolu).write_text(json.dumps(kaynaklar, ensure_ascii=False, indent=2), encoding="utf-8")
    aday.update(durum="onaylandi", onaylayan=onaylayan.strip(), onay_zamani=zaman or simdi(), kaynak_id=yeni["id"])
    kaydet(adaylar, aday_yolu)
    return aday


def reddet(aday_id: str, aday_yolu: Path = ADAY_DOSYASI, zaman: str | None = None) -> dict:
    adaylar = yukle(aday_yolu)
    aday = _bul(adaylar, aday_id)
    aday.update(durum="reddedildi", red_zamani=zaman or simdi())
    kaydet(adaylar, aday_yolu)
    return aday


def _yaz(a: dict) -> None:
    print(f"\n[{a['id']}] {a['kurum']} — {a['baslik']}  ({a['tarih'] or 'TARİH YOK'})  durum: {a['durum']}")
    print(f"  {a['url']}")
    print(f"  {a['metin'][:200]}{'…' if len(a['metin']) > 200 else ''}")
    print("  Editör bakmalı:", ", ".join(a["editor_kontrol"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = ap.add_subparsers(dest="komut", required=True)
    kt = alt.add_parser("kontrol", help="İzlenen adresleri tara, yeni adayları kaydet (ağ erişimi gerekir)")
    kt.add_argument("--yapilandirma", type=Path, default=IZLENEN_DOSYA)
    alt.add_parser("adaylar", help="Bekleyen adayları göster")
    on = alt.add_parser("onayla", help="Adayı kaynak havuzuna ekle (editör onayı)")
    on.add_argument("aday_id")
    on.add_argument("--onaylayan", required=True)
    on.add_argument("--tarih", help="Adayın tarihi yoksa YYYY-AA-GG")
    rd = alt.add_parser("reddet", help="Adayı reddet")
    rd.add_argument("aday_id")
    args = ap.parse_args()

    if args.komut == "kontrol":
        if not yapilandirma_yukle(args.yapilandirma):
            print(f"{IZLENEN_DOSYA} boş ya da yok. Örnek için data/izlenen_kaynaklar.ornek.json dosyasına bakın.")
        yeni, uyarilar = kontrol(yapilandirma=args.yapilandirma)
        for a in yeni:
            _yaz(a)
        for u in uyarilar:
            print("UYARI:", u)
        print(f"\n{len(yeni)} yeni aday.")
    elif args.komut == "adaylar":
        for a in yukle():
            if a["durum"] == "aday":
                _yaz(a)
    elif args.komut == "onayla":
        a = onayla(args.aday_id, args.onaylayan, tarih=args.tarih)
        print(f"Onaylandı: {a['kaynak_id']}. Kapsamı için: python ajanlar.py kapsam-oner {a['kaynak_id']}")
    else:
        print("Reddedildi:", reddet(args.aday_id)["id"])
