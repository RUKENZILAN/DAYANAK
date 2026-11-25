"""Kurum kaynaklarını bilinçli kullanıcı onayıyla yerel yapılandırmaya açar."""
import json
from pathlib import Path

p = Path(__file__).resolve().parent / "data" / "izlenen_kaynaklar.gercek.json"
rows = json.loads(p.read_text(encoding="utf-8"))
for row in rows:
    print("\n", row["ad"], "\n", row["url"])
    if not row.get("etkin"):
        print("Bu profil canlı sayfa yapısı doğrulanamadığı için devre dışı bırakılmıştır.")
        continue
    answer = input("Bu kaynağın kullanım şartlarını kontrol ettiniz ve bu kullanıma uygunluğunu teyit ettiniz mi? [e/H]: ").strip().lower()
    row["kullanim_kosulu_kontrol_edildi"] = answer == "e"
    if "mgm.gov.tr" in row["url"]:
        answer = input("MGM içeriğini bu projede saklamak/yeniden kullanmak için gereken izni aldınız mı? [e/H]: ").strip().lower()
        row["yeniden_kullanim_izni_alindi"] = answer == "e"
backup = p.with_suffix(p.suffix + ".bak")
if not backup.exists():
    backup.write_bytes(p.read_bytes())
p.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
print("Yapılandırma kaydedildi. Kontrol komutu:")
print("python toplayici.py kontrol --yapilandirma data/izlenen_kaynaklar.gercek.json")
