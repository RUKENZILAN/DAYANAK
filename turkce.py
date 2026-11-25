"""Dayanak - Türkçe metin katlama (karşılaştırma anahtarı): TEK yerde tanımlı.

Neden: Kandilli kayıtları BÜYÜK HARFLİ ve AKSANSIZdır (SIMAV, KUTAHYA, SINDIRGI, CINARCIK, KAGITHANE), AFAD kayıtları ve
kullanıcılar ise Türkçe karakterle yazar (Simav, Kütahya, Sındırgı, Çınarcık, Kağıthane). Büyük "I" harfi ı mı i mi
olduğu belli olmadığından iki tarafı da aynı ASCII biçime katlamak gerekir. Bu mantık daha önce birkaç yerde ayrı ayrı
yazılmıştı ve her biri Kandilli için farklı biçimde eksikti; artık hepsi buradan beslenir.

Sağlamlık: metin AYRIK (NFD) Unicode ile de gelebilir (bazı sistemlerden yapıştırılan "ş" = "s" + çengel işareti) ve Python'un
`"İ".lower()` çıktısı "i" + ayrı bir nokta işaretidir. Birleştirici işaretler atılır; böylece bunlar da aynı anahtarı verir.

Katlanan harfler: ı İ ş Ş ğ Ğ ü Ü ö Ö ç Ç ve şapkalı â î û.
"""
import unicodedata

_TR = str.maketrans("İıŞşĞğÜüÖöÇçÂâÎîÛû", "IiSsGgUuOoCcAaIiUu")


def nfc(s) -> str:
    """Birleşik (NFC) biçime getirir ve Python'un `"İ".lower()` artığı olan yalnız başına nokta işaretini (U+0307) atar.
    Türkçe harfleri KORUR (ş, ü, İ kalır); durak sözcük listeleri gibi Türkçe harfli karşılaştırmalar için."""
    return unicodedata.normalize("NFC", str(s)).replace("\u0307", "")


def _sade(s) -> str:
    ayrik = unicodedata.normalize("NFD", str(s))
    return "".join(c for c in ayrik if unicodedata.category(c) != "Mn").translate(_TR)


def katla(s: str) -> str:
    """BÜYÜK harfli ASCII karşılaştırma anahtarı: 'Şırnak' == 'SIRNAK' == 'sirnak'."""
    return _sade(s).upper().strip()


def ascii_kucuk(s) -> str:
    """Aynı katlamanın küçük harfli hâli (metin içinde alt dize aramak için): 'KUTAHYA' -> 'kutahya', 'Kütahya' -> 'kutahya'."""
    return _sade(s).lower()
