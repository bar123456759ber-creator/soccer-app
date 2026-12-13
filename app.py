"""
サッカーデータアプリ（自分専用）
試合一覧 → 試合詳細 → 選手詳細

データ: API-Football (https://www.api-football.com)
起動:   streamlit run app.py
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

LEAGUES = {
    "プレミアリーグ": 39,
    "ラ・リーガ": 140,
    "セリエA": 135,
    "ブンデスリーガ": 78,
    "リーグ・アン": 61,
    "チャンピオンズリーグ": 2,
    "ヨーロッパリーグ": 3,
}

FINISHED = {"FT", "AET", "PEN", "AWD", "WO", "CANC", "ABD"}
STATUS_JP = {
    "TBD": "未定", "NS": "試合前", "1H": "前半", "HT": "ハーフタイム", "2H": "後半",
    "ET": "延長", "BT": "延長前", "P": "PK戦", "SUSP": "中断", "INT": "中断",
    "FT": "試合終了", "AET": "延長終了", "PEN": "PK終了", "PST": "延期",
    "CANC": "中止", "ABD": "中止", "AWD": "没収試合", "WO": "不戦勝", "LIVE": "試合中",
}
STAT_JP = {
    "Ball Possession": "ポゼッション",
    "expected_goals": "xG（ゴール期待値）",
    "Total Shots": "シュート",
    "Shots on Goal": "枠内シュート",
    "Shots off Goal": "枠外シュート",
    "Blocked Shots": "ブロックされたシュート",
    "Shots insidebox": "PA内シュート",
    "Shots outsidebox": "PA外シュート",
    "Total passes": "パス",
    "Passes accurate": "パス成功",
    "Passes %": "パス成功率",
    "Corner Kicks": "コーナーキック",
    "Offsides": "オフサイド",
    "Fouls": "ファウル",
    "Yellow Cards": "イエローカード",
    "Red Cards": "レッドカード",
    "Goalkeeper Saves": "セーブ",
    "goals_prevented": "防いだ失点",
}
POS_JP = {"G": "GK", "D": "DF", "M": "MF", "F": "FW"}


class ApiError(Exception):
    pass


# ---------------------------------------------------------------- API ----

def api_get(endpoint, params, ttl):
    """API呼び出し。結果はディスクに保存して無料枠（1日100回）を節約する。

    ttl: 秒数 / None（ずっと使い回す）/ 関数（レスポンスを見て秒数かNoneを返す）
    """
    raw = endpoint + json.dumps(params, sort_keys=True)
    path = CACHE_DIR / (hashlib.md5(raw.encode()).hexdigest() + ".json")

    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        limit = ttl(cached["response"]) if callable(ttl) else ttl
        if limit is None or time.time() - cached["saved_at"] < limit:
            return cached["response"]

    key = st.session_state.get("api_key", "")
    r = requests.get(
        f"{API_BASE}/{endpoint}",
        headers={"x-apisports-key": key},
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

    path.write_text(
        json.dumps({"saved_at": time.time(), "response": data["response"]}, ensure_ascii=False),
        encoding="utf-8",
    )
    return data["response"]


def is_finished(fixture_resp):
    try:
        return fixture_resp[0]["fixture"]["status"]["short"] in FINISHED
    except (IndexError, KeyError, TypeError):
        return False


def get_rounds(league, season):
    return api_get("fixtures/rounds", {"league": league, "season": season}, ttl=24 * 3600)


def get_current_round(league, season):
    try:
        res = api_get("fixtures/rounds", {"league": league, "season": season, "current": "true"}, ttl=3600)
        return res[0] if res else None
    except ApiError:
        return None


def get_fixtures(league, season, rnd):
    def ttl(resp):
        if resp and all(f["fixture"]["status"]["short"] in FINISHED for f in resp):
            return None
        return 600
    return api_get("fixtures", {"league": league, "season": season, "round": rnd, "timezone": TZ}, ttl=ttl)


def get_match(fid):
    # id指定だと、イベント・メンバー・スタッツ・選手成績が1回で全部取れる
    return api_get("fixtures", {"id": fid, "timezone": TZ},
                   ttl=lambda r: None if is_finished(r) else 60)


def get_player_season(pid, season):
    return api_get("players", {"id": pid, "season": season}, ttl=24 * 3600)


# ---------------------------------------------------------- helpers ----

def go(page, **kwargs):
    st.session_state["page"] = page
    for k, v in kwargs.items():
        st.session_state[k] = v


def v(x, default="-"):
    return default if x is None or x == "" else x


def round_label(r):
    if r.startswith("Regular Season - "):
        return f"第{r.split(' - ')[1]}節"
    return r


def fmt_date(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%m/%d(%a) %H:%M")
    except (ValueError, TypeError):
        return iso or ""


def score_text(m):
    gh, ga = m["goals"]["home"], m["goals"]["away"]
    if gh is None:
        return "vs"
    s = f"{gh} - {ga}"
    pen = m.get("score", {}).get("penalty") or {}
    if pen.get("home") is not None:
        s += f"（PK {pen['home']}-{pen['away']}）"
    return s


# ------------------------------------------------------------ pages ----

def page_list(league_name, league_id, season):
    st.title(f"⚽ {league_name}")
    st.caption(f"{season}/{str(season + 1)[-2:]} シーズン")

    rounds = get_rounds(league_id, season)
    if not rounds:
        st.info("このシーズンの試合データがありません。")
        return

    current = get_current_round(league_id, season)
    idx = rounds.index(current) if current in rounds else len(rounds) - 1
    rnd = st.selectbox("節", rounds, index=idx, format_func=round_label)

    fixtures = sorted(get_fixtures(league_id, season, rnd), key=lambda f: f["fixture"]["timestamp"])
    if not fixtures:
        st.info("試合がありません。")
        return

    for f in fixtures:
        status = f["fixture"]["status"]["short"]
        home, away = f["teams"]["home"]["name"], f["teams"]["away"]["name"]
        with st.container(border=True):
            st.caption(f"{fmt_date(f['fixture']['date'])}　{STATUS_JP.get(status, status)}")
            st.button(
                f"{home}　{score_text(f)}　{away}",
                key=f"fx_{f['fixture']['id']}",
                use_container_width=True,
                on_click=go, args=("match",), kwargs={"fixture_id": f["fixture"]["id"]},
            )


def page_match(fid):
    st.button("← 試合一覧", on_click=go, args=("list",))
    res = get_match(fid)
    if not res:
        st.error("試合データが見つかりません。")
        return
    m = res[0]
    fx, teams = m["fixture"], m["teams"]
    status = fx["status"]["short"]

    c1, c2, c3 = st.columns([2, 1.4, 2])
    with c1:
        st.image(teams["home"]["logo"], width=56)
        st.markdown(f"**{teams['home']['name']}**")
    with c2:
        st.markdown(f"<h2 style='text-align:center'>{score_text(m)}</h2>", unsafe_allow_html=True)
        st.caption(STATUS_JP.get(status, status))
    with c3:
        st.image(teams["away"]["logo"], width=56)
        st.markdown(f"**{teams['away']['name']}**")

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
        st.info("試合経過のデータはまだありません。")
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
            icon = "🟥" if "Red" in detail or "Second" in detail else "🟨"
            text = f"{icon} {player}"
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
        st.info("スタッツはまだありません。")
        return
    home = {s["type"]: s["value"] for s in stats[0]["statistics"]}
    away = {s["type"]: s["value"] for s in stats[1]["statistics"]}
    order = [k for k in STAT_JP if k in home] + [k for k in home if k not in STAT_JP]
    rows = [{
        stats[0]["team"]["name"]: v(home.get(k), 0),
        "項目": STAT_JP.get(k, k),
        stats[1]["team"]["name"]: v(away.get(k), 0),
    } for k in order]
    df = pd.DataFrame(rows).astype(str)
    st.dataframe(df, hide_index=True, use_container_width=True)


def render_lineups(m, fid):
    lineups = m.get("lineups") or []
    if not lineups:
        st.info("メンバーはまだ発表されていません。")
        return

    # 出場時間を引けるようにしておく（途中出場の判定用）
    minutes = {}
    for team in m.get("players") or []:
        for p in team["players"]:
            g = p["statistics"][0]["games"]
            minutes[p["player"]["id"]] = g.get("minutes")

    cols = st.columns(len(lineups))
    for col, lu in zip(cols, lineups):
        team_id = lu["team"]["id"]
        with col:
            st.markdown(f"**{lu['team']['name']}**　{v(lu.get('formation'), '')}")
            st.caption("スタメン")
            for item in lu.get("startXI") or []:
                player_button(item["player"], team_id, fid)
            st.caption("ベンチ")
            for item in lu.get("substitutes") or []:
                p = item["player"]
                played = minutes.get(p["id"])
                player_button(p, team_id, fid, suffix=" ▶出場" if played else "")
            coach = (lu.get("coach") or {}).get("name")
            if coach:
                st.caption(f"監督: {coach}")


def player_button(p, team_id, fid, suffix=""):
    num = v(p.get("number"), "")
    pos = POS_JP.get(p.get("pos"), "")
    st.button(
        f"{num} {p['name']}　{pos}{suffix}",
        key=f"pl_{fid}_{team_id}_{p['id']}",
        use_container_width=True,
        on_click=go, args=("player",),
        kwargs={"fixture_id": fid, "player_id": p["id"], "team_id": team_id},
    )


def page_player(fid, pid, team_id, season):
    st.button("← 試合詳細", on_click=go, args=("match",))
    m = get_match(fid)[0]

    entry = None
    for team in m.get("players") or []:
        if team["team"]["id"] == team_id:
            entry = next((p for p in team["players"] if p["player"]["id"] == pid), None)

    if entry is None:
        st.info("この試合の選手データはありません（出場していない、またはデータ未提供）。")
        show_season_button(pid, season)
        return

    info, s = entry["player"], entry["statistics"][0]
    g = s["games"]

    c1, c2 = st.columns([1, 3])
    with c1:
        if info.get("photo"):
            st.image(info["photo"], width=90)
    with c2:
        st.subheader(info["name"])
        role = "途中出場" if g.get("substitute") else "先発"
        cap = "　©キャプテン" if g.get("captain") else ""
        st.caption(f"{POS_JP.get(g.get('position'), '')}　背番号 {v(g.get('number'))}　{role}{cap}")

    played = g.get("minutes")
    if not played:
        st.info("この試合には出場していません。")
        show_season_button(pid, season)
        return

    a, b = st.columns(2)
    a.metric("出場時間", f"{played}分")
    b.metric("評価点", v(g.get("rating")))

    shots, goals, passes = s.get("shots") or {}, s.get("goals") or {}, s.get("passes") or {}
    tackles, duels, dribbles = s.get("tackles") or {}, s.get("duels") or {}, s.get("dribbles") or {}
    fouls, cards = s.get("fouls") or {}, s.get("cards") or {}

    st.markdown("#### 攻撃")
    metric_row([
        ("ゴール", v(goals.get("total"), 0)),
        ("アシスト", v(goals.get("assists"), 0)),
        ("シュート（枠内）", f"{v(shots.get('total'), 0)}（{v(shots.get('on'), 0)}）"),
        ("ドリブル成功", f"{v(dribbles.get('success'), 0)}/{v(dribbles.get('attempts'), 0)}"),
    ])

    st.markdown("#### パス")
    total = passes.get("total") or 0
    acc_raw = passes.get("accuracy")
    if isinstance(acc_raw, str) and acc_raw.endswith("%"):
        rate = acc_raw
    else:
        try:
            rate = f"{int(acc_raw) / total * 100:.0f}%" if total else "-"
        except (TypeError, ValueError):
            rate = "-"
    metric_row([
        ("パス数", total),
        ("成功率", rate),
        ("キーパス", v(passes.get("key"), 0)),
    ])

    st.markdown("#### 守備")
    metric_row([
        ("タックル", v(tackles.get("total"), 0)),
        ("インターセプト", v(tackles.get("interceptions"), 0)),
        ("ブロック", v(tackles.get("blocks"), 0)),
        ("デュエル勝利", f"{v(duels.get('won'), 0)}/{v(duels.get('total'), 0)}"),
    ])

    if g.get("position") == "G":
        st.markdown("#### GK")
        metric_row([
            ("セーブ", v(goals.get("saves"), 0)),
            ("失点", v(goals.get("conceded"), 0)),
        ])

    st.markdown("#### その他")
    metric_row([
        ("被ファウル", v(fouls.get("drawn"), 0)),
        ("ファウル", v(fouls.get("committed"), 0)),
        ("警告/退場", f"{v(cards.get('yellow'), 0)}/{v(cards.get('red'), 0)}"),
        ("オフサイド", v(s.get("offsides"), 0)),
    ])

    st.divider()
    show_season_button(pid, season)


def metric_row(items):
    cols = st.columns(len(items))
    for col, (label, value) in zip(cols, items):
        col.metric(label, value)


def show_season_button(pid, season):
    key = f"season_{pid}_{season}"
    if st.button("今シーズンの成績を見る（API 1回）", key=f"btn_{key}"):
        st.session_state[key] = True
    if not st.session_state.get(key):
        return
    res = get_player_season(pid, season)
    if not res:
        st.info("シーズン成績のデータがありません。")
        return
    rows = []
    for s in res[0]["statistics"]:
        g, goals = s["games"], s["goals"]
        rows.append({
            "大会": s["league"]["name"],
            "チーム": s["team"]["name"],
            "出場": v(g.get("appearences"), 0),
            "分": v(g.get("minutes"), 0),
            "ゴール": v(goals.get("total"), 0),
            "アシスト": v(goals.get("assists"), 0),
            "評価点": (str(round(float(g["rating"]), 2)) if g.get("rating") else "-"),
        })
    st.dataframe(pd.DataFrame(rows).astype(str), hide_index=True, use_container_width=True)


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
    st.session_state.setdefault("page", "list")

    key = get_api_key()
    if not key:
        st.title("⚽ サッカーデータ")
        st.info("左のサイドバーに API-Football のAPIキーを入れてください。\n\n"
                "キーは https://dashboard.api-football.com で無料登録すると発行されます。")
        return
    st.session_state["api_key"] = key

    now = datetime.now()
    this_season = now.year if now.month >= 7 else now.year - 1
    seasons = list(range(this_season, this_season - 10, -1))

    league_name = st.sidebar.selectbox("リーグ", list(LEAGUES), on_change=go, args=("list",))
    season = st.sidebar.selectbox(
        "シーズン", seasons, format_func=lambda y: f"{y}/{str(y + 1)[-2:]}",
        on_change=go, args=("list",),
    )
    if "remaining" in st.session_state:
        st.sidebar.caption(f"今日の残りAPI回数: {st.session_state['remaining']}")
    st.sidebar.caption("一度見たデータは保存されるので、2回目以降は回数を使いません。")

    try:
        page = st.session_state["page"]
        if page == "match":
            page_match(st.session_state["fixture_id"])
        elif page == "player":
            page_player(st.session_state["fixture_id"], st.session_state["player_id"],
                        st.session_state["team_id"], season)
        else:
            page_list(league_name, LEAGUES[league_name], season)
    except ApiError as e:
        st.error(f"APIエラー: {e.args[0]}")
        st.caption("無料プランでは選べるシーズンが限られている場合があります。"
                   "別のシーズンを試すか、1日の回数上限に達していないか確認してください。")
    except requests.RequestException as e:
        st.error(f"通信エラー: {e}")


if __name__ == "__main__":
    main()
