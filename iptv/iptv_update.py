import json
import os
import re
import subprocess
import sys
import time
import urllib.request

# 配置（可直接修改）
BASE_FILE = "base.m3u8"                                   # 本地基准频道列表
EXTRA_FILE = "base.extra.m3u8"                            # 本地备选频道列表（对比时也算本地已有）
BUILD_SCRIPT = "build.py"                                 # 根据 BASE_FILE 分发到各代理播放列表的脚本
REMOTE_URLS = [
    "https://raw.githubusercontent.com/qwerttvv/Beijing-IPTV/refs/heads/master/IPTV-Unicom.m3u",
    "https://raw.githubusercontent.com/islercn/BeiJing-Unicom-IPTV-List/refs/heads/master/iptv.m3u",
    "https://raw.githubusercontent.com/wuwentao/bj-unicom-iptv/refs/heads/main/bj-unicom-iptv.m3u",
]  # 远程节目单（多个来源取并集，重复地址以先出现的为准）
CACHE_FILE = "cache/remote.m3u.json"                      # 远程节目单缓存（cache/ 已加入 .gitignore）
CACHE_DAYS = 7                                            # 缓存有效期（天），期内不重复下载和检测
OUT_HTML = "temp.html"                                    # 输出文件
BASE_URL = "http://192.168.10.30:5140/rtp/"               # rtp 地址前缀（用于生成可点击链接）
CHECK_TIMEOUT = 3                                         # 可用性检测超时（秒）
CHECK_ATTEMPTS = 2                                        # 可用性检测尝试次数（含首次）
AUTO_APPEND = True                                        # 将检测通过的新频道自动追加到 BASE_FILE

def build_entries(text):
    """Build dict addr -> (原始 #EXTINF 行, rtp:// 地址行)。

    规则：
    - 仅以 #EXTINF 开头的行（真正的指令，非注释）作为频道名。
    - 仅非 # 开头的行（排除被 # 注释掉的行）作为 rtp 地址。
    - 支持 rtp/ 和 rtp:// 两种格式。
    """
    result = {}
    extinf = None
    for line in text.splitlines():
        line = line.rstrip("\n")
        if line.startswith("#EXTINF"):
            extinf = line
        elif not line.startswith("#"):
            m = re.search(r"rtp[://]+(\d+\.\d+\.\d+\.\d+:\d+)", line)
            if m and extinf is not None:
                result.setdefault(m.group(1), (extinf, "rtp://" + m.group(1)))
    return result

def parse_name(extinf):
    m = re.search(r",(.+)$", extinf)
    return m.group(1).strip() if m else "?"

def build_map(text):
    """Build dict addr -> channel name。"""
    return {addr: parse_name(extinf) for addr, (extinf, _) in build_entries(text).items()}

def sort_key(addr):
    return [int(p) for p in addr.replace(":", ".").split(".")]

def candidate_urls(url):
    """主地址不可达时依次尝试的镜像，仅针对 GitHub 地址自动派生。"""
    urls = [url]
    if "github.com" not in url and "githubusercontent.com" not in url:
        return urls
    urls.append(f"https://ghproxy.net/{url}")
    m = re.match(
        r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(?:refs/heads/)?([^/]+)/(.*)$",
        url,
    )
    if m:
        owner, repo, branch, path = m.groups()
        urls.append(f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}")
    return urls

def fetch(url):
    """下载远程节目单，返回文本内容（不落盘）；主站失败时自动切换镜像。"""
    for u in candidate_urls(url):
        print(f"正在下载：{u}")
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read().decode("utf-8", errors="ignore")
        except OSError as e:
            print(f"  失败：{e}")
            continue
        print(f"已下载（{len(data)} 字节）")
        return data
    raise RuntimeError("所有地址均下载失败，请检查网络或代理设置")

def load_cache():
    """读取远程节目单缓存；不存在或损坏时返回空 dict。"""
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def save_cache(data):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

def fetch_remote_texts(cache):
    """返回 ({url: 内容}, changed, 说明)。

    - 缓存未超过 CACHE_DAYS 天且覆盖全部 REMOTE_URLS：直接复用，视为无变化。
    - 缓存过期：重新下载，与旧内容逐字比较；内容一致则刷新缓存时间并视为无变化。
    """
    cached = cache.get("urls", {})
    age = time.time() - cache.get("fetched_at", 0)
    if 0 <= age < CACHE_DAYS * 86400 and all(url in cached for url in REMOTE_URLS):
        return {url: cached[url] for url in REMOTE_URLS}, False, f"使用 {CACHE_DAYS} 天内缓存（{age / 86400:.1f} 天前下载）"

    texts = {}
    changed = False
    for url in REMOTE_URLS:
        data = fetch(url)
        if cached.get(url) != data:
            changed = True
        texts[url] = data
    save_cache({"fetched_at": time.time(), "urls": texts})
    return texts, changed, ("远程节目单有变化" if changed else "远程节目单无变化，已刷新缓存时间")

def check_available(url, timeout=CHECK_TIMEOUT, attempts=CHECK_ATTEMPTS):
    """通过代理探测地址是否有数据流，收到至少一个 MPEG-TS 包即视为可用。

    失败时重试，避免代理组播刚加入时的瞬时 503 导致误判。
    """
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, "status", 200) == 200 and len(resp.read(188)) >= 188:
                    return True
        except OSError:
            pass
        if i + 1 < attempts:
            time.sleep(0.2)
    return False

def check_all(addrs):
    """逐条探测并实时打印进度条（代理不支持并发拉流，也避免等待时像卡住）。"""
    total = len(addrs)
    available = {}
    ok = 0
    width = 24

    def render(done, hint=""):
        filled = round(width * done / total) if total else width
        bar = "█" * filled + "░" * (width - filled)
        print(f"\r[{bar}] {done}/{total}  ✓{ok} ✗{done - ok}{hint}".ljust(80), end="", flush=True)

    render(0)
    for addr in addrs:
        render(len(available), f"  检测 {addr} ...")
        good = check_available(BASE_URL + addr)
        available[addr] = good
        ok += good
        render(len(available))
    print(flush=True)
    return available

def status_html(ok):
    if ok is None:
        return '<span class="skip" title="未检测">—</span>'
    return '<span class="ok" title="可用">✓</span>' if ok else '<span class="bad" title="不可用">✗</span>'

# 1. 加载远程节目单（7 天缓存，无变化则不做可用性检测）
remote_texts, changed, note = fetch_remote_texts(load_cache())
print(note)
remote = {}
remote_entries = {}
for url in REMOTE_URLS:
    for addr, entry in build_entries(remote_texts[url]).items():
        remote_entries.setdefault(addr, entry)
        remote.setdefault(addr, parse_name(entry[0]))

# 2. 解析本地（主列表 + 备选池都算本地已有，避免已移出的频道被当成新频道重新追加）
local = {}
for path in (BASE_FILE, EXTRA_FILE):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            local.update(build_map(f.read()))
    except FileNotFoundError:
        pass

local_set = set(local)
remote_set = set(remote)

# 3. 找出新出现的电台（在远程、不在本地）
new_addrs = sorted(remote_set - local_set, key=sort_key)
# 本地有、远程没有的（可能下线的，附在另一栏便于对照）
gone_addrs = sorted(local_set - remote_set, key=sort_key)

# 3.5 仅远程有变化时才检测两侧地址（代理同时只允许少量流，逐条探测避免并发触发 503）
if changed and (new_addrs or gone_addrs):
    available = check_all(new_addrs + gone_addrs)
else:
    print("远程无变化，跳过可用性检测")
    available = {}

# 3.6 将检测通过的新频道追加到 base.m3u8（保留远程 #EXTINF，地址统一写成 rtp://）
to_add = [addr for addr in new_addrs if available.get(addr)]
if AUTO_APPEND and to_add:
    with open(BASE_FILE, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(size - 1, 0))
        needs_newline = size > 0 and f.read(1) != b"\n"
    with open(BASE_FILE, "a", encoding="utf-8") as f:
        if needs_newline:
            f.write("\n")
        f.write("\n")
        for addr in to_add:
            extinf, url_line = remote_entries[addr]
            f.write(f"{extinf}\n{url_line}\n")
    print(f"已追加 {len(to_add)} 个可用频道到 {BASE_FILE}：{', '.join(remote.get(a, '?') for a in to_add)}")

# 3.7 根据 base.m3u8 重新分发到 me.m3u8 / parents.m3u8
subprocess.run([sys.executable, BUILD_SCRIPT], check=True)

# 4. 生成 temp.html（与 IPTV_diff.py 风格一致）
html = []
html.append("<!DOCTYPE html>")
html.append("<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">")
html.append("<title>IPTV 新节目单对比</title>")
html.append("<style>")
html.append("body{font-family:-apple-system,Segoe UI,Arial,sans-serif;margin:24px;background:#fafafa;color:#222}")
html.append("h1{font-size:20px}")
html.append("p{color:#666}")
html.append(".wrap{display:flex;gap:16px;align-items:flex-start}")
html.append(".card{flex:1;background:#fff;border:1px solid #e3e3e3;border-radius:10px;padding:16px 20px;box-shadow:0 1px 3px rgba(0,0,0,.05)}")
html.append(".card h2{margin:0 0 12px;font-size:16px;display:flex;justify-content:space-between;align-items:center}")
html.append(".count{font-size:13px;color:#888;font-weight:normal}")
html.append("table{width:100%;border-collapse:collapse;font-size:14px}")
html.append("th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #f0f0f0}")
html.append("th{color:#666;font-weight:600}")
html.append(".addr{font-family:ui-monospace,Menlo,monospace;color:#c7254e;word-break:break-all}")
html.append(".copy{display:inline-block;margin-left:6px;cursor:pointer;user-select:none;color:#888;font-size:13px}")
html.append(".copy:hover{color:#3a9c3a}")
html.append(".copy.copied{color:#3a9c3a}")
html.append(".ok{color:#2e9e4f;font-weight:bold;font-size:16px}")
html.append(".bad{color:#e04444;font-weight:bold;font-size:16px}")
html.append(".skip{color:#999;font-weight:bold;font-size:16px}")
html.append("@media(max-width:720px){.wrap{flex-direction:column}}")
html.append("</style></head><body>")
html.append("<script>")
html.append("function copyUrl(btn){")
html.append("  const t=btn.getAttribute('data-url');")
html.append("  navigator.clipboard.writeText(t).then(()=>{")
html.append("    const old=btn.textContent; btn.textContent='✓'; btn.classList.add('copied');")
html.append("    setTimeout(()=>{btn.textContent=old; btn.classList.remove('copied');}, 1200);")
html.append("  });")
html.append("}")
html.append("</script>")
html.append(f"<h1>IPTV 新节目单对比：远程 vs {BASE_FILE} + {EXTRA_FILE}</h1>")
html.append(f"<p>对比基于 rtp 地址（形如 <code>239.3.1.63:8116</code>），合并 {len(REMOTE_URLS)} 个远程来源，本地范围含 {BASE_FILE} 与 {EXTRA_FILE}，列出远程相对本地新出现 / 消失的电台。点击 📋 复制带代理的地址；✓ 表示可用（新出现的可用频道已自动追加到 {BASE_FILE}），✗ 表示不可用，— 表示远程无变化未检测。{note}。</p>")
html.append("<div class=\"wrap\">")

html.append("<div class=\"card\">")
new_ok = sum(bool(available.get(a)) for a in new_addrs)
html.append(f"<h2>远程新出现的电台 <span class=\"count\">{len(new_addrs)} 条（可用 {new_ok}）</span></h2>")
html.append("<table><tr><th>#</th><th>频道</th><th>rtp 地址</th><th>状态</th></tr>")
for i, addr in enumerate(new_addrs, 1):
    url = BASE_URL + addr
    html.append(f"<tr><td>{i}</td><td>{remote.get(addr,'?')}</td><td class=\"addr\">{url}<span class=\"copy\" data-url=\"{url}\" onclick=\"copyUrl(this)\" title=\"复制\">📋</span></td><td>{status_html(available.get(addr))}</td></tr>")
html.append("</table></div>")

html.append("<div class=\"card\">")
gone_ok = sum(bool(available.get(a)) for a in gone_addrs)
html.append(f"<h2>本地有但远程消失的 <span class=\"count\">{len(gone_addrs)} 条（可用 {gone_ok}）</span></h2>")
html.append("<table><tr><th>#</th><th>频道</th><th>rtp 地址</th><th>状态</th></tr>")
for i, addr in enumerate(gone_addrs, 1):
    url = BASE_URL + addr
    html.append(f"<tr><td>{i}</td><td>{local.get(addr,'?')}</td><td class=\"addr\">{url}<span class=\"copy\" data-url=\"{url}\" onclick=\"copyUrl(this)\" title=\"复制\">📋</span></td><td>{status_html(available.get(addr))}</td></tr>")
html.append("</table></div>")

html.append("</div></body></html>")

with open(OUT_HTML, "w", encoding="utf-8") as f:
    f.write("\n".join(html))

print(f"新出现: {len(new_addrs)} 条（可用 {new_ok}）  消失: {len(gone_addrs)} 条（可用 {gone_ok}）-> 已生成 {OUT_HTML}")
