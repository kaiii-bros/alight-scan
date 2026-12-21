"""
Pemindai link Alight Motion dari komentar TikTok.

Cara pakai:
    pip install -r requirements.txt
    python app.py
Lalu buka http://127.0.0.1:5000 di browser.
"""
import os
import re
from urllib.parse import urlparse
import requests
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

ALIGHT_RE = re.compile(r"https?://(?:www\.)?alightcreative\.com/am/share/[^\s'\"<>)]+", re.I)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def is_tiktok_host(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "tiktok.com" or host.endswith(".tiktok.com")


def resolve_video_id(url: str):
    """Ikuti link pendek (vm.tiktok.com dll) lalu ambil ID video."""
    try:
        r = requests.get(url, headers={"User-Agent": UA}, allow_redirects=True, timeout=15)
        if is_tiktok_host(r.url):
            url = r.url
    except requests.RequestException:
        pass
    m = re.search(r"/video/(\d+)", url)
    return (m.group(1) if m else None), url


def comments_via_ytdlp(url: str):
    try:
        import yt_dlp
    except ImportError:
        return []
    opts = {"quiet": True, "skip_download": True, "getcomments": True, "no_warnings": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return [
            {"text": c.get("text", ""), "author": c.get("author", ""), "likes": c.get("like_count", 0)}
            for c in (info.get("comments") or [])
        ]
    except Exception:
        return []


def comments_via_web_api(video_id: str, max_pages: int = 20):
    """Cadangan: endpoint komentar web TikTok (bisa diblokir sewaktu-waktu)."""
    out, cursor = [], 0
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Referer": "https://www.tiktok.com/"})
    for _ in range(max_pages):
        try:
            r = s.get(
                "https://www.tiktok.com/api/comment/list/",
                params={"aid": 1988, "aweme_id": video_id, "count": 50, "cursor": cursor},
                timeout=15,
            )
            data = r.json()
        except Exception:
            break
        for c in data.get("comments") or []:
            out.append({
                "text": c.get("text", ""),
                "author": (c.get("user") or {}).get("nickname", ""),
                "likes": c.get("digg_count", 0),
            })
        if not data.get("has_more"):
            break
        cursor = data.get("cursor", cursor + 50)
    return out


def extract_links(comments):
    seen, results = set(), []
    for c in comments:
        for link in ALIGHT_RE.findall(c["text"]):
            link = link.rstrip(".,;")
            if link in seen:
                continue
            seen.add(link)
            results.append({"link": link, "comment": c["text"],
                            "author": c["author"], "likes": c["likes"]})
    return results


@app.post("/api/scan")
def scan():
    url = (request.json or {}).get("url", "").strip()
    if not url.startswith(("http://", "https://")) or not is_tiktok_host(url):
        return jsonify(error="Masukkan link TikTok yang valid."), 400
    video_id, final_url = resolve_video_id(url)
    comments = comments_via_ytdlp(final_url)
    if not comments and video_id:
        comments = comments_via_web_api(video_id)
    if not comments:
        return jsonify(error="Komentar tidak bisa diambil (TikTok memblokir atau video tanpa komentar). "
                             "Coba tempel komentar manual di bawah."), 502
    links = extract_links(comments)
    return jsonify(total_comments=len(comments), links=links)


PAGE = """<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pemindai Link Alight Motion</title>
<style>
body{font-family:system-ui,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;background:#111;color:#eee}
input,textarea,button{width:100%;padding:12px;border-radius:8px;border:1px solid #444;background:#1c1c1c;color:#eee;font-size:15px;box-sizing:border-box}
button{background:#fe2c55;border:0;font-weight:600;margin-top:8px;cursor:pointer}
.item{background:#1c1c1c;border-radius:8px;padding:12px;margin-top:10px;word-break:break-all}
.item small{color:#999;display:block;margin-top:6px}a{color:#25f4ee}
</style></head><body>
<h2>Pemindai Link Alight Motion</h2>
<input id="url" placeholder="Tempel link TikTok di sini">
<button onclick="scan()">Pindai Komentar</button>
<p id="status"></p><div id="out"></div>
<hr style="border-color:#333;margin:24px 0">
<h3>Cadangan: tempel komentar manual</h3>
<textarea id="manual" rows="5" placeholder="Salin komentar dari TikTok lalu tempel di sini"></textarea>
<button onclick="manual()">Ekstrak Link</button>
<script>
const RE=/https?:\\/\\/(?:www\\.)?alightcreative\\.com\\/am\\/share\\/[^\\s'"<>)]+/gi;
const esc=s=>s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function render(items){
  document.getElementById('out').innerHTML=items.map(i=>
   `<div class="item"><a href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.link)}</a>`+
   (i.comment?`<small>${esc(i.author||'')} · ${i.likes||0} suka — ${esc(i.comment)}</small>`:'')+`</div>`).join('');
}
async function scan(){
  const st=document.getElementById('status');st.textContent='Memindai komentar...';
  const r=await fetch('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({url:document.getElementById('url').value})});
  const d=await r.json();
  if(!r.ok){st.textContent=d.error;return}
  st.textContent=`${d.total_comments} komentar dipindai, ${d.links.length} link ditemukan.`;
  render(d.links);
}
function manual(){
  const t=document.getElementById('manual').value;
  const links=[...new Set((t.match(RE)||[]).map(l=>l.replace(/[.,;]+$/,'')))];
  document.getElementById('status').textContent=`${links.length} link ditemukan.`;
  render(links.map(link=>({link})));
}
</script></body></html>"""


@app.get("/")
def index():
    return render_template_string(PAGE)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
