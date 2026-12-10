#!/usr/bin/env python3
"""从 peter_tvbox_pro.json 自动派生精简版配置 tvbox_slim.json。"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

SRC_PATH = Path("peter_tvbox_pro.json")
OUT_PATH = Path("tvbox_slim.json")
MIN_SITES = 10

# (优先匹配的 key, 显示名称, 备选 api 匹配列表)
SLIM_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("my_Douban", "豆瓣片单(首页)", ("csp_PianDan", "csp_Douban")),
    ("fm_csp_Jpys", "金牌影视", ("csp_Jpys",)),
    ("fm_csp_SaoHuo", "烧火影视", ("csp_SaoHuo",)),
    ("my_SaoHuo", "烧火影视(备用)", ()),
    ("fm_csp_Gz360", "瓜子影视", ("csp_Gz360",)),
    ("wex_WexAiGuaZi", "瓜子影视(秒播)", ("csp_WexAiGuaZiGuard",)),
    ("my_Duboku", "独播库", ("csp_Duboku",)),
    ("wex_WexAiDuBoKu", "独播库(秒播)", ("csp_WexAiDuBoKuGuard",)),
    ("fm_荐片", "荐片影视", ("csp_Jianpian",)),
    ("wex_賤賤", "荐片影视(秒播)", ("csp_WexAiJianPianGuard",)),
    ("my_Wwys", "农民/糯米影视", ("csp_Wwys",)),
    ("my_TvDy", "天堂影视", ("csp_TvDy",)),
    ("wex_AiNewDuoDuo", "多多影视(4K)", ("csp_AiNewDuoDuoGuard",)),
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
    ("wex_DuanJuAiXingYa", "星芽短剧", ("csp_DuanJuAiXingYaGuard",)),
    ("wex_ManJuAiHeMa", "河马短剧", ("csp_ManJuAiHeMaGuard",)),
    ("my_DJHub", "短剧聚合", ("csp_DJHub",)),
    ("fm_csp_Dm84", "动漫巴士", ("csp_Dm84",)),
    ("wex_AnimeXiFan", "稀饭动漫", ("csp_AnimeXiFanGuard",)),
    ("wex_AnimeCiYuanCheng", "次元城动漫", ("csp_AnimeCiYuanChengGuard",)),
    ("seed_mdzy", "魔都动漫(直连)", ()),
    ("my_CZ", "厂长影视", ("csp_CZ",)),
    ("my_Libvio", "立播4K(海外剧)", ("csp_Libvio",)),
    ("wex_WexAiWenCai", "文才影视(秒播)", ("csp_WexAiWenCaiGuard",)),
    ("wex_WexAiReBo", "热播影视(秒播)", ("csp_WexAiReBoGuard",)),
    ("wex_WexHanXiaoQuan", "韩剧秒播", ("csp_WexAiHanXiaoQuanGuard",)),
    ("fm_csp_SP360", "360官源", ("csp_SP360",)),
    ("seed_bfzy", "暴风资源(直连)", ()),
    ("seed_lzzy", "量子资源(直连)", ()),
    ("seed_ffzy", "非凡资源(直连)", ()),
    ("seed_snzy", "索尼资源(直连)", ()),
    ("seed_jszy", "极速资源(直连)", ()),
    ("fm_config", "网盘配置中心", ("csp_Config",)),
]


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
        picked.append(item)
        if item.get("key"):
            used_keys.add(item["key"])

    if len(picked) < MIN_SITES:
        print(
            f"[slim-abort] only matched {len(picked)} sites (< {MIN_SITES}), keeping previous {OUT_PATH}",
            file=sys.stderr,
        )
        return 0

    out = {
        "spider": src.get("spider", ""),
        "wallpaper": src.get("wallpaper", ""),
        "lives": src.get("lives", []),
        "sites": picked,
        "parses": src.get("parses", []),
        "flags": src.get("flags", []),
        "ads": src.get("ads", []),
    }
    atomic_write_json(OUT_PATH, out)
    print(f"[slim-done] {len(picked)} sites -> {OUT_PATH}")
    if missing:
        print(f"[slim-skip] not found in upstream this run: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
