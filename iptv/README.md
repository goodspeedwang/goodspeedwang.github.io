# IPTV 使用说明

本目录用于管理 IPTV 频道列表，并生成带 HTTP 代理的 m3u8 播放列表。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `base.m3u8` | 基准频道列表：每组同频道多清晰度版本只保留最清晰的一条，保留原频道名称（如 4K）与原始 `rtp://` / `rtsp://` 地址（源数据，不要手改输出格式） |
| `base.extra.m3u8` | 本地备选池：从 `base.m3u8` 移出的低清晰度/重复版本（如 CCTV-16高清、卫视高清版、BRTV 标清版），不生成代理列表 |
| `build.py` | 基于 `base.m3u8` 生成带代理前缀的播放列表 |
| `me.m3u8` | 给自己用的列表（南边代理 `192.168.10.30:5140`） |
| `parents.m3u8` | 给父母用的列表（北边代理 `192.168.1.101:5140`） |
| `iptv_update.py` | 对比远程节目单（本地范围含 `base.m3u8` 与 `base.extra.m3u8`）并检测可用性，把新增可用频道追加到 `base.m3u8` 后重新执行 `build.py`；远程 m3u 缓存 7 天（`cache/remote.m3u.json`），无变化则跳过检测 |

## 生成播放列表

编辑 `build.py` 顶部的配置（可直接修改）：

```python
BASE_FILE = "base.m3u8"
PROXIES = {
    "me.m3u8": "http://192.168.10.30:5140/",       # 自己
    "parents.m3u8": "http://192.168.1.101:5140/",  # 父母
}
GH_PROXIES = {
    "me.m3u8": "https://gh-proxy.org/",            # GitHub 镜像（EPG / 台标）
    "parents.m3u8": "https://gh-proxy.org/",
}
```

运行：

```bash
cd iptv
python3 build.py
```

脚本会把 `base.m3u8` 中所有地址加上对应代理前缀：

- `rtp://239.3.1.129:8008` → `http://192.168.10.30:5140/rtp/239.3.1.129:8008`
- `rtsp://61.135.88.136/TVOD/...` → `http://192.168.10.30:5140/rtsp/61.135.88.136/TVOD/...`

> 新增一份代理列表，只需在 `PROXIES` 里加一行 `{输出文件: 代理前缀}` 即可，主循环会自动遍历生成。
