"""
サッカーデータアプリ（自分専用）
チームを探す → チームページ（選手一覧・試合） → 選手ページ

データ: API-Football (https://www.api-football.com)
"""

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

API_BASE = "https://v3.football.api-sports.io"
TZ = "Asia/Tokyo"
CACHE_DIR = Path(__file__).parent / ".cache"
CACHE_DIR.mkdir(exist_ok=True)

# 無料プランで見られるいちばん新しいシーズン（有料にしたら今のシーズンに変わる）
FREE_PLAN_LATEST = 2024

LEAGUES = {
    "プレミアリーグ": 39,
    "ラ・リーガ": 140,
    "セリエA": 135,
    "ブンデスリーガ": 78,
    "リーグ・アン": 61,
    "エールディヴィジ": 88,
    "プリメイラ・リーガ": 94,
}

# 日本語で検索されたときの読み替え（API は英語名でしか探せないため）
JP_TEAM_NAMES = {
    "アーセナル": "Arsenal", "マンチェスターシティ": "Manchester City", "マンシティ": "Manchester City",
    "マンチェスターユナイテッド": "Manchester United", "マンユナイテッド": "Manchester United",
    "マンu": "Manchester United", "リバプール": "Liverpool", "チェルシー": "Chelsea",
    "トッテナム": "Tottenham", "ニューカッスル": "Newcastle", "アストンビラ": "Aston Villa",
    "ブライトン": "Brighton", "ウェストハム": "West Ham", "クリスタルパレス": "Crystal Palace",
    "エバートン": "Everton", "フラム": "Fulham", "ブレントフォード": "Brentford",
    "レアルマドリード": "Real Madrid", "レアル": "Real Madrid", "バルセロナ": "Barcelona",
    "バルサ": "Barcelona", "アトレティコ": "Atletico Madrid", "レアルソシエダ": "Real Sociedad",
    "ソシエダ": "Real Sociedad", "ビジャレアル": "Villarreal", "セビージャ": "Sevilla",
    "ベティス": "Real Betis", "マジョルカ": "Mallorca",
    "バイエルン": "Bayern", "ドルトムント": "Dortmund", "レバークーゼン": "Leverkusen",
    "ライプツィヒ": "Leipzig", "フランクフルト": "Eintracht Frankfurt", "シュツットガルト": "Stuttgart",
    "フライブルク": "Freiburg", "ボルシアmg": "Monchengladbach",
    "ユベントス": "Juventus", "インテル": "Inter", "ミラン": "AC Milan", "acミラン": "AC Milan",
    "ナポリ": "Napoli", "ローマ": "AS Roma", "ラツィオ": "Lazio", "アタランタ": "Atalanta",
    "パリサンジェルマン": "Paris Saint Germain", "psg": "Paris Saint Germain", "パリ": "Paris Saint Germain",
    "マルセイユ": "Marseille", "モナコ": "Monaco", "リヨン": "Lyon", "ランス": "Reims",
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
             "Midfielder": "ミッドフィルダー", "Attacker": "フォワード"}


class ApiError(Exception):
    pass


# ---------------------------------------------------------------- API ----

def api_get(endpoint, params, ttl):
    """API呼び出し。結果は保存して無料枠（1日100回）を節約する。
    ttl: 秒数 / None（ずっと使い回す）/ 関数（レスポンスを見て決める）"""
    raw = endpoint + json.dumps(params, sort_keys=True)
    path = CACHE_DIR / (hashlib.md5(raw.encode()).hexdigest() + ".json")

    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        limit = ttl(cached["response"]) if callable(ttl) else ttl
        if limit is None or time.time() - cached["saved_at"] < limit:
            return cached["response"]

    r = requests.get(
        f"{API_BASE}/{endpoint}",
        headers={"x-apisports-key": st.session_state.get("api_key", "")},
        params=params,
        timeout=20,
    )
    r.raise_for_status()
    remaining = r.headers.get("x-ratelimit-requests-remaining")
    if remaining is not None:
        st.session_state["remaining"] = remaining

    data = r.json()
    if data.get("errors"):
        raise ApiError(data["errors"])

    path.write_text(json.dumps({"saved_at": time.time(), "response": data["response"]},
                               ensure_ascii=False), encoding="utf-8")
    return data["response"]


def past_season_ttl(season, live_ttl):
    """終わったシーズンのデータは変わらないので、ずっと使い回す"""
    now = datetime.now()
    current = now.year if now.month >= 7 else now.year - 1
    return None if season < current else live_ttl


def is_finished(resp):
    try:
        return resp[0]["fixture"]["status"]["short"] in FINISHED
    except (IndexError, KeyError, TypeError):
        return False


def search_teams(query):
    return api_get("teams", {"search": query}, ttl=7 * 24 * 3600)


def league_teams(league, season):
    return api_get("teams", {"league": league, "season": season}, ttl=past_season_ttl(season, 7 * 24 * 3600))


def get_team(team_id):
    res = api_get("teams", {"id": team_id}, ttl=7 * 24 * 3600)
    return res[0] if res else None


def get_squad(team_id):
    res = api_get("players/squads", {"team": team_id}, ttl=24 * 3600)
    return res[0]["players"] if res else []


def team_fixtures(team_id, season):
    return api_get("fixtures", {"team": team_id, "season": season, "timezone": TZ},
                   ttl=past_season_ttl(season, 1800))


def get_match(fid):
    return api_get("fixtures", {"id": fid, "timezone": TZ},
                   ttl=lambda r: None if is_finished(r) else 60)


def get_player(pid, season):
    res = api_get("players", {"id": pid, "season": season}, ttl=past_season_ttl(season, 12 * 3600))
    return res[0] if res else None


# ------------------------------------------------------- navigation ----

def go(page, **kwargs):
    """画面を移動する。戻るボタン用に今の画面を覚えておく"""
    keys = ("page", "team_id", "player_id", "fixture_id", "match_team_id")
    st.session_state.setdefault("history", []).append(
        {k: st.session_state.get(k) for k in keys})
    st.session_state["page"] = page
    for k, val in kwargs.items():
        st.session_state[k] = val


def back():
    hist = st.session_state.get("history") or []
    if hist:
        st.session_state.update(hist.pop())
    else:
        st.session_state["page"] = "home"


def go_home():
    st.session_state["history"] = []
    st.session_state["page"] = "home"


def back_button():
    c1, c2 = st.columns(2)
    c1.button("← 戻る", on_click=back, use_container_width=True)
    c2.button("🏠 ホーム", on_click=go_home, use_container_width=True)


# ---------------------------------------------------------- helpers ----

def v(x, default="-"):
    return default if x is None or x == "" else x


def fmt_date(iso, with_time=True):
    try:
        d = datetime.fromisoformat(iso)
        return d.strftime("%Y/%m/%d %H:%M") if with_time else d.strftime("%Y/%m/%d")
    except (ValueError, TypeError):
        return iso or ""


def score_text(m):
    gh, ga = m["goals"]["home"], m["goals"]["away"]
    if gh is None:
        return "vs"
    s = f"{gh} - {ga}"
    pen = (m.get("score") or {}).get("penalty") or {}
    if pen.get("home") is not None:
        s += f"（PK {pen['home']}-{pen['away']}）"
    return s


def season_label(y):
    return f"{y}/{str(y + 1)[-2:]}"


def metric_row(items):
    cols = st.columns(len(items))
    for col, (label, value) in zip(cols, items):
        col.metric(label, value)


def num(x):
    try:
        return int(x or 0)
    except (TypeError, ValueError):
        return 0


# ------------------------------------------------------------ pages ----

def page_home(season):
    st.title("⚽ サッカーデータ")
    st.caption(f"{season_label(season)} シーズン")

    st.subheader("チームを検索")
    q = st.text_input("チーム名", placeholder="例：アーセナル、Real Madrid、バイエルン",
                      label_visibility="collapsed")
    if q:
        key = q.strip().replace("・", "").replace(" ", "").replace("　", "").lower()
        query = JP_TEAM_NAMES.get(key, q.strip())
        if len(query) < 3 or not query.replace(" ", "").isascii():
            st.info("英語で3文字以上入れてください（例：Arsenal）。主なクラブは日本語でも探せます。")
        else:
            teams = search_teams(query)
            if not teams:
                st.info("見つかりませんでした。英語の名前で試してください（例：Liverpool）。")
            for t in teams[:15]:
                team = t["team"]
                label = f"{team['name']}（{v(team.get('country'), '')}）"
                st.button(label, key=f"s_{team['id']}", use_container_width=True,
                          on_click=go, args=("team",), kwargs={"team_id": team["id"]})

    st.subheader("リーグから選ぶ")
    league_name = st.selectbox("リーグ", list(LEAGUES), label_visibility="collapsed")
    teams = league_teams(LEAGUES[league_name], season)
    teams = sorted(teams, key=lambda t: t["team"]["name"])
    cols = st.columns(2)
    for i, t in enumerate(teams):
        team = t["team"]
        cols[i % 2].button(team["name"], key=f"l_{team['id']}", use_container_width=True,
                           on_click=go, args=("team",), kwargs={"team_id": team["id"]})


def page_team(team_id, season):
    back_button()
    info = get_team(team_id)
    if not info:
        st.error("チームが見つかりません。")
        return
    team, venue = info["team"], info.get("venue") or {}

    c1, c2 = st.columns([1, 3])
    with c1:
        if team.get("logo"):
            st.image(team["logo"], width=80)
    with c2:
        st.title(team["name"])
        st.caption(f"{v(team.get('country'), '')}　創立 {v(team.get('founded'))}年　"
                   f"ホーム: {v(venue.get('name'), '-')}")

    tab_players, tab_matches = st.tabs(["選手", f"試合（{season_label(season)}）"])

    with tab_players:
        squad = get_squad(team_id)
        if not squad:
            st.info("選手のデータがありません。")
        st.caption("今の所属選手です。タップすると選手のページを開きます。")
        for pos in POS_ORDER:
            members = [p for p in squad if p.get("position") == pos]
            if not members:
                continue
            st.markdown(f"**{POS_TITLE[pos]}**")
            for p in sorted(members, key=lambda p: num(p.get("number")) or 99):
                no = v(p.get("number"), "")
                st.button(f"{no}　{p['name']}　（{v(p.get('age'), '?')}歳）",
                          key=f"sq_{p['id']}", use_container_width=True,
                          on_click=go, args=("player",), kwargs={"player_id": p["id"]})

    with tab_matches:
        fixtures = team_fixtures(team_id, season)
        if not fixtures:
            st.info("このシーズンの試合データがありません。")
        played = [f for f in fixtures if f["fixture"]["status"]["short"] in FINISHED]
        upcoming = [f for f in fixtures if f not in played]
        played.sort(key=lambda f: f["fixture"]["timestamp"], reverse=True)
        upcoming.sort(key=lambda f: f["fixture"]["timestamp"])

        if played:
            w = sum(1 for f in played if (f["teams"]["home"]["id"] == team_id and f["teams"]["home"]["winner"])
                    or (f["teams"]["away"]["id"] == team_id and f["teams"]["away"]["winner"]))
            d = sum(1 for f in played if f["goals"]["home"] is not None
                    and f["goals"]["home"] == f["goals"]["away"])
            metric_row([("試合", len(played)), ("勝ち", w), ("引き分け", d), ("負け", len(played) - w - d)])

        for f in upcoming[:5] + played:
            home, away = f["teams"]["home"]["name"], f["teams"]["away"]["name"]
            status = f["fixture"]["status"]["short"]
            st.caption(f"{fmt_date(f['fixture']['date'])}　{f['league']['name']}　"
                       f"{STATUS_JP.get(status, status)}")
            st.button(f"{home}　{score_text(f)}　{away}", key=f"fx_{f['fixture']['id']}",
                      use_container_width=True, on_click=go, args=("match",),
                      kwargs={"fixture_id": f["fixture"]["id"]})


def page_player(pid, season):
    back_button()
    data = get_player(pid, season)
    if not data:
        st.info(f"{season_label(season)} シーズンのデータがありません。"
                "左上の「>>」からシーズンを変えてみてください。")
        return
    p = data["player"]
    stats = [s for s in data.get("statistics") or [] if num((s.get("games") or {}).get("minutes")) > 0]

    c1, c2 = st.columns([1, 3])
    with c1:
        if p.get("photo"):
            st.image(p["photo"], width=100)
    with c2:
        st.title(p["name"])
        birth = (p.get("birth") or {}).get("date")
        st.caption(f"{v(p.get('nationality'), '')}　{v(p.get('age'))}歳"
                   f"（{v(birth)}生まれ）　{v(p.get('height'))}　{v(p.get('weight'))}")

    st.caption(f"{season_label(season)} シーズン")
    if not stats:
        st.info("このシーズンは出場記録がありません。")
        return

    # 全大会の合計
    tot = lambda f: sum(f(s) for s in stats)
    apps = tot(lambda s: num(s["games"].get("appearences")))
    mins = tot(lambda s: num(s["games"].get("minutes")))
    goals = tot(lambda s: num(s["goals"].get("total")))
    assists = tot(lambda s: num(s["goals"].get("assists")))
    st.markdown("#### 全大会の合計")
    metric_row([("出場", apps), ("出場時間", f"{mins}分"), ("ゴール", goals), ("アシスト", assists)])

    # 大会ごとの一覧
    rows = []
    for s in stats:
        g = s["games"]
        rating = g.get("rating")
        rows.append({
            "大会": s["league"]["name"], "チーム": s["team"]["name"],
            "出場": num(g.get("appearences")), "先発": num(g.get("lineups")),
            "分": num(g.get("minutes")), "G": num(s["goals"].get("total")),
            "A": num(s["goals"].get("assists")),
            "評価点": f"{float(rating):.2f}" if rating else "-",
        })
    st.dataframe(pd.DataFrame(rows).astype(str), hide_index=True, use_container_width=True)

    # 大会を選んで詳しく
    names = [f"{s['league']['name']}（{s['team']['name']}）" for s in stats]
    idx = st.selectbox("詳しく見る大会", range(len(stats)), format_func=lambda i: names[i])
    s = stats[idx]
    g, gl, sh, ps = s["games"], s["goals"], s.get("shots") or {}, s.get("passes") or {}
    tk, du, dr = s.get("tackles") or {}, s.get("duels") or {}, s.get("dribbles") or {}
    fo, ca = s.get("fouls") or {}, s.get("cards") or {}
    m90 = max(num(g.get("minutes")), 1) / 90

    st.markdown("#### 攻撃")
    metric_row([
        ("ゴール", num(gl.get("total"))),
        ("アシスト", num(gl.get("assists"))),
        ("シュート（枠内）", f"{num(sh.get('total'))}（{num(sh.get('on'))}）"),
        ("ドリブル成功", f"{num(dr.get('success'))}/{num(dr.get('attempts'))}"),
    ])
    st.markdown("#### パス")
    acc = ps.get("accuracy")
    metric_row([
        ("パス数", num(ps.get("total"))),
        ("1試合平均の成功率", f"{acc}%" if acc not in (None, "") else "-"),
        ("キーパス", num(ps.get("key"))),
        ("90分あたりのキーパス", f"{num(ps.get('key')) / m90:.1f}"),
    ])
    st.markdown("#### 守備")
    duels_t = num(du.get("total"))
    metric_row([
        ("タックル", num(tk.get("total"))),
        ("インターセプト", num(tk.get("interceptions"))),
        ("ブロック", num(tk.get("blocks"))),
        ("デュエル勝率", f"{num(du.get('won')) / duels_t * 100:.0f}%" if duels_t else "-"),
    ])
    if g.get("position") == "Goalkeeper":
        st.markdown("#### GK")
        metric_row([("セーブ", num(gl.get("saves"))), ("失点", num(gl.get("conceded")))])
    st.markdown("#### その他")
    metric_row([
        ("被ファウル", num(fo.get("drawn"))),
        ("ファウル", num(fo.get("committed"))),
        ("警告", num(ca.get("yellow"))),
        ("退場", num(ca.get("red")) + num(ca.get("yellowred"))),
    ])


def page_match(fid):
    back_button()
    res = get_match(fid)
    if not res:
        st.error("試合データが見つかりません。")
        return
    m = res[0]
    fx, teams = m["fixture"], m["teams"]
    status = fx["status"]["short"]

    st.caption(f"{m['league']['name']}　{v(m['league'].get('round'), '')}")
    c1, c2, c3 = st.columns([2, 1.4, 2])
    with c1:
        st.image(teams["home"]["logo"], width=56)
        st.button(teams["home"]["name"], key="h_team", on_click=go, args=("team",),
                  kwargs={"team_id": teams["home"]["id"]})
    with c2:
        st.markdown(f"<h2 style='text-align:center'>{score_text(m)}</h2>", unsafe_allow_html=True)
        st.caption(STATUS_JP.get(status, status))
    with c3:
        st.image(teams["away"]["logo"], width=56)
        st.button(teams["away"]["name"], key="a_team", on_click=go, args=("team",),
                  kwargs={"team_id": teams["away"]["id"]})
    venue = fx.get("venue") or {}
    st.caption(f"{fmt_date(fx['date'])}　{v(venue.get('name'), '')}　主審: {v(fx.get('referee'))}")

    tab_ev, tab_stats, tab_lineup = st.tabs(["試合経過", "スタッツ", "メンバー"])
    with tab_ev:
        render_events(m)
    with tab_stats:
        render_stats(m)
    with tab_lineup:
        render_lineups(m, fid)


def render_events(m):
    events = m.get("events") or []
    if not events:
        st.info("試合経過のデータはありません。")
        return
    home_id = m["teams"]["home"]["id"]
    for e in events:
        t = e["time"]
        minute = f"{t['elapsed']}+{t['extra']}'" if t.get("extra") else f"{t['elapsed']}'"
        player = v((e.get("player") or {}).get("name"), "")
        other = v((e.get("assist") or {}).get("name"), "")
        etype, detail = e.get("type"), e.get("detail") or ""
        if etype == "Goal":
            if detail == "Own Goal":
                text = f"⚽ {player}（オウンゴール）"
            elif detail == "Penalty":
                text = f"⚽ {player}（PK）"
            elif detail == "Missed Penalty":
                text = f"❌ {player}（PK失敗）"
            else:
                text = f"⚽ {player}" + (f"　アシスト: {other}" if other else "")
        elif etype == "Card":
            text = f"{'🟥' if 'Red' in detail or 'Second' in detail else '🟨'} {player}"
        elif etype == "subst":
            text = f"🔁 {player} ⇄ {other}"
        elif etype == "Var":
            text = f"📺 VAR: {detail}（{player}）"
        else:
            text = f"{etype} {detail} {player}"
        side = "🏠" if e["team"]["id"] == home_id else "✈️"
        st.markdown(f"`{minute}` {side} {text}")


def render_stats(m):
    stats = m.get("statistics") or []
    if len(stats) < 2:
        st.info("スタッツはありません。")
        return
    home = {s["type"]: s["value"] for s in stats[0]["statistics"]}
    away = {s["type"]: s["value"] for s in stats[1]["statistics"]}
    order = [k for k in STAT_JP if k in home] + [k for k in home if k not in STAT_JP]
    rows = [{stats[0]["team"]["name"]: v(home.get(k), 0), "項目": STAT_JP.get(k, k),
             stats[1]["team"]["name"]: v(away.get(k), 0)} for k in order]
    st.dataframe(pd.DataFrame(rows).astype(str), hide_index=True, use_container_width=True)


def render_lineups(m, fid):
    lineups = m.get("lineups") or []
    if not lineups:
        st.info("メンバーのデータはありません。")
        return
    minutes = {}
    for team in m.get("players") or []:
        for p in team["players"]:
            minutes[p["player"]["id"]] = p["statistics"][0]["games"].get("minutes")

    st.caption("選手をタップすると、選手のページを開きます。")
    for lu in lineups:
        st.markdown(f"**{lu['team']['name']}**　{v(lu.get('formation'), '')}")
        st.caption("スタメン")
        for item in lu.get("startXI") or []:
            player_button(item["player"], fid)
        st.caption("ベンチ")
        for item in lu.get("substitutes") or []:
            p = item["player"]
            player_button(p, fid, suffix=" ▶出場" if minutes.get(p["id"]) else "")
        coach = (lu.get("coach") or {}).get("name")
        if coach:
            st.caption(f"監督: {coach}")
        st.divider()


def player_button(p, fid, suffix=""):
    if not p.get("id"):
        st.write(p.get("name"))
        return
    st.button(f"{v(p.get('number'), '')} {p['name']}　{POS_JP.get(p.get('pos'), '')}{suffix}",
              key=f"pl_{fid}_{p['id']}", use_container_width=True,
              on_click=go, args=("player",), kwargs={"player_id": p["id"]})


# ------------------------------------------------------------- main ----

def get_api_key():
    key = os.environ.get("API_FOOTBALL_KEY", "")
    if not key:
        try:
            key = st.secrets.get("API_FOOTBALL_KEY", "")
        except Exception:
            key = ""
    if not key:
        key = st.sidebar.text_input("API-Football のAPIキー", type="password")
    return key


def main():
    st.set_page_config(page_title="サッカーデータ", page_icon="⚽", layout="centered")
    st.session_state.setdefault("page", "home")

    key = get_api_key()
    if not key:
        st.title("⚽ サッカーデータ")
        st.info("APIキーが設定されていません。")
        return
    st.session_state["api_key"] = key

    now = datetime.now()
    this_season = now.year if now.month >= 7 else now.year - 1
    seasons = list(range(this_season, this_season - 10, -1))
    default = seasons.index(FREE_PLAN_LATEST) if FREE_PLAN_LATEST in seasons else 0
    season = st.sidebar.selectbox("シーズン", seasons, index=default, format_func=season_label)
    st.sidebar.caption("無料プランでは 2022/23〜2024/25 シーズンが見られます。")
    if "remaining" in st.session_state:
        st.sidebar.caption(f"今日の残りAPI回数: {st.session_state['remaining']}")

    try:
        page = st.session_state["page"]
        if page == "team":
            page_team(st.session_state["team_id"], season)
        elif page == "player":
            page_player(st.session_state["player_id"], season)
        elif page == "match":
            page_match(st.session_state["fixture_id"])
        else:
            page_home(season)
    except ApiError as e:
        st.error(f"APIエラー: {e.args[0]}")
        st.caption("無料プランでは 2022〜2024 年のシーズンしか見られません。"
                   "左上の「>>」からシーズンを変えるか、1日の回数上限（100回）に達していないか確認してください。")
        st.button("🏠 ホームに戻る", on_click=go_home)
    except requests.RequestException as e:
        st.error(f"通信エラー: {e}")


if __name__ == "__main__":
    main()
