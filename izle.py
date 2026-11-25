"""Dayanak - açıklama geldikçe yeniden değerlendirme (başlangıç adımı).

Akış:
  1. Kullanıcı, kaynak bulunamayan bir iddiayı AÇIKÇA "izle" derse iddia metni yerel
     `data/bekleyen_iddialar.json` dosyasına yazılır (varsayılan olarak hiçbir iddia saklanmaz).
  2. Kaynak havuzuna yeni açıklama eklenir (`python izle.py ekle-kaynak yeni.json`).
  3. `python izle.py kontrol` komutu, son kontrolden SONRA sisteme alınmış kaynak varsa
     bekleyen iddiaları yeniden karşılaştırır ve sonucu değişenleri listeler.

Henüz yok: otomatik kaynak toplama (tarayıcı/RSS), zamanlanmış çalıştırma ve kullanıcıya
bildirim (e-posta/mesaj). `kontrol` komutu değişiklikleri yalnızca ekrana yazar.
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime
from pathlib import Path

from verifier import (
    KAYNAK_DOSYASI, NEDEN_ACIKLAMALARI, NEDEN_TEKNIK, VERI_DIZINI, Dogrulayici, kaynaklari_yukle,
)
from kapsam import kaynak_sorunlari

BEKLEYEN_DOSYASI = VERI_DIZINI / "bekleyen_iddialar.json"


def simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")


def yukle(yol: Path = BEKLEYEN_DOSYASI) -> list[dict]:
    if not Path(yol).exists():
        return []
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def kaydet(liste: list[dict], yol: Path = BEKLEYEN_DOSYASI) -> None:
    Path(yol).write_text(json.dumps(liste, ensure_ascii=False, indent=2), encoding="utf-8")


def _durum(sonuc: dict) -> dict:
    return {"karar": sonuc["karar"], "neden": sonuc.get("kaynak_yok_nedeni"), "gerekce": sonuc["gerekce"]}


def ekle(iddia: str, sonuc: dict, yol: Path = BEKLEYEN_DOSYASI, zaman: str | None = None) -> dict:
    """İddiayı izlemeye alır. Yalnızca kullanıcı onayıyla çağrılmalıdır."""
    zaman = zaman or simdi()
    liste = yukle(yol)
    for kayit in liste:
        if kayit["iddia"] == iddia.strip() and kayit["durum"] == "izleniyor":
            return kayit  # aynı iddia iki kez izlenmez
    kayit = {
        "id": uuid.uuid4().hex[:8], "iddia": iddia.strip(), "kayit_zamani": zaman,
        "son_kontrol": zaman, "durum": "izleniyor", "gecmis": [{"zaman": zaman, **_durum(sonuc)}],
    }
    liste.append(kayit)
    kaydet(liste, yol)
    return kayit


def yeniden_degerlendir(d: Dogrulayici, yol: Path = BEKLEYEN_DOSYASI, zaman: str | None = None) -> list[dict]:
    """Son kontrolden sonra yeni kaynak gelen bekleyen iddiaları yeniden karşılaştırır.

    Yalnızca sonucu değişenleri döndürür. Teknik hata olursa kayıt güncellenmez; bir
    sonraki kontrolde yeniden denenir.
    """
    zaman = zaman or simdi()
    d.yenile(zorla=True)
    liste = yukle(yol)
    degisimler = []
    for kayit in liste:
        if kayit["durum"] != "izleniyor":
            continue
        yeni_kaynaklar = [k["id"] for k in d.kaynaklar if k.get("sisteme_alinma", "") > kayit["son_kontrol"]]
        if not yeni_kaynaklar:
            continue
        sonuc = d.dogrula(kayit["iddia"])
        if sonuc.get("kaynak_yok_nedeni") == NEDEN_TEKNIK:
            continue
        onceki, yeni = kayit["gecmis"][-1], _durum(sonuc)
        kayit["son_kontrol"] = zaman
        if (onceki["karar"], onceki["neden"]) != (yeni["karar"], yeni["neden"]):
            kayit["gecmis"].append({"zaman": zaman, **yeni, "yeni_kaynaklar": yeni_kaynaklar})
            if yeni["karar"] != "kaynak_yok":
                kayit["durum"] = "sonuc_olustu"
            degisimler.append({
                "id": kayit["id"], "iddia": kayit["iddia"], "onceki": onceki, "yeni": yeni,
                "yeni_kaynaklar": yeni_kaynaklar, "sonuc": sonuc,
            })
    kaydet(liste, yol)
    return degisimler


def kaynak_ekle(kayit: dict, yol: Path = KAYNAK_DOSYASI, zaman: str | None = None) -> dict:
    """Yeni resmi açıklamayı doğrulayıp havuza ekler ve sisteme alınma zamanını damgalar."""
    kayit = dict(kayit)
    kayit.setdefault("sisteme_alinma", zaman or simdi())
    sorunlar = kaynak_sorunlari(kayit)
    if sorunlar:
        raise ValueError("Kaynak eklenemedi: " + "; ".join(sorunlar))
    mevcut = kaynaklari_yukle(yol)
    if any(k["id"] == kayit["id"] for k in mevcut):
        raise ValueError(f"{kayit['id']} numaralı kaynak zaten var.")
    mevcut.append(kayit)
    Path(yol).write_text(json.dumps(mevcut, ensure_ascii=False, indent=2), encoding="utf-8")
    return kayit


def _yaz(degisimler: list[dict]) -> None:
    if not degisimler:
        print("Sonucu değişen iddia yok.")
    for x in degisimler:
        onceki = NEDEN_ACIKLAMALARI.get(x["onceki"]["neden"], x["onceki"]["karar"])
        print(f"\n[{x['id']}] {x['iddia']}\n  Önce : {onceki}\n  Şimdi: {x['yeni']['karar']} - {x['yeni']['gerekce']}"
              f"\n  Yeni kaynaklar: {', '.join(x['yeni_kaynaklar'])}")
    # Bildirim mekanizması henüz yok; burada yalnızca ekrana yazılır.


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = ap.add_subparsers(dest="komut", required=True)
    alt.add_parser("liste", help="İzlenen iddiaları göster")
    alt.add_parser("kontrol", help="Yeni kaynaklara göre yeniden değerlendir")
    ek = alt.add_parser("ekle-kaynak", help="JSON dosyasındaki açıklamayı havuza ekle")
    ek.add_argument("dosya")
    args = ap.parse_args()

    if args.komut == "liste":
        for k in yukle():
            print(f"[{k['id']}] {k['durum']:12s} son kontrol {k['son_kontrol']}  {k['iddia']}")
    elif args.komut == "kontrol":
        _yaz(yeniden_degerlendir(Dogrulayici()))
    else:
        veri = json.loads(Path(args.dosya).read_text(encoding="utf-8"))
        for kayit in (veri if isinstance(veri, list) else [veri]):
            print("Eklendi:", kaynak_ekle(kayit)["id"])
