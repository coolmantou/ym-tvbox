#!/usr/bin/env python3
"""从 peter_tvbox_pro.json + niubihu1/tvbox 自动派生 0-.so 精简版配置 tvbox_slim.json。"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

SRC_PATH = Path("peter_tvbox_pro.json")
OUT_PATH = Path("tvbox_slim.json")
NIUBIHU_URL = "https://raw.githubusercontent.com/niubihu1/tvbox/main/1.json"
WALLPAPER_URL = "https://wallpaper.shebushe.com/auto"  # 自建 VPS 私有壁纸站（自动检测横竖屏）
MIN_SITES = 10
MAX_FETCH_BYTES = 16 * 1024 * 1024
INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\s]+")

# 牛虎（niubihu1/tvbox，纯 Java 0-.so spider）精选规则：(原 key, 显示名称)
NIUBIHU_RULES: list[tuple[str, str]] = [
    # 置顶主力：咕噜（内含 咕噜4K 线路）
    ("咕噜", "咕噜4K(牛虎)"),
    # 免扫 4K（双端通用优先，App99/AppDrama 靠后）
    ("橘汁", "橘汁4K(牛虎)"),
    ("魔方", "魔方4K(牛虎)"),
    ("王子", "王子4K(牛虎)"),
    ("半日99", "半日4K(牛虎)"),
    ("天堂", "天堂4K(牛虎)"),
    ("苹果", "苹果4K(牛虎)"),
    ("华谊", "华谊4K(牛虎)"),
    # 免扫 2K 其余站点（7 站）
    ("河豚影视", "河豚2K(牛虎)"),
    ("热播影视", "热播2K(牛虎)"),
    ("一起影视", "一起看2K(牛虎)"),
    ("多多影视", "多多2K(牛虎)"),
    ("韩圈", "韩圈2K(牛虎)"),
    ("师兄", "师兄2K(牛虎)"),
    ("剧圈99", "剧圈2K(牛虎)"),
    # 高口碑影视（6 站）
    ("金牌影视", "金牌影视(牛虎)"),
    ("独播影视", "独播影视(牛虎)"),
    ("瓜子影视", "瓜子影视(牛虎)"),
    ("CZ", "厂长影视(牛虎)"),
    ("可可影视", "可可影视(牛虎)"),
    ("看剧", "看剧影视(牛虎)"),
    # 短剧（4 站）
    ("七猫短剧", "七猫短剧(牛虎)"),
    ("河马短剧", "河马短剧(牛虎)"),
    ("星芽短剧", "星芽短剧(牛虎)"),
    ("围观短剧", "围观短剧(牛虎)"),
    # 动漫（3 站）
    ("稀饭动漫", "稀饭动漫(牛虎)"),
    ("巴士动漫", "巴士动漫(牛虎)"),
    ("漫国动漫", "漫国动漫(牛虎)"),
]

# 本地 peter_tvbox_pro.json 精选规则：(优先匹配的 key, 显示名称, 备选 api 匹配列表)
# 仅保留 fm(肥猫，纯 Java 0-.so) + 实测国内直连存活的 seed_(无 jar 0-.so)，
# 彻底排除 my(FishGuard.so) 与 wex(wexguard.so)，全平台 0 闪退。
# 顺序：肥猫放前面 -> 牛虎放中间 -> 直连放后面。
FM_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("fm_csp_SaoHuo", "烧火", ("csp_SaoHuo",)),
    ("fm_荐片", "荐片", ("csp_Jianpian",)),
    ("fm_csp_Jpys", "金牌", ("csp_Jpys",)),
    ("fm_csp_Gz360", "瓜子", ("csp_Gz360",)),
    ("fm_csp_Dm84", "动漫巴士", ("csp_Dm84",)),
    ("fm_csp_SP360", "360官源", ("csp_SP360",)),
    ("fm_咕噜", "咕噜", ()),
    ("fm_干饭", "干饭", ()),
    ("fm_行动", "行动", ()),
    ("fm_再来", "再来", ()),
    ("fm_肥猫", "肥猫", ()),
]

# 实测国内直连秒开的 Type 1 采集源（已清理超时的暴风/量子/非凡/索尼/极速）
SEED_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("seed_hyzy", "虎牙资源(直连)", ()),
    ("seed_hhzy", "豪华资源(直连)", ()),
    ("seed_gszy", "光速资源(直连)", ()),
    ("seed_bdzy", "百度资源(直连)", ()),
    ("seed_taopian", "淘片资源(直连)", ()),
    ("seed_sdzy", "闪电资源(直连)", ()),
    ("seed_hnzy", "红牛资源(直连)", ()),
    ("seed_zdzy", "最大资源(直连)", ()),
    ("seed_zy360", "360短剧(直连)", ()),
    ("seed_mdzy", "魔都动漫(直连)", ()),
]

# 精简版保留的直播源白名单：(优先匹配的名称列表, 备选 url 子串, 显示名称)
SLIM_LIVE_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (("live",), "xhztv.top/xhz/live.txt", "live"),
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

    for names, url_hint, display_name in SLIM_LIVE_RULES:
        match_idx = next(
            (
                idx
                for idx, item in enumerate(lives)
                if idx not in used_indices and isinstance(item, dict) and item.get("name") in names
            ),
            None,
        )
        if match_idx is None and url_hint:
            match_idx = next(
                (
                    idx
                    for idx, item in enumerate(lives)
                    if idx not in used_indices and isinstance(item, dict) and url_hint in str(item.get("url", ""))
                ),
                None,
            )
        if match_idx is None:
            missing.append(display_name or names[0])
            continue
        item = copy.deepcopy(lives[match_idx])
        if display_name:
            item["name"] = display_name
        picked.append(item)
        used_indices.add(match_idx)

    existing_urls = {str(item.get("url", "")) for item in picked}
    for custom in CUSTOM_SLIM_LIVES:
        if str(custom.get("url", "")) not in existing_urls:
            picked.append(copy.deepcopy(custom))
            existing_urls.add(str(custom.get("url", "")))

    return picked, missing


def clean_jar_url(value: str) -> str:
    return INVISIBLE_RE.sub("", value)


def _parse_json_lenient(raw: str) -> object:
    raw = raw.lstrip("\ufeff")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # 仅剥离不含引号的整行 // 注释，避免误伤字符串内容
        lines = [
            ln
            for ln in raw.splitlines()
            if not (ln.strip().startswith("//") and '"' not in ln and "'" not in ln)
        ]
        return json.loads("\n".join(lines), strict=False)


def fetch_niubihu() -> dict | None:
    """拉取 niubihu1/tvbox 主配置（纯 Java 0-.so），带重试退避与大小上限，失败返回 None。"""
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(NIUBIHU_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                raw_bytes = r.read(MAX_FETCH_BYTES + 1)
                if len(raw_bytes) > MAX_FETCH_BYTES:
                    raise ValueError(f"niubihu1 config exceeds {MAX_FETCH_BYTES} bytes")
                raw = raw_bytes.decode("utf-8", errors="replace")
            data = _parse_json_lenient(raw)
            if not isinstance(data, dict):
                raise ValueError("niubihu1 config root is not a JSON object")
            spider = clean_jar_url(str(data.get("spider", "")))
            sites = data.get("sites", [])
            if not isinstance(sites, list) or not spider:
                raise ValueError("niubihu1 config missing sites list or spider")
            data["spider"] = spider
            return data
        except Exception as e:
            last_err = e
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    print(f"[slim-warn] fetch niubihu1 failed after 3 tries: {last_err}", file=sys.stderr)
    return None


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


def pick_local_rules(
    rules: list[tuple[str, str, tuple[str, ...]]],
    sites: list[dict],
    by_key: dict[str, dict],
    used_keys: set[str],
    missing: list[str],
) -> list[dict]:
    result: list[dict] = []
    for key, display_name, fallback_apis in rules:
        match = by_key.get(key)
        if match is None and fallback_apis:
            for api_name in fallback_apis:
                match = next(
                    (
                        s
                        for s in sites
                        if isinstance(s, dict) and s.get("api") == api_name and s.get("key") not in used_keys
                    ),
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
        result.append(item)
        if item.get("key"):
            used_keys.add(item["key"])
    return result


def main() -> int:
    if not SRC_PATH.is_file():
        print(f"[slim-error] missing source file: {SRC_PATH}", file=sys.stderr)
        return 1

    try:
        src = json.loads(SRC_PATH.read_text(encoding="utf-8-sig"))
    except Exception as e:
        print(f"[slim-error] invalid source file {SRC_PATH}: {e}", file=sys.stderr)
        return 1
    if not isinstance(src, dict) or not isinstance(src.get("sites"), list):
        print(f"[slim-error] source file {SRC_PATH} missing sites list", file=sys.stderr)
        return 1
    sites = [s for s in src["sites"] if isinstance(s, dict)]
    by_key = {s.get("key"): s for s in sites if s.get("key")}

    picked: list[dict] = []
    used_keys: set[str] = set()
    missing: list[str] = []

    # 1. 肥猫系列放最前（纯 Java 0-.so，稳定主 jar）
    picked.extend(pick_local_rules(FM_RULES, sites, by_key, used_keys, missing))

    # 2. 牛虎系列放中间（niubihu1/tvbox，纯 Java 0-.so，保留原始 key，显式挂独立 jar 避免 tuoguanyun 轮换拖垮肥猫）
    nh_data = fetch_niubihu()
    if nh_data is None and OUT_PATH.is_file():
        try:
            prev = json.loads(OUT_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(prev, dict) and isinstance(prev.get("sites"), list) and prev["sites"]:
                print(
                    f"[slim-abort] niubihu1 unavailable; keeping previous {OUT_PATH} "
                    f"({len(prev['sites'])} sites) to avoid wiping 28 nh sites",
                    file=sys.stderr,
                )
                return 0
        except Exception:
            pass
    niubihu_spider = nh_data["spider"] if nh_data else ""
    if nh_data:
        nh_by_key = {
            s.get("key"): s
            for s in nh_data.get("sites", [])
            if isinstance(s, dict) and s.get("key")
        }
        for orig_key, display_name in NIUBIHU_RULES:
            match = nh_by_key.get(orig_key)
            if match is None:
                missing.append(f"{display_name}(nh:{orig_key})")
                continue
            item = copy.deepcopy(match)
            site_key = orig_key if orig_key not in used_keys else f"nh_{orig_key}"
            item["key"] = site_key
            item["name"] = display_name
            if isinstance(item.get("jar"), str) and item["jar"].strip():
                item["jar"] = clean_jar_url(item["jar"])
            elif niubihu_spider and str(item.get("api", "")).startswith("csp_"):
                item["jar"] = niubihu_spider
            else:
                item.pop("jar", None)
            picked.append(item)
            used_keys.add(site_key)

    # 3. 直连采集源放最后（Type 1 CMS JSON，无 jar 0-.so）
    picked.extend(pick_local_rules(SEED_RULES, sites, by_key, used_keys, missing))

    if len(picked) < MIN_SITES:
        print(
            f"[slim-abort] only matched {len(picked)} sites (< {MIN_SITES}), keeping previous {OUT_PATH}",
            file=sys.stderr,
        )
        return 0

    # 全局 spider 优先使用稳定的肥猫纯 Java jar（避免牛虎每日轮换 PNG 失效时拖垮全局配置）
    fm_spider = next(
        (s["jar"] for s in picked if s.get("key", "").startswith("fm_") and s.get("jar")),
        "",
    )
    global_spider = fm_spider or niubihu_spider or clean_jar_url(str(src.get("spider", "")))
    for s in picked:
        if s.get("jar") == global_spider:
            s.pop("jar", None)

    picked_lives, missing_lives = select_lives(
        src.get("lives", []) if isinstance(src.get("lives"), list) else []
    )
    out: dict = {
        "spider": global_spider,
        "wallpaper": WALLPAPER_URL,
    }
    if nh_data:
        for extra_key in ("danmaku",):
            if nh_data.get(extra_key):
                out[extra_key] = nh_data[extra_key]
    out["lives"] = picked_lives
    out["sites"] = picked
    nh_parses = nh_data.get("parses") if nh_data else None
    out["parses"] = nh_parses if isinstance(nh_parses, list) and nh_parses else (
        src.get("parses", []) if isinstance(src.get("parses"), list) else []
    )
    if nh_data:
        for extra_key in ("rules", "doh", "ijk"):
            if nh_data.get(extra_key):
                out[extra_key] = nh_data[extra_key]
    nh_flags = nh_data.get("flags") if nh_data else None
    out["flags"] = nh_flags if isinstance(nh_flags, list) and nh_flags else (
        src.get("flags", []) if isinstance(src.get("flags"), list) else []
    )
    out["ads"] = src.get("ads", []) if isinstance(src.get("ads"), list) else []
    atomic_write_json(OUT_PATH, out)
    print(f"[slim-done] {len(picked)} sites, {len(picked_lives)} lives -> {OUT_PATH}")
    if missing:
        print(f"[slim-skip] not found in upstream this run: {', '.join(missing)}")
    if missing_lives:
        print(f"[slim-live-skip] not found in upstream this run: {', '.join(missing_lives)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
