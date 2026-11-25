"""DAYANAK — sade Streamlit arayüzü. python -m streamlit run app.py"""
from datetime import date, datetime
from html import escape
import json
import os
from urllib.parse import urlparse
import streamlit as st
import time
from pathlib import Path
import dayanak_roller as rr
import gercek_veri as gv
import turkce
from verifier import kaynaklari_yukle, KAYNAK_DOSYASI
import izle
from kapsam import (ayni_olay_kaynaklari, farklilik_nedenleri,
                    karsilastirma_satirlari, zaman_bilgisi)
from verifier import (Dogrulayici, NEDEN_AYRINTI, NEDEN_HAVUZDA_YOK,
                      NEDEN_TEKNIK, NEDEN_TUTARSIZ, model_bilgisi)

st.set_page_config(page_title="DAYANAK · Kaynakla karşılaştır", page_icon="◈", layout="centered")
st.markdown("""<style>
:root {color-scheme:light;}
.stApp {background:#f6f7f9;color:#182334;}
[data-testid="stHeader"] {background:rgba(246,247,249,.96);}
[data-testid="stSidebar"] {background:#eef1f5;color:#182334;}
.block-container {max-width:960px;padding-top:2.5rem;padding-bottom:3rem;}
.stApp p,.stApp li,.stApp label {line-height:1.65;}
.stApp h1,.stApp h2,.stApp h3 {color:#182334;letter-spacing:-.025em;}
.stApp h2 {font-size:1.35rem;margin-top:1rem;}
.stApp h3 {font-size:1.05rem;}
[data-testid="stCaptionContainer"] {color:#526174;}
[data-testid="stTextArea"] textarea {background:#fff;color:#182334;border:1px solid #c5ced9;border-radius:12px;line-height:1.7;font-size:1rem;}
[data-testid="stForm"] {background:#fff;border:1px solid #dce2e9;border-radius:16px;padding:1.2rem;}
.stButton button,.stFormSubmitButton button {border-radius:10px;min-height:44px;}
button[kind="primary"] {background:#254c77;border:1px solid #254c77;color:white;}
button:focus-visible,a:focus-visible,textarea:focus-visible {outline:3px solid #da9c32!important;outline-offset:3px;}
.brand {font-size:.78rem;letter-spacing:.19em;color:#375575;font-weight:750;}
.hero {font-size:2.5rem;font-weight:730;letter-spacing:-.055em;line-height:1.15;margin:.6rem 0;}
.lead {color:#526174;max-width:660px;margin:0 0 1.4rem;}
.note {background:#fff8e9;border:1px solid #e9d3a5;border-radius:12px;padding:.8rem 1rem;color:#664b19;font-size:.88rem;margin:1rem 0;}
.verdict {border:1px solid #d6dfe8;border-left:5px solid #62768c;border-radius:14px;padding:1.2rem 1.35rem;background:white;margin:1.1rem 0;}
.verdict.good {border-left-color:#28795e;background:#f2faf6;}
.verdict.bad {border-left-color:#b34f44;background:#fff6f4;}
.verdict.wait {border-left-color:#a07825;background:#fffbf1;}
.verdict .eyebrow {font-size:.73rem;letter-spacing:.11em;text-transform:uppercase;color:#526174;}
.verdict h2 {font-size:1.45rem;margin:.3rem 0 .5rem;}
.verdict p {margin:0;white-space:pre-wrap;overflow-wrap:anywhere;}
.quote-card {background:white;border:1px solid #dce2e9;border-radius:12px;padding:1rem 1.15rem;margin:.65rem 0;overflow-wrap:anywhere;}
.quote-meta {font-size:.76rem;color:#526174;margin-bottom:.6rem;}
.quote-label {font-size:.74rem;font-weight:700;color:#526174;margin-top:.5rem;}
.quote-text {white-space:pre-wrap;margin:.2rem 0;color:#182334;}
.footer {border-top:1px solid #dce2e9;padding-top:1rem;margin-top:2rem;color:#526174;font-size:.8rem;}
@media(max-width:640px){.block-container{padding-top:1.5rem}.hero{font-size:2rem}.verdict{padding:1rem}}
</style>""", unsafe_allow_html=True)


def model_durumu(saglayici:str,model:str)->tuple[bool,str]:
    """Model sunucusuna ulaşılabiliyor mu? (hazır_mı, kısa açıklama). Sorguyu göndermez, yalnızca erişimi yoklar; sonucu 30 sn saklar."""
    onbellek=st.session_state.get("_model_durumu")
    if onbellek and onbellek[0]==(saglayici,model) and time.time()-onbellek[1]<30:
        return onbellek[2]
    sonuc=_model_durumu_yokla(saglayici,model)
    st.session_state["_model_durumu"]=((saglayici,model),time.time(),sonuc)
    return sonuc


def _model_durumu_yokla(saglayici:str,model:str)->tuple[bool,str]:
    if saglayici=="claude":
        if os.environ.get("ANTHROPIC_API_KEY"):
            return True,"API anahtarı tanımlı."
        return False,"ANTHROPIC_API_KEY tanımlı değil."
    import urllib.request
    adres=os.environ.get("OLLAMA_ADRES","http://localhost:11434").rstrip("/")
    try:
        with urllib.request.urlopen(adres+"/api/tags",timeout=1.5) as yanit:
            kurulu=[m.get("name","") for m in json.loads(yanit.read().decode("utf-8")).get("models",[])]
    except Exception:
        return False,f"Ollama sunucusuna ({adres}) ulaşılamıyor."
    if model not in kurulu:
        return False,f"Ollama çalışıyor ama '{model}' modeli kurulu değil."
    return True,"Model hazır."

def dogrulayici_getir():

    # Yönetici envanteri arşivleri de görür; kullanıcı motoru ayrıca filtrelenir.

    return Dogrulayici(kaynaklar=kaynaklari_yukle(KAYNAK_DOSYASI))

def text(value):
    return escape(str(value if value is not None else ""))

def card(m):
    meta = " · ".join(str(x) for x in [m.get("unsur", "Ayrıntı"), m.get("kaynak_id", "—"),
                            "Kural" if m.get("kural") else "Model çıkarımı", m.get("sonuc", "")] if x)
    st.markdown(f'<div class="quote-card"><div class="quote-meta">{text(meta)}</div>'
        f'<div class="quote-label">İDDİADAKİ İFADE</div><div class="quote-text">{text(m.get("iddia"))}</div>'
        f'<div class="quote-label">KAYNAK ALINTISI</div><div class="quote-text">{text(m.get("kaynak"))}</div></div>', unsafe_allow_html=True)

def clear_result():
    for key in ("sonuc", "sorgulanan", "sorgu_tarihi", "izleme_mesaji", "tamamlanma", "kaynak_imza"):
        st.session_state.pop(key, None)
    st.session_state["iddia_girdisi"] = ""

def signature(d):
    import hashlib
    return hashlib.sha256(json.dumps(d.kaynaklar, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def aday_parmak_izi(aday):
    import hashlib
    return hashlib.sha256(json.dumps(aday, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def yonetici_gerekli():
    try:
        return rr.yonetici_zorunlu(st.session_state)
    except PermissionError:
        st.error("Bu işlem için yönetici girişi gerekli veya oturum süresi dolmuş.")
        st.stop()


def giris_ekrani():
    st.title("Yönetici girişi")
    account=rr.hesap_oku()
    if account is None:
        st.info("Yönetici hesabı kurulu değil veya yapılandırması geçersiz. Mevcut hesabı silmeyin; yerel hesap kurulumunu kontrol edin.")
        return
    wait=st.session_state.get('giris_bekle',0)
    if time.time()<wait:st.warning("Bu oturum için bekleme uygulanıyor; kısa süre sonra yeniden deneyin.")
    with st.form('giris_formu',clear_on_submit=True):
        username=st.text_input("Kullanıcı adı")
        password=st.text_input("Parola",type="password",max_chars=1024)
        submit=st.form_submit_button("Giriş yap",disabled=time.time()<wait)
    if submit and time.time()>=st.session_state.get('giris_bekle',0):
        if rr.parola_dogrula(account,username,password):
            rr.oturum_ac(st.session_state,account)
            st.session_state['giris_hatalari']=0
            st.rerun()
        else:
            n=st.session_state.get('giris_hatalari',0)+1
            st.session_state['giris_hatalari']=n
            if n>=5:st.session_state['giris_bekle']=time.time()+60
            st.error("Kullanıcı adı veya parola hatalı.")
    st.caption("Bu yerel prototip girişi internet yayını için tek başına yeterli güvenlik sağlamaz.")


def olay_yaz(action,target):
    actor=yonetici_gerekli()
    try:rr.islem_kaydi(actor,action,str(target))
    except OSError:st.warning("İşlem günlüğü yazılamadı; işlem sonucunu kontrol edin.")


@st.cache_resource
def kullanici_motoru(serialized):
    return Dogrulayici(kaynaklar=json.loads(serialized))


def elle_ekle(d):
    actor=yonetici_gerekli()
    st.subheader("Elle gerçek kaynak ekle")
    st.caption("Özgün kaynak metnini aktarın. Bağlantı otomatik ziyaret edilmez. Kayıt önce aday olur, ayrıca onaylanmadan sorguya girmez.")
    with st.form('elle_kayit',clear_on_submit=False):
        kurum=st.text_input("Kurum")
        baslik=st.text_input("Başlık")
        url=st.text_input("Özgün kaynak URL'si")
        published=st.date_input("Doğrulanmış yayım tarihi",value=date.today())
        body=st.text_area("Kaynak metninin tamamı",height=220)
        consent=st.checkbox("Kaynağı, metni ve yayım tarihini kontrol ettim; gerçek kaynak adayı olarak kaydedilmesini onaylıyorum.")
        save=st.form_submit_button("Aday olarak kaydet",type="primary")
    if save:
        if not consent:
            st.warning("Önce kaynak incelemesini onaylayın.")
            return
        try:
            actor=yonetici_gerekli()
            import toplayici as tp
            from hashlib import sha1
            row={'kurum':kurum.strip(),'baslik':baslik.strip(),'url':url.strip(),'tarih':published.isoformat(),'metin':body.strip()}
            problems=gv.temel_sorunlar(row)
            if problems:raise ValueError('Kayıt uygun değil: '+', '.join(problems))
            if not 40<=len(row['metin'])<=6000:raise ValueError('Metin 40–6000 karakter olmalı; metin otomatik kısaltılmaz.')
            rows=tp.yukle()
            digest=tp.metin_ozeti(row['metin'])
            if any(a.get('url')==row['url'] and a.get('metin_ozeti')==digest for a in rows):
                raise ValueError('Aynı bağlantı/metin zaten aday dosyasında var; inceleme veya işlenmiş adaylar bölümünü kontrol edin.')
            sources=kaynaklari_yukle(KAYNAK_DOSYASI)
            previous=next((k for k in reversed(sources) if k.get('url')==row['url'] and not k.get('yerine_gecen')),None)
            if previous and tp.metin_ozeti(previous['metin'])==digest:raise ValueError('Aynı bağlantı/metin havuzda zaten var.')
            key=sha1((row['url']+'|'+digest).encode()).hexdigest()[:8]
            if any(a.get('id')==key for a in rows):raise ValueError('Aday kimliği çakıştı; kayıt yapılmadı.')
            row.update(id=key,durum='aday',ad='Elle gerçek kayıt',metin_ozeti=digest,getirme_zamani=tp.simdi(),
                kisaltildi=False,guncelleme_adayi=bool(previous),onceki_kaynak_id=previous['id'] if previous else None,
                veri={'kayit_turu':'kurumsal_aciklama','veri_niteligi':'gercek'},
                provenans={'adres':row['url'],'giris_yontemi':'elle','giren_hesap':actor,'url_otomatik_okundu':False},
                editor_kontrol=['elle_girilen_metin','metni_kaynakla_karsilastir','yayim_tarihini_dogrula'])
            yonetici_gerekli()
            Path(tp.ADAY_DOSYASI).parent.mkdir(parents=True,exist_ok=True)
            tp.kaydet(rows+[row])
            olay_yaz('elle_aday_ekle',key)
            st.success(f"{key} aday olarak kaydedildi. Kaynak toplama ve onay sekmesinde bu kimliği seçip inceleyin.")
        except (ValueError,OSError,PermissionError) as exc:st.error(str(exc))


def kaynaklarda_ara(d):
    st.title("Kaynaklarda ara")
    st.caption("Yalnız yayımlanmış, insan incelemesi bulunan gerçek kaynaklar. Bu ekran kayıt bulur, doğruluk kararı vermez.")
    q=st.text_input("Konu veya yer",placeholder="Örn. Bala, deprem, İstanbul")
    kurum=st.selectbox("Kurum",['Tümü']+sorted({k.get('kurum','') for k in d.kaynaklar}))
    norm=turkce.ascii_kucuk  # aksan ve harf boyutu gözetilmez: 'Kütahya' = 'KUTAHYA' (Kandilli adları büyük harfli, aksansız)
    terms=norm(q).split()
    rows=[k for k in d.kaynaklar if (kurum=='Tümü' or k.get('kurum')==kurum) and all(w in norm(k.get('baslik','')+' '+k.get('metin','')+' '+k.get('kurum','')) for w in terms)]
    rows.sort(key=lambda k:k.get('tarih',''),reverse=True)
    st.caption(f"{len(rows)} kayıt. En fazla ilk 100 kayıt gösterilir. Aksan ve büyük/küçük harf farkı gözetilmez (örn. Kütahya = KUTAHYA); eş anlamlı arama yoktur.")
    for k in rows[:100]:
        with st.expander(f"{k['id']} · {k.get('baslik','Açıklama')}"):
            st.caption(f"{k.get('kurum','—')} · Yayım: {k.get('tarih','—')}")
            st.write(k.get('metin',''))
            url=str(k.get('url',''))
            if gv.url_gecerli(url):st.link_button("Özgün kaynağı aç ↗",url)
    if not rows:st.info("Mevcut gerçek havuzda eşleşme yok. Bu, olay yaşanmadığı anlamına gelmez.")


def kaynak_paneli(d):
    yonetici_gerekli()
    from pathlib import Path
    try:
        import toplayici as tp
    except ImportError as exc:
        st.error("Toplayıcı yüklenemedi. toplayici.py ve bağımlılıklarını kontrol edin.")
        st.code(str(exc))
        return
    st.markdown('<div class="brand">◈ DAYANAK / EDİTÖR</div>', unsafe_allow_html=True)
    st.title("Kaynak yönetimi")
    st.caption("Tara → adayı incele → açık onayla kaynak havuzuna ekle. Bu bölüm yalnız yöneticiye açıktır.")
    flash = st.session_state.pop("kaynak_flash", None)
    if flash:
        st.success(flash)
    base = Path(tp.IZLENEN_DOSYA).parent
    configs = [p for p in (base / "izlenen_kaynaklar.gercek.json", Path(tp.IZLENEN_DOSYA)) if p.exists()]
    configs = list(dict.fromkeys(configs))
    with st.expander("1 · Kaynakları tara", expanded=True):
        if not configs:
            st.warning("İzlenecek kaynak yapılandırması bulunamadı. Gerçek kaynak paketindeki JSON dosyasını data/ klasörüne ekleyin.")
        else:
            config = st.selectbox("Kaynak yapılandırması", configs, format_func=lambda p: p.name)
            try:
                config_rows = tp.yapilandirma_yukle(config)
                st.table([{"Kaynak": g.get("ad", "—"), "Tür": g.get("tur", "—"),
                           "Etkin": bool(g.get("etkin", True)),
                           "Koşullar teyitli": g.get("kullanim_kosulu_kontrol_edildi") is True,
                           "MGM izin teyidi": g.get("yeniden_kullanim_izni_alindi", "—")} for g in config_rows])
                if not config_rows:
                    st.info("Seçilen yapılandırma boş.")
                st.caption("Bu panel izin bayraklarını değiştirmez. Koşulları doğrulamadığınız kaynakları etkinleştirmeyin. Tarama aday dosyasına kayıt yapar; ana havuzu değiştirmez.")
                if st.button("Kaynakları şimdi tara", disabled=not config_rows, type="primary", key="kaynak_tara"):
                    with st.spinner("Kurum sayfaları okunuyor; bu işlem zaman alabilir…"):
                        yonetici_gerekli()
                        new_items, warnings = tp.kontrol(yapilandirma=config)
                        olay_yaz('tarama',config.name)
                    st.session_state["tarama_sonucu"] = {"zaman": datetime.now().strftime("%d.%m.%Y %H:%M"),
                        "yeni_aday": len(new_items), "uyarilar": warnings, "yapilandirma": str(config)}
                scan = st.session_state.get("tarama_sonucu")
                if scan:
                    st.write(f"Son tarama: {scan['zaman']} · Yeni aday: {scan['yeni_aday']}")
                    st.caption("Yapılandırma: " + scan["yapilandirma"])
                    if scan["uyarilar"]:
                        with st.expander(f"Tarama uyarıları · {len(scan['uyarilar'])}", expanded=True):
                            for message in scan["uyarilar"]:
                                st.warning(str(message))
                    if not scan["yeni_aday"]:
                        st.info("Yeni aday oluşmadı. Bu, uyarı veya deprem olmadığı anlamına gelmez; tekrarlar elenmiş ya da bir kaynak okunamamış olabilir.")
            except Exception as exc:
                st.error("Yapılandırma okunamadı veya tarama tamamlanamadı.")
                st.code(str(exc))
        report_path = Path(tp.ADAY_DOSYASI).with_name("toplama_son_kontrol.json")
        if report_path.exists():
            with st.expander("Son kontrol raporu (dosyadan)"):
                try:
                    st.json(json.loads(report_path.read_text(encoding="utf-8")))
                except (OSError, ValueError) as exc:
                    st.warning("Rapor okunamadı: " + str(exc))
    try:
        candidates = tp.yukle()
        pending = [x for x in candidates if x.get("durum") == "aday"]
    except Exception as exc:
        st.error("Aday dosyası okunamadı. Dosyayı silmeyin; JSON içeriğini kontrol edin.")
        st.code(str(exc))
        return
    st.subheader("2 · Bekleyen adayları incele")
    c1, c2 = st.columns(2)
    c1.metric("Bekleyen aday", len(pending))
    c2.metric("Kaynak havuzu", len(d.kaynaklar))
    st.caption("Toplayıcı aday kimlikleri aşağıdaki listeden seçilir; elle ADAY_ID veya rastgele sayı yazmanız gerekmez.")
    if not pending:
        st.info("Onay bekleyen aday yok. Önce kaynakları tarayın; daha önce onaylanan veya reddedilen kayıtlar bu listede gösterilmez.")
    else:
        records = {x["id"]: x for x in pending}
        selected = st.selectbox("İncelenecek aday", list(records), key="incelenecek_aday",
            format_func=lambda i: f"{i} · {records[i].get('kurum', '—')} · {records[i].get('baslik', 'Başlıksız')}")
        a = records[selected]
        snapshot = aday_parmak_izi(a)
        st.markdown("### " + str(a.get("baslik", "Açıklama")))
        st.code(str(a["id"]), language=None)
        st.caption(f"Kurum: {a.get('kurum', '—')} · Yayım: {a.get('tarih') or 'Bulunamadı'} · Toplanma: {a.get('getirme_zamani', '—')}")
        url = str(a.get("url", ""))
        if urlparse(url).scheme in ("http", "https") and urlparse(url).netloc:
            st.link_button("Özgün kaynak sayfasını aç ↗", url)
        st.text_area("Toplanan metnin tamamı", value=str(a.get("metin", "")), height=240,
            disabled=True, key="aday_metin_" + snapshot)
        if a.get("kisaltildi"):
            st.warning("Metin toplanırken kısaltılmış. Onaylamadan önce özgün sayfanın tamamını inceleyin.")
        if a.get("guncelleme_adayi"):
            st.warning("Bu bir güncelleme adayıdır. Önceki kaynak: " + str(a.get("onceki_kaynak_id")) + ". Onay, kaynak geçmişini etkileyebilir.")
        if a.get("editor_kontrol"):
            st.write("Editörün kontrol etmesi gerekenler")
            st.code("\n".join(str(v) for v in a["editor_kontrol"]))
        with st.expander("Yapılandırılmış veri ve kaynak izi"):
            st.json({"veri": a.get("veri", {}), "provenans": a.get("provenans", {})})
        st.subheader("3 · İnceleme kararı")
        st.caption("Onaylanan kayıt data/sources_gercek.json dosyasına eklenir. Bu işlem kendiliğinden kapsam çıkarımı veya izlenen iddiaların yeniden değerlendirilmesini başlatmaz.")
        with st.form("aday_karar_" + snapshot):
            reviewer=yonetici_gerekli()
            st.text_input("Onaylayan hesap",value=reviewer,disabled=True)
            published = None
            date_verified = True
            if not a.get("tarih"):
                st.warning("Yayım tarihi bulunamadı. Olay tarihini yayım tarihi yerine kullanmayın.")
                published = st.date_input("Kaynaktan doğruladığınız yayım tarihi", value=date.today())
                date_verified = st.checkbox("Bu yayım tarihini özgün kaynaktan doğruladım.")
            reviewed = st.checkbox("Metni, kurumu, kaynak bağlantısını ve tarihi inceledim; seçili kaydı havuza eklemeyi onaylıyorum.")
            reject_confirm = st.checkbox("Alternatif: Bu adayın reddedilmesini onaylıyorum.")
            left, right = st.columns(2)
            approve = left.form_submit_button("Seçili adayı onayla", type="primary")
            reject = right.form_submit_button("Seçili adayı reddet")
        if approve or reject:
            try:
                latest = next((x for x in tp.yukle() if x.get("id") == selected), None)
                if latest is None or latest.get("durum") != "aday" or aday_parmak_izi(latest) != snapshot:
                    st.error("Aday kaydı değişmiş veya zaten işlenmiş. Sayfayı yenileyip tekrar inceleyin.")
                elif approve and (not reviewer.strip() or not reviewed or not date_verified or reject_confirm):
                    st.warning("Onay için adınızı yazın, inceleme onayını verin ve varsa tarihi doğrulayın. Ret kutusunu boş bırakın.")
                elif reject and (not reject_confirm or reviewed):
                    st.warning("Reddetmek için yalnız ret onayını seçin; havuza ekleme onayını kaldırın.")
                else:
                    if approve:
                        reviewer=yonetici_gerekli()
                        saved = tp.onayla(selected, reviewer, tarih=published.isoformat() if published else None)
                        olay_yaz('aday_onayla',selected)
                        st.session_state["kaynak_flash"] = f"{selected} onaylandı. Yeni kaynak: {saved.get('kaynak_id', '—')}."
                        try:
                            d.yenile(zorla=True)
                        except Exception as exc:
                            st.warning("Kayıt onaylandı ancak arayüz havuzu yenileyemedi. Uygulamayı yeniden başlatın: " + str(exc))
                            return
                    else:
                        yonetici_gerekli()
                        tp.reddet(selected)
                        olay_yaz('aday_reddet',selected)
                        st.session_state["kaynak_flash"] = f"{selected} reddedildi; ana kaynak havuzuna eklenmedi."
                    st.rerun()
            except Exception as exc:
                st.error("İşlem tamamlanamadı. Kaydı yeniden kontrol edin; hata sonrasında körlemesine tekrar onaylamayın.")
                st.code(str(exc))
    with st.expander("İşlenmiş adaylar"):
        processed = [x for x in candidates if x.get("durum") != "aday"]
        if processed:
            st.table([{"Aday": x.get("id"), "Başlık": x.get("baslik"), "Durum": x.get("durum"),
                       "Kaynak": x.get("kaynak_id", "—")} for x in processed])
        else:
            st.caption("Henüz işlenmiş aday yok.")
    st.caption("Birden fazla editörle eşzamanlı dosya yazımı için tasarlanmamıştır. Paneli kimlik doğrulaması olmadan internete açmayın.")


account=rr.hesap_oku()
is_admin=rr.oturum_gecerli(st.session_state,account)
with st.sidebar:
    st.markdown("### DAYANAK")
    page=st.radio("Ekran",["İddia karşılaştır","Kaynaklarda ara","Yönetim"],key="dayanak_ekran_gercek")
    if is_admin:
        st.caption("Yönetici: "+account['username'])
        if st.button("Yönetici çıkışı"):
            rr.kapat(st.session_state)
            clear_result()
            st.rerun()
    st.button("Yeni sorgu",on_click=clear_result)
if page=="Yönetim" and not is_admin:
    giris_ekrani()
    st.stop()
try:
    full_d=dogrulayici_getir()
except Exception as exc:
    st.error("Gerçek kaynak havuzu yüklenemedi. Veri geçişini ve kaynak dosyasını yönetici kontrol etmeli.")
    if is_admin:st.code(str(exc))
    st.stop()
if page=="Yönetim":
    yonetici_gerekli()
    d=full_d
    t1,t2,t3,t4=st.tabs(["Kaynak toplama ve onay","Elle kayıt ekle","Kaynak havuzu","İzleme ve teknik kayıtlar"])
    with t1:kaynak_paneli(full_d)
    with t2:elle_ekle(full_d)
    with t3:
        st.subheader("Gerçek kaynak envanteri")
        st.table([{'ID':k.get('id'),'Başlık':k.get('baslik'),'Yayın':k.get('yayim_durumu','yayinda'),'İnceleme geçerli':gv.gercek_kayit_mi(k)} for k in full_d.kaynaklar])
        st.caption("Arşiv durumu ve içerik değiştirme bu sürümde toplu olarak yapılmaz. Kaynak güncellemesi yeni aday ve incelemeyle yürütülür.")
    with t4:
        yonetici_gerekli()
        try:
            pending = [x for x in izle.yukle() if x.get("durum") != "kapali"]
            if pending:
                st.divider()
                with st.expander(f"İzlenen iddialar · {len(pending)}"):
                    st.caption("Yeniden değerlendirme model çağrıları yapar ve yerel izleme kayıtlarını günceller.")
                    consent=st.checkbox("İzleme kayıtlarını yeniden değerlendirmeyi ve güncellemeyi onaylıyorum.")
                    if st.button("Yeni açıklamalara göre yeniden değerlendir",disabled=not consent):
                        yonetici_gerekli()
                        with st.spinner("İzlenen iddialar yeniden karşılaştırılıyor…"):
                            changes = izle.yeniden_degerlendir(kullanici_motoru(json.dumps(gv.sorgu_kaynaklari(d.kaynaklar),sort_keys=True,ensure_ascii=False)))
                        if not changes:
                            st.info("Sonucu değişen iddia yok.")
                        for change in changes:
                            st.write(change["iddia"])
                            st.write("Önce:", change.get("onceki", {}).get("karar"))
                            st.write("Şimdi:", change.get("yeni", {}).get("karar"))
                            st.write(change.get("yeni", {}).get("gerekce", ""))
                        pending = [x for x in izle.yukle() if x.get("durum") != "kapali"]
                    for item in pending:
                        st.write(item.get("iddia", ""))
                        st.caption(f"Durum: {item.get('durum', '—')} · Son kontrol: {item.get('son_kontrol', '—')}")
        except Exception as exc:
            st.warning("İzleme kayıtları okunamadı veya güncellenemedi.")
            with st.expander("İzleme hata ayrıntısı"):
                st.code(str(exc))
    st.stop()
public=gv.sorgu_kaynaklari(full_d.kaynaklar)
d=kullanici_motoru(json.dumps(public,sort_keys=True,ensure_ascii=False))
provider,model=model_bilgisi()
model_hazir,model_not=model_durumu(provider,model)
with st.sidebar:
    st.metric("Yayındaki gerçek kaynak",len(public))
    st.caption(("🟢 " if model_hazir else "🔴 ")+f"Model: {provider}/{model} — {model_not}")
    st.caption("Sentetik/test kayıtları veya yedek havuz kullanılmaz. Kaynak eksikliği, olay olmadığı anlamına gelmez.")
    custom=st.checkbox("Farklı referans tarihi kullan",value=False)
    reference=st.date_input("Karşılaştırma tarihi",value=date.today(),disabled=not custom)
    active_date=reference if custom else date.today()
    with st.expander("Gizlilik"):
        st.caption("İddia ve aday kaynaklar yapılandırılmış model sunucusuna gönderilir. Ollama varsayılanı yereldir; yapılandırma farklı olabilir. Kullanıcı sorgusu arşivi bu ekranda tutulmaz; sağlayıcı politikası ayrıdır.")
if not model_hazir:
    st.warning(f"Karşılaştırma modeli kullanılamıyor: {model_not} Deprem kaydı kuralıyla eşleşen iddialar yine yanıtlanır; diğer iddialar \"karşılaştırma tamamlanamadı\" döner ve bu, iddia hakkında hüküm değildir.")
if not public:
    st.info("Yayındaki gerçek kaynak havuzu boş. Sistem test verisine dönmez. Yönetici gerçek kaynakları inceleyip eklemelidir.")
if page=="Kaynaklarda ara":
    kaynaklarda_ara(d)
    st.stop()
if st.session_state.get('sonuc') and st.session_state.get('kaynak_imza')!=signature(d):
    st.session_state.pop('sonuc',None)
    st.info("Havuz değişti; eski sonuç kaldırıldı. Yeniden karşılaştırın.")

st.markdown('<div class="brand">◈ DAYANAK</div><div class="hero">İddiayı değil,<br>dayanağını görün.</div>'
    '<p class="lead">Bir iddiayı kaynak havuzuyla karşılaştırın. Sonucu, gerekçesini ve kullanılan açıklamaları birlikte inceleyin.</p>', unsafe_allow_html=True)
with st.form("sorgu_formu"):
    claim = st.text_area("Karşılaştırmak istediğiniz iddia", key="iddia_girdisi", height=125,
        placeholder="Tek bir iddia yazın. Varsa tarih, yer ve süreyi ekleyin.")
    st.caption(f"Karşılaştırma tarihi: {active_date.strftime('%d.%m.%Y')} · Yalnızca mevcut havuz taranır; canlı web araması yapılmaz.")
    submit = st.form_submit_button("Kaynaklarla karşılaştır", type="primary", use_container_width=True)
if submit:
    if not public:
        st.warning("Gerçek yayın havuzu boş; karşılaştırma başlatılmadı.")
    elif not claim.strip():
        st.warning("Karşılaştırmak için önce bir iddia yazın.")
    else:
        clear_keys = ("sonuc", "izleme_mesaji")
        for key in clear_keys:
            st.session_state.pop(key, None)
        with st.spinner("Kaynaklar ve iddiadaki ayrıntılar karşılaştırılıyor…"):
            try:
                result = d.dogrula(claim.strip(), referans_tarih=active_date)
                st.session_state.update(sonuc=result, sorgulanan=claim.strip(),
                    sorgu_tarihi=active_date.isoformat(), tamamlanma=datetime.now().strftime("%d.%m.%Y · %H:%M"),
                    kaynak_imza=signature(d))
            except Exception as exc:
                st.error("Karşılaştırma tamamlanamadı. Bu, iddianın doğru veya yanlış olduğu anlamına gelmez.")
                st.caption("Teknik ayrıntı için yöneticiyle iletişime geçin.")

r = st.session_state.get("sonuc")
if r:
    st.divider()
    st.caption("SON KARŞILAŞTIRMA · " + st.session_state.get("tamamlanma", ""))
    st.write(st.session_state.get("sorgulanan", ""))
    if claim.strip() != st.session_state.get("sorgulanan") or active_date.isoformat() != st.session_state.get("sorgu_tarihi"):
        st.info("Aşağıdaki sonuç önceki iddia/tarih için geçerlidir. Yeni giriş için yeniden karşılaştırın.")
    if st.session_state.get("kaynak_imza") != signature(d):
        st.warning("Kaynak havuzu son karşılaştırmadan beri değişti. Güncel sonuç için yeniden karşılaştırın.")
    decision, reason = r.get("karar"), r.get("kaynak_yok_nedeni")
    titles = {"ortusuyor": ("good", "Kaynaklarla örtüşüyor"), "celisiyor": ("bad", "Kaynakla çelişen ayrıntı bulundu")}
    fallback = {NEDEN_HAVUZDA_YOK: "İlgili kaynak bulunamadı", NEDEN_AYRINTI: "Bu ayrıntı doğrulanamadı",
                NEDEN_TEKNIK: "Karşılaştırma tamamlanamadı", NEDEN_TUTARSIZ: "Kaynaklar arasında belirsizlik var"}
    tone, title = titles.get(decision, ("wait", fallback.get(reason, "Karar verilemedi")))
    st.markdown(f'<section class="verdict {tone}"><div class="eyebrow">Karşılaştırma sonucu</div>'
        f'<h2>{text(title)}</h2><p>{text(r.get("gerekce", "Gerekçe bulunmuyor."))}</p></section>', unsafe_allow_html=True)
    st.caption("Bu sonuç yalnızca incelenen kaynaklar için geçerlidir; kesin doğruluk veya yanlışlık hükmü değildir.")
    if r.get("kapsam_ozeti"):
        st.info(r["kapsam_ozeti"])
    if r.get("zaman_notlari"):
        with st.expander("Tarih ve kapsam notları", expanded=True):
            for note in r["zaman_notlari"]:
                st.write(note)
    used = r.get("kullanilan_kaynaklar", [])
    evidence_tab, source_tab, detail_tab = st.tabs(["Kanıtlar", f"Kaynaklar · {len(used)}", "Çalışma bilgisi"])
    with evidence_tab:
        positives, negatives = r.get("uyusan", []), r.get("uyusmayan", [])
        st.caption("Alıntılar model çıkarımı ve kural bulgularıdır; anlam değerlendirmesi hatalı olabilir. Tek bir eşleşme iddianın tamamını kanıtlamaz.")
        if not positives and not negatives:
            st.info("Gösterilebilecek kabul edilmiş kanıt maddesi yok. Kaynakları ve inceleme ayrıntılarını kontrol edin.")
        for title_, items in [("Örtüşen ayrıntılar", positives), ("Çelişki olarak değerlendirilen ayrıntılar", negatives)]:
            if items:
                st.markdown("### " + title_)
                for m in items:
                    card(m)
        if r.get("kuskulu_celiskiler"):
            with st.expander(f"Karara alınmayan kuşkulu çelişkiler · {len(r['kuskulu_celiskiler'])}"):
                st.caption("Bu maddeler doğrulanmış çelişki değildir; kararın çekimser kalmasına neden olabilir.")
                for m in r["kuskulu_celiskiler"]:
                    card(m)
    with source_tab:
        if not used:
            st.info("Bu sonuç için kullanılan bir kaynak yok.")
        for kid in used:
            k = d.kaynak_getir(kid)
            if k:
                with st.expander(f"{kid} · {k.get('baslik', 'Açıklama')}", expanded=len(used) == 1):
                    st.caption(f"{k.get('kurum', '—')} · Yayım: {k.get('tarih', '—')}")
                    st.write(k.get("metin", ""))
                    for key, value in zaman_bilgisi(k).items():
                        st.write(f"{key}: {value}")
                    url = str(k.get("url", ""))
                    if urlparse(url).scheme in ("https", "http") and urlparse(url).netloc:
                        st.link_button("Kaynak sayfasını aç ↗", url)
        group = ayni_olay_kaynaklari(d.kaynaklar, used) if used else []
        if group:
            with st.expander("Aynı olayın diğer açıklamaları"):
                st.table(karsilastirma_satirlari(group))
                for note in farklilik_nedenleri(group):
                    st.write(note)
    with detail_tab:
        st.caption("Karşılaştırma tarihi: "+st.session_state.get('sorgu_tarihi',''))
        st.caption("Kaynaklar insan incelemesiyle havuza alınmıştır; bu olayın mutlak doğruluğu garantisi değildir.")
        if r.get('hata'):
            st.warning("Teknik karşılaştırma hatası oluştu. Yöneticiye bildirin; kaynakları yeniden eklemeyin.")

else:
    st.caption("NASIL ÇALIŞIR?  1 · İddianızı yazın   2 · Kaynaklarla karşılaştırın   3 · Gerekçe ve alıntıları inceleyin")

st.markdown('<div class="footer">DAYANAK · Araştırma prototipi<br>Kapalı kaynak havuzu kullanılır. Kaynak bulunamaması, kurumun açıklama yapmadığını kanıtlamaz. Sistem yanılabilir.</div>', unsafe_allow_html=True)
