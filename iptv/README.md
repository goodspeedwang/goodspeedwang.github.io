# IPTV 使用说明

本目录用于管理 IPTV 频道列表，并生成带 HTTP 代理的 m3u8 播放列表。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `base.m3u8` | 主频道列表：每组同频道多清晰度版本只保留最清晰的一条，含原始 `rtp://` / `rtsp://` 地址（源数据，不要手改输出格式） |
| `base.extra.m3u8` | 备选频道列表：从 `base.m3u8` 移出的低清晰度/重复版本（如 CCTV-16高清、卫视高清版、BRTV 标清版） |
| `build.py` | 基于 `base.m3u8` 和 `base.extra.m3u8` 生成带代理前缀的播放列表 |
| `me.m3u8` / `me.extra.m3u8` | 给自己用的主列表与备选列表（南边代理 `192.168.10.30:5140`） |
| `parents.m3u8` / `parents.extra.m3u8` | 给父母用的主列表与备选列表（北边代理 `192.168.1.101:5140`） |
| `iptv_update.py` | 对比远程节目单并检测可用性，把新增可用频道追加到 `base.m3u8` 后重新执行 `build.py`；远程 m3u 缓存 7 天（`cache/remote.m3u.json`），无变化则跳过检测 |

## 生成播放列表

编辑 `build.py` 顶部的配置（可直接修改）：

```python
ME_PROXY = "http://192.168.10.30:5140/"       # 南边
PARENTS_PROXY = "http://192.168.1.101:5140/"  # 北边
GH_PROXY = "https://gh-proxy.org/"             # GitHub 镜像（EPG / 台标）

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
```

运行：

```bash
cd iptv
python3 build.py
```

脚本会把两份基准文件中所有地址加上对应代理前缀：

- `rtp://239.3.1.129:8008` → `http://192.168.10.30:5140/rtp/239.3.1.129:8008`
- `rtsp://61.135.88.136/TVOD/...` → `http://192.168.10.30:5140/rtsp/61.135.88.136/TVOD/...`

> 新增一份代理列表，只需在 `BASE_FILES` 对应基准文件下加一行 `{输出文件: 代理前缀}` 即可，主循环会自动遍历生成。
