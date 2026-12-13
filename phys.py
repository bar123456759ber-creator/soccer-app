"""
フィジカルデータ（走行距離・スプリント・最高速度など）

出典：SkillCorner Open Data（MIT ライセンス） https://github.com/SkillCorner/opendata
  - A-League（オーストラリア1部）2024/25 シーズンの全選手のフィジカル集計
  - 同シーズン20試合の位置データから計算した、試合ごとの走行距離・最高速度・スプリント・ヒートマップ
    （計算スクリプト：tools/build_tracking.py）

ヨーロッパ主要リーグのこうしたデータは有料サービス（SkillCorner・Opta など）のみで、無料では公開されていない。
"""

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"

TEAM_JA = {
    "Adelaide United Football Club": "アデレード・ユナイテッド", "Auckland FC": "オークランドFC",
    "Brisbane Roar FC": "ブリスベン・ロアー", "Central Coast Mariners Football Club": "セントラルコースト・マリナーズ",
    "Macarthur FC": "マッカーサーFC", "Melbourne City FC": "メルボルン・シティ",
    "Melbourne Victory Football Club": "メルボルン・ビクトリー", "Newcastle United Jets FC": "ニューカッスル・ジェッツ",
    "Perth Glory Football Club": "パース・グローリー", "Sydney Football Club": "シドニーFC",
    "Wellington Phoenix FC": "ウェリントン・フェニックス", "Western Sydney Wanderers FC": "ウェスタン・シドニー・ワンダラーズ",
    "Western United": "ウェスタン・ユナイテッド", "Western United FC": "ウェスタン・ユナイテッド",
}

POS_GROUP_JA = {"Center Forward": "センターフォワード", "Central Defender": "センターバック",
                "Full Back": "サイドバック", "Midfield": "ミッドフィルダー", "Wide Attacker": "ウイング"}

ROLE_JA = {"GK": "GK", "LCB": "CB", "RCB": "CB", "CB": "CB", "LB": "左SB", "RB": "右SB", "LWB": "左WB",
           "RWB": "右WB", "DM": "DM", "LDM": "DM", "RDM": "DM", "CM": "CM", "LCM": "CM", "RCM": "CM",
           "AM": "トップ下", "LM": "左MF", "RM": "右MF", "LW": "左WG", "RW": "右WG", "CF": "CF",
           "LF": "FW", "RF": "FW", "SS": "FW", "SUB": "控え"}

# 表示する指標：(キー, 名前, 単位, 小数桁, 説明)
METRICS = [
    ("total_distance_full_all", "走行距離", "m", 0, "1試合で走った距離"),
    ("total_metersperminute_full_all", "1分あたり走行距離", "m", 1, "出場1分あたりの走行距離"),
    ("running_distance_full_all", "ランニング距離", "m", 0, "時速15〜20kmで走った距離"),
    ("hsr_distance_full_all", "高速走行距離", "m", 0, "時速20〜25kmで走った距離"),
    ("hsr_count_full_all", "高速走行回数", "回", 1, "時速20〜25kmで走った回数"),
    ("sprint_distance_full_all", "スプリント距離", "m", 0, "時速25km以上で走った距離"),
    ("sprint_count_full_all", "スプリント回数", "回", 1, "時速25km以上で走った回数"),
    ("hi_distance_full_all", "高強度走行距離", "m", 0, "時速20km以上で走った距離"),
    ("highaccel_count_full_all", "急加速の回数", "回", 1, "強い加速をした回数"),
    ("highdecel_count_full_all", "急減速の回数", "回", 1, "強いブレーキをかけた回数"),
    ("explacceltosprint_count_full_all", "爆発的なスプリント", "回", 2, "止まった状態から一気にスプリントした回数"),
    ("psv99", "最高速度", "km/h", 1, "試合中のトップスピード（PSV-99）"),
    ("psv99_top5", "最高速度（上位5試合平均）", "km/h", 1, "速かった5試合のトップスピードの平均"),
    ("timetosprint_top3", "スプリントまでの時間", "秒", 2, "スプリントに達するまでの時間（短いほど速い）"),
]
METRIC = {k: (name, unit, d, desc) for k, name, unit, d, desc in METRICS}
LOWER_IS_BETTER = {"timetosprint_top3"}


@lru_cache(maxsize=1)
def season():
    return json.loads((DATA / "physical_aleague_2024.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def matches():
    out = []
    folder = DATA / "tracking"
    for f in sorted(folder.glob("*.json")):
        out.append(json.loads(f.read_text(encoding="utf-8")))
    out.sort(key=lambda m: m["date"])
    return out


def players():
    return season()["players"]


def player(pid):
    return next((p for p in players() if p["id"] == pid), None)


def match(mid):
    return next((m for m in matches() if m["id"] == mid), None)


def player_matches(pid):
    key = str(pid)
    return [(m, m["players"][key]) for m in matches() if key in m["players"]]


def team_ja(name, enabled=True):
    if not enabled:
        return name or ""
    return TEAM_JA.get(name, name or "")


def fmt(key, val):
    if val is None:
        return "-"
    name, unit, d, _ = METRIC[key]
    s = f"{val:,.{d}f}" if d else f"{round(val):,}"
    return f"{s}{unit}" if unit in ("回", "秒") else f"{s} {unit}"


def percentile(p, key, same_pos=True, min_matches=3):
    """同じポジション（count_match >= 3）の中で、何%の選手より上か"""
    val = p.get(key)
    if val is None:
        return None
    pool = [q[key] for q in players()
            if q.get(key) is not None and (q.get("count_match") or 0) >= min_matches
            and (not same_pos or q["pos"] == p["pos"])]
    if len(pool) < 5:
        return None
    if key in LOWER_IS_BETTER:
        below = sum(1 for x in pool if x > val)
    else:
        below = sum(1 for x in pool if x < val)
    return round(below / len(pool) * 100)


def pos_average(pos, key, min_matches=3):
    vals = [q[key] for q in players() if q["pos"] == pos and q.get(key) is not None
            and (q.get("count_match") or 0) >= min_matches]
    return sum(vals) / len(vals) if vals else None


def age(birth):
    try:
        b = date.fromisoformat(birth)
    except (TypeError, ValueError):
        return None
    t = date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def heatmap_svg(heat, gx=16, gy=10, color="224,68,62"):
    """16×10 マスのヒートマップを、ピッチの絵の上に描いた SVG（左→右に攻める向き）"""
    w, h = 105, 68
    cw, ch = w / gx, h / gy
    cells = []
    for i, val in enumerate(heat):
        if val <= 0:
            continue
        x, y = (i % gx) * cw, (gy - 1 - i // gx) * ch
        cells.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{cw:.2f}" height="{ch:.2f}" '
                     f'fill="rgba({color},{min(val / 99, 1) * 0.85:.2f})"/>')
    line = 'stroke="rgba(255,255,255,.55)" stroke-width=".4" fill="none"'
    pitch = (f'<rect x="0" y="0" width="{w}" height="{h}" fill="#2d6a3e"/>'
             + "".join(cells)
             + f'<rect x=".2" y=".2" width="{w - .4}" height="{h - .4}" {line}/>'
             f'<line x1="{w / 2}" y1="0" x2="{w / 2}" y2="{h}" {line}/>'
             f'<circle cx="{w / 2}" cy="{h / 2}" r="9.15" {line}/>'
             f'<rect x="0" y="{h / 2 - 20.16}" width="16.5" height="40.32" {line}/>'
             f'<rect x="{w - 16.5}" y="{h / 2 - 20.16}" width="16.5" height="40.32" {line}/>'
             f'<rect x="0" y="{h / 2 - 9.16}" width="5.5" height="18.32" {line}/>'
             f'<rect x="{w - 5.5}" y="{h / 2 - 9.16}" width="5.5" height="18.32" {line}/>')
    arrow = (f'<text x="{w / 2}" y="{h - 2}" font-size="3.2" fill="rgba(255,255,255,.8)" '
             f'text-anchor="middle">攻撃方向 →</text>')
    return (f'<svg viewBox="0 0 {w} {h}" style="width:100%;border-radius:8px;display:block" '
            f'xmlns="http://www.w3.org/2000/svg">{pitch}{arrow}</svg>')
