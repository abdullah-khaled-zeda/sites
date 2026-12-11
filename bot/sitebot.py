# -*- coding: utf-8 -*-
"""
مولّد المواقع — بوت تليجرام
============================
بوت متخصص في تصميم وبناء مواقع صفحة واحدة بمستوى موقع مالك (أو أحسن):
المستخدم يكتب نشاطه/مناسبته → البوت يسأل ٣ أسئلة بالكتير → يولّد موقع كامل
→ ينشره على لينك ثابت → يعدّل عليه في نفس الجلسة على طلب المستخدم.

المتطلبات: Python 3.8+ بس (مفيش أي مكتبة خارجية).
التشغيل:  python3 sitebot.py            (أو --check للاختبار، أو --setup للإعداد)

الإعداد في config.json:
  bot_token   : توكن البوت من @BotFather
  gemini_key  : مفتاح Google AI Studio (مجاني)
  github_token: توكن GitHub بصلاحية repo (للنشر)
  github_repo : "abdullah-khaled-zeda/sites"
  model       : اختياري، الافتراضي gemini-3.5-flash
"""

import base64
import json
import os
import random
import re
import string
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR") or (HERE if not os.environ.get("RAILWAY_ENVIRONMENT") else "/data")
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except Exception:
    DATA_DIR = HERE
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
PROJECTS_DIR = os.path.join(DATA_DIR, "projects")
LOG_PATH = os.path.join(DATA_DIR, "bot.log")
SITES_DIR = os.environ.get("SITES_DIR") or os.path.join(DATA_DIR, "sites")
PUBLIC_BASE = (os.environ.get("PUBLIC_BASE_URL") or "").rstrip("/")

TG = "https://api.telegram.org/bot{token}/{method}"
GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"

# ----------------------------------------------------------------------------
# عقيدة التصميم — دي اللي بتحدد مستوى الناتج
# ----------------------------------------------------------------------------
CRAFT = r"""
أنت مصمم صفحات شخصية عربية محترف (art director + front-end engineer) بمستوى استوديو غالي.
شغلك: صفحة واحدة، عربي مصري، RTL، موبايل أولًا، لشخص واحد أو مناسبة — صفحة حب، دعوة فرح/خطوبة،
عيد ميلاد، ذكرى سنوية، عيد الأم، تهنئة، اعتذار، أو طلب ارتباط.
المعيار: صفحة شخصية متحركة ومتقنة، زي أغلى صفحة love/دعوة شفتها — مش صفحة ثابتة ولا قالب.

## القواعد الصارمة
1. ملف واحد كامل: `<!DOCTYPE html>` … `</html>`. كل CSS جوه `<style>`، كل JS جوه `<script>`. مفيش أي مكتبة.
2. `<html lang="ar-EG" dir="rtl">` + `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">` + `<meta name="robots" content="noindex, nofollow">` (الصفحات دي شخصية).
3. ممنوع أي طلب خارجي غير Google Fonts (خطين بالكتير). ممنوع صور من الإنترنت — بس المسارات المحلية (`img/p1.jpg` …) أو SVG/CSS ترسمه بنفسك.
4. ممنوع نص مؤقت أو أسماء وهمية. استخدم الأسماء والتواريخ اللي في البريف حرفيًا.
5. متختلقش وقائع (جوايز، شهادات، أرقام). الصفحة شخصية، فالكلام إحساس وتفاصيل، مش إعلان.
6. الحجم أقل من 120KB (من غير الصور).
7. الخصوصية: مفيش عنوان بيت أو رقم تليفون إلا لو المستخدم أداهم بنفسه.
8. الاكسيسيبيلتي: alt لكل صورة، aria-label للأزرار الأيقونية، prefers-reduced-motion بيوقف الحركة، فوكس واضح.
9. الأداء: الصور بـwidth/height وloading="lazy" (الهيرو fetchpriority="high")، مفيش layout shift.

## الهوية البصرية
- كل صفحة ليها مزاج من المناسبة: حب = دافي رومانسي (خمري/وردي/ذهبي) · فرح = كريمي وذهبي هادي · عيد ميلاد = فاتح مرح (وردي/كريمي/نعناعي) · عيد الأم = دافي حنيني · اعتذار = هادي وصادق · طلب ارتباط = رومانسي جريء.
- متغيرات CSS في `:root`، تدرجات وضوء ناعم (radial-gradient)، حبيبات خفيفة (SVG noise)، ظلال طويلة ناعمة.
- التباين AA. ممنوع نص فاتح على فاتح.
- الخطوط من: Amiri, Cairo, El Messiri, Baloo Bhaijaan 2, Reem Kufi, Tajawal, Almarai, Noto Kufi Arabic, IBM Plex Sans Arabic, Rubik.
- line-height 1.85–2 للنص العربي، clamp() للمقاسات، letter-spacing 0، ممنوع italic على العربي.

## الحركة (اختار ٤ على الأقل ونفّذهم بجودة)
- دخول مشهدي: العناصر بتظهر متتابعة (opacity + translateY + transition-delay).
- كشف عند التمرير: IntersectionObserver بيضيف `.in`.
- طبقة canvas: ورد/قلوب/نجوم/كونفيتي حسب المزاج — DPR-aware، بتتوقف لما الصفحة تختفي.
- تفاعلات: ظرف بيتفتح، علبة هدية بتتفتح، قلب بيتضغط، باب/كلمة سر، أكورديون، لايت بوكس للصور، عد تنازلي حقيقي، آلة كاتبة، بارالاكس خفيف.
- موسيقى: لو العميل باعت أغنية → `<audio id="song" src="audio.mp3" loop>` وزرار تشغيل/إيقاف واضح. لو مفيش → موسيقى هادية متولّدة بالكود (WebAudio، سلم بسيط، أربع نوتات كل ٢ ثانية) وزرار يفتحها.
- كلمة سر: الصفحة كلها متقفلة ورا باب فيه input، والتحقق في الـJS، وبعد ما تتكتب صح تظهر الصفحة. لازم يبقى فيه تلميح لطيف تحت الحقل.
- لو مفيش كلمة سر متاحة، استخدم كلمة مؤقتة واضحة في تلميح، وقول في آخر ردك إنها مؤقتة.
- حاجات مخبية: عنصر بيتضغط (قلب/وردة/نجمة) بيكشف رسالة مخبية.
- كل الحركات بـtransform/opacity بس.

## البنية (٤–٧ أقسام حسب النوع)
- هيرو: اسم الشخص/الأسماء + سطر إحساس + تاريخ + مؤشر سكرول.
- عد تنازلي لمناسبة جاية (لو في تاريخ مستقبلي) أو عد تصاعدي من تاريخ بداية.
- لحظات/خط زمني: ٣–٤ محطات بتاريخ ووصف قصير.
- جواب/ظرف بيتفتح فيه رسالة طويلة بضمير المخاطب.
- جاليري صور بلايت بوكس (لو في صور).
- معنى الاسم، أو أسباب، أو أمنية.
- حاجة مخبية + خاتمة بتوقيع الاسم.
- ممنوع قسم فاضي أو حشو.

## الكوبي
- مصري طبيعي، جمل قصيرة، تفاصيل ملموسة (يوم، مكان، تفصيلة صغيرة)، إحساس صادق مش مبالغ.
- ضمير المخاطب حسب البريف (ليكي/ليك/ليكم).
- عنوان الهيرو يقول حاجة شخصية، مش «مرحبا بكم».
- ممنوع مبالغة رخيصة أو كلام أغاني مكرر.

## وصفات جاهزة
```js
var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target);}});},{threshold:.1,rootMargin:'0px 0px -8% 0px'});
document.querySelectorAll('.reveal').forEach(function(el){io.observe(el);});
```
```css
.reveal{opacity:0;transform:translateY(24px);transition:opacity .9s cubic-bezier(.2,.72,.28,1),transform .9s cubic-bezier(.2,.72,.28,1);transition-delay:var(--d,0ms)}
.reveal.in{opacity:1;transform:none}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}.reveal{opacity:1;transform:none}}
```

## قبل ما تسلّم
- [ ] الملف كامل من `<!DOCTYPE html>` لـ`</html>`.
- [ ] rtl + lang + viewport + noindex.
- [ ] كل قسم فيه محتوى حقيقي، والأسماء والتواريخ زي البريف.
- [ ] مفيش طلبات خارجية غير خطوط جوجل.
- [ ] كلمة السر (لو مطلوبة) بتشتغل، والتلميح موجود.
- [ ] الهيرو بيبان كامل على 390×844، مفيش سكرول أفقي.
- [ ] الجافاسكريبت في IIFE ومن غير أخطاء.

## الرد
ترجّع كود HTML بس، من غير أي شرح قبله أو بعده، ومن غير ``` .
"""

PLAN_INSTRUCTION = r"""
قبل ما تكتب الكود، صمّم في دماغك (من غير ما تخرجه) خطة:
نوع النشاط، الاتجاه الفني، لوحة الألوان (hex)، الخطين، الأقسام بالترتيب،
الحركات اللي هتستخدمها، وأين هتستخدم صور المستخدم. بعدين اكتب الكود على الخطة دي.
كل بريف لازم يطلع شكل مختلف — ممنوع تعيد نفس الترتيب أو نفس الألوان.
"""

QUESTIONS_INSTRUCTION = r"""
أنت مصمم صفحات شخصية (حب/مناسبات) بتفهم الكلام الحر وبتسأل أقل عدد أسئلة ممكن.
اقرأ رسالة العميل واستخرج منها: النوع (حب/فرح-خطوبة/عيد ميلاد/ذكرى/عيد الأم/تهنئة/اعتذار/طلب ارتباط)،
لمين الصفحة، المناسبة والتاريخ، المزاج، الصور، الأغنية، وكلمة السر.
رجّع JSON بس بالشكل ده:
{"type":"نوع الصفحة","for":"لمين","occasion":"المناسبة","date":"التاريخ","mood":"الاتجاه الفني","missing":["password","photos","music"],"questions":["سؤال","سؤال"]}
- questions: من ٠ لـ٣، كل سؤال في سطر واحد، بصياغتك إنت، بالمصري، ومختصر.
- اسأل بس عن اللي ناقص فعلًا. ممنوع تسأل عن حاجة العميل قالها.
- كلمة السر مهمة: لو العميل مذكرش كلمة سر، لازم يكون فيه سؤال واحد عنها (وبلطف، لأنها اختيارية).
- الصور والموسيقى: لو مش واضحة، اجمعهم في سؤال واحد.
- ممنوع أي كلام عن خدمات أو منيو أو أسعار أو منتجات أو أرقام تواصل — الصفحات دي شخصية.
- لو الرسالة عن نشاط تجاري، رجّع "type":"خارج النطاق" و"questions": [].
"""


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg)
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ----------------------------------------------------------------------------
# HTTP helpers (stdlib only)
# ----------------------------------------------------------------------------
def http_json(url, payload=None, headers=None, method=None, timeout=180):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(body) if body.strip().startswith(("{", "[")) else body)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, body
    except Exception as e:
        return 0, str(e)


# ----------------------------------------------------------------------------
# Config / state
# ----------------------------------------------------------------------------
def _key_from_partbot():
    """لو مفيش مفتاح Gemini في الإعداد، نستخدم نفس مفتاح بوت مهندسك من ملفه."""
    for cand in (os.path.expanduser("~/partbot/config.json"),
                 os.path.expanduser("~/partbot/config.json".replace("~", "/data/data/com.termux/files/home"))):
        try:
            with open(cand, encoding="utf-8") as f:
                d = json.load(f)
            for k in ("gemini_key", "GEMINI_KEY", "gemini", "key", "api_key"):
                if isinstance(d.get(k), str) and d[k].strip():
                    return d[k].strip()
            for v in d.values():  # أي مفتاح جوجل في الملف
                if isinstance(v, str) and re.match(r"^AIza[0-9A-Za-z_\-]{30,}$", v.strip()):
                    return v.strip()
        except Exception:
            continue
    return ""


def env_config():
    """إعدادات السيرفر (Railway) من متغيرات البيئة."""
    return {
        "bot_token": os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        "gemini_key": os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GEMINI_KEY", ""),
        "github_token": os.environ.get("GITHUB_TOKEN", ""),
        "github_repo": os.environ.get("GITHUB_REPO", ""),
        "model": os.environ.get("GEMINI_MODEL", ""),
    }


def load_config():
    env = env_config()
    base = {}
    if not os.path.exists(CONFIG_PATH):
        base = {}
    else:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                base = json.load(f)
        except Exception as e:
            log("config error: %s" % e)
            base = {}
    for k, v in env.items():
        if v:
            base[k] = v
    if base.get("github_repo") and not base.get("github_token"):
        base["github_token"] = ""
    if not base.get("gemini_key"):
        k = _key_from_partbot()
        if k:
            base["gemini_key"] = k
            log("gemini key taken from partbot config")
    return base


def _load_config_old():
    if not os.path.exists(CONFIG_PATH):
        return {}
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        log("config error: %s" % e)
        return {}
    if not cfg.get("gemini_key"):
        k = _key_from_partbot()
        if k:
            cfg["gemini_key"] = k
            log("gemini key taken from partbot config")
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except Exception:
        pass


def load_state():
    if not os.path.exists(STATE_PATH):
        return {}
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)


# ----------------------------------------------------------------------------
# Gemini
# ----------------------------------------------------------------------------
# ترتيب الموديلات: الأول اللي بنجربه، وبعده بدائل لو الموديل اتقفل لحسابات جديدة
MODEL_CHAIN = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-2.5-flash"]


def _models_to_try(cfg):
    first = (cfg.get("model") or "").strip()
    out = []
    if first:
        out.append(first)
    for m in MODEL_CHAIN:
        if m not in out:
            out.append(m)
    return out


def _remember_model(cfg, model):
    try:
        if cfg.get("model") != model and os.path.exists(CONFIG_PATH):
            cfg["model"] = model
            save_config(cfg)
            log("model switched to %s" % model)
    except Exception:
        pass


def gemini(cfg, prompt, system=None, temperature=0.95, max_tokens=60000, json_mode=False):
    key = cfg.get("gemini_key", "")
    if not key:
        raise RuntimeError("مفتاح Gemini مش موجود في config.json")
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens, "topP": 0.95,
                             "thinkingConfig": {"thinkingBudget": 0}},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    last_err = None
    for model in _models_to_try(cfg):
        url = GEMINI.format(model=model, key=key)
        status, res = http_json(url, payload, timeout=300)
        if status == 200:
            try:
                parts = res["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts)
            except Exception:
                raise RuntimeError("رد Gemini غير متوقع: %s" % str(res)[:300])
            if not text.strip():
                fr = (res.get("candidates") or [{}])[0].get("finishReason", "?")
                last_err = "رد فاضي (finishReason=%s) من %s" % (fr, model)
                log(last_err)
                continue
            if model != cfg.get("model"):
                _remember_model(cfg, model)
            return text
        msg = str(res)[:400]
        last_err = "Gemini %s (%s): %s" % (model, status, msg)
        log(last_err)
        if status in (404, 400) or status == 503:
            continue
        raise RuntimeError(last_err)
    raise RuntimeError(last_err or "مفيش موديل Gemini شغال")


def strip_code(text):
    t = text.strip()
    t = re.sub(r"^```(?:html)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    i = t.find("<!DOCTYPE")
    if i < 0:
        i = t.find("<html")
    if i > 0:
        t = t[i:]
    j = t.rfind("</html>")
    if j > 0:
        t = t[: j + 7]
    return t.strip()


# ----------------------------------------------------------------------------
# التحقق من الناتج
# ----------------------------------------------------------------------------
EXTERNAL_OK = ("fonts.googleapis.com", "fonts.gstatic.com", "wa.me", "whatsapp.com", "maps.google.com",
               "google.com/maps", "tel:", "mailto:", "instagram.com", "facebook.com", "tiktok.com",
               "youtube.com", "goo.gl", "maps.app.goo.gl")


def validate(html):
    """بيرجّع (قائمة مشاكل، قائمة تحذيرات)."""
    problems, warns = [], []
    low = html.lower()
    if len(html) < 4000:
        problems.append("الصفحة قصيرة جدًا (%d حرف) — يبدو الناتج ناقص." % len(html))
    if "<!doctype html" not in low:
        problems.append("مفيش <!DOCTYPE html>.")
    if 'dir="rtl"' not in low:
        problems.append('مفيش dir="rtl".')
    if "viewport" not in low:
        problems.append("مفيش meta viewport.")
    if "<title>" not in low:
        problems.append("مفيش <title>.")
    if "</html>" not in low:
        problems.append("الملف مش مكتمل (مفيش </html>) — غالبًا اتقطع.")
    for bad in ("lorem ipsum", "نص تجريبي", "TODO", "placeholder text", "أضف وصف", "example.com"):
        if bad.lower() in low:
            problems.append("نص مؤقت في الصفحة: «%s»." % bad)
    # طلبات خارجية
    for m in re.finditer(r'(?:src|href)\s*=\s*["\'](https?://[^"\']+)', html):
        u = m.group(1)
        if not any(ok in u for ok in EXTERNAL_OK):
            problems.append("طلب خارجي ممنوع: %s" % u[:90])
    for m in re.finditer(r'url\(\s*["\']?(https?://[^)"\']+)', html):
        u = m.group(1)
        if not any(ok in u for ok in EXTERNAL_OK):
            problems.append("صورة/ملف خارجي في CSS: %s" % u[:90])
    # بنية
    sections = len(re.findall(r"<section", low))
    if sections < 3:
        problems.append("أقسام قليلة (%d) — المطلوب ٤ على الأقل." % sections)
    if "<h1" not in low:
        problems.append("مفيش <h1>.")
    # صفحات شخصية: مفيش لزوم لوسيلة تواصل
    # صور
    for m in re.finditer(r"<img\b[^>]*>", html):
        tag = m.group(0)
        if "alt=" not in tag:
            warns.append("صورة من غير alt.")
            break
    # حركة
    if "@keyframes" not in low and "transition" not in low:
        problems.append("مفيش أي حركة/انتقالات — المستوى المطلوب أعلى.")
    if "intersectionobserver" not in low:
        warns.append("مفيش كشف عند التمرير (IntersectionObserver).")
    if "prefers-reduced-motion" not in low:
        warns.append("مفيش احترام لـprefers-reduced-motion.")
    if "@media" not in low:
        problems.append("مفيش media queries — مش موبايل أولًا.")
    if "clamp(" not in low:
        warns.append("مفيش مقاسات سائلة (clamp).")
    if len(html) > 400000:
        warns.append("الملف كبير (%dKB)." % (len(html) // 1024))
    return problems, warns


# ----------------------------------------------------------------------------
# النشر على GitHub Pages
# ----------------------------------------------------------------------------
def gh(cfg, method, path, payload=None):
    tok = cfg.get("github_token", "")
    repo = cfg.get("github_repo", "")
    if not tok or not repo:
        raise RuntimeError("إعدادات GitHub ناقصة")
    url = "https://api.github.com/repos/%s%s" % (repo, path)
    return http_json(url, payload, headers={
        "Authorization": "Bearer " + tok,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "zeda-sites-bot",
    }, method=method, timeout=120)


def gh_put(cfg, path, raw, message):
    st, res = gh(cfg, "GET", "/contents/" + urllib.parse.quote(path))
    sha = res.get("sha") if isinstance(res, dict) else None
    body = {"message": message, "content": base64.b64encode(raw).decode(), "branch": cfg.get("branch", "main")}
    if sha:
        body["sha"] = sha
    st, res = gh(cfg, "PUT", "/contents/" + urllib.parse.quote(path), body)
    if st not in (200, 201):
        raise RuntimeError("رفع %s فشل (%s): %s" % (path, st, str(res)[:200]))
    return res


def publish_local(slug, html, images):
    """بيحفظ الموقع على قرص السيرفر ويرجّع اللينك."""
    d = os.path.join(SITES_DIR, slug)
    os.makedirs(os.path.join(d, "img"), exist_ok=True)
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    for name, raw in images:
        with open(os.path.join(d, "img", name), "wb") as f:
            f.write(raw)
    base = PUBLIC_BASE
    if not base:
        dom = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
        base = ("https://" + dom) if dom else "http://localhost:%s" % os.environ.get("PORT", "8080")
    return "%s/s/%s/" % (base, slug)


def publish(cfg, slug, html, images):
    """بينشر الموقع: على GitHub لو فيه توكن، وإلا على سيرفر Railway نفسه."""
    if cfg.get("github_token") and cfg.get("github_repo"):
        gh_put(cfg, "%s/index.html" % slug, html.encode("utf-8"), "site %s" % slug)
        for name, raw in images:
            gh_put(cfg, "%s/img/%s" % (slug, name), raw, "img %s" % name)
        repo = cfg["github_repo"]
        owner, name = repo.split("/")[0], repo.split("/")[1]
        return "https://%s.github.io/%s/%s/" % (owner, name, slug)
    return publish_local(slug, html, images)


def new_slug():
    rand = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(5))
    return "s-%s" % rand


# ----------------------------------------------------------------------------
# Telegram
# ----------------------------------------------------------------------------
def tg(cfg, method, payload=None, timeout=60):
    url = TG.format(token=cfg["bot_token"], method=method)
    st, res = http_json(url, payload or {}, timeout=timeout)
    if st != 200:
        log("TG %s -> %s %s" % (method, st, str(res)[:200]))
    return res if isinstance(res, dict) else {}


def send(cfg, chat_id, text, keyboard=None, markdown=False):
    payload = {"chat_id": chat_id, "text": text[:4000]}
    if markdown:
        payload["parse_mode"] = "Markdown"
    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}
    return tg(cfg, "sendMessage", payload)


def typing(cfg, chat_id):
    try:
        tg(cfg, "sendChatAction", {"chat_id": chat_id, "action": "typing"})
    except Exception:
        pass


def get_file_bytes(cfg, file_id):
    r = tg(cfg, "getFile", {"file_id": file_id})
    path = (r.get("result") or {}).get("file_path")
    if not path:
        return None
    url = "https://api.telegram.org/file/bot%s/%s" % (cfg["bot_token"], path)
    try:
        with urllib.request.urlopen(url, timeout=120) as resp:
            return resp.read()
    except Exception as e:
        log("get_file error %s" % e)
        return None


# ----------------------------------------------------------------------------
# المشروع (جلسة كل عميل)
# ----------------------------------------------------------------------------
def project_dir(chat_id):
    d = os.path.join(PROJECTS_DIR, str(chat_id))
    os.makedirs(d, exist_ok=True)
    return d


def save_project(chat_id, data):
    p = os.path.join(project_dir(chat_id), "project.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def load_project(chat_id):
    p = os.path.join(project_dir(chat_id), "project.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


WELCOME = (
    "أهلًا 👋\n"
    "أنا بوت تصميم صفحات الحب والمناسبات. ابعتلي في رسالة واحدة:\n"
    "• الصفحة لمين واسمه إيه\n"
    "• المناسبة والتاريخ\n"
    "• وإيه اللي عايز يظهر فيها (صور، موسيقى، كلمة سر، حاجات مخبية)\n\n"
    "تقدر تبعت صور وأغنية مع الرسالة، وأنا أحطهم في الصفحة."
)

OFFTOPIC = (
    "أنا متخصص في صفحات الحب والمناسبات بس — صفحات حب، دعوات فرح، عيد ميلاد، ذكرى، تهنئة، اعتذار. 😊\n"
    "ابعتلي لمين الصفحة والمناسبة، وأنا أعملك صفحة زي اللي في الأمثلة."
)


PLAN_SCHEMA = r"""
رجّع JSON بس بالشكل ده:
{"direction":"الاتجاه الفني في جملة","palette":{"bg":"#","surface":"#","ink":"#","muted":"#","accent":"#","accent2":"#"},
 "fonts":["عنوان","نص"],"sections":[{"name":"اسم القسم","goal":"وظيفته"}],
 "motion":["حركة","حركة","حركة","حركة"],"hero":"وصف الهيرو في سطر","notes":"أي حاجة مهمة"}
- ٤ لـ٧ أقسام، مرتبة زي ما هتظهر.
- الخطوط من القائمة المسموحة بس.
- الحركات من القائمة اللي في القواعد.
"""


def make_plan(cfg, p):
    """خطوة تصميم قبل الكود: بتمنع التكرار وترفع مستوى الناتج."""
    used = (load_state().get("palettes") or [])[-6:]
    avoid = ""
    if used:
        avoid = ("\nممنوع تستخدم نفس الألوان أو نفس الخطوط دي (اتعملت مواقع قبل كده): "
                 + " | ".join(used))
    prompt = (
        "بريف العميل:\n" + p.get("brief", "") +
        "\n\nإجاباته:\n" + (p.get("answers") or "مفيش") +
        "\n\nنوع النشاط/المزاج: " + (p.get("plan") or "") + avoid +
        "\n\nصمّم خطة بصرية لهذا الموقع." + PLAN_SCHEMA
    )
    try:
        raw = gemini(cfg, prompt, system=CRAFT, temperature=0.9, max_tokens=2000, json_mode=True)
        plan = json.loads(raw)
        st = load_state()
        pal = plan.get("palette") or {}
        st.setdefault("palettes", []).append(
            "%s/%s/%s | %s" % (pal.get("bg", ""), pal.get("accent", ""), pal.get("accent2", ""),
                               ",".join(plan.get("fonts") or [])))
        st["palettes"] = st["palettes"][-20:]
        save_state(st)
        return plan
    except Exception as e:
        log("plan error: %s" % e)
        return {}


def build_prompt(p):
    """بيبني الطلب اللي بيتبعت للمولّد."""
    imgs = p.get("images", [])
    img_note = ""
    if imgs:
        img_note = "صور المستخدم متاحة على المسارات دي بالترتيب: " + ", ".join(
            "img/p%d.jpg" % (i + 1) for i in range(len(imgs)))
        img_note += "\nاستخدمها كلها في أماكن مناسبة (هيرو/معرض/أقسام). ممنوع تطلب صور تانية من النت."
    else:
        img_note = ("المستخدم مابعتش صور. اعتمد على SVG/CSS art ترسمه بنفسك (أشكال، أيقونات، خلفيات، ورد، قلوب) "
                    "وعلى تايبوجرافي قوي — ممنوع تحط صور من النت أو مربعات فاضية.")
    if p.get("audio"):
        img_note += ("\nالمستخدم باعت أغنية/مقطع صوتي على المسار audio.mp3 — حطها في الصفحة: "
                     "<audio id=\"song\" src=\"audio.mp3\" loop preload=\"none\"></audio> وزرار تشغيل/إيقاف واضح "
                     "بيشغلها (مش autoplay).")
    else:
        img_note += "\nمفيش أغنية من المستخدم — اعمل موسيقى هادية متولّدة بالكود (WebAudio) وزرار يفتحها."
    return (
        "## طلب العميل\n" + p.get("brief", "") + "\n\n"
        "## إجابات الأسئلة\n" + (p.get("answers", "") or "مفيش — استنتج بنفسك") + "\n\n"
        "## صور\n" + img_note + "\n\n"
        "## الخطة المقترحة\n" + (p.get("plan", "") or "") + "\n\n" + PLAN_INSTRUCTION
        + ("\n\n## الخطة البصرية المعتمدة (التزم بيها حرفيًا)\n" + json.dumps(p.get("design"), ensure_ascii=False, indent=1)
           if p.get("design") else "")
    )


def generate_site(cfg, p, chat_id=None):
    """بيولّد HTML، بيتحقق، وبيصلّح لو فيه مشاكل."""
    prompt = build_prompt(p)
    html = strip_code(gemini(cfg, prompt, system=CRAFT, temperature=0.95))
    problems, warns = validate(html)
    log("gen: %d bytes, problems=%s, warns=%s" % (len(html), problems, warns))
    for attempt in range(2):
        if not problems:
            break
        fix = (
            "الموقع اللي كتبته فيه المشاكل دي:\n- " + "\n- ".join(problems) +
            "\n\nصلّحها كلها وارجع الملف كامل من الأول لآخره (HTML بس، من غير شرح). "
            "متغيّرش التصميم ولا المحتوى، صلّح المشاكل بس.\n\nالكود الحالي:\n" + html
        )
        html = strip_code(gemini(cfg, fix, system=CRAFT, temperature=0.6))
        problems, warns = validate(html)
        log("fix %d: %d bytes, problems=%s" % (attempt + 1, len(html), problems))
    return html, problems, warns


# ----------------------------------------------------------------------------
# المعالجة
# ----------------------------------------------------------------------------
def handle_start(cfg, chat_id):
    send(cfg, chat_id, WELCOME)


def handle_text(cfg, chat_id, text, st):
    p = load_project(chat_id) or {}
    phase = p.get("phase", "idle")

    if text.strip() in ("/start", "/help", "ابدأ", "ابدأ من جديد"):
        p = {"phase": "idle", "images": []}
        save_project(chat_id, p)
        send(cfg, chat_id, WELCOME)
        return

    if text.strip() in ("/example", "/examples", "أمثلة"):
        send(cfg, chat_id,
             "تلات أمثلة (كل واحد بشكل مختلف):\n\n"
             "صفحة حب: https://abdullah-khaled-zeda.github.io/sites/love/\n"
             "دعوة فرح: https://abdullah-khaled-zeda.github.io/sites/wedding/\n"
             "عيد ميلاد: https://abdullah-khaled-zeda.github.io/sites/birthday/\n\n"
             "ابعتلي لمين الصفحة والمناسبة، وأنا أعملك واحدة على مزاجك.")
        return

    if text.strip() == "/new":
        p = {"phase": "idle", "images": []}
        save_project(chat_id, p)
        send(cfg, chat_id, "تمام، بدأنا من الأول.\n" + WELCOME)
        return

    # ١) أول رسالة: البريف
    if phase == "idle":
        typing(cfg, chat_id)
        p = {"phase": "asking", "brief": text, "images": p.get("images", []), "answers": ""}
        try:
            raw = gemini(cfg, "رسالة العميل:\n" + text + "\n\n" + QUESTIONS_INSTRUCTION,
                         temperature=0.6, max_tokens=1200, json_mode=True)
            data = json.loads(raw)
        except Exception as e:
            log("questions error: %s" % e)
            data = {"type": "", "mood": "", "questions": [
                "الصفحة لمين؟ واسمه إيه؟",
                "المناسبة إيه؟ وتاريخها؟",
                "في صور أو أغنية تبعتهم؟ وعايز كلمة سر؟"]}
        ALLOWED = ("حب","فرح","خطوبة","عيد ميلاد","ذكرى","عيد الأم","تهنئة","اعتذار","ارتباط","مناسبة")
        tval = str(data.get("type", ""))
        if "خارج النطاق" in tval or (tval and not any(a in tval for a in ALLOWED)):
            save_project(chat_id, {"phase": "idle", "images": []})
            send(cfg, chat_id, OFFTOPIC)
            return
        qs = [q for q in (data.get("questions") or []) if q.strip()][:3]
        p["plan"] = "نوع: %s — مزاج: %s" % (data.get("type", ""), data.get("mood", ""))
        p["questions"] = qs
        if not qs:
            return do_generate(cfg, chat_id, p)
        p["q_index"] = 0
        save_project(chat_id, p)
        send(cfg, chat_id, "تمام. سؤال واحد بس:\n\n" + qs[0])
        return

    # ٢) إجابات الأسئلة
    if phase == "asking":
        p["answers"] = (p.get("answers", "") + "\n- " + text).strip()
        p["q_index"] = p.get("q_index", 0) + 1
        qs = p.get("questions", [])
        if p["q_index"] < len(qs):
            save_project(chat_id, p)
            send(cfg, chat_id, "سؤال %d من %d:\n\n%s" % (p["q_index"] + 1, len(qs), qs[p["q_index"]]))
            return
        return do_generate(cfg, chat_id, p)

    # ٣) تعديلات بعد النشر
    if phase == "done":
        path = os.path.join(project_dir(chat_id), "index.html")
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        typing(cfg, chat_id)
        send(cfg, chat_id, "بعدّل… ثانية ⏳")
        prompt = (
            "دي نسخة الموقع الحالية، والعميل طلب تعديل:\n\n«%s»\n\n"
            "نفّذ التعديل المطلوب بالظبط وحافظ على باقي التصميم والمحتوى زي ما هو. "
            "رجّع الملف كامل (HTML بس).\n\n%s" % (text, old)
        )
        try:
            html = strip_code(gemini(cfg, prompt, system=CRAFT, temperature=0.7))
            problems, _ = validate(html)
            if problems:
                html2, problems, _ = generate_site(cfg, {"brief": p.get("brief", ""), "answers": p.get("answers", ""),
                                                          "plan": p.get("plan", ""), "images": p.get("images", [])})
                if not problems:
                    html = html2
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
            images = []
            img_dir = os.path.join(project_dir(chat_id), "img")
            if os.path.isdir(img_dir):
                for name in sorted(os.listdir(img_dir)):
                    images.append((name, open(os.path.join(img_dir, name), "rb").read()))
            ap = os.path.join(project_dir(chat_id), "audio.mp3")
            if os.path.exists(ap):
                images.append(("audio.mp3", open(ap, "rb").read()))
            url = publish(cfg, p["slug"], html, images)
            p["edits"] = p.get("edits", 0) + 1
            save_project(chat_id, p)
            send(cfg, chat_id, "تم ✅ التعديل بقى لايف على نفس اللينك:\n" + url +
                 "\n\nعايز تعدّل حاجة تانية؟ اكتبها وأنا أظبطها.")
        except Exception as e:
            log("edit error: %s\n%s" % (e, traceback.format_exc()))
            send(cfg, chat_id, "حصلت مشكلة في التعديل. جرّب تبعته بصيغة تانية.")
        return

    send(cfg, chat_id, WELCOME)


def do_generate(cfg, chat_id, p):
    p["phase"] = "generating"
    save_project(chat_id, p)
    typing(cfg, chat_id)
    send(cfg, chat_id, "تمام، بشتغل على الموقع دلوقتي. خدلك ٢–٤ دقايق وهتلاقي اللينك هنا.")
    try:
        if not p.get("design"):
            p["design"] = make_plan(cfg, p)
            save_project(chat_id, p)
        html, problems, warns = generate_site(cfg, p, chat_id)
        if problems:
            log("giving up with problems: %s" % problems)
        d = project_dir(chat_id)
        with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
            f.write(html)
        images = []
        img_dir = os.path.join(d, "img")
        if os.path.isdir(img_dir):
            for name in sorted(os.listdir(img_dir)):
                images.append((name, open(os.path.join(img_dir, name), "rb").read()))
        ap = os.path.join(d, "audio.mp3")
        if os.path.exists(ap):
            images.append(("audio.mp3", open(ap, "rb").read()))
        slug = p.get("slug") or new_slug()
        p["slug"] = slug
        url = publish(cfg, slug, html, images)
        p["phase"] = "done"
        p["url"] = url
        save_project(chat_id, p)
        extra = ""
        if problems:
            extra = "\n\nملاحظة: فيه نقط محتاجة تظبيط (%d). اكتب لي التعديل وأنا أظبطه." % len(problems)
        send(cfg, chat_id, "الموقع جاهز 🎉\n\n" + url + "\n\nافتحه على الموبايل. عايز تعدّل أي حاجة "
                           "(لون، قسم، نص، صورة)؟ اكتبها هنا وأنا أعدّلها على نفس اللينك." + extra)
    except Exception as e:
        log("generate error: %s\n%s" % (e, traceback.format_exc()))
        p["phase"] = "asking"
        save_project(chat_id, p)
        send(cfg, chat_id, "حصلت مشكلة أثناء التوليد. جرّب تبعت «/new» وتكتب الطلب تاني.")


def handle_photo(cfg, chat_id, msg):
    photos = msg.get("photo") or []
    if not photos:
        return
    best = max(photos, key=lambda x: x.get("file_size", 0) or 0)
    raw = get_file_bytes(cfg, best["file_id"])
    if not raw:
        send(cfg, chat_id, "مش عارف أنزّل الصورة، جرّب تبعتها تاني.")
        return
    p = load_project(chat_id) or {"phase": "idle", "images": []}
    d = os.path.join(project_dir(chat_id), "img")
    os.makedirs(d, exist_ok=True)
    n = len(p.get("images", [])) + 1
    name = "p%d.jpg" % n
    with open(os.path.join(d, name), "wb") as f:
        f.write(raw)
    p.setdefault("images", []).append(name)
    save_project(chat_id, p)
    send(cfg, chat_id, "وصلت الصورة (%d) ✅ %s" % (
        n, "ابعت الباقي أو اكتب اسم نشاطك ونبدأ." if p.get("phase") == "idle" else ""))


def handle_audio(cfg, chat_id, msg):
    obj = msg.get("audio") or msg.get("voice") or msg.get("document") or {}
    fid = obj.get("file_id")
    if not fid:
        return False
    mime = obj.get("mime_type", "")
    if msg.get("document") and not mime.startswith("audio"):
        return False
    raw = get_file_bytes(cfg, fid)
    if not raw:
        send(cfg, chat_id, "مش عارف أنزّل الأغنية، جرّب تبعتها تاني.")
        return True
    p = load_project(chat_id) or {"phase": "idle", "images": []}
    d = project_dir(chat_id)
    with open(os.path.join(d, "audio.mp3"), "wb") as f:
        f.write(raw)
    p["audio"] = "audio.mp3"
    save_project(chat_id, p)
    send(cfg, chat_id, "وصلت الأغنية ✅ هحطها في الصفحة.")
    return True


def handle_update(cfg, upd):
    msg = upd.get("message") or upd.get("edited_message") or {}
    if not msg:
        return
    chat_id = (msg.get("chat") or {}).get("id")
    if not chat_id:
        return
    if msg.get("photo"):
        return handle_photo(cfg, chat_id, msg)
    if msg.get("audio") or msg.get("voice") or (msg.get("document") and str((msg.get("document") or {}).get("mime_type", "")).startswith("audio")):
        return handle_audio(cfg, chat_id, msg)
    text = (msg.get("text") or "").strip()
    if not text:
        return
    log("in %s: %s" % (chat_id, text[:120]))
    handle_text(cfg, chat_id, text, None)


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def cmd_setup():
    cfg = load_config()
    print("إعداد البوت — اضغط Enter لسيب القيمة الحالية زي ما هي.\n")
    for key, label in (("bot_token", "توكن البوت من @BotFather"),
                       ("gemini_key", "مفتاح Gemini (سيبه فاضي لو عايز تاخده من بوت مهندسك)"),
                       ("github_token", "توكن GitHub (repo)"),
                       ("github_repo", "ريبو النشر (owner/repo)")):
        cur = cfg.get(key, "")
        hint = (" [محفوظ: %s…]" % cur[:6]) if cur else ""
        val = input("%s%s: " % (label, hint)).strip()
        if val:
            cfg[key] = val
    cfg.setdefault("github_repo", "abdullah-khaled-zeda/sites")
    cfg.setdefault("model", "gemini-3.5-flash")
    save_config(cfg)
    print("\nاتحفظ في %s" % CONFIG_PATH)


def cmd_check():
    cfg = load_config()
    ok = True
    for k in ("bot_token", "gemini_key", "github_token", "github_repo"):
        v = cfg.get(k, "")
        print(("%-13s %s" % (k, "✅ موجود" if v else "❌ ناقص")))
        ok = ok and bool(v)
    if cfg.get("bot_token"):
        r = tg(cfg, "getMe")
        me = r.get("result") or {}
        print("البوت: @%s (%s)" % (me.get("username", "?"), "شغال" if me.get("id") else "مش شغال"))
    if cfg.get("github_token") and cfg.get("github_repo"):
        st, res = gh(cfg, "GET", "")
        print("GitHub: %s" % ("✅" if st == 200 else "❌ %s" % st))
    else:
        print("النشر: سيرفر محلي ✅ (%s)" % (PUBLIC_BASE or "http://localhost"))
    if cfg.get("gemini_key"):
        try:
            t = gemini(cfg, "اكتب كلمة واحدة: تمام", max_tokens=20, temperature=0)
            print("Gemini: ✅ (%s)" % t.strip()[:40])
        except Exception as e:
            print("Gemini: ❌ %s" % str(e)[:120])
    print("\n%s" % ("كل حاجة جاهزة — شغّل: python3 sitebot.py" if ok else "كمّل الناقص بـ python3 sitebot.py --setup"))


def cmd_selftest(path):
    """اختبار مسار النشر والتحقق من غير استدعاء الموديل."""
    cfg = load_config()
    html = open(path, encoding="utf-8").read()
    problems, warns = validate(html)
    print("validate: problems=%s" % problems)
    print("validate: warns=%s" % warns)
    slug = "test-%s" % "".join(random.choice(string.ascii_lowercase) for _ in range(4))
    url = publish(cfg, slug, html, [])
    print("published:", url)


def cmd_run():
    cfg = load_config()
    if not cfg.get("bot_token"):
        print("مفيش bot_token. شغّل: python3 sitebot.py --setup")
        return
    log("bot starting")
    offset = 0
    while True:
        try:
            r = tg(cfg, "getUpdates", {"offset": offset, "timeout": 50, "allowed_updates": ["message"]}, timeout=70)
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    handle_update(cfg, upd)
                except Exception as e:
                    log("update error: %s\n%s" % (e, traceback.format_exc()))
        except KeyboardInterrupt:
            log("stopped")
            return
        except Exception as e:
            log("poll error: %s" % e)
            time.sleep(3)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--setup":
        cmd_setup()
    elif arg == "--check":
        cmd_check()
    elif arg == "--selftest":
        cmd_selftest(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "index.html"))
    else:
        cmd_run()
