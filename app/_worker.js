/**
 * مولّد صفحات الحب والمناسبات — Cloudflare Worker
 * ------------------------------------------------
 * بيستقبل طلب من الواجهة، يفهمه بالموديل، يولّد صفحة كاملة، يراجعها ويصلّحها،
 * ينشرها على ريبو GitHub، ويرجّع اللينك.
 *
 * المتغيرات (Secrets):
 *   GEMINI_KEY   مفتاح Google AI Studio
 *   GH_TOKEN     توكن GitHub (repo scope أو public_repo)
 * المتغيرات (Vars):
 *   GH_REPO      abdullah-khaled-zeda/sites
 *   MODEL        gemini-3.5-flash
 *   DAILY_CAP    25
 *   IP_CAP       2
 *   OWNER_CODE   كود سري يعدّي الحدود (اختياري)
 * KV binding: SITES_KV
 */

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
  'Access-Control-Max-Age': '86400',
};

const BUILD = '2026-12-30-stream';

const ALLOWED_TOPICS = ['حب', 'فرح', 'خطوبة', 'جواز', 'زواج', 'عيد ميلاد', 'ميلاد', 'ذكرى', 'سنوية',
  'عيد الأم', 'أم', 'تهنئة', 'مبروك', 'اعتذار', 'أسف', 'ارتباط', 'مناسبة', 'عيد', 'خطوبة'];
const BIZ_WORDS = ['مطعم', 'عيادة', 'شركة', 'محل', 'منيو', 'أسعار', 'منتجات', 'خدماتنا', 'فاتورة'];

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
    if (url.pathname === '/api/health') return json({ ok: true, v: BUILD });
    if (url.pathname === '/api/owner' && request.method === 'POST') {
      try {
        return await ownerList(request, env);
      } catch (e) {
        return json({ error: friendly(e) }, e && e.busy ? 429 : 500);
      }
    }
    if (url.pathname === '/api/publish' && request.method === 'POST') {
      try {
        return await publish(request, env);
      } catch (e) {
        return json({ error: friendly(e) }, e && e.busy ? 429 : 500);
      }
    }
    if (url.pathname === '/api/refine' && request.method === 'POST') {
      try {
        return await refine(request, env);
      } catch (e) {
        return json({ error: friendly(e) }, e && e.busy ? 429 : 500);
      }
    }
    if (url.pathname === '/api/generate/stream' && request.method === 'POST') {
      try {
        return await generateStream(request, env);
      } catch (e) {
        return json({ error: friendly(e) }, e && e.busy ? 429 : 500);
      }
    }
    if (url.pathname === '/api/generate' && request.method === 'POST') {
      try {
        return await generate(request, env);
      } catch (e) {
        return json({ error: friendly(e) }, e && e.busy ? 429 : 500);
      }
    }
    if (env.ASSETS) return env.ASSETS.fetch(request);
    return json({ error: 'not found' }, 404);
  },
};

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS },
  });
}

/* ---------------- الحماية ---------------- */
async function checkLimits(env, request, body) {
  if (env.OWNER_CODE && body.code && String(body.code) === String(env.OWNER_CODE)) return null;
  const ip = request.headers.get('CF-Connecting-IP') || 'x';
  const day = new Date().toISOString().slice(0, 10);
  const kv = env.SITES_KV;
  if (kv) {
    const gk = 'c:' + day;
    const g = parseInt((await kv.get(gk)) || '0', 10);
    if (g >= parseInt(env.DAILY_CAP || '25', 10)) return 'خلص حد الصفحات النهاردة. جرّب بكرة.';
    const ik = 'i:' + ip + ':' + day;
    const i = parseInt((await kv.get(ik)) || '0', 10);
    if (i >= parseInt(env.IP_CAP || '2', 10)) return 'وصلت لحد الصفحات من الجهاز ده النهاردة.';
    const ck = 'cd:' + ip;
    if (await kv.get(ck)) return 'استنى دقيقة بين كل صفحة والتانية.';
    await kv.put(ck, '1', { expirationTtl: 60 });
    await kv.put(gk, String(g + 1), { expirationTtl: 90000 });
    await kv.put(ik, String(i + 1), { expirationTtl: 90000 });
  }
  return null;
}

function offTopic(brief) {
  const hasAllowed = ALLOWED_TOPICS.some((w) => brief.includes(w));
  const hasBiz = BIZ_WORDS.some((w) => brief.includes(w));
  return hasBiz && !hasAllowed;
}

/* ---------------- الموديل ---------------- */
function friendly(e) {
  const m = String((e && e.message) || e || '');
  if (e && e.busy) return 'الخدمة مزحومة دلوقتي (حدود الاستخدام المجانية). استنى دقيقة وجرّب تاني — الشغل اللي عملته محفوظ.';
  if (/429|quota|RESOURCE_EXHAUSTED/i.test(m)) return 'حدود الاستخدام المجانية خلصت مؤقتًا. استنى دقيقة وجرّب تاني.';
  if (/402|403/i.test(m)) return 'مشكلة في مفتاح الخدمة — كلّمنا على واتساب.';
  return 'حصلت مشكلة مؤقتة. جرّب تاني بعد لحظة.';
}

async function gemini(env, prompt, { system, jsonMode, temperature = 0.95, maxTokens = 60000 } = {}) {
  const chain = String(env.MODEL || 'gemini-3.5-flash').split(',');
  if (!chain.length) chain.push('gemini-3.5-flash');
  const body = {
    contents: [{ role: 'user', parts: [{ text: prompt }] }],
    generationConfig: {
      temperature,
      maxOutputTokens: maxTokens,
      topP: 0.95,
      thinkingConfig: { thinkingBudget: 0 },
    },
  };
  if (system) body.systemInstruction = { parts: [{ text: system }] };
  if (jsonMode) body.generationConfig.responseMimeType = 'application/json';
  let lastErr = null;
  for (const raw of chain) {
    const model = raw.trim();
    if (!model) continue;
    try {
      const r = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${env.GEMINI_KEY}`,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      );
      const d = await r.json();
      if (!r.ok) {
        lastErr = new Error('model ' + model + ' -> ' + r.status);
        if (r.status === 429 || r.status === 503 || r.status === 500) continue;
        throw lastErr;
      }
      const parts = (d.candidates && d.candidates[0] && d.candidates[0].content && d.candidates[0].content.parts) || [];
      const text = parts.map((p) => p.text || '').join('');
      if (!text.trim()) { lastErr = new Error('empty'); continue; }
      return text;
    } catch (e) {
      lastErr = e;
      continue;
    }
  }
  if (env.AI) {
    for (const model of ['@cf/meta/llama-3.1-8b-instruct', '@cf/meta/llama-3.3-70b-instruct-fp8-fast']) {
      try {
        const msgs = [];
        if (system) msgs.push({ role: 'system', content: system });
        msgs.push({ role: 'user', content: prompt });
        const r = await env.AI.run(model, { messages: msgs, max_tokens: Math.min(4096, maxTokens), temperature });
        const text = (r && (r.response || r.result || '')) || '';
        if (String(text).trim().length > 40) return String(text);
      } catch (e) {}
    }
  }
  const e = new Error('busy');
  e.busy = true;
  throw e;
}

function stripCode(t) {
  let s = String(t).trim();
  s = s.replace(/^```(?:html)?\s*/i, '').replace(/\s*```$/, '');
  const i = s.indexOf('<!DOCTYPE');
  if (i > 0) s = s.slice(i);
  const j = s.lastIndexOf('</html>');
  if (j > 0) s = s.slice(0, j + 7);
  return s.trim();
}

/* ---------------- المراجعة ---------------- */

function b64dec(t) {
  const bin = atob(String(t).replace(/[^A-Za-z0-9+/=]/g, ''));
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new TextDecoder().decode(bytes);
}

async function ghGetText(env, path) {
  const [owner, repo] = (env.GH_REPO || 'abdullah-khaled-zeda/sites').split('/');
  const api = `https://api.github.com/repos/${owner}/${repo}/contents/${encodeURI(path)}?ref=main`;
  const r = await fetch(api, {
    headers: { Authorization: 'Bearer ' + env.GH_TOKEN, Accept: 'application/vnd.github+json', 'User-Agent': 'mawqe3-studio' },
  });
  if (!r.ok) return null;
  const j = await r.json();
  try { return b64dec(j.content || ''); } catch (e) { return null; }
}

async function logEntry(env, entry) {
  try {
    const cur = await ghGetText(env, 'log/pages.json');
    let arr = [];
    if (cur) { try { arr = JSON.parse(cur) || []; } catch (e) { arr = []; } }
    if (!Array.isArray(arr)) arr = [];
    arr.unshift(entry);
    if (arr.length > 800) arr = arr.slice(0, 800);
    await ghPut(env, 'log/pages.json', new TextEncoder().encode(JSON.stringify(arr)), 'log: ' + entry.url);
  } catch (e) {}
}

async function ownerList(request, env) {
  const body = await request.json().catch(() => ({}));
  const code = String(body.code || '').trim();
  if (!env.OWNER_CODE) return json({ error: 'لوحة المالك مش مفعّلة لسه.' }, 503);
  if (code !== String(env.OWNER_CODE)) return json({ error: 'الكود غلط.' }, 401);
  const cur = await ghGetText(env, 'log/pages.json');
  let arr = [];
  if (cur) { try { arr = JSON.parse(cur) || []; } catch (e) { arr = []; } }
  return json({ pages: Array.isArray(arr) ? arr : [] });
}

function injectSong(html, src) {
  const el = `<audio id="mwq-song" src="${src}" preload="none" loop></audio><button id="mwq-song-btn" type="button" aria-label="تشغيل الأغنية" style="position:fixed;inset-inline-end:16px;bottom:16px;z-index:9998;width:52px;height:52px;border-radius:50%;border:0;background:rgba(0,0,0,.55);color:#fff;font-size:20px;cursor:pointer;backdrop-filter:blur(6px)">♪</button><script>(function(){var a=document.getElementById('mwq-song'),b=document.getElementById('mwq-song-btn');if(!a||!b)return;b.addEventListener('click',function(){if(a.paused){a.play();b.textContent='⏸';}else{a.pause();b.textContent='♪';}});})();</script>`;
  return /<\/body>/i.test(html) ? html.replace(/<\/body>/i, el + '</body>') : html + el;
}

function toB64(u8) {
  let out = '';
  const CH = 0x8000;
  for (let i = 0; i < u8.length; i += CH) out += String.fromCharCode.apply(null, u8.subarray(i, i + CH));
  return btoa(out);
}

function fromB64(b64) {
  const bin = atob(String(b64));
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return u8;
}

const GATE_SHELL = `
<div id="mwq-gate" style="position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;padding:24px;background:radial-gradient(circle at 30% 20%,#3a1a2a,#1a0d14 70%);font-family:system-ui,'Segoe UI',Tahoma,sans-serif;direction:rtl">
  <form id="mwq-form" style="width:100%;max-width:380px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);border-radius:22px;padding:28px 22px;text-align:center;color:#fff;box-shadow:0 30px 70px rgba(0,0,0,.45)">
    <div style="font-size:34px;line-height:1">&#128274;</div>
    <h2 style="margin:14px 0 6px;font-size:21px;font-weight:800">المكان ده ليكي</h2>
    <p style="margin:0 0 18px;font-size:14px;opacity:.75">اكتبي الكلمة اللي بينا، والباب هيفتح لوحده.</p>
    <input id="mwq-pass" type="password" autocomplete="off" aria-label="كلمة السر" placeholder="الكلمة هنا" style="width:100%;padding:14px 16px;border-radius:14px;border:1px solid rgba(255,255,255,.2);background:rgba(0,0,0,.28);color:#fff;font-size:16px;text-align:center;outline:none">
    <button type="submit" style="width:100%;margin-top:12px;padding:14px;border:0;border-radius:14px;background:linear-gradient(135deg,#e57b9a,#c2517a);color:#fff;font-size:16px;font-weight:800;cursor:pointer">افتح</button>
    <p id="mwq-err" style="margin:12px 0 0;font-size:13px;color:#ffb3c6;min-height:18px"></p>
  </form>
</div>
<script>(function(){
var P=__PAYLOAD__;
function b64d(s){var b=atob(s),u=new Uint8Array(b.length);for(var i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return u;}
var de=document.documentElement;de.style.overflow='hidden';
var f=document.getElementById('mwq-form'), inp=document.getElementById('mwq-pass'), err=document.getElementById('mwq-err');
async function unlock(){
  err.textContent='';
  try{
    var enc=new TextEncoder();
    var bk=await crypto.subtle.importKey('raw',enc.encode(inp.value.trim()),'PBKDF2',false,['deriveKey']);
    var k=await crypto.subtle.deriveKey({name:'PBKDF2',salt:b64d(P.s),iterations:100000,hash:'SHA-256'},bk,{name:'AES-GCM',length:256},false,['decrypt']);
    var pt=await crypto.subtle.decrypt({name:'AES-GCM',iv:b64d(P.i)},k,b64d(P.c));
    var txt=new TextDecoder().decode(pt);
    document.getElementById('mwq-gate').remove();
    de.style.overflow='';
    document.body.insertAdjacentHTML('afterbegin',txt);
  }catch(ex){ err.textContent='الكلمة مش دي… جرّبي تاني.'; inp.value=''; inp.focus(); }
}
f.addEventListener('submit',function(e){e.preventDefault();unlock();});
var btn=f.querySelector('button');
if(btn){btn.type='button';btn.addEventListener('click',function(e){e.preventDefault();unlock();});}
setTimeout(function(){try{inp.focus();}catch(e){}},300);
})();</script>`;

async function encryptPage(html, password) {
  const m = html.match(/<body[^>]*>/i);
  const end = html.search(/<\/body>/i);
  if (!m || end < 0) return html;
  const start = m.index + m[0].length;
  const head = html.slice(0, start);
  const body = html.slice(start, end);
  const tail = html.slice(end);
  const enc = new TextEncoder();
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const baseKey = await crypto.subtle.importKey('raw', enc.encode(String(password)), 'PBKDF2', false, ['deriveKey']);
  const key = await crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations: 100000, hash: 'SHA-256' },
    baseKey, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']
  );
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, enc.encode(body)));
  const payload = { s: toB64(salt), i: toB64(iv), c: toB64(ct) };
  return head + GATE_SHELL.replace('__PAYLOAD__', JSON.stringify(payload)) + tail;
}

function ensurePhotos(html, n) {
  if (!n) return html;
  if (/img\/p1\.(jpg|jpeg|png)/i.test(html)) return html;
  const figs = Array.from({ length: n }, (_, i) =>
    `<figure style="margin:0"><img src="img/p${i + 1}.jpg" alt="صورة ${i + 1}" loading="lazy" style="width:100%;border-radius:18px;display:block"></figure>`).join('');
  const sec = `<section style="padding:32px 16px;max-width:900px;margin:0 auto;display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(220px,1fr))">${figs}</section>`;
  return /<\/body>/i.test(html) ? html.replace(/<\/body>/i, sec + '</body>') : html + sec;
}

async function waitForLive(url) {
  for (let i = 0; i < 14; i++) {
    try {
      const r = await fetch(url, { method: 'GET', headers: { 'User-Agent': 'mawqe3-studio' } });
      if (r.ok) return true;
    } catch (e) {}
    await new Promise((res) => setTimeout(res, 6000));
  }
  return false;
}

async function publish(request, env) {
  const files0 = [];
  const body = await request.json();
  const html = String(body.html || '');
  const password = String(body.password || '').trim().slice(0, 40) || 'بحبك';
  if (html.length < 2000 || !/<\/html>/i.test(html)) return json({ error: 'الصفحة لسه مش جاهزة للنشر.' }, 400);
  const limit = await checkLimits(env, request, body);
  if (limit) return json({ error: limit }, 429);
  const id = slug();
  let withPhotos = ensurePhotos(html, Array.isArray(body.photos) ? body.photos.length : 0);
  let finalHtml = withPhotos.indexOf('mwq-gate') > -1 ? fixReveal(withPhotos) : finishPage(withPhotos);
  const song = typeof body.song === 'string' && body.song.length > 200 ? body.song : '';
  let songBytes = null;
  if (song) {
    try {
      songBytes = Uint8Array.from(atob(song.split(',').pop()), (c) => c.charCodeAt(0));
      if (songBytes.length > 9000000) songBytes = null;
    } catch (e) { songBytes = null; }
  }
  if (songBytes) finalHtml = injectSong(finalHtml, 'song.mp3');
  if (finalHtml.indexOf('mwq-gate') < 0) finalHtml = await encryptPage(finalHtml, password);
  const photos = Array.isArray(body.photos) ? body.photos.slice(0, 4) : [];
  let url = '';
  photos.forEach((p, i) => {
    try {
      const raw = Uint8Array.from(atob(String(p).split(',').pop()), (c) => c.charCodeAt(0));
      if (raw.length < 4000000) url = '' , files0.push({ path: `${id}/img/p${i + 1}.jpg`, bytes: raw, msg: 'img ' + i });
    } catch (e) {}
  });
  if (songBytes) await ghPut(env, `${id}/song.mp3`, songBytes, 'song ' + id);
  url = await ghPut(env, `${id}/index.html`, new TextEncoder().encode(finalHtml), 'page ' + id);
  for (const f of files0) await ghPut(env, f.path, f.bytes, f.msg);
  await waitForLive(url);
  await logEntry(env, {
    ts: new Date().toISOString(),
    url,
    slug: id,
    brief: String(body.brief || '').slice(0, 600),
    password,
    photos: photos.length,
    song: songBytes ? 1 : 0,
  });
  return json({ url, password });
}

function stripFences(t) {
  return String(t || '').replace(/^\s*```(?:html)?/i, '').replace(/```\s*$/, '').trim();
}

async function refine(request, env) {
  const body = await request.json();
  const html = String(body.html || '');
  const note = String(body.note || '').trim().slice(0, 400);
  const password = String(body.password || '').trim().slice(0, 40) || 'بحبك';
  if (html.length < 2000) return json({ error: 'الصفحة لسه مش جاهزة.' }, 400);
  if (note.length < 2) return json({ error: 'اكتب التعديل المطلوب.' }, 400);
  const limit = await checkLimits(env, request, body);
  if (limit) return json({ error: limit }, 429);
  const prompt = `دي صفحة HTML كاملة عملتها لعميل، وهوا عايز تعديل:

«${note}»

عدّل الصفحة زي ما طلب بالظبط، من غير ما تغيّر اللي مش طالبه. حافظ على:
- البنية والأقسام والكلام العربي اللي مش داخل في التعديل.
- نفس الهوية (ألوان، خطوط، مزاج) إلا لو التعديل بيطلب تغييرها.
- كل الصور والموسيقى والحركات الموجودة تفضل شغالة.
- الموبايل ٣٩٠px، RTL، ومفيش أي طلب خارجي غير Google Fonts.

الصفحة الحالية:
${html.slice(0, 60000)}

ارجع HTML كامل بس، من غير شرح ومن غير \`\`\`.`;
  const raw = await gemini(env, prompt, { system: CRAFT, temperature: 0.6, maxTokens: 12000 });
  const out = stripFences(raw);
  if (out.length < 2000 || !/<\/html>/i.test(out)) return json({ error: 'التعديل رجع ناقص، جرّب تاني.' }, 502);
  const finalHtml = finishPage(out);
  return json({ html: finalHtml, problems: validate(finalHtml) });
}

const GATE_MARK = 'data-mawqe3-gate';
function injectGate(html, password) {
  if (html.includes(GATE_MARK) || html.includes('id="mwq-gate"')) return html;
  html = stripFakePasswords(html);
  const gate = `
<div ${GATE_MARK} id="mwq-gate" style="position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;padding:24px;background:radial-gradient(circle at 30% 20%,#3a1a2a,#1a0d14 70%);font-family:system-ui,'Segoe UI',Tahoma,sans-serif;direction:rtl">
  <form id="mwq-form" style="width:100%;max-width:380px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);border-radius:22px;padding:28px 22px;text-align:center;color:#fff;box-shadow:0 30px 70px rgba(0,0,0,.45)">
    <div style="font-size:34px;line-height:1">&#128274;</div>
    <h2 style="margin:14px 0 6px;font-size:21px;font-weight:800">المكان ده ليكي</h2>
    <p style="margin:0 0 18px;font-size:14px;opacity:.75">اكتبي الكلمة اللي بينا، والباب هيفتح لوحده.</p>
    <input id="mwq-pass" type="password" autocomplete="off" aria-label="كلمة السر" placeholder="الكلمة هنا" style="width:100%;padding:14px 16px;border-radius:14px;border:1px solid rgba(255,255,255,.2);background:rgba(0,0,0,.28);color:#fff;font-size:16px;text-align:center;outline:none">
    <button type="submit" style="width:100%;margin-top:12px;padding:14px;border:0;border-radius:14px;background:linear-gradient(135deg,#e57b9a,#c2517a);color:#fff;font-size:16px;font-weight:800;cursor:pointer">افتح</button>
    <p id="mwq-err" style="margin:12px 0 0;font-size:13px;color:#ffb3c6;min-height:18px"></p>
  </form>
</div>
<script>(function(){var P=${JSON.stringify(String(password))};var g=document.getElementById('mwq-gate');var de=document.documentElement;de.style.overflow='hidden';var f=document.getElementById('mwq-form');var i=document.getElementById('mwq-pass');var e=document.getElementById('mwq-err');f.addEventListener('submit',function(ev){ev.preventDefault();if(i.value.trim()===P){g.remove();de.style.overflow='';}else{e.textContent='الكلمة مش دي… جرّبي تاني.';i.value='';i.focus();}});setTimeout(function(){try{i.focus();}catch(_){}},400);})();</script>`;
  const m = html.match(/<body[^>]*>/i);
  if (!m) return gate + html;
  const i = m.index + m[0].length;
  return html.slice(0, i) + gate + html.slice(i);
}

function validate(html) {
  const p = [];
  const low = html.toLowerCase();
  if (html.length < 5000) p.push('الصفحة قصيرة جدًا');
  if (!low.includes('<!doctype html')) p.push('مفيش doctype');
  if (!low.includes('dir="rtl"')) p.push('مفيش rtl');
  if (!low.includes('viewport')) p.push('مفيش viewport');
  if (!low.includes('</html>')) p.push('الملف مقطوع');
  if (html.split('<section').length - 1 < 3) p.push('أقسام قليلة');
  for (const bad of ['lorem ipsum', 'نص تجريبي', 'TODO', 'example.com']) {
    if (low.includes(bad)) p.push('نص مؤقت: ' + bad);
  }
  const ext = html.match(/(?:src|href)="(https?:\/\/[^"]+)"/g) || [];
  for (const m of ext) {
    if (!/fonts\.googleapis|fonts\.gstatic|wa\.me|maps\.google/.test(m)) p.push('طلب خارجي: ' + m.slice(0, 60));
  }
  if (!low.includes('prefers-reduced-motion')) p.push('مفيش احترام لتقليل الحركة');
  const hidesContent = /\.(reveal|reveal-on-scroll|fade-in|fade-up)[^{]*\{[^}]*opacity\s*:\s*0/i.test(html);
  if (hidesContent && !/IntersectionObserver/i.test(html)) p.push('أقسام مخفية بـopacity:0 ومفيش سكربت IntersectionObserver بيفتحها');
  const body = html.replace(/<script[\s\S]*?<\/script>/gi, ' ').replace(/<style[\s\S]*?<\/style>/gi, ' ').replace(/<[^>]+>/g, ' ');
  const words = (body.match(/[\u0600-\u06FF]+/g) || []).length;
  if (words < 220) p.push('الكلام قليل جدًا للصفحة (' + words + ' كلمة)');
  const first = body.slice(0, 420);
  const heroWords = (first.match(/[\u0600-\u06FF]+/g) || []).length;
  if (heroWords < 18) p.push('أول شاشة فيها كلام قليل — لازم عنوان وجملة حقيقية');
  return p;
}

async function reviewAndFix(env, html, brief) {
  const problems = validate(html);
  const prompt = `دي صفحة ويب اتولدت لطلب العميل: «${brief}».

راجعها كأنك مصمم كبير بيستلم شغل من فريق، وصلّح اللي ضعيف. ركّز على:
- الشكل على الموبايل ٣٩٠px: مسافات، مقاسات خط، سكرول أفقي، عناصر مقطوعة.
- التباين والقراءة: نص رمادي فاتح على خلفية داكنة، أو العكس.
- الإحساس: هل الحركات لطيفة ومحترمة (مش كتير ومش عشوائية)؟
- الكوبي: هل بيتكلم زي إنسان مصري حقيقي، ولا كلام تسويقي؟ اختصر أي حشو.
- مراجعة لغة إجبارية: اقرا كل جملة عربي. صحّح أي إملاء غلط (زي "النهاردة" و"إن شاء الله" والهمزات والتاء المربوطة)، وأي جملة مفيهاش تطابق بين الفاعل والفعل أو بين الصفة والموصوف، وأي جملة شكلها مترجمة أو مكتوبة بآلة — خليها جملة يقولها إنسان مصري بصوته. أي جملة مش مفهومة من أول قراية تتكتب تاني.
- أول شاشة لازم يكون فيها محتوى حقيقي: عنوان كبير + جملة تشرح الحكاية + عنصر واحد على الأقل (تاريخ/عدّاد/توقيع/زرار)، مش سطر واحد وتاريخ وخلاص.
- التفاصيل الناقصة: هل في عنوان واضح، وصف، وتوقيع؟ هل قسم فاضي؟
${problems.length ? '- المشاكل التقنية دي لازم تتصلح: ' + problems.join(' | ') : ''}

رجّع الملف كامل بعد التصليح (HTML بس، من غير شرح). متغيّرش نوع التصميم ولا المحتوى الشخصي.`;

  const fixed = stripCode(await gemini(env, prompt, { system: CRAFT, temperature: 0.55 }));
  return fixed.length > 3000 ? fixed : html;
}


/* ---------------- تصليح بعد التوليد ---------------- */

// كشف عند التمرير: لو الموديل كتب عناصر مخفية بـopacity:0 مستنية كلاس،
// لازم فيه سكربت بيفتحها. بنحطه هنا مهما الموديل نسي، عشان الصفحة متطلعش فاضية.
const REVEAL_MARK = 'data-mwq-reveal';

function fixReveal(html) {
  if (html.indexOf(REVEAL_MARK) > -1) return html;
  const needs =
    /class\s*=\s*["'][^"']*(reveal|fade-in|fade-up|animate-in|appear)/i.test(html) ||
    /data-reveal/i.test(html) ||
    /\.(reveal|reveal-on-scroll|fade-in|fade-up)[^{]*\{[^}]*opacity\s*:\s*0/i.test(html);
  if (!needs) return html;
  const s = `<script ${REVEAL_MARK}>(function(){`
    + `if(window.__mwqReveal)return;window.__mwqReveal=1;`
    + `var SEL='.reveal,.reveal-on-scroll,.fade-in,.fade-up,.animate-in,[data-reveal],[data-animate]';`
    + `var CLS=['active','in','is-visible','revealed','visible'];`
    + `function open(el){if(!el||el.__mwqShown)return;el.__mwqShown=1;`
    + `try{for(var i=0;i<CLS.length;i++){el.classList.add(CLS[i]);}}catch(e){}`
    + `try{el.style.opacity='';el.style.transform='';el.style.visibility='';}catch(e){}}`
    + `function hid(el){try{var c=getComputedStyle(el);return parseFloat(c.opacity||'1')<0.06||c.visibility==='hidden';}catch(e){return false;}}`
    + `function all(){try{return [].slice.call(document.querySelectorAll(SEL));}catch(e){return [];}}`
    + `var io=null;`
    + `if('IntersectionObserver' in window){io=new IntersectionObserver(function(es){for(var i=0;i<es.length;i++){if(es[i].isIntersecting){open(es[i].target);io.unobserve(es[i].target);}}},{threshold:0.06,rootMargin:'0px 0px -3% 0px'});}`
    + `function attach(){var els=all();if(!io){for(var i=0;i<els.length;i++)open(els[i]);return;}for(var j=0;j<els.length;j++){var el=els[j];if(!el.__mwqSeen){el.__mwqSeen=1;try{io.observe(el);}catch(e){}}}}`
    + `function sweep(){var els=all();for(var i=0;i<els.length;i++){var el=els[i];if(el.__mwqShown)continue;var r=el.getBoundingClientRect();if(r.bottom>0&&r.top<innerHeight*0.96&&hid(el))open(el);}}`
    + `function tick(){attach();sweep();}`
    + `tick();setTimeout(tick,250);setTimeout(tick,900);setTimeout(tick,2200);setTimeout(tick,4500);`
    + `try{new MutationObserver(function(){tick();}).observe(document.documentElement,{childList:true,subtree:true});}catch(e){}`
    + `window.addEventListener('scroll',sweep,{passive:true});window.addEventListener('resize',sweep,{passive:true});`
    + `})();<\/script>`;
  return /<\/body>/i.test(html) ? html.replace(/<\/body>/i, s + '</body>') : html + s;
}

// باب كلمة السر بيتحط من السيرفر — أي input password جاي من الموديل ديكور بيكسر الباب الحقيقي
function stripFakePasswords(html) {
  return String(html).replace(/<input\b[^>]*type\s*=\s*["']?password["']?[^>]*>/gi, '');
}

function finishPage(html) {
  return fixReveal(stripFakePasswords(html));
}


/* ---------------- مراجعة سريعة: تعديلات مش إعادة كتابة ---------------- */
// إعادة كتابة الصفحة كلها في المراجعة كانت بتضاعف وقت التوليد.
// هنا الموديل بيرجّع قائمة تعديلات صغيرة بنطبقها بنفسنا، وبنرجع لإعادة الكتابة بس لو التعديلات فشلت.

function applyEdits(html, edits) {
  let out = String(html);
  let applied = 0;
  const used = [];
  for (const e of edits) {
    const f = String((e && e.find) || '');
    const r = String((e && e.replace) != null ? e.replace : '');
    if (f.length < 8 || f.length > 4000) continue;
    const i = out.indexOf(f);
    if (i < 0) continue;
    if (out.indexOf(f, i + 1) > -1) continue; // مش فريد — نتجاهله
    out = out.slice(0, i) + r + out.slice(i + f.length);
    applied++;
    used.push(f.slice(0, 40));
  }
  return { html: out, applied, used };
}

async function reviewFast(env, html, brief) {
  const problems = validate(html);
  const prompt = `دي صفحة ويب اتولدت لطلب العميل: «${brief}».

راجعها كأنك مصمم كبير بيستلم شغل من فريق، وصلّح اللي ضعيف:
- الموبايل ٣٩٠px: مسافات، مقاسات خط، سكرول أفقي، عناصر مقطوعة.
- التباين والقراءة: نص رمادي فاتح على خلفية داكنة أو العكس.
- الحركة: لطيفة ومحترمة، مش كتير ومش عشوائية.
- الكوبي: مصري طبيعي من غير حشو. مراجعة لغة إجبارية: صحّح الإملاء والهمزات والتاء المربوطة، وتطابق الفاعل والفعل والصفة والموصوف، وأي جملة شكلها مترجمة أو مكتوبة بآلة.
- أول شاشة: عنوان كبير + جملة تشرح الحكاية + عنصر واحد على الأقل.
${problems.length ? '- المشاكل التقنية دي لازم تتصلح: ' + problems.join(' | ') : ''}

مهم جدًا: متعيدش كتابة الصفحة. رجّع تعديلات بس، JSON بالشكل ده:
{"edits":[{"find":"مقطع حرفي موجود في الملف","replace":"النص الجديد"}],"notes":"ملخص في سطر"}
قواعد:
- كل find لازم يكون موجود حرفيًا مرة واحدة بس في الملف، ومش أقل من ١٠ حروف.
- كل تعديل صغير ومحدد (جملة، سطر CSS، قيمة)، مفيش تعديل بيمسح نص كبير.
- متغيّرش التصميم ولا المحتوى الشخصي، صلّح بس.
- لو الصفحة كويسة رجّع {"edits":[]}.

الصفحة:
${html.slice(0, 60000)}`;

  let edits = [];
  let raw = '';
  try {
    raw = await gemini(env, prompt, { system: CRAFT, jsonMode: true, temperature: 0.35, maxTokens: 5000 });
    let parsed = null;
    try { parsed = JSON.parse(raw); } catch (e) {
      const m = raw.match(/\{[\s\S]*\}/);
      if (m) { try { parsed = JSON.parse(m[0]); } catch (e2) { parsed = null; } }
    }
    edits = parsed && Array.isArray(parsed.edits) ? parsed.edits.slice(0, 40) : [];
  } catch (e) {
    edits = [];
  }

  if (edits.length) {
    const res = applyEdits(html, edits);
    const after = validate(res.html);
    if (res.applied > 0 && res.html.length > html.length * 0.85 && after.length <= problems.length) {
      return { html: res.html, mode: 'edits:' + res.applied };
    }
  }

  // الموديل رد بصفحة كاملة بدل تعديلات؟ نستخدمها لو سليمة.
  const alt = stripCode(raw);
  if (alt.length > 3000 && /<\/html>/i.test(alt) && validate(alt).length <= problems.length) {
    return { html: alt, mode: 'rewrite' };
  }

  if (!edits.length) return { html, mode: 'clean' };

  const fixed = await reviewAndFix(env, html, brief);
  return { html: fixed, mode: 'full-fallback' };
}


/* ---------------- توليد متدفّق: المستخدم يشوف الصفحة وهي بتتبني ---------------- */

async function geminiStream(env, prompt, system, onChunk) {
  const chain = String(env.MODEL || 'gemini-3.5-flash').split(',').map((x) => x.trim()).filter(Boolean);
  if (!chain.length) chain.push('gemini-3.5-flash');
  let lastErr = null;
  for (const model of chain) {
    let acc = '';
    try {
      const body = {
        contents: [{ role: 'user', parts: [{ text: prompt }] }],
        generationConfig: { temperature: 0.95, maxOutputTokens: 60000, topP: 0.95, thinkingConfig: { thinkingBudget: 0 } },
      };
      if (system) body.systemInstruction = { parts: [{ text: system }] };
      const r = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:streamGenerateContent?alt=sse&key=${env.GEMINI_KEY}`,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      );
      if (!r.ok || !r.body) { lastErr = new Error('stream ' + r.status); continue; }
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\n')) > -1) {
          const line = buf.slice(0, idx).trim();
          buf = buf.slice(idx + 1);
          if (line.indexOf('data:') !== 0) continue;
          const payload = line.slice(5).trim();
          if (!payload || payload === '[DONE]') continue;
          try {
            const j = JSON.parse(payload);
            const parts = (j.candidates && j.candidates[0] && j.candidates[0].content && j.candidates[0].content.parts) || [];
            const t = parts.map((x) => x.text || '').join('');
            if (t) { acc += t; try { onChunk(t); } catch (e) {} }
          } catch (e) {}
        }
      }
      if (acc.trim().length > 500) return acc;
      lastErr = new Error('stream empty');
    } catch (e) { lastErr = e; }
    if (acc.trim().length > 500) return acc;
  }
  throw lastErr || new Error('stream failed');
}

async function generateStream(request, env) {
  const body = await request.json();
  const brief = String(body.brief || '').trim().slice(0, 1200);
  if (brief.length < 4) return json({ error: 'اكتبلي جملة عن المناسبة الأول 🙂' }, 400);
  if (offTopic(brief)) return json({ error: 'أنا بعمل صفحات حب ومناسبات بس.' }, 400);
  const limit = await checkLimits(env, request, body);
  if (limit) return json({ error: limit }, 429);

  const password = String(body.password || '').trim().slice(0, 40) || 'بحبك';
  const photos = Array.isArray(body.photos) ? body.photos.slice(0, 4) : [];

  const enc = new TextEncoder();
  const ts = new TransformStream();
  const w = ts.writable.getWriter();
  const send = (obj) => w.write(enc.encode('data: ' + JSON.stringify(obj) + '\n\n')).catch(() => {});

  (async () => {
    const t0 = Date.now();
    try {
      await send({ t: 'phase', v: 'plan' });
      const plan = await makePlan(env, brief, password, photos.length);
      const t1 = Date.now();
      await send({ t: 'phase', v: 'write' });
      const html = stripCode(await geminiStream(env, writePrompt(brief, password, photos.length, plan), CRAFT, (chunk) => {
        send({ t: 'delta', v: chunk });
      }));
      const t2 = Date.now();
      if (html.length < 2000 || !/<\/html>/i.test(html)) throw new Error('short page');
      await send({ t: 'phase', v: 'review' });
      const rev = await reviewFast(env, html, brief);
      const t3 = Date.now();
      const finalHtml = finishPage(rev.html);
      const timings = { plan: t1 - t0, write: t2 - t1, review: t3 - t2, total: Date.now() - t0, reviewMode: rev.mode };
      try { console.log('mawqe3-timings ' + JSON.stringify(timings)); } catch (e) {}
      await send({ t: 'done', html: finalHtml, password, problems: validate(finalHtml), timings });
    } catch (e) {
      try { await send({ t: 'error', v: friendly(e) }); } catch (_) {}
    } finally {
      try { await w.close(); } catch (_) {}
    }
  })();

  return new Response(ts.readable, {
    headers: { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no', ...CORS },
  });
}

/* ---------------- النشر ---------------- */
function slug() {
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
  let s = 's-';
  for (let i = 0; i < 6; i++) s += chars[Math.floor(Math.random() * chars.length)];
  return s;
}

async function ghPut(env, path, bytes, message) {
  const [owner, repo] = (env.GH_REPO || 'abdullah-khaled-zeda/sites').split('/');
  const api = `https://api.github.com/repos/${owner}/${repo}/contents/${encodeURI(path)}`;
  const headers = {
    Authorization: 'Bearer ' + env.GH_TOKEN,
    Accept: 'application/vnd.github+json',
    'User-Agent': 'mawqe3-studio',
    'Content-Type': 'application/json',
  };
  const cur = await fetch(api + '?ref=main', { headers });
  let sha;
  if (cur.ok) {
    const c = await cur.json();
    sha = c.sha;
  }
  const body = { message, branch: 'main', content: b64(bytes) };
  if (sha) body.sha = sha;
  const r = await fetch(api, { method: 'PUT', headers, body: JSON.stringify(body) });
  if (!r.ok) throw new Error('GitHub ' + r.status + ' ' + (await r.text()).slice(0, 160));
  return `https://${owner}.github.io/${repo}/${path.split('/')[0]}/`;
}

function b64(bytes) {
  let bin = '';
  const arr = new Uint8Array(bytes);
  const chunk = 0x8000;
  for (let i = 0; i < arr.length; i += chunk) {
    bin += String.fromCharCode.apply(null, arr.subarray(i, i + chunk));
  }
  return btoa(bin);
}

/* ---------------- المسار الرئيسي ---------------- */
async function generate(request, env) {
  const body = await request.json();
  const brief = String(body.brief || '').trim().slice(0, 1200);
  if (brief.length < 4) return json({ error: 'اكتبلي جملة عن المناسبة الأول 🙂' }, 400);
  if (offTopic(brief)) return json({ error: 'أنا بعمل صفحات حب ومناسبات بس.' }, 400);

  const limit = await checkLimits(env, request, body);
  if (limit) return json({ error: limit }, 429);

  const password = String(body.password || '').trim().slice(0, 40) || 'بحبك';
  const photos = Array.isArray(body.photos) ? body.photos.slice(0, 4) : [];

  const t0 = Date.now();
  const plan = await makePlan(env, brief, password, photos.length);
  const t1 = Date.now();
  const html = await writePage(env, brief, password, photos.length, plan);
  const t2 = Date.now();
  const rev = await reviewFast(env, html, brief);
  const t3 = Date.now();
  const timings = { plan: t1 - t0, write: t2 - t1, review: t3 - t2, total: t3 - t0, reviewMode: rev.mode };
  try { console.log('mawqe3-timings ' + JSON.stringify(timings)); } catch (e) {}

  const finalHtml = finishPage(rev.html);
  if (body.preview) return json({ html: await encryptPage(finalHtml, password), password, problems: validate(finalHtml), timings });
  const id = slug();
  const files = [{ path: `${id}/index.html`, bytes: new TextEncoder().encode(finalHtml), msg: 'page ' + id }];
  photos.forEach((p, i) => {
    try {
      const raw = Uint8Array.from(atob(String(p).split(',').pop()), (c) => c.charCodeAt(0));
      files.push({ path: `${id}/img/p${i + 1}.jpg`, bytes: raw, msg: 'img ' + i });
    } catch (e) {}
  });

  let url = '';
  for (const f of files) url = await ghPut(env, f.path, f.bytes, f.msg);
  return json({ url, password, reviewed: validate(finalHtml).length === 0, timings });
}

async function makePlan(env, brief, password, photoCount) {
  const prompt = `طلب العميل: «${brief}»
كلمة السر: ${password} — عدد الصور: ${photoCount}

صمّم خطة بصرية للصفحة. رجّع JSON بس:
{"direction":"الاتجاه الفني","palette":{"bg":"#","surface":"#","ink":"#","muted":"#","accent":"#","accent2":"#"},
 "fonts":["عنوان","نص"],"sections":[{"name":"","goal":""}],"motion":["","","",""],"hero":"","copy_tone":""}
- ٤ لـ٧ أقسام مناسبة للمناسبة نفسها.
- الخطوط من: Amiri, Cairo, El Messiri, Baloo Bhaijaan 2, Reem Kufi, Tajawal, Almarai, Noto Kufi Arabic, IBM Plex Sans Arabic, Rubik.`;
  try {
    const raw = await gemini(env, prompt, { system: CRAFT, jsonMode: true, temperature: 0.9, maxTokens: 1500 });
    return JSON.parse(raw);
  } catch (e) {
    return {};
  }
}

function writePrompt(brief, password, photoCount, plan) {
  const photos = photoCount
    ? `صور المستخدم على المسارات: ${Array.from({ length: photoCount }, (_, i) => `img/p${i + 1}.jpg`).join(', ')}`
    : 'مفيش صور — استخدم SVG/CSS art ترسمه بنفسك.';
  const prompt = `## طلب العميل
${brief}

## الخطة البصرية المعتمدة (التزم بيها)
${JSON.stringify(plan)}

## صور
${photos}

## كلمة السر
متعملش إنت أي باب أو شاشة باسوورد ولا input من نوع password — الباب بيتحط تلقائي بعد التوليد. اكتب الصفحة كأنها مفتوحة.

اكتب الملف كامل دلوقتي.`;
  return prompt;
}

async function writePage(env, brief, password, photoCount, plan) {
  return stripCode(await gemini(env, writePrompt(brief, password, photoCount, plan), { system: CRAFT, temperature: 0.95, maxTokens: 60000 }));
}

/* ---------------- عقيدة التصميم ---------------- */
const CRAFT = `أنت مصمم صفحات شخصية عربي محترف (art director + front-end) بمستوى استوديو غالي.
شغلك: صفحة واحدة، عربي مصري، RTL، موبايل أولًا، لمناسبة شخصية: حب، فرح/خطوبة، عيد ميلاد، ذكرى، عيد الأم، تهنئة، اعتذار، طلب ارتباط.

## قواعد صارمة
1. ملف HTML واحد كامل. CSS في <style>، JS في <script>. مفيش مكتبات.
2. <html lang="ar-EG" dir="rtl"> + meta viewport + <meta name="robots" content="noindex, nofollow">.
3. ممنوع أي طلب خارجي غير Google Fonts (خطين). ممنوع صور من الإنترنت — بس المسارات المحلية أو SVG/CSS.
4. ممنوع نص مؤقت. استخدم الأسماء والتواريخ اللي في الطلب حرفيًا.
5. الحجم أقل من 120KB من غير الصور.
6. اكسسيبيلتي: alt لكل صورة، aria-label للأزرار الأيقونية، prefers-reduced-motion، مناطق لمس 44px.
7. أداء: width/height وloading="lazy" للصور (الهيرو fetchpriority="high").
8. أي عنصر مخفي بـopacity:0 (زي .reveal) لازم السكربت اللي بيفتحه (IntersectionObserver بيضيف active) يكون مكتوب كامل في نفس الملف. الأفضل: المحتوى ظاهر افتراضيًا والحركة تحسين فوقه — صفحة فاضية أسوأ من صفحة ساكنة.
9. ممنوع أي صندوق كلمة سر أو زرار «افتح» بيفتح الصفحة — الباب بيتحط تلقائي بعد التوليد.

## الهوية
- كل مناسبة ليها مزاج مختلف: حب = خمري/وردي/ذهبي دافي · فرح = كريمي وذهبي · عيد ميلاد = فاتح مرح · عيد الأم = حنيني · اعتذار = هادي.
- متغيرات CSS في :root، تدرجات وضوء ناعم، ظلال طويلة، تباين AA.
- خطوط من القائمة. line-height 1.85–2، clamp()، letter-spacing 0، ممنوع italic على العربي.

## الحركة (٤ على الأقل)
دخول متتابع للهيرو · كشف عند التمرير بـIntersectionObserver · canvas (ورد/قلوب/نجوم/كونفيتي) DPR-aware وبيتوقف لما الصفحة تختفي · ظرف/هدية بتتفتح · عد تنازلي · لايت بوكس · حاجة مخبية بتتضغط · موسيقى هادية متولّدة بالكود (WebAudio) بزرار تشغيل.
كل الحركات بـtransform/opacity.

## البنية
هيرو بالاسم والتاريخ · عد تنازلي · لحظات · جواب/ظرف · جاليري · معنى الاسم أو أسباب · سر مخبي · خاتمة بتوقيع. ٤–٧ أقسام.

## الكوبي
مصري طبيعي، جمل قصيرة، تفاصيل ملموسة، إحساس صادق. ممنوع تخترع أسماء أو حكايات مش موجودة في الطلب: لو الاسم مش مذكور، اكتب من غير أسماء أو بصيغة محايدة ("ليكي"، "لك")، ومتضيفش تواريخ أو أماكن من عندك. ممنوع مبالغة رخيصة أو كلام تسويقي. ممنوع أي ذكر لخدمات أو أسعار أو منتجات أو أرقام تواصل.

## الرد
كود HTML بس، من غير شرح ومن غير \`\`\`.`;
