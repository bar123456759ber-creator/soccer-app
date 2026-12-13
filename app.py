"""
サッカーデータアプリ（自分専用）

画面の移動は URL（?p=...）で行うので、ブラウザの「戻る」も使える。
  ホーム → 大会（順位表・試合・得点/アシスト） → チーム（今シーズン） → 過去シーズンの詳細
  検索   → チーム / 選手

データ:
  今シーズン        football-data.org（fd.py）
  詳細データ（過去） API-Football
  日本語名          Wikidata（ja.py）
"""

import hashlib
import html
import json
import os
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import requests
import streamlit as st

import importlib

import fd
import ja
import phys


def _fresh(mod):
    """fd.py / ja.py が更新されていたら読み込み直す
    （Streamlit は app.py しか自動で読み直さないため）"""
    mtime = os.path.getmtime(mod.__file__)
    if getattr(mod, "_loaded_mtime", None) != mtime:
        mod = importlib.reload(mod)
        mod._loaded_mtime = mtime
    return mod


fd = _fresh(fd)
ja = _fresh(ja)
phys = _fresh(phys)

API_BASE = "https://v3.football.api-sports.io"
TZ = "Asia/Tokyo"
CACHE_DIR = Path(__file__).parent / ".cache"
CACHE_DIR.mkdir(exist_ok=True)

FREE_PLAN_LATEST = 2024  # API-Football 無料プランで見られる最新シーズン
SEASON = FREE_PLAN_LATEST  # main() で URL から設定

JP_SEARCH = {
    "アーセナル": "Arsenal", "マンチェスターシティ": "Manchester City", "マンシティ": "Manchester City",
    "シティ": "Manchester City", "マンチェスターユナイテッド": "Manchester United",
    "マンユナイテッド": "Manchester United", "マンu": "Manchester United", "ユナイテッド": "Manchester United",
    "リバプール": "Liverpool", "リヴァプール": "Liverpool", "チェルシー": "Chelsea",
    "トッテナム": "Tottenham", "スパーズ": "Tottenham", "ニューカッスル": "Newcastle",
    "アストンビラ": "Aston Villa", "アストンヴィラ": "Aston Villa", "ブライトン": "Brighton",
    "ウェストハム": "West Ham", "クリスタルパレス": "Crystal Palace", "エバートン": "Everton",
    "エヴァートン": "Everton", "フラム": "Fulham", "ブレントフォード": "Brentford",
    "ボーンマス": "Bournemouth", "ノッティンガム": "Nottingham Forest", "ウルブズ": "Wolves",
    "レアルマドリード": "Real Madrid", "レアル": "Real Madrid", "バルセロナ": "Barcelona",
    "バルサ": "Barcelona", "アトレティコ": "Atletico Madrid", "アトレティコマドリード": "Atletico Madrid",
    "レアルソシエダ": "Real Sociedad", "ソシエダ": "Real Sociedad", "ビジャレアル": "Villarreal",
    "セビージャ": "Sevilla", "ベティス": "Real Betis", "マジョルカ": "Mallorca", "バレンシア": "Valencia",
    "ビルバオ": "Athletic Club", "ジローナ": "Girona",
    "バイエルン": "Bayern", "ドルトムント": "Dortmund", "レバークーゼン": "Leverkusen",
    "ライプツィヒ": "Leipzig", "フランクフルト": "Eintracht Frankfurt", "シュツットガルト": "Stuttgart",
    "シュトゥットガルト": "Stuttgart", "フライブルク": "Freiburg", "ボルシアmg": "Monchengladbach",
    "ヴォルフスブルク": "Wolfsburg", "ブレーメン": "Werder Bremen", "マインツ": "Mainz",
    "ユベントス": "Juventus", "ユヴェントス": "Juventus", "インテル": "Inter", "ミラン": "AC Milan",
    "acミラン": "AC Milan", "ナポリ": "Napoli", "ローマ": "AS Roma", "ラツィオ": "Lazio",
    "アタランタ": "Atalanta", "フィオレンティーナ": "Fiorentina", "ボローニャ": "Bologna",
    "パリサンジェルマン": "Paris Saint Germain", "psg": "Paris Saint Germain", "パリ": "Paris Saint Germain",
    "マルセイユ": "Marseille", "モナコ": "Monaco", "リヨン": "Lyon", "ランス": "Reims", "リール": "Lille",
    "アヤックス": "Ajax", "フェイエノールト": "Feyenoord", "psv": "PSV",
    "ポルト": "FC Porto", "ベンフィカ": "Benfica", "スポルティング": "Sporting CP",
    "セルティック": "Celtic", "レンジャーズ": "Rangers",
}

FINISHED = {"FT", "AET", "PEN", "AWD", "WO", "CANC", "ABD"}
STATUS_JP = {
    "TBD": "未定", "NS": "試合前", "1H": "前半", "HT": "ハーフタイム", "2H": "後半",
    "ET": "延長", "BT": "延長前", "P": "PK戦", "SUSP": "中断", "INT": "中断",
    "FT": "試合終了", "AET": "延長終了", "PEN": "PK終了", "PST": "延期",
    "CANC": "中止", "ABD": "中止", "AWD": "没収試合", "WO": "不戦勝", "LIVE": "試合中",
}
STAT_JP = {
    "Ball Possession": "ポゼッション", "expected_goals": "xG（ゴール期待値）",
    "Total Shots": "シュート", "Shots on Goal": "枠内シュート", "Shots off Goal": "枠外シュート",
    "Blocked Shots": "ブロックされたシュート", "Shots insidebox": "PA内シュート",
    "Shots outsidebox": "PA外シュート", "Total passes": "パス", "Passes accurate": "パス成功",
    "Passes %": "パス成功率", "Corner Kicks": "コーナーキック", "Offsides": "オフサイド",
    "Fouls": "ファウル", "Yellow Cards": "イエローカード", "Red Cards": "レッドカード",
    "Goalkeeper Saves": "セーブ", "goals_prevented": "防いだ失点",
}
POS_JP = {"G": "GK", "D": "DF", "M": "MF", "F": "FW",
          "Goalkeeper": "GK", "Defender": "DF", "Midfielder": "MF", "Attacker": "FW"}
POS_ORDER = ["Goalkeeper", "Defender", "Midfielder", "Attacker"]
POS_TITLE = {"Goalkeeper": "ゴールキーパー", "Defender": "ディフェンダー",
             "Midfielder": "ミッドフィルダー", "Attacker": "フォワード",
             "GK": "ゴールキーパー", "DF": "ディフェンダー", "MF": "ミッドフィルダー", "FW": "フォワード"}
WEEKDAY = "月火水木金土日"

CSS = """
<style>
.block-container{padding-top:2.2rem;padding-bottom:4rem;max-width:760px}
a.lk,a.il{color:inherit!important;text-decoration:none!important}
a.lk{display:block}
.card{border:1px solid rgba(128,128,128,.25);border-radius:12px;padding:9px 12px;margin:6px 0;background:rgba(128,128,128,.06)}
a.lk:active .card,a.lk:hover .card{background:rgba(128,128,128,.16)}
.sub{font-size:.74rem;opacity:.65;line-height:1.4}
.mc{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center;gap:8px}
.mc-t{display:flex;align-items:center;gap:6px;font-weight:600;font-size:.88rem;min-width:0;line-height:1.25}
.mc-t.r{justify-content:flex-end;text-align:right}
.mc-s{font-weight:800;font-size:1.05rem;white-space:nowrap;text-align:center;min-width:3.4rem}
.hd{display:flex;align-items:center;gap:12px;margin:4px 0 6px}
.hd .t{font-size:1.45rem;font-weight:800;line-height:1.2}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:6px 0}
.grid2 .card{margin:0;height:100%}
.gi{display:flex;align-items:center;gap:8px;font-weight:600;font-size:.88rem;line-height:1.25}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:8px;margin:6px 0 10px}
.tile{border:1px solid rgba(128,128,128,.25);border-radius:10px;padding:7px 10px;background:rgba(128,128,128,.06)}
.tile .v{font-size:1.2rem;font-weight:800;line-height:1.25}
.tile .l{font-size:.7rem;opacity:.7}
table.tb{width:100%;border-collapse:collapse;font-size:.84rem}
table.tb th{font-size:.68rem;opacity:.65;font-weight:600;text-align:center;padding:4px 2px;border-bottom:1px solid rgba(128,128,128,.3)}
table.tb td{padding:6px 2px;border-bottom:1px solid rgba(128,128,128,.15);text-align:center;vertical-align:middle}
table.tb td.l,table.tb th.l{text-align:left}
table.tb td.b{font-weight:800}
.tn{display:flex;align-items:center;gap:6px;font-weight:600}
.q1{box-shadow:inset 3px 0 0 #3b82f6}.q2{box-shadow:inset 3px 0 0 #f59e0b}.q3{box-shadow:inset 3px 0 0 #e0443e}
.fm{display:inline-block;width:22px;height:22px;line-height:22px;border-radius:6px;text-align:center;font-size:.7rem;font-weight:700;color:#fff;margin-right:3px}
.fw{background:#2e9e5b}.fdw{background:#8a8a8a}.fl{background:#d64545}
.sec{font-weight:800;font-size:1rem;margin:16px 0 4px}
.nav{display:flex;gap:8px;margin-bottom:8px}
.nav a{flex:1;text-align:center;border:1px solid rgba(128,128,128,.3);border-radius:10px;padding:7px 4px;font-size:.82rem;color:inherit!important;text-decoration:none!important}
.bar{margin:8px 0}
.bar .lb{display:flex;justify-content:space-between;font-size:.82rem}
.bar .lb span:nth-child(2){font-size:.72rem;opacity:.7}
.bt{height:7px;border-radius:4px;display:flex;overflow:hidden;gap:2px;margin-top:2px}
.bh{background:#e0443e;border-radius:4px}.ba{background:#3b82f6;border-radius:4px}
.ev{display:flex;gap:8px;align-items:center;padding:6px 0;border-bottom:1px solid rgba(128,128,128,.12);font-size:.86rem}
.ev .m{width:3.3rem;font-weight:700;opacity:.8;flex:none}
.dot{width:8px;height:8px;border-radius:50%;flex:none}
.pl{display:flex;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid rgba(128,128,128,.12);font-size:.88rem}
.pl .nm{flex:1;min-width:0;font-weight:600}
.pl .st{font-size:.74rem;opacity:.7;white-space:nowrap}
.num{width:1.7rem;text-align:center;opacity:.6;font-size:.78rem;flex:none}
img.cr{object-fit:contain;flex:none}
img.ph{border-radius:50%;object-fit:cover;flex:none;background:rgba(128,128,128,.2)}
.empty{opacity:.7;font-size:.85rem;padding:8px 0}
</style>
"""


class ApiError(Exception):
    pass


# ---------------------------------------------------------- API-Football ----

def api_raw(endpoint, params, ttl):
    raw = endpoint + json.dumps(params, sort_keys=True)
    path = CACHE_DIR / (hashlib.md5(raw.encode()).hexdigest() + ".json")
    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        limit = ttl(cached["response"]) if callable(ttl) else ttl
        if limit is None or time.time() - cached["saved_at"] < limit:
            return cached
    r = requests.get(f"{API_BASE}/{endpoint}", params=params, timeout=20,
                     headers={"x-apisports-key": st.session_state.get("api_key", "")})
    r.raise_for_status()
    remaining = r.headers.get("x-ratelimit-requests-remaining")
    if remaining is not None:
        st.session_state["remaining"] = remaining
    data = r.json()
    if data.get("errors"):
        raise ApiError(data["errors"])
    saved = {"saved_at": time.time(), "response": data["response"], "paging": data.get("paging")}
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    return saved


def api_get(endpoint, params, ttl):
    return api_raw(endpoint, params, ttl)["response"]


def past_ttl(season, live_ttl):
    now = datetime.now()
    current = now.year if now.month >= 7 else now.year - 1
    return None if season < current else live_ttl


def is_finished(resp):
    try:
        return resp[0]["fixture"]["status"]["short"] in FINISHED
    except (IndexError, KeyError, TypeError):
        return False


def af_search_teams(q):
    return api_get("teams", {"search": q}, ttl=7 * 24 * 3600)


def af_search_players(q):
    return api_get("players/profiles", {"search": q}, ttl=7 * 24 * 3600)


def af_league_teams(league, season):
    return api_get("teams", {"league": league, "season": season}, ttl=past_ttl(season, 7 * 24 * 3600))


def af_team(team_id):
    res = api_get("teams", {"id": team_id}, ttl=7 * 24 * 3600)
    return res[0] if res else None


def af_season_players(team_id, season):
    out, page = [], 1
    while True:
        data = api_raw("players", {"team": team_id, "season": season, "page": page},
                       ttl=past_ttl(season, 12 * 3600))
        out += data["response"]
        total = (data.get("paging") or {}).get("total") or 1
        if page >= total or page >= 5:
            break
        page += 1
    return out


def af_team_fixtures(team_id, season):
    return api_get("fixtures", {"team": team_id, "season": season, "timezone": TZ},
                   ttl=past_ttl(season, 1800))


def af_match(fid):
    return api_get("fixtures", {"id": fid, "timezone": TZ}, ttl=lambda r: None if is_finished(r) else 60)


def af_player(pid, season):
    res = api_get("players", {"id": pid, "season": season}, ttl=past_ttl(season, 12 * 3600))
    return res[0] if res else None


# --------------------------------------------------------------- 表示部品 ----

def esc(x):
    return html.escape(str(x if x is not None else ""))


def url(**kw):
    params = {k: str(v) for k, v in kw.items() if v is not None and v != ""}
    params.setdefault("s", str(SEASON))
    if not ja.ENABLED:
        params["ja"] = "0"
    return "?" + urlencode(params)


def a(href, inner, cls="lk"):
    return f'<a class="{cls}" href="{esc(href)}" target="_self">{inner}</a>'


def img(src, size=22, cls="cr"):
    if not src:
        return f'<span style="width:{size}px;display:inline-block"></span>'
    return f'<img class="{cls}" src="{esc(src)}" width="{size}" height="{size}" loading="lazy">'


def md(s):
    st.markdown(s, unsafe_allow_html=True)


def nav(back=None, back_label="戻る"):
    items = []
    if back:
        items.append(f'<a href="{esc(back)}" target="_self">← {esc(back_label)}</a>')
    items.append(f'<a href="{esc(url())}" target="_self">🏠 ホーム</a>')
    items.append(f'<a href="{esc(url(p="search"))}" target="_self">🔍 検索</a>')
    md(f'<div class="nav">{"".join(items)}</div>')


def header(logo, title, sub="", size=56, photo=False):
    md(f'<div class="hd">{img(logo, size, "ph" if photo else "cr")}'
       f'<div><div class="t">{esc(title)}</div><div class="sub">{sub}</div></div></div>')


def tiles(items):
    md('<div class="tiles">' + "".join(
        f'<div class="tile"><div class="v">{esc(v)}</div><div class="l">{esc(l)}</div></div>'
        for l, v in items) + "</div>")


def sec(title):
    md(f'<div class="sec">{esc(title)}</div>')


def empty(text):
    md(f'<div class="empty">{esc(text)}</div>')


def match_card(home, hcrest, away, acrest, score, top="", bottom="", href=None):
    inner = (f'<div class="card">' + (f'<div class="sub">{top}</div>' if top else "") +
             f'<div class="mc"><div class="mc-t r">{esc(home)}{img(hcrest)}</div>'
             f'<div class="mc-s">{esc(score)}</div>'
             f'<div class="mc-t">{img(acrest)}{esc(away)}</div></div>' +
             (f'<div class="sub" style="text-align:center">{bottom}</div>' if bottom else "") + "</div>")
    return a(href, inner) if href else inner


def form_badges(seq):
    out = []
    for r in seq:
        cls, txt = {"W": ("fw", "勝"), "D": ("fdw", "分"), "L": ("fl", "敗")}.get(r, (None, None))
        if cls:
            out.append(f'<span class="fm {cls}">{txt}</span>')
    return "".join(out)


def bar(label, hv, av):
    def n(x):
        try:
            return float(str(x).replace("%", "") or 0)
        except ValueError:
            return 0.0
    h, w = n(hv), n(av)
    tot = h + w
    hp = 50 if tot == 0 else h / tot * 100
    return (f'<div class="bar"><div class="lb"><b>{esc(hv)}</b><span>{esc(label)}</span><b>{esc(av)}</b></div>'
            f'<div class="bt"><div class="bh" style="width:{hp:.0f}%"></div>'
            f'<div class="ba" style="width:{100 - hp:.0f}%"></div></div></div>')


# ------------------------------------------------------------- 小さな関数 ----

def v(x, default="-"):
    return default if x is None or x == "" else x


def num(x):
    try:
        return int(x or 0)
    except (TypeError, ValueError):
        return 0


def season_label(y):
    return f"{y}/{str(y + 1)[-2:]}"


def full_name(p):
    return f"{p.get('firstname') or ''} {p.get('lastname') or ''}".strip()


def fmt_dt(d, with_year=False):
    if not d:
        return ""
    y = f"{d.year}年" if with_year else ""
    return f"{y}{d.month}月{d.day}日（{WEEKDAY[d.weekday()]}）{d:%H:%M}"


def af_dt(iso):
    try:
        return datetime.fromisoformat(iso)
    except (ValueError, TypeError):
        return None


def af_score(m):
    gh, ga = m["goals"]["home"], m["goals"]["away"]
    if gh is None:
        return "vs"
    s = f"{gh} - {ga}"
    pen = (m.get("score") or {}).get("penalty") or {}
    if pen.get("home") is not None:
        s += f" (PK{pen['home']}-{pen['away']})"
    return s


def fd_token():
    try:
        return st.secrets.get("FOOTBALL_DATA_KEY", "") or os.environ.get("FOOTBALL_DATA_KEY", "")
    except Exception:
        return os.environ.get("FOOTBALL_DATA_KEY", "")


def fd_team_name(t):
    t = t or {}
    if ja.ENABLED:
        for n in (t.get("shortName"), t.get("name")):
            if n and n in ja.TEAM_JA:
                return ja.TEAM_JA[n]
    return ja.team(t.get("name") or t.get("shortName") or "")


def comp_name(code):
    for k, c in fd.COMPS.items():
        if c == code:
            return k
    return code


def fd_match_html(m, team_link_comp=None, top_extra=""):
    d = fd.jst(m.get("utcDate"))
    status = fd.STATUS_JA.get(m.get("status"), m.get("status") or "")
    top = esc(" ".join(x for x in (fmt_dt(d), top_extra, status) if x))
    refs = [r.get("name") for r in m.get("referees") or [] if r.get("type") == "REFEREE"]
    bottom = " ".join(x for x in (esc(fd.half(m)), f"主審 {esc(ja.referee(refs[0]))}" if refs else "") if x)
    return match_card(fd_team_name(m["homeTeam"]), m["homeTeam"].get("crest"),
                      fd_team_name(m["awayTeam"]), m["awayTeam"].get("crest"),
                      fd.score(m), top, bottom)


def prefetch_fd_teams(ms):
    ja.prefetch(fd_team_name, [(m[s],) for m in ms for s in ("homeTeam", "awayTeam")])


# ------------------------------------------------------------------ ホーム ----

def page_home():
    st.markdown("## ⚽ サッカーデータ")
    search_box()

    sec("大会")
    cards = []
    for name, code in fd.COMPS.items():
        cards.append(a(url(p="comp", c=code),
                       f'<div class="card"><div class="gi">{img(fd.emblem(code), 26)}{esc(name)}</div></div>'))
    md('<div class="grid2">' + "".join(cards) + "</div>")
    md(a(url(p="phys"), '<div class="card"><div class="gi">🏃 フィジカルデータ（走行距離・スプリント・最高速度・ヒートマップ）›</div></div>'))

    token = fd_token()
    if not token:
        empty("今シーズンのデータを見るには、football-data.org のキーの設定が必要です。")
        return
    sec("今週の試合")
    try:
        data = fd.week_matches(token)
    except fd.FdError as e:
        empty(str(e))
        return
    ms = sorted(data.get("matches") or [], key=lambda m: m.get("utcDate") or "")
    if not ms:
        empty("この前後の日程に試合はありません。")
        return
    prefetch_fd_teams(ms)
    by_comp = {}
    for m in ms:
        by_comp.setdefault((m.get("competition") or {}).get("code"), []).append(m)
    for code in list(fd.COMPS.values()) + [c for c in by_comp if c not in fd.COMPS.values()]:
        if code not in by_comp:
            continue
        md(f'<div class="sub" style="margin-top:10px">{a(url(p="comp", c=code), f"<b>{esc(comp_name(code))}</b> ›", "il")}</div>')
        md("".join(fd_match_html(m, top_extra=fd.stage_label(m)) for m in by_comp[code]))


def search_box(default=""):
    with st.form("search", border=False):
        c1, c2 = st.columns([4, 1])
        q = c1.text_input("検索", value=default, placeholder="チーム名・選手名（例：アーセナル、サカ）",
                          label_visibility="collapsed")
        go = c2.form_submit_button("検索", use_container_width=True)
    if go and q.strip():
        st.query_params.from_dict({"p": "search", "q": q.strip(), "s": str(SEASON),
                                   **({} if ja.ENABLED else {"ja": "0"})})
        st.rerun()


# ------------------------------------------------------------------ 検索 ----

def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def page_search(q):
    nav()
    st.markdown("### 🔍 検索")
    search_box(q)
    if not q:
        empty("チーム名や選手名を入れて検索してください。日本語でも英語でも探せます。")
        return

    key = q.replace("・", "").replace(" ", "").replace("　", "").lower()
    if q.isascii():
        team_qs, player_qs = [q], [q]
    else:
        team_qs = [JP_SEARCH[key]] if key in JP_SEARCH else (
            ja.wikidata_search_en(q, "team", 2) or [x for x in [ja.wikidata_en(q, "team")] if x])
        player_qs = ja.wikidata_search_en(q, "player", 3) or [x for x in [ja.wikidata_en(q, "player")] if x]

    # チーム
    sec("チーム")
    teams, seen = [], set()
    for tq in team_qs:
        words = [w for w in strip_accents(tq).replace(".", " ").split()
                 if w.upper() not in ("FC", "CF", "AC", "SC", "AFC", "SSC", "AS", "CD", "SL", "SK")]
        cleaned = "".join(c for c in " ".join(words) if c.isalnum() or c == " ").strip()
        if len(cleaned) < 3:
            continue
        try:
            for t in af_search_teams(cleaned):
                if t["team"]["id"] not in seen:
                    seen.add(t["team"]["id"])
                    teams.append(t)
        except ApiError as e:
            empty(f"チームを検索できませんでした：{e.args[0]}")
            break
    teams = teams[:12]
    if teams:
        ja.prefetch(ja.team, [(t["team"]["name"],) for t in teams])
        md("".join(a(url(p="team", id=t["team"]["id"]),
                     f'<div class="card"><div class="gi">{img(t["team"].get("logo"), 26)}'
                     f'{esc(ja.team(t["team"]["name"]))}<span class="sub">　{esc(ja.country(t["team"].get("country")))}</span>'
                     f'</div></div>') for t in teams))
    else:
        empty("見つかりませんでした。")

    # 選手
    sec("選手")
    players, seen = [], set()
    words = [strip_accents(w).lower() for pq in player_qs for w in pq.split()]
    for pq in player_qs:
        last = "".join(c for c in strip_accents(pq.split()[-1]) if c.isalnum())
        if len(last) < 3:
            continue
        try:
            res = af_search_players(last)
        except ApiError as e:
            empty(f"選手を検索できませんでした：{e.args[0]}")
            break
        for r in res:
            if r["player"]["id"] not in seen:
                seen.add(r["player"]["id"])
                players.append(r["player"])

    def score(p):
        n = strip_accents(f"{p.get('name')} {full_name(p)}").lower()
        return sum(w in n for w in words)
    players = sorted(players, key=lambda p: -score(p))[:15]
    if players:
        ja.prefetch(ja.player, [(p["id"], p["name"], full_name(p)) for p in players])
        rows = []
        for p in players:
            sub = " ".join(x for x in (ja.country(p.get("nationality")),
                                        f"{p['age']}歳" if p.get("age") else "",
                                        POS_JP.get(p.get("position"), "")) if x)
            rows.append(a(url(p="player", id=p["id"]),
                          f'<div class="pl">{img(p.get("photo"), 36, "ph")}'
                          f'<div class="nm">{esc(ja.player(p["id"], p["name"], full_name(p)))}'
                          f'<div class="sub">{esc(p["name"])}　{esc(sub)}</div></div></div>'))
        md("".join(rows))
    else:
        empty("見つかりませんでした。英語の名字（例：Saka）でも試してみてください。")


# ---------------------------------------------------------- 大会（今シーズン） ----

def page_comp(code):
    nav()
    token = fd_token()
    data = fd.standings(code, token)
    comp = data.get("competition") or {}
    season = data.get("season") or {}
    sy = (season.get("startDate") or "")[:4]
    header(comp.get("emblem") or fd.emblem(code), comp_name(code),
           f"{esc(sy)}/{esc((season.get('endDate') or '')[2:4])} シーズン　第{esc(v(season.get('currentMatchday')))}節まで")

    t1, t2, t3, t4 = st.tabs(["順位表", "試合", "得点王", "アシスト"])
    with t1:
        render_standings(data, code)
        if code in fd.AF_LEAGUE:
            md(a(url(p="league", l=fd.AF_LEAGUE[code]),
                 f'<div class="card"><div class="gi">📊 過去シーズンの選手の詳細データ（{season_label(SEASON)}）›</div></div>'))
    with t2:
        render_comp_matches(code, token)
    with t3:
        render_scorers(code, token, "goals")
    with t4:
        render_scorers(code, token, "assists")


def render_standings(data, code):
    tables = [s for s in data.get("standings") or [] if s.get("type") == "TOTAL"]
    rows_all = [r for s in tables for r in s.get("table") or []]
    if not rows_all:
        empty("順位表のデータがありません。")
        return
    ja.prefetch(fd_team_name, [(r["team"],) for r in rows_all])
    n = len(rows_all) if len(tables) == 1 else 0
    for s in tables:
        if s.get("group"):
            md(f'<div class="sec">{esc(s["group"].replace("GROUP_", "グループ"))}</div>')
        body = []
        for r in s.get("table") or []:
            pos = r["position"]
            q = "q1" if pos <= 4 else ("q3" if n and pos > n - 3 else "")
            team_html = a(url(p="fdteam", id=r["team"]["id"], c=code),
                          f'<span class="tn">{img(r["team"].get("crest"), 20)}{esc(fd_team_name(r["team"]))}</span>', "il")
            body.append(f'<tr class="{q}"><td>{pos}</td><td class="l">{team_html}</td>'
                        f'<td>{r["playedGames"]}</td><td>{r["won"]}-{r["draw"]}-{r["lost"]}</td>'
                        f'<td>{r["goalDifference"]:+d}</td><td class="b">{r["points"]}</td></tr>')
        md('<table class="tb"><tr><th></th><th class="l">チーム</th><th>試合</th><th>勝-分-敗</th>'
           '<th>得失</th><th>勝点</th></tr>' + "".join(body) + "</table>")
    md('<div class="sub" style="margin-top:6px">チーム名をタップすると、そのチームのページを開きます。</div>')


def render_comp_matches(code, token):
    data = fd.matches(code, token)
    ms = data.get("matches") or []
    if not ms:
        empty("試合データがありません。")
        return
    labels = []
    for m in ms:
        lb = fd.stage_label(m)
        if lb not in labels:
            labels.append(lb)
    done = [fd.stage_label(m) for m in ms if m.get("status") == "FINISHED"]
    idx = labels.index(done[-1]) if done and done[-1] in labels else 0
    sel = st.selectbox("節", labels, index=idx, key=f"md_{code}", label_visibility="collapsed")
    chosen = sorted([m for m in ms if fd.stage_label(m) == sel], key=lambda m: m.get("utcDate") or "")
    prefetch_fd_teams(chosen)
    md("".join(fd_match_html(m) for m in chosen))


def render_scorers(code, token, by):
    data = fd.scorers(code, token)
    sc = data.get("scorers") or []
    if not sc:
        empty("データがまだありません。")
        return
    sc = sorted(sc, key=lambda s: (-num(s.get(by)), -num(s.get("goals" if by == "assists" else "assists"))))
    ja.prefetch(ja.player, [(None, s["player"]["name"]) for s in sc])
    ja.prefetch(fd_team_name, [(s["team"],) for s in sc])
    body = []
    for i, s in enumerate(sc, 1):
        team = s["team"]
        body.append(f'<tr><td>{i}</td><td class="l"><b>{esc(ja.player(None, s["player"]["name"]))}</b>'
                    f'<div class="sub"><span class="tn">{img(team.get("crest"), 14)}{esc(fd_team_name(team))}</span></div></td>'
                    f'<td class="b">{num(s.get(by))}</td><td>{num(s.get("goals" if by == "assists" else "assists"))}</td>'
                    f'<td>{num(s.get("playedMatches"))}</td></tr>')
    first, second = ("ゴール", "アシスト") if by == "goals" else ("アシスト", "ゴール")
    md(f'<table class="tb"><tr><th></th><th class="l">選手</th><th>{first}</th><th>{second}</th><th>試合</th></tr>'
       + "".join(body) + "</table>")
    md('<div class="sub" style="margin-top:6px">無料プランでは上位20人までです。</div>')


# ------------------------------------------------------- チーム（今シーズン） ----

def page_fdteam(team_id, code):
    nav(url(p="comp", c=code) if code else None, comp_name(code) if code else "戻る")
    token = fd_token()
    info = fd.team(team_id, token)
    area = (info.get("area") or {}).get("name")
    coach = (info.get("coach") or {}).get("name")
    sub = "　".join(x for x in (esc(ja.country(area)), f"創立 {esc(info['founded'])}年" if info.get("founded") else "",
                                f"監督 {esc(ja.coach(coach))}" if coach else "") if x)
    if info.get("venue"):
        sub += f"<br>🏟 {esc(ja.venue(info['venue']))}"
    header(info.get("crest"), fd_team_name(info), sub, 60)

    now = datetime.now()
    season = now.year if now.month >= 7 else now.year - 1
    ms = (fd.team_matches(team_id, season, token).get("matches") or [])
    played = [m for m in ms if m.get("status") == "FINISHED"]
    upcoming = [m for m in ms if m.get("status") in ("SCHEDULED", "TIMED", "IN_PLAY", "PAUSED", "LIVE")]

    # 順位と成績
    row = None
    if code:
        try:
            for s in fd.standings(code, token).get("standings") or []:
                if s.get("type") == "TOTAL":
                    row = next((r for r in s.get("table") or [] if r["team"]["id"] == team_id), row)
        except fd.FdError:
            pass
    def result(m):
        w = (m.get("score") or {}).get("winner")
        if w == "DRAW":
            return "D"
        home = m["homeTeam"]["id"] == team_id
        return "W" if (w == "HOME_TEAM") == home else "L"
    if row:
        sec(f"{comp_name(code)}の成績")
        tiles([("順位", f"{row['position']}位"), ("勝点", row["points"]), ("試合", row["playedGames"]),
               ("勝-分-敗", f"{row['won']}-{row['draw']}-{row['lost']}"),
               ("得点", row["goalsFor"]), ("失点", row["goalsAgainst"])])
    if played:
        last5 = [result(m) for m in played[-5:]]
        md(f'<div class="sub">直近5試合（全大会）</div><div style="margin:4px 0 8px">{form_badges(last5)}</div>')

    prefetch_fd_teams(upcoming[:3] + played[-10:])
    ja.prefetch(ja.league, [((m.get("competition") or {}).get("name"),) for m in ms])
    if upcoming:
        sec("次の試合")
        md("".join(fd_match_html(m, top_extra=f"{ja.league((m.get('competition') or {}).get('name'))} {fd.stage_label(m)}")
                   for m in upcoming[:3]))
    sec("最近の試合")
    if played:
        md("".join(fd_match_html(m, top_extra=f"{ja.league((m.get('competition') or {}).get('name'))} {fd.stage_label(m)}")
                   for m in reversed(played[-10:])))
    else:
        empty("今シーズンの試合はまだありません。")

    squad = info.get("squad") or []
    if squad:
        sec("選手")
        ja.prefetch(ja.player, [(None, p.get("name")) for p in squad])
        groups = {}
        for p in squad:
            groups.setdefault(fd.pos_group(p.get("position")), []).append(p)
        for g in ["GK", "DF", "MF", "FW", "その他"]:
            if g not in groups:
                continue
            md(f'<div class="sub" style="margin-top:8px"><b>{esc(POS_TITLE.get(g, g))}</b></div>')
            rows = []
            for p in groups[g]:
                age = ""
                if p.get("dateOfBirth"):
                    b = datetime.fromisoformat(p["dateOfBirth"][:10])
                    age = f"{now.year - b.year - ((now.month, now.day) < (b.month, b.day))}歳"
                rows.append(f'<div class="pl"><div class="nm">{esc(ja.player(None, p.get("name")))}</div>'
                            f'<div class="st">{esc(age)}　{esc(ja.country(p.get("nationality")))}</div></div>')
            md("".join(rows))

    q = info.get("shortName") or info.get("name") or ""
    sec("もっと詳しく")
    md(a(url(p="search", q=q),
         f'<div class="card"><div class="gi">📊 選手ごとの詳細データ（{season_label(SEASON)}）を見る ›</div></div>'))


# ------------------------------------------------------- 詳細データ（過去） ----

def page_league(league_id):
    nav()
    teams = af_league_teams(league_id, SEASON)
    lname = next((k for k, c in fd.COMPS.items() if fd.AF_LEAGUE.get(c) == league_id), "リーグ")
    header(f"https://media.api-sports.io/football/leagues/{league_id}.png", lname,
           f"{season_label(SEASON)} シーズン　チームを選んでください", 48)
    ja.prefetch(ja.team, [(t["team"]["name"],) for t in teams])
    teams = sorted(teams, key=lambda t: ja.team(t["team"]["name"]))
    md('<div class="grid2">' + "".join(
        a(url(p="team", id=t["team"]["id"]),
          f'<div class="card"><div class="gi">{img(t["team"].get("logo"), 26)}{esc(ja.team(t["team"]["name"]))}</div></div>')
        for t in teams) + "</div>")


def page_team(team_id):
    nav()
    info = af_team(team_id)
    if not info:
        empty("チームが見つかりません。")
        return
    tm, venue = info["team"], info.get("venue") or {}
    sub = "　".join(x for x in (esc(ja.country(tm.get("country"))),
                                f"創立 {esc(tm['founded'])}年" if tm.get("founded") else "") if x)
    if venue.get("name"):
        cap = f"（{venue['capacity']:,}人）" if venue.get("capacity") else ""
        sub += f"<br>🏟 {esc(ja.venue(venue['name']))}{esc(cap)}"
    header(tm.get("logo"), ja.team(tm["name"]), sub, 60)
    md(f'<div class="sub">{season_label(SEASON)} シーズンの詳細データ（シーズンは左上の「>>」で変更）</div>')

    t1, t2 = st.tabs(["選手", "試合"])
    with t1:
        plist = af_season_players(team_id, SEASON)
        ja.prefetch(ja.player, [(p["player"]["id"], p["player"]["name"], full_name(p["player"])) for p in plist])
        rows = []
        for p in plist:
            stats = [s for s in p.get("statistics") or [] if (s.get("team") or {}).get("id") == team_id]
            if not stats:
                continue
            pos = next((s["games"].get("position") for s in stats if s["games"].get("position")), None)
            ratings = [float(s["games"]["rating"]) for s in stats if s["games"].get("rating")]
            rows.append({"p": p["player"], "pos": pos,
                         "apps": sum(num(s["games"].get("appearences")) for s in stats),
                         "mins": sum(num(s["games"].get("minutes")) for s in stats),
                         "g": sum(num(s["goals"].get("total")) for s in stats),
                         "a": sum(num(s["goals"].get("assists")) for s in stats),
                         "r": max(ratings) if ratings else None})
        rows = [r for r in rows if r["apps"] > 0]
        if not rows:
            empty("このシーズンの選手データがありません。")
        for pos in POS_ORDER + [None]:
            members = sorted([r for r in rows if r["pos"] == pos], key=lambda r: -r["mins"])
            if not members:
                continue
            md(f'<div class="sub" style="margin-top:10px"><b>{esc(POS_TITLE.get(pos, "その他"))}</b></div>')
            md("".join(a(url(p="player", id=r["p"]["id"], t=team_id),
                         f'<div class="pl">{img(r["p"].get("photo"), 34, "ph")}'
                         f'<div class="nm">{esc(ja.player(r["p"]["id"], r["p"]["name"], full_name(r["p"])))}</div>'
                         f'<div class="st">{r["apps"]}試合 {r["g"]}G {r["a"]}A'
                         + (f' ★{r["r"]:.1f}' if r["r"] else "") + "</div></div>")
                       for r in members))
        md('<div class="sub" style="margin-top:6px">★は評価点（10点満点）です。</div>')

    with t2:
        fixtures = af_team_fixtures(team_id, SEASON)
        played = sorted([f for f in fixtures if f["fixture"]["status"]["short"] in FINISHED],
                        key=lambda f: f["fixture"]["timestamp"], reverse=True)
        if played:
            def res(f):
                h = f["teams"]["home"]["id"] == team_id
                me, op = (f["goals"]["home"], f["goals"]["away"]) if h else (f["goals"]["away"], f["goals"]["home"])
                return "D" if me == op else ("W" if (me or 0) > (op or 0) else "L")
            rs = [res(f) for f in played]
            tiles([("試合", len(rs)), ("勝ち", rs.count("W")), ("引き分け", rs.count("D")), ("負け", rs.count("L"))])
        ja.prefetch(ja.team, [(f["teams"][s]["name"],) for f in played for s in ("home", "away")])
        ja.prefetch(ja.league, [(f["league"]["name"],) for f in played])
        md("".join(match_card(ja.team(f["teams"]["home"]["name"]), f["teams"]["home"].get("logo"),
                              ja.team(f["teams"]["away"]["name"]), f["teams"]["away"].get("logo"),
                              af_score(f),
                              esc(f"{fmt_dt(af_dt(f['fixture']['date']), True)}　{ja.league(f['league']['name'])} "
                                  f"{ja.round_name(f['league'].get('round'))}"),
                              href=url(p="match", id=f["fixture"]["id"]))
                   for f in played))
        if not played:
            empty("このシーズンの試合データがありません。")


def page_player(pid, team_id=None):
    nav(url(p="team", id=team_id) if team_id else None, "チーム")
    data = af_player(pid, SEASON)
    if not data:
        empty(f"{season_label(SEASON)} シーズンのデータがありません。左上の「>>」からシーズンを変えてみてください。")
        return
    p = data["player"]
    stats = [s for s in data.get("statistics") or [] if num((s.get("games") or {}).get("minutes")) > 0]
    ja.prefetch(ja.team, [(s["team"]["name"],) for s in stats])
    ja.prefetch(ja.league, [(s["league"]["name"],) for s in stats])
    birth = (p.get("birth") or {}).get("date")
    bd = af_dt(birth) if birth else None
    sub = (f"{esc(p['name'])}<br>{esc(ja.country(p.get('nationality')))}　{esc(v(p.get('age')))}歳"
           + (f"（{bd.year}年{bd.month}月{bd.day}日生まれ）" if bd else "")
           + f"<br>身長 {esc((p.get('height') or '-').replace(' ', ''))}　体重 {esc((p.get('weight') or '-').replace(' ', ''))}")
    header(p.get("photo"), ja.player(p["id"], p["name"], full_name(p)), sub, 76, photo=True)

    section = st.radio("表示", ["今季の成績", "シーズン比較", "移籍・タイトル", "ケガ・欠場"],
                       horizontal=True, label_visibility="collapsed", key=f"psec_{pid}")
    if section == "シーズン比較":
        render_player_seasons(pid)
        return
    if section == "移籍・タイトル":
        render_player_career(pid)
        return
    if section == "ケガ・欠場":
        render_player_sidelined(pid)
        return

    if not stats:
        empty(f"{season_label(SEASON)} シーズンは出場記録がありません。")
        return

    # 大会ごとの一覧
    sec(f"{season_label(SEASON)} シーズン　大会ごとの成績")
    body = []
    for s in stats:
        g = s["games"]
        r = g.get("rating")
        body.append(f'<tr><td class="l"><b>{esc(ja.league(s["league"]["name"]))}</b>'
                    f'<div class="sub"><span class="tn">{img(s["team"].get("logo"), 14)}{esc(ja.team(s["team"]["name"]))}</span></div></td>'
                    f'<td>{num(g.get("appearences"))}</td><td>{num(g.get("minutes")):,}</td><td>{num(s["goals"].get("total"))}</td>'
                    f'<td>{num(s["goals"].get("assists"))}</td><td class="b">{f"{float(r):.2f}" if r else "-"}</td></tr>')
    md('<table class="tb"><tr><th class="l">大会</th><th>試合</th><th>分</th><th>G</th><th>A</th><th>評価点</th></tr>'
       + "".join(body) + "</table>")

    # 詳しく見る対象（全大会の合計 or 大会ひとつ）
    options = ["全大会の合計"] + [f"{ja.league(s['league']['name'])}（{ja.team(s['team']['name'])}）" for s in stats]
    sec("詳しいデータ")
    idx = st.selectbox("大会", range(len(options)), format_func=lambda i: options[i],
                       label_visibility="collapsed", key=f"pcomp_{pid}")
    s = combine_stats(stats) if idx == 0 else stats[idx - 1]
    render_player_detail(pid, s, None if idx == 0 else stats[idx - 1]["league"])


def combine_stats(stats):
    """大会ごとの成績を合計する（評価点・パス成功率は出場時間で重みづけ平均）"""
    out = {}
    for s in stats:
        for grp, vals in s.items():
            if not isinstance(vals, dict) or grp in ("team", "league"):
                continue
            o = out.setdefault(grp, {})
            for k, x in vals.items():
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    o[k] = (o.get(k) or 0) + x
    mins = [num(s["games"].get("minutes")) for s in stats]
    def wavg(getter):
        pairs = [(float(getter(s)), m) for s, m in zip(stats, mins) if getter(s) not in (None, "")]
        tot = sum(m for _, m in pairs)
        return (sum(x * m for x, m in pairs) / tot) if tot else None
    out.setdefault("games", {})["rating"] = wavg(lambda s: s["games"].get("rating"))
    out["games"]["position"] = next((s["games"].get("position") for s in stats if s["games"].get("position")), None)
    acc = wavg(lambda s: (s.get("passes") or {}).get("accuracy"))
    out.setdefault("passes", {})["accuracy"] = round(acc) if acc is not None else None
    return out


def pct(a_, b_):
    return f"{a_ / b_ * 100:.0f}%" if b_ else "-"


def render_player_detail(pid, s, league):
    g, gl, sh, ps = s.get("games") or {}, s.get("goals") or {}, s.get("shots") or {}, s.get("passes") or {}
    tk, du, dr = s.get("tackles") or {}, s.get("duels") or {}, s.get("dribbles") or {}
    fo, ca, pn = s.get("fouls") or {}, s.get("cards") or {}, s.get("penalty") or {}
    sb = s.get("substitutes") or {}
    mins = num(g.get("minutes"))
    m90 = max(mins, 1) / 90
    p90 = lambda x: f"{num(x) / m90:.2f}"
    G, A = num(gl.get("total")), num(gl.get("assists"))
    shots, on = num(sh.get("total")), num(sh.get("on"))
    rating = g.get("rating")

    # リーグ内の順位（得点・アシスト）
    if league and league.get("id"):
        ranks = []
        for ep, label in (("players/topscorers", "得点"), ("players/topassists", "アシスト")):
            try:
                top = api_get(ep, {"league": league["id"], "season": SEASON}, ttl=past_ttl(SEASON, 6 * 3600))
                r = next((i for i, t in enumerate(top, 1) if t["player"]["id"] == pid), None)
                if r:
                    ranks.append(f"{label}ランキング {r}位")
            except ApiError:
                pass
        if ranks:
            md(f'<div class="card"><div class="gi">🏅 {esc(ja.league(league.get("name")))}：{esc("　".join(ranks))}</div></div>')

    sec("出場")
    tiles([("出場", f"{num(g.get('appearences'))}試合"), ("先発", f"{num(g.get('lineups'))}試合"),
           ("途中出場", num(sb.get("in"))), ("途中交代", num(sb.get("out"))), ("ベンチ", num(sb.get("bench"))),
           ("出場時間", f"{mins:,}分"),
           ("1試合平均", f"{mins / max(num(g.get('appearences')), 1):.0f}分"),
           ("評価点", f"{float(rating):.2f}" if rating else "-")])
    sec("ゴール・アシスト")
    tiles([("ゴール", G), ("アシスト", A), ("ゴール+アシスト", G + A),
           ("90分あたりゴール", p90(G)), ("90分あたりアシスト", p90(A)), ("90分あたりG+A", p90(G + A)),
           ("何分に1ゴール", f"{mins // G:,}分" if G else "-"),
           ("PK成功", f"{num(pn.get('scored'))}/{num(pn.get('scored')) + num(pn.get('missed'))}"),
           ("PK獲得", num(pn.get("won")))])
    sec("シュート")
    tiles([("シュート", shots), ("枠内シュート", on), ("枠内率", pct(on, shots)),
           ("決定率", pct(G, shots)), ("90分あたりシュート", p90(shots))])
    sec("パス・ドリブル")
    acc = ps.get("accuracy")
    tiles([("パス", f"{num(ps.get('total')):,}"), ("90分あたりパス", f"{num(ps.get('total')) / m90:.1f}"),
           ("パス成功率", f"{acc}%" if acc not in (None, "") else "-"),
           ("キーパス", num(ps.get("key"))), ("90分あたりキーパス", p90(ps.get("key"))),
           ("ドリブル成功", f"{num(dr.get('success'))}/{num(dr.get('attempts'))}"),
           ("ドリブル成功率", pct(num(dr.get("success")), num(dr.get("attempts"))))])
    sec("守備・デュエル")
    tiles([("タックル", num(tk.get("total"))), ("インターセプト", num(tk.get("interceptions"))),
           ("ブロック", num(tk.get("blocks"))),
           ("90分あたりタックル+インターセプト", f"{(num(tk.get('total')) + num(tk.get('interceptions'))) / m90:.2f}"),
           ("デュエル勝利", f"{num(du.get('won'))}/{num(du.get('total'))}"),
           ("デュエル勝率", pct(num(du.get("won")), num(du.get("total")))),
           ("ドリブルで抜かれた", num(dr.get("past"))), ("PK献上", num(pn.get("commited")))])
    if g.get("position") == "Goalkeeper":
        saves, conc = num(gl.get("saves")), num(gl.get("conceded"))
        sec("ゴールキーパー")
        tiles([("セーブ", saves), ("失点", conc), ("セーブ率", pct(saves, saves + conc)),
               ("90分あたり失点", p90(conc)), ("PKセーブ", num(pn.get("saved")))])
    sec("ファウル・カード")
    tiles([("ファウルを受けた", num(fo.get("drawn"))), ("ファウル", num(fo.get("committed"))),
           ("イエロー", num(ca.get("yellow"))), ("イエロー2枚で退場", num(ca.get("yellowred"))),
           ("レッド", num(ca.get("red")))])


def render_player_seasons(pid):
    now = datetime.now()
    this_season = now.year if now.month >= 7 else now.year - 1
    seasons = [y for y in range(this_season, this_season - 10, -1) if 2022 <= y <= FREE_PLAN_LATEST]
    rows = []
    for y in sorted(seasons):
        try:
            d = af_player(pid, y)
        except ApiError:
            continue
        st_ = [s for s in (d or {}).get("statistics") or [] if num((s.get("games") or {}).get("minutes")) > 0]
        if not st_:
            continue
        c = combine_stats(st_)
        teams = []
        for s in st_:
            n = ja.team(s["team"]["name"])
            if n not in teams:
                teams.append(n)
        rows.append((y, c, "・".join(teams)))
    if not rows:
        empty("比べられるシーズンのデータがありません。")
        return
    sec("シーズンごとの成績（全大会）")
    body = []
    for y, c, teams in rows:
        g, gl = c["games"], c["goals"]
        mins = num(g.get("minutes"))
        ga90 = (num(gl.get("total")) + num(gl.get("assists"))) / max(mins, 1) * 90
        r = g.get("rating")
        body.append(f'<tr><td class="l"><b>{season_label(y)}</b><div class="sub">{esc(teams)}</div></td>'
                    f'<td>{num(g.get("appearences"))}</td><td>{num(gl.get("total"))}</td><td>{num(gl.get("assists"))}</td>'
                    f'<td>{ga90:.2f}</td><td class="b">{f"{r:.2f}" if r else "-"}</td></tr>')
    md('<table class="tb"><tr><th class="l">シーズン</th><th>試合</th><th>G</th><th>A</th><th>90分G+A</th><th>評価点</th></tr>'
       + "".join(body) + "</table>")
    sec("ゴールとアシストの推移")
    mx = max(num(c["goals"].get("total")) + num(c["goals"].get("assists")) for _, c, _ in rows) or 1
    bars = []
    for y, c, _ in rows:
        G, A = num(c["goals"].get("total")), num(c["goals"].get("assists"))
        bars.append(f'<div class="bar"><div class="lb"><b>{season_label(y)}</b><span>{G}ゴール・{A}アシスト</span><b></b></div>'
                    f'<div class="bt"><div class="bh" style="width:{G / mx * 100:.0f}%"></div>'
                    f'<div class="ba" style="width:{A / mx * 100:.0f}%"></div></div></div>')
    md("".join(bars) + '<div class="sub"><span style="color:#e0443e">●</span> ゴール　<span style="color:#3b82f6">●</span> アシスト</div>')
    md('<div class="sub" style="margin-top:6px">無料プランで見られる 2022/23〜2024/25 シーズンを比べています。</div>')


TRANSFER_JA = {"Loan": "レンタル移籍", "Free": "フリー移籍", "N/A": "", "Back from Loan": "レンタル復帰",
               "Free Transfer": "フリー移籍", "Transfer": "移籍"}


def render_player_career(pid):
    try:
        tr = api_get("transfers", {"player": pid}, ttl=7 * 24 * 3600)
    except ApiError as e:
        tr = []
        empty(f"移籍履歴を読み込めませんでした：{e.args[0]}")
    transfers = (tr[0].get("transfers") if tr else None) or []
    sec("移籍履歴")
    if transfers:
        names = [(t["teams"][k]["name"],) for t in transfers for k in ("in", "out") if t["teams"][k].get("name")]
        ja.prefetch(ja.team, names)
        rows = []
        for t in sorted(transfers, key=lambda t: t.get("date") or "", reverse=True):
            tin, tout = t["teams"]["in"], t["teams"]["out"]
            typ = t.get("type") or ""
            typ = TRANSFER_JA.get(typ, typ.replace("€", "€ ").replace("  ", " "))
            d = (t.get("date") or "")[:10].replace("-", "/")
            rows.append(f'<div class="card"><div class="sub">{esc(d)}　{esc(typ)}</div>'
                        f'<div class="mc"><div class="mc-t r">{esc(ja.team(tout.get("name")))}{img(tout.get("logo"))}</div>'
                        f'<div class="mc-s">→</div><div class="mc-t">{img(tin.get("logo"))}{esc(ja.team(tin.get("name")))}</div></div></div>')
        md("".join(rows))
    else:
        empty("移籍履歴のデータはありません。")

    try:
        trophies = api_get("trophies", {"player": pid}, ttl=7 * 24 * 3600)
    except ApiError as e:
        trophies = []
        empty(f"タイトルを読み込めませんでした：{e.args[0]}")
    sec("獲得タイトル")
    wins = [t for t in trophies if (t.get("place") or "").lower() == "winner"]
    if wins:
        ja.prefetch(ja.league, [(t.get("league"),) for t in wins])
        groups = {}
        for t in wins:
            groups.setdefault(ja.league(t.get("league")), []).append(t.get("season") or "")
        rows = [f'<div class="pl"><div class="nm">🏆 {esc(name)}</div><div class="st">{len(ss)}回</div></div>'
                f'<div class="sub" style="margin:-2px 0 6px 1.6rem">{esc("、".join(sorted(ss, reverse=True)))}</div>'
                for name, ss in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
        md("".join(rows))
        others = len([t for t in trophies if (t.get("place") or "").lower() != "winner"])
        if others:
            md(f'<div class="sub">ほかに準優勝などが {others} 回あります。</div>')
    else:
        empty("タイトルのデータはありません。")


INJURY_WORDS = [
    ("Hamstring", "ハムストリング"), ("Knee", "膝"), ("Ankle", "足首"), ("Muscle", "筋肉"), ("Groin", "鼠径部"),
    ("Calf", "ふくらはぎ"), ("Thigh", "太もも"), ("Back", "背中"), ("Foot", "足"), ("Toe", "つま先"),
    ("Shoulder", "肩"), ("Hip", "股関節"), ("Achilles", "アキレス腱"), ("Ligament", "靭帯"), ("Cruciate", "十字靭帯"),
    ("Meniscus", "半月板"), ("Concussion", "脳震盪"), ("Head", "頭部"), ("Hand", "手"), ("Wrist", "手首"),
    ("Rib", "肋骨"), ("Fracture", "骨折"), ("Broken", "骨折"), ("Surgery", "手術"), ("Strain", "肉離れ"),
    ("Tear", "断裂"), ("Torn", "断裂"), ("Sprain", "捻挫"), ("Bruise", "打撲"), ("Knock", "打撲"),
    ("Inflammation", "炎症"), ("Illness", "体調不良"), ("Virus", "ウイルス感染"), ("Covid-19", "新型コロナ"),
    ("Coronavirus", "新型コロナ"), ("Suspended", "出場停止"), ("Red Card", "退場による出場停止"),
    ("Yellow Cards", "警告累積"), ("Rest", "休養"), ("Personal Reasons", "個人的な理由"), ("Injury", "負傷"),
    ("Lack of fitness", "コンディション不良"), ("Fitness", "コンディション"), ("Unknown", "不明"),
]


def injury_ja(text):
    if not ja.ENABLED or not text:
        return text or ""
    out = text
    for en, jp in INJURY_WORDS:
        out = out.replace(en, jp)
    return out.replace(" ", "")


def render_player_sidelined(pid):
    try:
        res = api_get("sidelined", {"player": pid}, ttl=24 * 3600)
    except ApiError as e:
        empty(f"データを読み込めませんでした：{e.args[0]}")
        return
    if not res:
        empty("ケガや出場停止の記録はありません。")
        return
    sec("ケガ・出場停止の履歴")
    rows = []
    for x in sorted(res, key=lambda x: x.get("start") or "", reverse=True):
        start, end = (x.get("start") or ""), (x.get("end") or "")
        days = ""
        try:
            dd = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days
            days = f"{dd}日間"
        except ValueError:
            pass
        rows.append(f'<div class="pl"><div class="nm">{esc(injury_ja(x.get("type")))}'
                    f'<div class="sub">{esc(start.replace("-", "/"))} 〜 {esc(end.replace("-", "/") or "")}</div></div>'
                    f'<div class="st">{esc(days)}</div></div>')
    md("".join(rows))
    md(f'<div class="sub" style="margin-top:6px">合計 {len(res)} 回</div>')


def page_match(fid):
    nav()
    res = af_match(fid)
    if not res:
        empty("試合データが見つかりません。")
        return
    m = res[0]
    fx, teams = m["fixture"], m["teams"]
    people = []
    for lu in m.get("lineups") or []:
        for it in (lu.get("startXI") or []) + (lu.get("substitutes") or []):
            people.append((it["player"].get("id"), it["player"].get("name")))
    for e in m.get("events") or []:
        for k in ("player", "assist"):
            if (e.get(k) or {}).get("name"):
                people.append((e[k].get("id"), e[k]["name"]))
    ja.prefetch(ja.player, people)

    status = fx["status"]["short"]
    top = esc(f"{ja.league(m['league']['name'])}　{ja.round_name(m['league'].get('round'))}")
    venue = (fx.get("venue") or {}).get("name")
    bottom = esc(f"{fmt_dt(af_dt(fx['date']), True)}　{STATUS_JP.get(status, status)}")
    if venue:
        bottom += f"<br>🏟 {esc(ja.venue(venue))}"
    if fx.get("referee"):
        bottom += f"　主審 {esc(ja.referee(fx['referee']))}"
    md(match_card(ja.team(teams["home"]["name"]), teams["home"].get("logo"),
                  ja.team(teams["away"]["name"]), teams["away"].get("logo"), af_score(m), top, bottom))
    md('<div class="grid2">'
       + a(url(p="team", id=teams["home"]["id"]), f'<div class="card"><div class="gi">{img(teams["home"].get("logo"))}チームページ ›</div></div>')
       + a(url(p="team", id=teams["away"]["id"]), f'<div class="card"><div class="gi">{img(teams["away"].get("logo"))}チームページ ›</div></div>')
       + "</div>")

    t1, t2, t3 = st.tabs(["試合経過", "スタッツ", "メンバー"])
    home_id = teams["home"]["id"]
    with t1:
        events = m.get("events") or []
        rows = []
        for e in events:
            t = e["time"]
            minute = f"{t['elapsed']}+{t['extra']}'" if t.get("extra") else f"{t['elapsed']}'"
            pl = ja.player((e.get("player") or {}).get("id"), (e.get("player") or {}).get("name")) if (e.get("player") or {}).get("name") else ""
            ot = ja.player((e.get("assist") or {}).get("id"), (e.get("assist") or {}).get("name")) if (e.get("assist") or {}).get("name") else ""
            et, dt = e.get("type"), e.get("detail") or ""
            if et == "Goal":
                text = {"Own Goal": f"⚽ {pl}（オウンゴール）", "Penalty": f"⚽ {pl}（PK）",
                        "Missed Penalty": f"❌ {pl}（PK失敗）"}.get(dt, f"⚽ {pl}" + (f"　アシスト {ot}" if ot else ""))
            elif et == "Card":
                red = "Red" in dt or "Second" in dt
                text = f"{'🟥' if red else '🟨'} {pl}"
            elif et == "subst":
                text = f"🔁 {pl} ⇄ {ot}"
            elif et == "Var":
                text = f"📺 VAR {ja.var_detail(dt)}（{pl}）"
            else:
                text = f"{et} {dt} {pl}"
            color = "#e0443e" if e["team"]["id"] == home_id else "#3b82f6"
            rows.append(f'<div class="ev"><div class="m">{esc(minute)}</div><span class="dot" style="background:{color}"></span>'
                        f'<div>{esc(text)}</div></div>')
        if rows:
            md("".join(rows))
            md(f'<div class="sub" style="margin-top:6px"><span style="color:#e0443e">●</span> {esc(ja.team(teams["home"]["name"]))}　'
               f'<span style="color:#3b82f6">●</span> {esc(ja.team(teams["away"]["name"]))}</div>')
        else:
            empty("試合経過のデータはありません。")
    with t2:
        stats = m.get("statistics") or []
        if len(stats) >= 2:
            home = {x["type"]: x["value"] for x in stats[0]["statistics"]}
            away = {x["type"]: x["value"] for x in stats[1]["statistics"]}
            order = [k for k in STAT_JP if k in home] + [k for k in home if k not in STAT_JP]
            md(f'<div class="sub"><span style="color:#e0443e">●</span> {esc(ja.team(stats[0]["team"]["name"]))}　'
               f'<span style="color:#3b82f6">●</span> {esc(ja.team(stats[1]["team"]["name"]))}</div>')
            md("".join(bar(STAT_JP.get(k, k), v(home.get(k), 0), v(away.get(k), 0)) for k in order))
        else:
            empty("スタッツはありません。")
    with t3:
        lineups = m.get("lineups") or []
        if not lineups:
            empty("メンバーのデータはありません。")
        played = {}
        for tm in m.get("players") or []:
            for p in tm["players"]:
                st_ = p["statistics"][0]
                played[p["player"]["id"]] = (st_["games"].get("minutes"), st_["games"].get("rating"))
        for lu in lineups:
            md(f'<div class="sec"><span class="tn">{img(lu["team"].get("logo"))}{esc(ja.team(lu["team"]["name"]))}'
               f'　<span class="sub">{esc(v(lu.get("formation"), ""))}</span></span></div>')
            for label, items in (("スタメン", lu.get("startXI") or []), ("ベンチ", lu.get("substitutes") or [])):
                md(f'<div class="sub"><b>{label}</b></div>')
                rows = []
                for it in items:
                    p = it["player"]
                    mins, rating = played.get(p.get("id"), (None, None))
                    extra = (f"{mins}分" if mins else "") + (f" ★{float(rating):.1f}" if rating else "")
                    inner = (f'<div class="pl"><div class="num">{esc(v(p.get("number"), ""))}</div>'
                             f'<div class="nm">{esc(ja.player(p.get("id"), p.get("name")))}</div>'
                             f'<div class="st">{esc(POS_JP.get(p.get("pos"), ""))} {esc(extra)}</div></div>')
                    rows.append(a(url(p="player", id=p["id"], t=lu["team"]["id"]), inner) if p.get("id") else inner)
                md("".join(rows))
            c = (lu.get("coach") or {}).get("name")
            if c:
                md(f'<div class="sub" style="margin-top:4px">監督 {esc(ja.coach(c))}</div>')



# ------------------------------------------------------------ フィジカル ----

def pname_sc(name):
    return ja.player(None, name) if name else ""


def ptile(label, value, pctl=None):
    extra = ""
    if pctl is not None:
        color = "#2e9e5b" if pctl >= 70 else ("#d64545" if pctl < 30 else "#8a8a8a")
        extra = f'<div class="l" style="color:{color};opacity:1">同ポジションで上位{100 - pctl}%</div>'
    return (f'<div class="tile"><div class="v">{esc(value)}</div><div class="l">{esc(label)}</div>{extra}</div>')


def page_phys():
    nav()
    st.markdown("### 🏃 フィジカルデータ")
    md('<div class="sub">A-League（オーストラリア1部）2024/25 シーズン。数字はフル出場した試合の平均です。<br>'
       'ヨーロッパの主要リーグの走行データは有料サービスのみのため、無料で全選手分が公開されているこのリーグを使っています。'
       '（出典：SkillCorner Open Data）</div>')
    ps = phys.players()
    teams = sorted({p["team"] for p in ps}, key=lambda t: phys.team_ja(t, ja.ENABLED))
    c1, c2 = st.columns(2)
    metric_keys = [k for k, *_ in phys.METRICS]
    mk = c1.selectbox("ランキング", metric_keys, format_func=lambda k: phys.METRIC[k][0], key="ph_metric")
    pos = c2.selectbox("ポジション", ["すべて"] + list(phys.POS_GROUP_JA),
                       format_func=lambda x: phys.POS_GROUP_JA.get(x, x), key="ph_pos")
    team = st.selectbox("チーム", ["すべて"] + teams, format_func=lambda t: phys.team_ja(t, ja.ENABLED) if t != "すべて" else t,
                        key="ph_team")
    pool = [p for p in ps if p.get(mk) is not None and (p.get("count_match") or 0) >= 3
            and (pos == "すべて" or p["pos"] == pos) and (team == "すべて" or p["team"] == team)]
    pool.sort(key=lambda p: p[mk], reverse=mk not in phys.LOWER_IS_BETTER)
    pool = pool[:30]
    md(f'<div class="sub" style="margin:4px 0">{esc(phys.METRIC[mk][3])}（3試合以上フル出場した選手）</div>')
    ja.prefetch(ja.player, [(None, p["name"]) for p in pool])
    body = []
    for i, p in enumerate(pool, 1):
        body.append(f'<tr><td>{i}</td><td class="l">{a(url(p="physp", id=p["id"]), f"<b>{esc(pname_sc(p["name"]))}</b>", "il")}'
                    f'<div class="sub">{esc(phys.team_ja(p["team"], ja.ENABLED))}・{esc(phys.POS_GROUP_JA.get(p["pos"], p["pos"]))}</div></td>'
                    f'<td class="b">{esc(phys.fmt(mk, p[mk]))}</td></tr>')
    md('<table class="tb"><tr><th></th><th class="l">選手</th><th>記録</th></tr>' + "".join(body) + "</table>")
    if not pool:
        empty("条件に合う選手がいません。")

    sec("試合ごとの走行データ（20試合）")
    md('<div class="sub">位置データが公開されている試合です。タップすると、両チームの選手の走行距離・最高速度などが見られます。</div>')
    cards = []
    for m in reversed(phys.matches()):
        d = fd.jst(m["date"])
        cards.append(match_card(phys.team_ja(m["home"]["name"], ja.ENABLED), None,
                                phys.team_ja(m["away"]["name"], ja.ENABLED), None,
                                f"{m['score'][0]} - {m['score'][1]}", esc(fmt_dt(d, True)),
                                href=url(p="physm", id=m["id"])))
    md("".join(cards))


def page_physp(pid):
    nav(url(p="phys"), "フィジカル")
    p = phys.player(pid)
    pm = phys.player_matches(pid)
    if not p and not pm:
        empty("選手のデータが見つかりません。")
        return
    name = p["name"] if p else pm[0][1]["name"]
    team = p["team"] if p else ""
    sub = esc(name)
    if p:
        ag = phys.age(p.get("birth"))
        sub += (f"<br>{esc(phys.team_ja(team, ja.ENABLED))}　{esc(phys.POS_GROUP_JA.get(p['pos'], p['pos']))}"
                + (f"　{ag}歳" if ag else "") + f"<br>A-League 2024/25　フル出場 {num(p.get('count_match'))}試合")
    header(None, pname_sc(name), sub, 1)

    if p and (p.get("count_match") or 0) > 0:
        sec("シーズン平均（フル出場した試合）")
        keys = ["total_distance_full_all", "total_metersperminute_full_all", "sprint_count_full_all",
                "sprint_distance_full_all", "hi_distance_full_all", "hsr_count_full_all",
                "psv99", "psv99_top5", "highaccel_count_full_all", "highdecel_count_full_all",
                "explacceltosprint_count_full_all", "timetosprint_top3"]
        md('<div class="tiles">' + "".join(ptile(phys.METRIC[k][0], phys.fmt(k, p.get(k)), phys.percentile(p, k))
                                           for k in keys) + "</div>")
        md('<div class="sub">「上位○%」は、同じポジションの選手（3試合以上フル出場）の中での位置です。</div>')

        sec(f"同じポジション（{phys.POS_GROUP_JA.get(p['pos'], p['pos'])}）の平均と比べると")
        bars = []
        for k in ["total_distance_full_all", "hi_distance_full_all", "sprint_count_full_all", "psv99"]:
            avg = phys.pos_average(p["pos"], k)
            if avg is None or p.get(k) is None:
                continue
            bars.append(bar(phys.METRIC[k][0], phys.fmt(k, p[k]), phys.fmt(k, avg)))
        md("".join(bars) + '<div class="sub"><span style="color:#e0443e">●</span> この選手　'
           '<span style="color:#3b82f6">●</span> ポジション平均</div>')

        sec("ボールを持っている時・持っていない時")
        tip, otip = p.get("total_distance_full_tip"), p.get("total_distance_full_otip")
        tiles([("攻撃時の走行距離", phys.fmt("total_distance_full_all", tip)),
               ("守備時の走行距離", phys.fmt("total_distance_full_all", otip)),
               ("攻撃時 1分あたり", phys.fmt("total_metersperminute_full_all", p.get("total_metersperminute_full_tip"))),
               ("守備時 1分あたり", phys.fmt("total_metersperminute_full_all", p.get("total_metersperminute_full_otip"))),
               ("攻撃時のスプリント", phys.fmt("sprint_count_full_all", p.get("sprint_count_full_tip"))),
               ("守備時のスプリント", phys.fmt("sprint_count_full_all", p.get("sprint_count_full_otip")))])

    sec("試合ごとのデータ（位置データから計算）")
    if not pm:
        empty("この選手が出場した試合の位置データは公開されていません。")
        return
    total = [0] * len(pm[0][1]["heat"])
    for _, x in pm:
        total = [t + h for t, h in zip(total, x["heat"])]
    mx = max(total) or 1
    md('<div class="sub">出場した試合をまとめたヒートマップ（よくいた場所ほど赤い）</div>'
       + phys.heatmap_svg([round(t / mx * 99) for t in total]))
    tiles([("試合", len(pm)), ("平均走行距離", f"{sum(x['distance'] for _, x in pm) / len(pm):,.0f} m"),
           ("最高速度", f"{max(x['top_speed'] for _, x in pm):.1f} km/h"),
           ("スプリント合計", f"{sum(x['sprints'] for _, x in pm)}回")])
    rows = []
    for m, x in sorted(pm, key=lambda t: t[0]["date"], reverse=True):
        home = str(x["team_id"]) == str(m["home"]["id"])
        opp = m["away"] if home else m["home"]
        d = fd.jst(m["date"])
        res = f"{m['score'][0]}-{m['score'][1]}"
        summary = (f'<b>{esc(f"{d.month}/{d.day}" if d else "")} vs {esc(phys.team_ja(opp["name"], ja.ENABLED))}</b>'
                   f'（{"ホーム" if home else "アウェイ"} {esc(res)}）<br>'
                   f'<span class="sub">{esc(phys.ROLE_JA.get(x.get("pos"), x.get("pos") or ""))}　{x["minutes"]:.0f}分　'
                   f'走行 {x["distance"]:,}m　最高 {x["top_speed"]}km/h　スプリント {x["sprints"]}回</span>')
        rows.append(f'<details class="card"><summary>{summary}</summary>'
                    f'<div class="tiles">{ptile("走行距離", f"{x['distance']:,} m")}'
                    f'{ptile("最高速度", f"{x["top_speed"]} km/h")}{ptile("スプリント", f"{x["sprints"]}回")}'
                    f'{ptile("スプリント距離", f"{x["sprint_m"]:,} m")}{ptile("高速走行距離", f"{x["hsr_m"]:,} m")}'
                    f'{ptile("出場時間", f"{x["minutes"]:.0f}分")}</div>'
                    f'{phys.heatmap_svg(x["heat"])}'
                    f'<div style="margin-top:6px">{a(url(p="physm", id=m["id"]), "この試合の全選手を見る ›", "il")}</div></details>')
    md("".join(rows))
    md('<div class="sub" style="margin-top:6px">試合ごとの数字は、公開されている位置データ（1秒に10回の記録）から計算したものです。'
       'スプリントは時速25.2km以上、高速走行は時速19.8〜25.2kmで数えています。</div>')


def page_physm(mid):
    nav(url(p="phys"), "フィジカル")
    m = phys.match(mid)
    if not m:
        empty("試合が見つかりません。")
        return
    d = fd.jst(m["date"])
    md(match_card(phys.team_ja(m["home"]["name"], ja.ENABLED), None, phys.team_ja(m["away"]["name"], ja.ENABLED), None,
                  f"{m['score'][0]} - {m['score'][1]}",
                  esc(f"A-League 2024/25　{fmt_dt(d, True)}"),
                  esc(f"🏟 {m.get('stadium') or ''}")))
    ja.prefetch(ja.player, [(None, x["name"]) for x in m["players"].values()])
    key = st.radio("並び替え", ["走行距離", "最高速度", "スプリント"], horizontal=True, label_visibility="collapsed",
                   key=f"pm_{mid}")
    field = {"走行距離": "distance", "最高速度": "top_speed", "スプリント": "sprints"}[key]
    for side in ("home", "away"):
        t = m[side]
        ps = [(pid, x) for pid, x in m["players"].items() if str(x["team_id"]) == str(t["id"])]
        ps.sort(key=lambda px: -px[1][field])
        outfield = [x for _, x in ps if x.get("pos") != "GK"]
        sec(phys.team_ja(t["name"], ja.ENABLED))
        tiles([("チーム合計走行距離", f"{sum(x['distance'] for _, x in ps) / 1000:.1f} km"),
               ("スプリント合計", f"{sum(x['sprints'] for _, x in ps)}回"),
               ("最高速度", f"{max((x['top_speed'] for x in outfield), default=0):.1f} km/h")])
        body = []
        for pid, x in ps:
            body.append(f'<tr><td class="l">{a(url(p="physp", id=pid), f"<b>{esc(pname_sc(x["name"]))}</b>", "il")}'
                        f'<div class="sub">{esc(phys.ROLE_JA.get(x.get("pos"), x.get("pos") or ""))}　{x["minutes"]:.0f}分</div></td>'
                        f'<td{" class=b" if field == "distance" else ""}>{x["distance"]:,}</td>'
                        f'<td{" class=b" if field == "top_speed" else ""}>{x["top_speed"]}</td>'
                        f'<td{" class=b" if field == "sprints" else ""}>{x["sprints"]}</td></tr>')
        md('<table class="tb"><tr><th class="l">選手</th><th>走行(m)</th><th>最高(km/h)</th><th>スプリント</th></tr>'
           + "".join(body) + "</table>")
    md('<div class="sub" style="margin-top:6px">選手をタップすると、この試合のヒートマップも見られます。</div>')


# ------------------------------------------------------------------- main ----

def get_api_key():
    key = os.environ.get("API_FOOTBALL_KEY", "")
    if not key:
        try:
            key = st.secrets.get("API_FOOTBALL_KEY", "")
        except Exception:
            key = ""
    return key


def main():
    global SEASON
    st.set_page_config(page_title="サッカーデータ", page_icon="⚽", layout="centered")
    md(CSS)

    qp = st.query_params
    ja.ENABLED = qp.get("ja") != "0"
    now = datetime.now()
    this_season = now.year if now.month >= 7 else now.year - 1
    seasons = list(range(this_season, this_season - 10, -1))
    try:
        SEASON = int(qp.get("s", FREE_PLAN_LATEST))
    except ValueError:
        SEASON = FREE_PLAN_LATEST
    if SEASON not in seasons:
        SEASON = FREE_PLAN_LATEST

    with st.sidebar:
        st.markdown("### 設定")
        new_s = st.selectbox("詳細データのシーズン", seasons, index=seasons.index(SEASON), format_func=season_label)
        st.caption("無料プランでは 2022/23〜2024/25 が見られます。")
        new_ja = st.toggle("名前を日本語で表示", value=ja.ENABLED)
        if new_s != SEASON or new_ja != ja.ENABLED:
            qp["s"] = str(new_s)
            if new_ja:
                if "ja" in qp:
                    del qp["ja"]
            else:
                qp["ja"] = "0"
            st.rerun()
        if "remaining" in st.session_state:
            st.caption(f"今日の残りAPI回数（詳細データ）：{st.session_state['remaining']}")

    key = get_api_key()
    st.session_state["api_key"] = key

    page = qp.get("p", "home")
    try:
        if page == "search":
            page_search(qp.get("q", ""))
        elif page == "phys":
            page_phys()
        elif page == "physp":
            page_physp(int(qp.get("id")))
        elif page == "physm":
            page_physm(int(qp.get("id")))
        elif page == "comp":
            page_comp(qp.get("c", "PL"))
        elif page == "fdteam":
            page_fdteam(int(qp.get("id")), qp.get("c"))
        elif page == "league":
            page_league(int(qp.get("l")))
        elif page == "team":
            page_team(int(qp.get("id")))
        elif page == "player":
            t = qp.get("t")
            page_player(int(qp.get("id")), int(t) if t and t.isdigit() else None)
        elif page == "match":
            page_match(int(qp.get("id")))
        else:
            page_home()
    except ApiError as e:
        st.warning(f"詳細データを読み込めませんでした：{e.args[0]}")
        st.caption("無料プランでは 2022〜2024 年のシーズンしか見られません。1日の上限は100回です。")
        md(a(url(), '<div class="card">🏠 ホームに戻る</div>'))
    except fd.FdError as e:
        st.warning(str(e))
        md(a(url(), '<div class="card">🏠 ホームに戻る</div>'))
    except (TypeError, ValueError):
        st.warning("ページを開けませんでした。")
        md(a(url(), '<div class="card">🏠 ホームに戻る</div>'))
    except requests.RequestException as e:
        st.error(f"通信エラー：{e}")


if __name__ == "__main__":
    main()
