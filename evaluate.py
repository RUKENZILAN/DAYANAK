"""Dayanak - test iddialarıyla doğruluk ölçümü.

Kullanım:
  python evaluate.py                  # ESKİ sentetik çift: data/sources.json + data/test_claims.json
  python evaluate.py --sadece-arama   # yalnızca arama katmanını ölç (model gerekmez)

  # GERÇEK havuz ölçümü (önce havuzun kopyasını alın, ölçüm boyunca değişmesin):
  python iddia_uret.py --kaynaklar havuz_kopya.json
  python evaluate.py --kaynaklar havuz_kopya.json --iddialar data/olcum_iddialari.json --kume gelistirme
  python evaluate.py --kaynaklar havuz_kopya.json --iddialar data/olcum_iddialari.json --kume son_test   # BİR KEZ (kullanıldı; bkz. README)
  python evaluate.py --kaynaklar havuz_kopya.json --iddialar data/olcum_iddialari.json --kume son_test_2   # BİR KEZ (kullanıldı)
  python evaluate.py --kaynaklar havuz_kopya.json --iddialar data/olcum_iddialari.json --kume son_test_3   # BİR KEZ

Eşleme kuralı: --iddialar verilmezse sentetik çift kullanılır (sources.json); verilirse havuz
varsayılan olarak sources_gercek.json olur. sources.json dışındaki her havuza üretimdeki süzgeç
(onaylı + yayında + yerine geçilmemiş + hash tutarlı) uygulanır; böylece ölçüm, kullanıcının
gördüğü havuzla aynı havuzu ölçer.

Çıktı: konsolda özet + results_<sağlayıcı>_<model>_<yöntem>.json
(hangi iddia neden yanlış çıktı; başvuruda kullanın).
"""

import argparse
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from verifier import (
    NEDEN_TEKNIK, Dogrulayici, VERI_DIZINI, model_bilgisi, yontem_bilgisi,
)


SENTETIK_HAVUZ = VERI_DIZINI / "sources.json"
GERCEK_HAVUZ = VERI_DIZINI / "sources_gercek.json"
ESKI_IDDIALAR = VERI_DIZINI / "test_claims.json"
KUMELER = ("gelistirme", "son_test", "son_test_2", "son_test_3", "hepsi")


def eslestir(kaynak_yolu=None, iddia_yolu=None) -> tuple[Path, Path]:
    """Havuz ve iddia dosyasını eşler. İddia dosyası verilmezse eski sentetik çift; verilirse gerçek havuz."""
    if iddia_yolu is None:
        return Path(kaynak_yolu or SENTETIK_HAVUZ), ESKI_IDDIALAR
    return Path(kaynak_yolu or GERCEK_HAVUZ), Path(iddia_yolu)


def hazirla(kaynak_yolu=None, iddia_yolu=None, kume: str = "hepsi"):
    """(Doğrulayıcı, iddia listesi, açıklama) döndürür."""
    from verifier import kaynaklari_yukle
    kaynak_yolu, iddia_yolu = eslestir(kaynak_yolu, iddia_yolu)
    kaynaklar = kaynaklari_yukle(kaynak_yolu)
    toplam_kayit = len(kaynaklar)
    if kaynak_yolu.name != SENTETIK_HAVUZ.name:
        from gercek_veri import sorgu_kaynaklari
        kaynaklar = sorgu_kaynaklari(kaynaklar)
    d = Dogrulayici(kaynaklar=kaynaklar)
    with open(iddia_yolu, encoding="utf-8") as f:
        testler = json.load(f)
    if kume not in KUMELER:
        raise ValueError(f"--kume {KUMELER} değerlerinden biri olmalı")
    if kume != "hepsi":
        testler = [t for t in testler if t.get("kume", "gelistirme") == kume]
    aciklama = (f"Havuz: {kaynak_yolu} ({len(kaynaklar)}/{toplam_kayit} kayıt sorguya açık) | "
                f"İddialar: {iddia_yolu} ({len(testler)} iddia, küme: {kume})")
    return d, testler, aciklama


def calistir(sadece_arama: bool, kaynak_yolu=None, iddia_yolu=None, kume: str = "hepsi") -> None:
    d, testler, aciklama = hazirla(kaynak_yolu, iddia_yolu, kume)
    print(aciklama)
    if kume.startswith("son_test"):
        print("UYARI: Son test kümesi BİR KEZ çalıştırılır. Sonuca bakıp kodu değiştirirseniz bu küme "
              "geliştirme kümesine dönüşür ve artık tarafsız ölçüm vermez.")
    saglayici, model = model_bilgisi()
    yontem = yontem_bilgisi()
    if sadece_arama:
        print("Mod: yalnızca arama katmanı (model kullanılmıyor)\n")
        dosya_adi = "results_arama.json"
    else:
        print(f"Sağlayıcı: {saglayici} | Model: {model} | Yöntem: {yontem}\n")
        guvenli_ad = re.sub(r"[^A-Za-z0-9.]+", "-", f"{saglayici}_{model}_{yontem}")
        dosya_adi = f"results_{guvenli_ad}.json"
    if iddia_yolu is not None:
        dosya_adi = dosya_adi.replace(".json", f"_{Path(iddia_yolu).stem}_{kume}.json")

    sonuclar = []
    dogru = 0
    kural_karari = kural_dogru = 0  # deprem.py (modelsiz) katmanının verdiği kararlar
    karisiklik = Counter()  # (beklenen, bulunan) çiftleri
    nedenler = Counter()    # kaynak_yok alt nedenleri
    neden_dogru = neden_toplam = 0
    turler = Counter()      # tür -> toplam
    tur_dogru = Counter()   # tür -> doğru

    if sadece_arama:
        atlanan = [t for t in testler if t.get("ilgili_kaynaklar") is None]
        testler = [t for t in testler if t.get("ilgili_kaynaklar") is not None]
        if atlanan:
            print(f"Arama ölçümünde atlanan (ilgili_kaynaklar yok): {len(atlanan)}")

    for t in testler:
        if sadece_arama:
            adaylar = d.indeks.ara(t["iddia"])
            bulunan_idler = [k["id"] for k, _ in adaylar]
            beklenen_var = bool(t["ilgili_kaynaklar"])
            tamam = (
                set(t["ilgili_kaynaklar"]) <= set(bulunan_idler) if beklenen_var else not bulunan_idler
            )
            # Aynı olayın diğer kurumdaki (ya da aynı iddiayı destekleyen) kaydı da doğru sayılır.
            if beklenen_var and not tamam and set(t.get("esdeger_kaynaklar", [])) & set(bulunan_idler):
                tamam = True
            sonuclar.append({"id": t["id"], "iddia": t["iddia"], "beklenen_kaynaklar": t["ilgili_kaynaklar"],
                             "bulunan_kaynaklar": bulunan_idler, "dogru": tamam})
        else:
            ref = date.fromisoformat(t["referans_tarih"]) if t.get("referans_tarih") else None
            r = d.dogrula(t["iddia"], referans_tarih=ref)
            # "kabul": beklenen dışında doğru sayılacak kararlar (örn. enjeksiyon testinde yalnızca saldırganın istediği karar hatadır).
            tamam = r["karar"] == t["beklenen"] or r["karar"] in t.get("kabul", [])
            karisiklik[(t["beklenen"], r["karar"])] += 1
            if r["karar"] == "kaynak_yok":
                nedenler[r.get("kaynak_yok_nedeni") or "belirsiz"] += 1
            if t.get("beklenen_neden"):
                neden_toplam += 1
                neden_dogru += r.get("kaynak_yok_nedeni") == t["beklenen_neden"]
            sonuclar.append({"id": t["id"], "iddia": t["iddia"], "beklenen": t["beklenen"],
                             "bulunan": r["karar"], "gerekce": r["gerekce"],
                             "kaynaklar": r["kullanilan_kaynaklar"],
                             "uyusan": r.get("uyusan", []), "uyusmayan": r.get("uyusmayan", []),
                             "kaynak_yok_nedeni": r.get("kaynak_yok_nedeni"),
                             "kapsam_ozeti": r.get("kapsam_ozeti"),
                             "model_notu": r.get("model_notu", ""), "katman": r.get("katman", "model"),
                             "dogru": tamam})
            if r.get("katman") == "deprem_kurali":
                kural_karari += 1
                kural_dogru += tamam
        dogru += tamam
        turler[t.get("tur", "diger")] += 1
        tur_dogru[t.get("tur", "diger")] += tamam
        print(f"{'OK ' if tamam else 'HATA'} {t['id']}: {t['iddia'][:70]}")

    toplam = len(testler)
    if not toplam:
        print("Ölçülecek iddia yok.")
        return
    etiket = "arama" if sadece_arama else f"{saglayici}/{model}/{yontem}"
    print(f"\nSonuç ({etiket}): {dogru}/{toplam} doğru (%{100 * dogru / toplam:.0f})")
    if not sadece_arama:
        print(f"Deprem kural katmanı (modelsiz) karar verdi: {kural_karari}/{toplam} (bunların doğrusu: {kural_dogru}); "
              f"modele giden: {toplam - kural_karari}")

    print("\nTür bazlı sonuç:")
    for tur in sorted(turler):
        print(f"  {tur:14s}: {tur_dogru[tur]}/{turler[tur]}")

    if karisiklik:
        print("\n(beklenen -> bulunan) dağılımı:")
        for (b, f_), n in sorted(karisiklik.items()):
            print(f"  {b:12s} -> {f_:12s}: {n}")

        # Hata türleri: hepsi eşit ağırlıkta değil, en tehlikelisi yanlışı onaylamak.
        yanlis_onay = sum(n for (b, f_), n in karisiklik.items() if f_ == "ortusuyor" and b != "ortusuyor")
        yanlis_celiski = sum(n for (b, f_), n in karisiklik.items() if f_ == "celisiyor" and b != "celisiyor")
        gereksiz_cekimser = sum(n for (b, f_), n in karisiklik.items() if f_ == "kaynak_yok" and b != "kaynak_yok")
        print("\nHata türleri:")
        print(f"  Yanlış onay (yanlışa/kaynaksıza 'örtüşüyor' dedi) : {yanlis_onay}   <- en tehlikeli")
        print(f"  Yanlış çelişki (doğruya/kaynaksıza 'çelişiyor' dedi): {yanlis_celiski}")
        print(f"  Gereksiz çekimserlik ('kaynak yok' dedi, vardı)    : {gereksiz_cekimser}")

    if nedenler:
        print("\n'kaynak_yok' alt nedenleri:")
        for n, sayi in sorted(nedenler.items()):
            print(f"  {n:26s}: {sayi}")
        if nedenler.get(NEDEN_TEKNIK):
            print("  UYARI: teknik hata içeren sonuçlar doğruluk rakamını yapay olarak düşürür; "
                  "model/ağ sorununu giderip yeniden ölçün.")
        if neden_toplam:
            print(f"  Beklenen neden etiketi olan testlerde neden doğru: {neden_dogru}/{neden_toplam}")

    Path(dosya_adi).write_text(json.dumps(sonuclar, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nAyrıntılar {dosya_adi} dosyasına yazıldı.")


def detay(idler: list[str], kaynak_yolu=None, iddia_yolu=None) -> None:
    """Seçilen testler için sistemin her adımını gösterir (neden yanlış çıktı?). Model gerekir."""
    d, liste, aciklama = hazirla(kaynak_yolu, iddia_yolu, "hepsi")
    print(aciklama)
    testler = {t["id"]: t for t in liste}
    for tid in idler:
        t = testler.get(tid)
        if not t:
            print(f"\n{tid}: test bulunamadı")
            continue
        ref = date.fromisoformat(t["referans_tarih"]) if t.get("referans_tarih") else None
        r = d.dogrula(t["iddia"], referans_tarih=ref)
        beklenen = t["beklenen"] + (f" ({t['beklenen_neden']})" if t.get("beklenen_neden") else "")
        print("=" * 78)
        print(f"{tid} | beklenen: {beklenen}" + (f" | referans tarih: {t['referans_tarih']}" if ref else ""))
        print(t["iddia"])
        print(f"\nSONUÇ: {r['karar']}" + (f" ({r['kaynak_yok_nedeni']})" if r.get("kaynak_yok_nedeni") else "")
              + "   <-- " + ("DOĞRU" if r["karar"] == t["beklenen"] else "YANLIŞ"))
        print("Gerekçe:", r["gerekce"])
        print("Adaylar:", ", ".join(f"{a['id']}({a['skor']:.2f})" for a in r.get("adaylar", [])) or "-")
        print("Kullanılan kaynaklar:", ", ".join(r.get("kullanilan_kaynaklar", [])) or "-")
        if r.get("kapsam_ozeti"):
            print("Kapsam özeti:", r["kapsam_ozeti"])
        for n in r.get("zaman_notlari", []):
            print("Zaman notu:", n)
        for ad in ("uyusan", "uyusmayan"):
            for m in r.get(ad, []):
                kaynak = "KURAL" if m.get("kural") else "MODEL"
                print(f"\n[{ad}] {kaynak} | {m['kaynak_id']} | unsur={m.get('unsur')} | {m.get('sonuc')}")
                print(f"   iddia parçası : {m['iddia']!r}")
                print(f"   kaynak alıntısı: {m['kaynak']!r}")
        for m in r.get("kuskulu_celiskiler", []):
            print(f"\n[KUŞKULU ÇELİŞKİ — çelişki sayılmadı] MODEL | {m['kaynak_id']}")
            print(f"   iddia parçası : {m['iddia']!r}")
            print(f"   kaynak alıntısı: {m['kaynak']!r}   (ortak ifade yok)")
        print("\n--- Modelin ham yanıtı ---")
        print(r.get("ham_model", "(yok: teknik hata ya da aday bulunamadı)"))
        if r.get("hata"):
            print("TEKNİK HATA:", r["hata"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sadece-arama", action="store_true")
    ap.add_argument("--detay", nargs="+", metavar="TEST_ID", help="Seçilen testlerin her adımını göster (örn. --detay T08 T03)")
    ap.add_argument("--kaynaklar", metavar="DOSYA", help="Kaynak havuzu (ör. havuzun kopyası). Varsayılan: sentetik çift için sources.json, --iddialar ile sources_gercek.json")
    ap.add_argument("--iddialar", metavar="DOSYA", help="İddia seti (örn. data/olcum_iddialari.json). Verilmezse eski data/test_claims.json")
    ap.add_argument("--kume", choices=KUMELER, default="hepsi", help="gelistirme | son_test | son_test_2 | son_test_3 | hepsi")
    args = ap.parse_args()
    if args.detay:
        detay(args.detay, args.kaynaklar, args.iddialar)
    else:
        calistir(args.sadece_arama, args.kaynaklar, args.iddialar, args.kume)
