#!/usr/bin/env python3
"""Build compact bilingual (EN/ZH) Amiibo metadata DB from AmiiboAPI raw JSON.

NOTE: This contains ONLY public metadata (IDs, names, series, release dates).
It does NOT include copyrighted Nintendo .bin dumps or cryptographic keys.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_PATH = ROOT / "data" / "amiibo_api_raw.json"
OUT_PATH = ROOT / "data" / "amiibo_db.json"

SERIES_ZH = {
    "0x00": "任天堂明星大乱斗",
    "0x01": "超级马力欧",
    "0x02": "迷你机器人",
    "0x03": "耀西的毛线世界",
    "0x04": "斯普拉遁",
    "0x05": "集合啦！动物森友会",
    "0x06": "8位马力欧",
    "0x07": "小龙斯派罗",
    "0x09": "塞尔达传说",
    "0x0a": "铲子骑士",
    "0x0c": "星之卡比",
    "0x0d": "宝可梦",
    "0x0e": "马力欧运动 超级巨星",
    "0x0f": "怪物猎人",
    "0x10": "盒盒男孩",
    "0x11": "皮克敏",
    "0x12": "火焰之纹章",
    "0x13": "密特罗德",
    "0x14": "其他",
    "0x15": "洛克人",
    "0x16": "暗黑破坏神",
    "0x17": "实况力量棒球",
    "0x18": "怪物猎人：崛起",
    "0x19": "游戏王",
    "0x1a": "咚奇刚",
    "0x1b": "异度神剑3",
    "0x1c": "我的马力欧积木",
    "0x1d": "街头霸王6",
    "0x1e": "卡比的驭天飞行者",
    "0xff": "超级任天堂世界",
}

TYPES_ZH = {
    "0x00": "手办",
    "0x01": "卡片",
    "0x02": "毛线",
    "0x03": "手环",
    "0x04": "积木",
}

# Common English -> Chinese name/character mappings for display enrichment.
# Unlisted names gracefully fall back to the official English name.
NAME_ZH_EXACT = {
    "Mario": "马力欧",
    "Luigi": "路易吉",
    "Peach": "碧姬公主",
    "Bowser": "酷霸王",
    "Yoshi": "耀西",
    "Rosalina": "罗莎塔",
    "Toad": "奇诺比奥",
    "Wario": "瓦力欧",
    "Waluigi": "瓦路易吉",
    "Donkey Kong": "咚奇刚",
    "Diddy Kong": "迪迪刚",
    "Daisy": "菊花公主",
    "Boo": "害羞幽灵",
    "Goomba": "栗宝宝",
    "Koopa Troopa": "慢慢龟",
    "Link": "林克",
    "Zelda": "塞尔达",
    "Ganondorf": "加侬多夫",
    "Sheik": "希克",
    "Toon Link": "卡通林克",
    "Young Link": "少年林克",
    "Wolf Link": "狼林克",
    "Midna": "米多娜",
    "Bokoblin": "波克布林",
    "Guardian": "守护者",
    "Daruk": "达尔克尔",
    "Mipha": "米法",
    "Revali": "力巴尔",
    "Urbosa": "乌尔波扎",
    "Tulin": "丘栗",
    "Sidon": "希多",
    "Yunobo": "阿陨",
    "Riju": "露珠",
    "Mineru": "米涅鲁",
    "Pikachu": "皮卡丘",
    "Mewtwo": "超梦",
    "Charizard": "喷火龙",
    "Lucario": "路卡利欧",
    "Jigglypuff": "胖丁",
    "Greninja": "甲贺忍蛙",
    "Pichu": "皮丘",
    "Squirtle": "杰尼龟",
    "Ivysaur": "妙蛙草",
    "Incineroar": "炽焰咆哮虎",
    "Kirby": "卡比",
    "King Dedede": "帝帝帝大王",
    "Meta Knight": "魅塔骑士",
    "Waddle Dee": "瓦豆鲁迪",
    "Samus": "萨姆斯",
    "Zero Suit Samus": "零式萨姆斯",
    "Ridley": "利德雷",
    "Dark Samus": "黑暗萨姆斯",
    "E.M.M.I.": "E.M.M.I.",
    "Marth": "马尔斯",
    "Ike": "艾克",
    "Lucina": "露琪娜",
    "Robin": "鲁弗莱",
    "Roy": "罗伊",
    "Corrin": "神威",
    "Chrom": "库洛姆",
    "Byleth": "贝雷特",
    "Alm": "阿雷姆",
    "Celica": "赛莉卡",
    "Tiki": "琪姬",
    "Isabelle": "西施惠",
    "Tom Nook": "狸克",
    "K.K.": "K.K.",
    "K.K. Slider": "K.K.",
    "Timmy & Tommy": "豆狸与粒狸",
    "Mabel": "绢儿",
    "Blathers": "傅达",
    "Celeste": "傅珂",
    "Raymond": "杰克",
    "Marshal": "小润",
    "Ankha": "艳后",
    "Inkling Boy": "墨灵男孩",
    "Inkling Girl": "墨灵女孩",
    "Inkling Squid": "墨灵乌贼",
    "Octoling Boy": "章鱼男孩",
    "Octoling Girl": "章鱼女孩",
    "Octoling Octopus": "章鱼",
    "Callie": "萤",
    "Marie": "小萤",
    "Pearl": "小姬",
    "Marina": "饭田",
    "Shiver": "莎莎",
    "Frye": "曼曼",
    "Big Man": "鬼福",
    "Fox": "火狐",
    "Falco": "法尔科",
    "Wolf": "沃尔夫",
    "Captain Falcon": "飞隼队长",
    "Ness": "奈斯",
    "Lucas": "琉加",
    "Sonic": "索尼克",
    "Mega Man": "洛克人",
    "Pac-Man": "吃豆人",
    "Ryu": "隆",
    "Ken": "肯",
    "Cloud": "克劳德",
    "Sephiroth": "萨菲罗斯",
    "Sora": "索拉",
    "Bayonetta": "贝优妮塔",
    "Snake": "斯内克",
    "Shulk": "修尔克",
    "Pyra": "焰",
    "Mythra": "光",
    "Noah": "诺亚",
    "Mio": "弥央",
    "Steve": "史蒂夫",
    "Alex": "艾莉克丝",
    "Joker": "JOKER",
    "Hero": "勇者",
    "Banjo & Kazooie": "阿邦与阿卡",
    "Terry": "特瑞",
    "Min Min": "面面",
    "Kazuya": "三岛一八",
    "Palico": "艾露猫",
    "Palamute": "牙猎犬",
    "Magnamalo": "怨虎龙",
    "Malzeno": "爵银龙",
    "Pikmin": "皮克敏",
    "Olimar": "欧力马",
    "Splatfest": "祭典",
}

NAME_ZH_PARTS = [
    ("Link - ", "林克 - "),
    ("Zelda - ", "塞尔达 - "),
    ("Mario - ", "马力欧 - "),
    ("Luigi - ", "路易吉 - "),
    ("Peach - ", "碧姬 - "),
    ("Bowser - ", "酷霸王 - "),
    ("Tears of the Kingdom", "王国之泪"),
    ("Breath of the Wild", "旷野之息"),
    ("Skyward Sword", "御天之剑"),
    ("Majora's Mask", "姆吉拉的假面"),
    ("Twilight Princess", "黄昏公主"),
    ("Ocarina of Time", "时之笛"),
    ("Wind Waker", "风之律动"),
    ("Link's Awakening", "织梦岛"),
    ("Wedding", "婚礼"),
    ("Rider", "骑乘"),
    ("Archer", "弓箭"),
    ("8-Bit", "8位"),
    ("Gold", "金色"),
    ("Silver", "银色"),
    ("Yarn", "毛线"),
    ("Player 2", "2P"),
    ("Cat ", "猫咪"),
    ("Metal ", "金属"),
    ("Shadow ", "暗影"),
    ("Dark ", "黑暗"),
    ("Classic", "经典"),
    ("Modern", "现代"),
    ("Summer Outfit", "夏装"),
    ("Winter Outfit", "冬装"),
    ("Green", "绿"),
    ("Pink", "粉"),
    ("Blue", "蓝"),
    ("Red", "红"),
    ("Purple", "紫"),
    ("Orange", "橙"),
    ("Yellow", "黄"),
    ("Neon ", "霓虹"),
]


def translate_name(name: str) -> str:
    if name in NAME_ZH_EXACT:
        return NAME_ZH_EXACT[name]
    out = name
    for en, zh in NAME_ZH_PARTS:
        if en in out:
            out = out.replace(en, zh)
    return out


def parse_amiibo_id(hex_id: str) -> dict[str, str]:
    clean = hex_id.lower().removeprefix("0x").zfill(16)
    head = clean[:8]
    tail = clean[8:16]
    # Nintendo Amiibo ID layout:
    # head = [character:12b][variant:4b][type:8b] -> bytes 0..3 (actually 0xXXXXYYZZ where ZZ=type)
    # tail = [model_number:16b][amiibo_series:8b][0x02:8b]
    game_series = f"0x{head[:3]}"
    type_code = f"0x{head[6:8]}"
    series_code = f"0x{tail[4:6]}"
    return {
        "id": clean,
        "head": head,
        "tail": tail,
        "game_series_code": game_series,
        "type_code": type_code,
        "series_code": series_code,
    }


def main() -> None:
    raw = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    raw_series = raw.get("amiibo_series", {})
    raw_types = raw.get("types", {})
    raw_game_series = raw.get("game_series", {})
    raw_amiibos = raw.get("amiibos", {})

    series_map = {}
    for code, en_name in raw_series.items():
        series_map[code.lower()] = {
            "en": en_name,
            "zh": SERIES_ZH.get(code.lower(), en_name),
        }

    types_map = {}
    for code, en_name in raw_types.items():
        types_map[code.lower()] = {
            "en": en_name,
            "zh": TYPES_ZH.get(code.lower(), en_name),
        }

    items = {}
    for raw_id, meta in raw_amiibos.items():
        parsed = parse_amiibo_id(raw_id)
        name_en = meta.get("name", "Unknown")
        name_zh = translate_name(name_en)
        sc = parsed["series_code"].lower()
        tc = parsed["type_code"].lower()
        gsc = parsed["game_series_code"].lower()
        rel = meta.get("release", {})
        release_date = rel.get("jp") or rel.get("na") or rel.get("eu") or rel.get("au") or ""
        items[parsed["id"]] = {
            "id": parsed["id"],
            "name_en": name_en,
            "name_zh": name_zh,
            "series": sc,
            "game_series": raw_game_series.get(gsc, raw_game_series.get(gsc.replace("0x", "0x"), "")),
            "type": tc,
            "release": release_date,
        }

    out = {
        "source": "AmiiboAPI public metadata (no .bin dumps or keys)",
        "count": len(items),
        "series": series_map,
        "types": types_map,
        "amiibos": items,
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size / 1024:.1f} KB) with {len(items)} amiibos.")


if __name__ == "__main__":
    main()
