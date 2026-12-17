#!/usr/bin/env python3
"""从 peter_tvbox_pro.json 自动派生精简版配置 tvbox_slim.json。"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
from pathlib import Path

SRC_PATH = Path("peter_tvbox_pro.json")
OUT_PATH = Path("tvbox_slim.json")
MIN_SITES = 10
INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\s]+")

# (优先匹配的 key, 显示名称, 备选 api 匹配列表)
# 仅保留 my(摸鱼儿，单一 FishGuard.so) + fm(肥猫，纯 Java 无 so) + seed(直连无 jar)，
# 避免与 wex(wexguard.so) 双原生 .so 保护壳同时加载导致 Fongmi 闪退。
SLIM_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("fm_csp_Jpys", "金牌影视", ("csp_Jpys",)),
    ("fm_csp_SaoHuo", "烧火影视", ("csp_SaoHuo",)),
    ("my_SaoHuo", "烧火影视(备用)", ()),
    ("fm_csp_Gz360", "瓜子影视", ("csp_Gz360",)),
    ("my_Guazi", "瓜子影视(备用)", ("csp_Guazi",)),
    ("my_Duboku", "独播库", ("csp_Duboku",)),
    ("fm_荐片", "荐片影视", ("csp_Jianpian",)),
    ("my_Jianpian", "荐片磁力", ()),
    ("my_Wwys", "农民/糯米影视", ("csp_Wwys",)),
    ("my_TvDy", "天堂影视", ("csp_TvDy",)),
    # 摸鱼儿（my）免网盘直连 4K 片源（21 站）
    ("my_bl", "摆烂4K", ()),
    ("my_jz", "煮雪4K", ()),
    ("my_hy", "棠梨4K", ()),
    ("my_KaiFan", "开饭4K", ("csp_KaiFan",)),
    ("my_XieHui", "歇会4K", ("csp_XieHui",)),
    ("my_shangtou", "上头4K", ("csp_ShangTou",)),
    ("my_FaDai", "发呆4K", ("csp_FaDai",)),
    ("my_HuangYou", "晃悠4K", ("csp_HuangYou",)),
    ("my_SuiYuan", "随缘4K", ("csp_SuiYuan",)),
    ("my_TangPing", "躺平4K", ("csp_TangPing",)),
    ("my_LaiChuang", "赖床4K", ("csp_LaiChuang",)),
    ("my_bandeng", "板凳4K", ("csp_BanDeng",)),
    ("my_xiaozuo", "等风4K", ("csp_DengFeng",)),
    ("my_KanJu", "流映4K", ("csp_KanJu",)),
    ("my_夜猫", "夜猫4K", ()),
    ("my_拼图", "拼图4K", ()),
    ("my_嗑剧", "嗑剧4K", ()),
    ("my_凝光", "凝光4K", ()),
    ("my_素笺", "素笺4K", ()),
    ("my_长泽", "长泽4K", ()),
    ("my_云岫", "云岫4K", ()),
    ("my_HonHon", "红红短剧", ("csp_HonHon",)),
    ("my_DJHub", "短剧聚合", ("csp_DJHub",)),
    ("fm_csp_Dm84", "动漫巴士", ("csp_Dm84",)),
    ("my_XingHui", "星绘动漫", ("csp_XingHui",)),
    ("my_XgAnime", "西瓜动漫", ("csp_XgAnime",)),
    ("seed_mdzy", "魔都动漫(直连)", ()),
    ("my_CZ", "厂长影视", ("csp_CZ",)),
    ("my_Libvio", "立播4K(海外剧)", ("csp_Libvio",)),
    ("my_wencai", "文才影视", ("csp_WenCai",)),
    ("my_Rebo", "热播影视", ("csp_AppRJ",)),
    ("my_fishhxq", "韩圈影视", ("csp_FishHxq",)),
    ("fm_csp_SP360", "360官源", ("csp_SP360",)),
    ("seed_bfzy", "暴风资源(直连)", ()),
    ("seed_lzzy", "量子资源(直连)", ()),
    ("seed_ffzy", "非凡资源(直连)", ()),
    ("seed_snzy", "索尼资源(直连)", ()),
    ("seed_jszy", "极速资源(直连)", ()),
    ("fm_config", "网盘配置中心", ("csp_Config",)),
]

# 精简版保留的直播源白名单：(优先匹配的名称列表, 备选 url 子串)
SLIM_LIVE_RULES: list[tuple[tuple[str, ...], str]] = [
    (("直播·IPv4", "直播IPv4"), "live.zbds.top/tv/iptv4.txt"),
    (("综合直播",), "193.123.86.190:14888/TV/iptv.php"),
    (("live",), "xhztv.top/xhz/live.txt"),
]

# 精简版额外追加的自定义直播源
CUSTOM_SLIM_LIVES: list[dict] = [
    {
        "name": "全球直播(Global2)",
        "type": 0,
        "url": "https://www.shebushe.com/m3u/Global2.m3u",
        "ua": "okhttp/3.15",
    },
]


def select_lives(lives: list[dict]) -> tuple[list[dict], list[str]]:
    picked: list[dict] = []
    used_indices: set[int] = set()
    missing: list[str] = []

    for names, url_hint in SLIM_LIVE_RULES:
        match_idx = next(
            (
                idx
                for idx, item in enumerate(lives)
                if idx not in used_indices and item.get("name") in names
            ),
            None,
        )
        if match_idx is None and url_hint:
            match_idx = next(
                (
                    idx
                    for idx, item in enumerate(lives)
                    if idx not in used_indices and url_hint in str(item.get("url", ""))
                ),
                None,
            )
        if match_idx is None:
            missing.append(names[0])
            continue
        picked.append(copy.deepcopy(lives[match_idx]))
        used_indices.add(match_idx)

    existing_urls = {str(item.get("url", "")) for item in picked}
    for custom in CUSTOM_SLIM_LIVES:
        if str(custom.get("url", "")) not in existing_urls:
            picked.append(copy.deepcopy(custom))
            existing_urls.add(str(custom.get("url", "")))

    return picked, missing


def clean_jar_url(value: str) -> str:
    return INVISIBLE_RE.sub("", value)


def atomic_write_json(path: Path, data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    json.loads(payload)
    fd, tmp_name = tempfile.mkstemp(prefix=".slim_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main() -> int:
    if not SRC_PATH.is_file():
        print(f"[slim-error] missing source file: {SRC_PATH}", file=sys.stderr)
        return 1

    src = json.loads(SRC_PATH.read_text(encoding="utf-8"))
    sites = src.get("sites", [])
    by_key = {s.get("key"): s for s in sites if s.get("key")}

    picked: list[dict] = []
    used_keys: set[str] = set()
    missing: list[str] = []

    for key, display_name, fallback_apis in SLIM_RULES:
        match = by_key.get(key)
        if match is None and fallback_apis:
            for api_name in fallback_apis:
                match = next(
                    (s for s in sites if s.get("api") == api_name and s.get("key") not in used_keys),
                    None,
                )
                if match is not None:
                    break
        if match is None or match.get("key") in used_keys:
            missing.append(f"{display_name}({key})")
            continue
        item = copy.deepcopy(match)
        item["name"] = display_name
        if isinstance(item.get("jar"), str):
            item["jar"] = clean_jar_url(item["jar"])
        picked.append(item)
        if item.get("key"):
            used_keys.add(item["key"])

    if len(picked) < MIN_SITES:
        print(
            f"[slim-abort] only matched {len(picked)} sites (< {MIN_SITES}), keeping previous {OUT_PATH}",
            file=sys.stderr,
        )
        return 0

    # 全局 spider 切为 my 主 jar（避免加载无关的 wexguard.so），并去掉与全局 spider 重复的站点 jar 字段
    my_spider = next(
        (s["jar"] for s in picked if s.get("key", "").startswith("my_") and s.get("jar")),
        "",
    )
    global_spider = my_spider or clean_jar_url(str(src.get("spider", "")))
    for s in picked:
        if s.get("jar") == global_spider:
            s.pop("jar", None)

    picked_lives, missing_lives = select_lives(src.get("lives", []))
    out = {
        "spider": global_spider,
        "wallpaper": src.get("wallpaper", ""),
        "lives": picked_lives,
        "sites": picked,
        "parses": src.get("parses", []),
        "flags": src.get("flags", []),
        "ads": src.get("ads", []),
    }
    atomic_write_json(OUT_PATH, out)
    print(f"[slim-done] {len(picked)} sites, {len(picked_lives)} lives -> {OUT_PATH}")
    if missing:
        print(f"[slim-skip] not found in upstream this run: {', '.join(missing)}")
    if missing_lives:
        print(f"[slim-live-skip] not found in upstream this run: {', '.join(missing_lives)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
