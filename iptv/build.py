import re

ME_PROXY = "http://192.168.10.30:5140/"       # 南边
PARENTS_PROXY = "http://192.168.1.101:5140/"  # 北边
GH_PROXY = "https://gh-proxy.org/"             # GitHub 上的 EPG / 台标地址统一走镜像

# 配置：基准文件 -> {输出文件: 代理前缀}（可直接修改）
BASE_FILES = {
    "base.m3u8": {
        "me.m3u8": ME_PROXY,
        "parents.m3u8": PARENTS_PROXY,
    },
    "base.extra.m3u8": {
        "me.extra.m3u8": ME_PROXY,
        "parents.extra.m3u8": PARENTS_PROXY,
    },
}

def convert(text, proxy, gh_proxy=""):
    """将文本中所有 rtp:// 和 rtsp:// 地址加上代理前缀，并按需给 GitHub 地址加镜像前缀。"""
    # rtp://239.3.1.x:port -> proxy + rtp/239.3.1.x:port
    # rtsp://host/...       -> proxy + rtsp/host/...
    if gh_proxy:
        text = re.sub(r"https://raw\.githubusercontent\.com/",
                      lambda m: gh_proxy + m.group(0), text)
    text = re.sub(r"rtp://(\d+\.\d+\.\d+\.\d+:\d+)",
                  lambda m: proxy + "rtp/" + m.group(1), text)
    text = re.sub(r"rtsp://([^\s\"']+)",
                  lambda m: proxy + "rtsp/" + m.group(1), text)
    return text

for base_file, outputs in BASE_FILES.items():
    with open(base_file, encoding="utf-8") as f:
        content = f.read()
    for out_file, proxy in outputs.items():
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(convert(content, proxy, GH_PROXY))
        print(f"已生成 {out_file}（{proxy}）")
