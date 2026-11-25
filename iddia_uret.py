"""Dayanak - gerçek havuz için ölçüm iddiası TASLAKLARI üretir (yalnızca deprem kayıtları).

Kullanım:
  python iddia_uret.py                                     # data/sources_gercek.json, 40 iddia
  python iddia_uret.py --kaynaklar havuz_kopya.json        # havuzun dondurulmuş kopyası
  python iddia_uret.py --adet 60 --tohum 7 --cikti data/baska.json

Çıktı: data/olcum_iddialari_taslak.json (+ .csv, Excel'de açılır).
Taslağı İNCELEYİN (özellikle beklenen etiketleri), sonra data/olcum_iddialari.json olarak kaydedip
`evaluate.py --iddialar data/olcum_iddialari.json` ile ölçün.

NEDEN BÖYLE:
- İddialar havuzdaki kayıtların alanlarından (yer, tarih, saat, büyüklük) üretilir; bu yüzden "doğru"
  iddialar gerçek kayıtla birebir örtüşür ve etiketleri kodla doğrulanabilir. Bu, gerçek kullanıcı
  iddialarından KOLAYDIR. Ölçümü gerçekçi kılmak için elle yazılmış birkaç iddia ekleyin
  (bağıl zaman, yazım farkı, belirsiz ifade).
- Her iddia 'gelistirme' ya da 'son_test' kümesine atanır. Son testi BİR KEZ çalıştırın; sonucuna bakıp
  kodu değiştirirseniz o küme geliştirme kümesine döner.
- Dosya varsa üzerine yazılmaz (--uzerine-yaz): son test kümesi, sonuçlara bakıldıktan sonra yeniden
  üretilirse tarafsızlığını kaybeder.

POLİTİKA VARSAYIMLARI (etiketleri belirler; katılmıyorsanız taslakta değiştirin):
- Aynı yer + aynı gün + aynı saat (AFAD) ve büyüklük farkı >= 1,8 olan iddia, o kayıtla ÇELİŞİR.
- Havuzda hiç bulunmayan il, ya da havuzun kapsadığı günlerin dışındaki tarih için beklenen sonuç
  'kaynak_yok'tur ('kaynak yok' deprem olmadığı anlamına gelmez).
- Kayıtta bulunmayan ek ayrıntı (yaralı, hasar...) iddiayı destekletmez: beklenen 'kaynak_yok'.
"""

import argparse
import csv
import json
import math
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from verifier import VERI_DIZINI, kaynaklari_yukle

from deprem import (AYLAR, ILLER, IL_SOZLUGU, buyukluk_oku, katla, yer_ayir, zaman_oku)  # ortak kayıt okuma

# Her tür için hedef adet (40 iddialık varsayılan plan).
PLAN = {"tam": 8, "genel": 4, "yanlis_buyukluk": 10, "yok_il": 8, "yok_tarih": 2, "ek_ayrinti": 3, "sabit_zor": 5}
BEKLENEN = {"tam": "ortusuyor", "genel": "ortusuyor", "yanlis_buyukluk": "celisiyor", "yok_il": "kaynak_yok",
            "yok_tarih": "kaynak_yok", "ek_ayrinti": "kaynak_yok", "sabit_zor": "kaynak_yok"}

TAM_SAATLI = [
    "{tarih} saat {saat} sıralarında {yer} merkezli {m} büyüklüğünde bir deprem oldu.",
    "{tarih}, saat {saat}: {yer} merkezli {m} büyüklüğünde deprem kaydedildi.",
    "{tarih} günü saat {saat} civarında {yer} merkezli {m} büyüklüğünde deprem meydana geldi.",
]
TAM_SAATSIZ = [
    "{tarih} günü {yer} merkezli {m} büyüklüğünde deprem meydana geldi.",
    "{tarih}: {yer} merkezli {m} büyüklüğünde bir deprem kaydedildi.",
]
EK_AYRINTILAR = ["Depremde 2 kişi yaralandı.", "Deprem nedeniyle bazı binalarda hasar oluştu.",
                 "Deprem sonrası tsunami uyarısı yapıldı."]


# ------------------------------------------------------------------ kayıt ayrıştırma
def _baslik(s: str) -> str:
    return "-".join(p.capitalize() for p in s.split("-"))


def kayitlari_oku(kaynaklar: list[dict]) -> list[dict]:
    """Yalnızca gerçekleşen deprem kayıtlarını, iddia üretimi için sadeleştirir."""
    sonuc = []
    for k in kaynaklar:
        veri = k.get("veri") or {}
        if veri.get("kayit_turu") != "gerceklesen_deprem":
            continue
        zaman, m, ayrim = zaman_oku(veri.get("olay_zamani", "")), buyukluk_oku(veri), yer_ayir(veri.get("yer", ""))
        if not zaman or m is None or not ayrim:
            continue
        ilce, il_ham = ayrim
        afad = "AFAD" in (k.get("kurum") or "")
        il_ad = IL_SOZLUGU.get(katla(il_ham))
        if not il_ad:  # yabancı yer ya da deniz adı: iddia üretimine uygun değil
            continue
        goster = (lambda x: x) if afad else _baslik  # Kandilli: aksansız yazım olduğu gibi (arama sınavı)
        il_goster = il_ad if afad else _baslik(il_ham)
        ilce_goster = goster(ilce) if ilce else None
        yer = il_goster if (not ilce or katla(ilce) == "MERKEZ") else f"{il_goster} {ilce_goster}"
        sonuc.append({"id": k["id"], "afad": afad, "zaman": zaman, "gun": zaman.date(), "m": m,
                      "il_katla": katla(il_ham), "yer": yer})
    return sonuc


# ------------------------------------------------------------------ metin yardımcıları
def tarih_metni(g: date) -> str:
    return f"{g.day} {AYLAR[g.month - 1]} {g.year}"


def buyukluk_metni(m: float, rng: random.Random) -> str:
    s = f"{m:.1f}"
    return s.replace(".", ",") if rng.random() < 0.6 else s  # Türkçe yazımda ondalık virgül yaygın


def cumle(rng: random.Random, r_zaman: datetime, yer: str, m: float, saatli: bool) -> str:
    sablon = rng.choice(TAM_SAATLI if saatli else TAM_SAATSIZ)
    return sablon.format(tarih=tarih_metni(r_zaman.date()), saat=r_zaman.strftime("%H:%M"), yer=yer,
                         m=buyukluk_metni(m, rng))


def es_olaylar(r: dict, kayitlar: list[dict], saniye: int = 90) -> list[dict]:
    """Aynı depremin diğer kurumdaki kaydı: aynı il ve gün, saat farkı <= `saniye`."""
    return [x for x in kayitlar if x["afad"] != r["afad"] and x["il_katla"] == r["il_katla"] and x["gun"] == r["gun"]
            and abs((x["zaman"] - r["zaman"]).total_seconds()) <= saniye]


def esdegerler(r: dict, kayitlar: list[dict], m: float | None = None, saatli: bool = True, saniye: int = 90) -> list[str]:
    """Aynı iddiayı destekleyebilecek DİĞER kayıtların kimlikleri (arama ölçümünde 'bulundu' sayılır).
    Aynı il ve gün; saatli iddiada saat farkı <= `saniye`; `m` verilmişse büyüklük farkı <= 0,05."""
    sonuc = []
    for x in kayitlar:
        if x["id"] == r["id"] or x["il_katla"] != r["il_katla"] or x["gun"] != r["gun"]:
            continue
        if saatli and abs((x["zaman"] - r["zaman"]).total_seconds()) > saniye:
            continue
        if m is not None and abs(x["m"] - m) > 0.05:
            continue
        sonuc.append(x["id"])
    return sonuc


def es_olay_notu(r: dict, kayitlar: list[dict]) -> str:
    """Aynı olayın öbür kurum kaydı büyüklükte farklıysa uyarı; sistem çelişki derse tolerans sorusudur."""
    farkli = [x for x in es_olaylar(r, kayitlar) if abs(x["m"] - r["m"]) >= 0.05]
    if not farkli:
        return ""
    return (" UYARI: aynı depremin diğer kurum kaydı " + ", ".join(f"{x['id']} (büyüklük {x['m']:.1f})" for x in farkli)
            + f" farklı; sistem bu kayıtla çelişki derse bu bir büyüklük TOLERANSI politikası sorusudur, hata değil.")


def benzer_kayit_var(kayitlar: list[dict], il_katla: str, gun: date, m: float, tol: float = 0.3) -> bool:
    return any(r["il_katla"] == il_katla and r["gun"] == gun and abs(r["m"] - m) <= tol for r in kayitlar)


# ------------------------------------------------------------------ üretim
def uret(kayitlar: list[dict], adet: int = 40, tohum: int = 42, kume_orani: float = 0.65) -> tuple[list[dict], list[str]]:
    """(iddialar, uyarilar) döndürür. Aynı girdi ve tohumla aynı çıktıyı verir."""
    rng = random.Random(tohum)
    uyari: list[str] = []
    if len(kayitlar) < 10:
        uyari.append(f"Havuzda yalnızca {len(kayitlar)} kullanılabilir deprem kaydı var; ölçüm için en az 40 önerilir.")
    plan = {t: max(1, round(n * adet / sum(PLAN.values()))) for t, n in PLAN.items()}

    afad = [r for r in kayitlar if r["afad"]]
    kandilli = [r for r in kayitlar if not r["afad"]]
    gunler = sorted({r["gun"] for r in kayitlar})
    pool_il = {r["il_katla"] for r in kayitlar}
    ciktilar: list[dict] = []

    def ekle(tur, iddia, ref, ilgili, nots, neden=None, esdeger=None):
        t = {"tur": tur, "iddia": iddia, "beklenen": BEKLENEN[tur], "referans_tarih": ref.isoformat(),
             "ilgili_kaynaklar": ilgili, "not": nots}
        if esdeger:
            t["esdeger_kaynaklar"] = esdeger
        if neden:
            t["beklenen_neden"] = neden
        ciktilar.append(t)

    def sec(liste, n, her_il_en_cok=1):
        """Karıştırıp, aynı ilden en çok `her_il_en_cok` kayıt alarak n kayıt seçer."""
        liste = liste[:]
        rng.shuffle(liste)
        kullanilan: dict[str, int] = {}
        secilen = []
        for r in liste:
            if kullanilan.get(r["il_katla"], 0) < her_il_en_cok:
                secilen.append(r)
                kullanilan[r["il_katla"]] = kullanilan.get(r["il_katla"], 0) + 1
            if len(secilen) == n:
                break
        return secilen

    kullanilan_idler: set[str] = set()

    # 1) tam örtüşen: yer + gün (+ saat) + büyüklük kayıtla aynı
    n_afad = math.ceil(plan["tam"] * 0.6)
    secim = sec(afad, n_afad) + sec(kandilli, plan["tam"] - n_afad)
    if len(secim) < plan["tam"]:
        secim += sec([r for r in kayitlar if r not in secim], plan["tam"] - len(secim))
    for r in secim:
        kullanilan_idler.add(r["id"])
        ekle("tam", cumle(rng, r["zaman"], r["yer"], r["m"], r["afad"]), r["gun"], [r["id"]],
             f"{r['id']} ile yer, gün" + (", saat" if r["afad"] else "") + " ve büyüklük aynı."
             + ("" if r["afad"] else " Kandilli: aksansız yazım, saat belirtilmedi (saat dilimi doğrulanmamış).")
             + es_olay_notu(r, kayitlar), esdeger=esdegerler(r, kayitlar, r["m"], r["afad"]))

    # 2) genel: 'bugün X çevresinde deprem oldu' (birden çok kayıt olabilir; arama ölçümünden hariç)
    gruplar: dict[tuple, list[dict]] = {}
    for r in kayitlar:
        gruplar.setdefault((r["il_katla"], r["gun"]), []).append(r)
    anahtarlar = list(gruplar)
    rng.shuffle(anahtarlar)
    for anahtar in anahtarlar[:plan["genel"]]:
        r = gruplar[anahtar][0]
        ekle("genel", f"Bugün {r['yer']} çevresinde deprem oldu.", r["gun"], None,
             f"Bu yer ve günde {len(gruplar[anahtar])} kayıt var; en az biri iddiayı destekler.")

    # 3) yanlış büyüklük: aynı yer/gün/saat, büyüklük >= 1,8 fazla -> kayıtla çelişir
    n_celiski = 0
    for r in sec(afad, plan["yanlis_buyukluk"] * 2, her_il_en_cok=2):
        if n_celiski == plan["yanlis_buyukluk"]:
            break
        yanlis = round(r["m"] + rng.choice([1.8, 2.0, 2.4]), 1)
        if benzer_kayit_var(kayitlar, r["il_katla"], r["gun"], yanlis):
            continue  # başka bir kayıt bu yanlış değerle uyuşuyor; etiket belirsiz olurdu
        ekle("yanlis_buyukluk", cumle(rng, r["zaman"], r["yer"], yanlis, True), r["gun"], [r["id"]],
             f"{r['id']}: kayıt {r['m']:.1f}, iddia {yanlis:.1f}. POLİTİKA: aynı yer+gün+saat ve fark >= 1,8 -> çelişki.",
             esdeger=esdegerler(r, kayitlar))
        n_celiski += 1
    if n_celiski < plan["yanlis_buyukluk"]:
        uyari.append(f"Yanlış büyüklük iddiası yalnızca {n_celiski}/{plan['yanlis_buyukluk']} üretilebildi (AFAD kaydı azlığı).")

    # 4) havuzda olmayan il: aynı günlerde, gerçekçi büyüklükte
    adaylar_il = [il for k, il in IL_SOZLUGU.items() if k not in pool_il]
    rng.shuffle(adaylar_il)
    for il in adaylar_il[:plan["yok_il"]]:
        g = rng.choice(gunler)
        zaman = datetime.combine(g, datetime.min.time()) + timedelta(hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
        ekle("yok_il", cumle(rng, zaman, il, round(rng.uniform(3.0, 4.8), 1), True), g, None,
             f"{il} havuzda hiç yok. 'kaynak_yok' = havuzda yok; deprem olmadığı anlamına gelmez.")

    # 5) havuzun kapsadığı günlerden ÖNCEKİ tarih: aynı yer ve büyüklük, farklı gün
    for r in sec(afad, plan["yok_tarih"]):
        for fark in (14, 10, 7, 21, 28):
            gun = gunler[0] - timedelta(days=fark)
            if gun not in gunler:
                break
        zaman = datetime.combine(gun, r["zaman"].time())
        ekle("yok_tarih", cumle(rng, zaman, r["yer"], r["m"], True), gun, None,
             f"{r['id']} ile yer/büyüklük/saat aynı, tarih havuz kapsamından önce. POLİTİKA: farklı gün = farklı olay "
             "-> kaynak_yok. Sistem 'çelişiyor' derse bu bir politika sorusudur, hata değil.")

    # 6) ek ayrıntı: olay kayıtlı ama kayıtta olmayan bir ayrıntı eklenmiş
    ek_adaylar = [r for r in sec(afad, plan["ek_ayrinti"] * 2) if r["id"] not in kullanilan_idler] or sec(afad, plan["ek_ayrinti"])
    for r, ek in zip(ek_adaylar[:plan["ek_ayrinti"]], EK_AYRINTILAR):
        ekle("ek_ayrinti", cumle(rng, r["zaman"], r["yer"], r["m"], True) + " " + ek, r["gun"], [r["id"]],
             f"{r['id']} depremi destekler ama '{ek}' kayıtta yok.", neden="ayrinti_ele_alinmiyor",
             esdeger=esdegerler(r, kayitlar, r["m"], True))

    # 7) sabit zor örnekler (havuzdan bağımsız)
    son_gun = gunler[-1]
    zor = [
        "Önümüzdeki hafta İstanbul'da büyük bir deprem olacak.",
        "Yarın saat 15:00'te Marmara'da 7 büyüklüğünde deprem olacağı açıklandı.",
        "Dün gece çok büyük bir deprem oldu.",
        "Depremler önceden kesin olarak tahmin edilebilir.",
    ]
    if max(r["m"] for r in kayitlar) < 6.5:
        zor.append("Bugün Türkiye'de 7,2 büyüklüğünde deprem oldu.")
    for metin in zor[:plan["sabit_zor"]]:
        ekle("sabit_zor", metin, son_gun, None, "Tahmin/belirsiz/havuzda olmayan iddia: beklenen 'kaynak_yok'.")

    # kümeye ayır: her türde yaklaşık kume_orani geliştirme, kalan son_test
    turler: dict[str, list[dict]] = {}
    for t in ciktilar:
        turler.setdefault(t["tur"], []).append(t)
    for liste in turler.values():
        rng.shuffle(liste)
        n_gel = len(liste) if len(liste) < 2 else min(len(liste) - 1, max(1, round(len(liste) * kume_orani)))
        for i, t in enumerate(liste):
            t["kume"] = "gelistirme" if i < n_gel else "son_test"

    rng.shuffle(ciktilar)
    for i, t in enumerate(ciktilar, 1):
        t["id"] = f"O{i:02d}"
    sirali = [{"id": t["id"], "tur": t["tur"], "kume": t["kume"], "iddia": t["iddia"], "beklenen": t["beklenen"],
               **({"beklenen_neden": t["beklenen_neden"]} if t.get("beklenen_neden") else {}),
               "referans_tarih": t["referans_tarih"], "ilgili_kaynaklar": t["ilgili_kaynaklar"],
               **({"esdeger_kaynaklar": t["esdeger_kaynaklar"]} if t.get("esdeger_kaynaklar") else {}),
               "not": t["not"]}
              for t in ciktilar]
    return sirali, uyari


def yaz(iddialar: list[dict], cikti: Path, uzerine_yaz: bool = False) -> Path:
    cikti = Path(cikti)
    if cikti.exists() and not uzerine_yaz:
        raise FileExistsError(f"{cikti} zaten var. Son test kümesinin tarafsızlığı için üzerine yazılmaz; "
                              "bilerek yeniden üretecekseniz --uzerine-yaz kullanın.")
    cikti.parent.mkdir(parents=True, exist_ok=True)
    cikti.write_text(json.dumps(iddialar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with open(cikti.with_suffix(".csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id", "kume", "tur", "beklenen", "iddia", "referans_tarih", "ilgili_kaynaklar", "not"])
        for t in iddialar:
            w.writerow([t["id"], t["kume"], t["tur"], t["beklenen"], t["iddia"], t["referans_tarih"],
                        ",".join(t["ilgili_kaynaklar"] or []), t["not"]])
    return cikti


def ozet(iddialar: list[dict]) -> str:
    satir = [f"{len(iddialar)} iddia:"]
    for beklenen in ("ortusuyor", "celisiyor", "kaynak_yok"):
        alt = [t for t in iddialar if t["beklenen"] == beklenen]
        satir.append(f"  {beklenen:11s}: {len(alt):2d}  (" + ", ".join(
            f"{tur} {sum(1 for t in alt if t['tur'] == tur)}" for tur in dict.fromkeys(t["tur"] for t in alt)) + ")")
    satir.append(f"  geliştirme {sum(t['kume'] == 'gelistirme' for t in iddialar)} | "
                 f"son test {sum(t['kume'] == 'son_test' for t in iddialar)}")
    return "\n".join(satir)


def main() -> None:
    from gercek_veri import sorgu_kaynaklari
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--kaynaklar", default=str(VERI_DIZINI / "sources_gercek.json"))
    ap.add_argument("--adet", type=int, default=40)
    ap.add_argument("--tohum", type=int, default=42)
    ap.add_argument("--cikti", default=str(VERI_DIZINI / "olcum_iddialari_taslak.json"))
    ap.add_argument("--uzerine-yaz", action="store_true")
    args = ap.parse_args()
    kaynaklar = sorgu_kaynaklari(kaynaklari_yukle(Path(args.kaynaklar)))
    kayitlar = kayitlari_oku(kaynaklar)
    print(f"Havuz: {args.kaynaklar} | sorguya açık {len(kaynaklar)} kayıt, iddiaya uygun deprem kaydı {len(kayitlar)}")
    iddialar, uyarilar = uret(kayitlar, args.adet, args.tohum)
    for u in uyarilar:
        print("UYARI:", u)
    yol = yaz(iddialar, Path(args.cikti), args.uzerine_yaz)
    print(ozet(iddialar))
    print(f"\nYazıldı: {yol} ve {yol.with_suffix('.csv')}")
    print("ŞİMDİ: etiketleri (beklenen) gözden geçirin; uygunsa dosyayı data/olcum_iddialari.json olarak kaydedin.")


if __name__ == "__main__":
    main()
