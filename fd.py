"""
football-data.org（無料プラン）から「今シーズン」の試合結果・順位表・得点ランキングを取る。

無料プランの制限:
  - 1分あたり10回まで → 結果を保存して呼び出しを減らす
  - 主要12大会のみ、選手ごとの細かい成績やメンバー表はなし
"""

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path

import requests

FD_BASE = "https://api.football-data.org/v4"
CACHE_DIR = Path(__file__).parent / ".cache" / "fd"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

COMPS = {
    "プレミアリーグ": "PL",
    "ラ・リーガ": "PD",
    "セリエA": "SA",
    "ブンデスリーガ": "BL1",
    "リーグ・アン": "FL1",
    "エールディヴィジ": "DED",
    "プリメイラ・リーガ": "PPL",
    "UEFAチャンピオンズリーグ": "CL",
    "チャンピオンシップ（イングランド2部）": "ELC",
    "ブラジル・セリエA": "BSA",
}

STAGE_JA = {
    "REGULAR_SEASON": "", "LEAGUE_STAGE": "リーグフェーズ", "GROUP_STAGE": "グループステージ",
    "PLAYOFFS": "プレーオフ", "LAST_32": "ラウンド32", "LAST_16": "ラウンド16",
    "QUARTER_FINALS": "準々決勝", "SEMI_FINALS": "準決勝", "THIRD_PLACE": "3位決定戦", "FINAL": "決勝",
}

STATUS_JA = {
    "SCHEDULED": "試合前", "TIMED": "試合前", "IN_PLAY": "試合中", "PAUSED": "ハーフタイム",
    "LIVE": "試合中", "FINISHED": "試合終了", "POSTPONED": "延期", "SUSPENDED": "中断",
    "CANCELLED": "中止", "AWARDED": "没収試合",
}


class FdError(Exception):
    pass


def fd_get(path, params, ttl, token):
    raw = path + json.dumps(params or {}, sort_keys=True)
    cpath = CACHE_DIR / (hashlib.md5(raw.encode()).hexdigest() + ".json")
    if cpath.exists():
        cached = json.loads(cpath.read_text(encoding="utf-8"))
        if ttl is None or time.time() - cached["saved_at"] < ttl:
            return cached["data"]
    else:
        cached = None

    if not token:
        raise FdError("football-data.org のキーがまだ設定されていません。")
    try:
        r = requests.get(f"{FD_BASE}{path}", headers={"X-Auth-Token": token},
                         params=params or {}, timeout=20)
    except requests.RequestException:
        if cached:
            return cached["data"]
        raise FdError("football-data.org に接続できませんでした。少し待ってから開き直してください。")

    if r.status_code == 429:
        if cached:  # 回数オーバーのときは古いデータでも表示する
            return cached["data"]
        raise FdError("1分あたりの回数上限（10回）に達しました。1分ほど待ってから開き直してください。")
    if r.status_code in (401, 403):
        if cached:
            return cached["data"]
        raise FdError("このデータは無料プランでは見られないか、キーが正しくありません。")
    if r.status_code >= 400:
        if cached:
            return cached["data"]
        raise FdError(f"football-data.org でエラーが起きました（{r.status_code}）。")

    data = r.json()
    cpath.write_text(json.dumps({"saved_at": time.time(), "data": data}, ensure_ascii=False),
                     encoding="utf-8")
    return data


def standings(code, token):
    return fd_get(f"/competitions/{code}/standings", None, 600, token)


def matches(code, token):
    return fd_get(f"/competitions/{code}/matches", None, 600, token)


def scorers(code, token):
    return fd_get(f"/competitions/{code}/scorers", {"limit": 20}, 3600, token)


def team(team_id, token):
    return fd_get(f"/teams/{team_id}", None, 24 * 3600, token)


def team_matches(team_id, season, token):
    return fd_get(f"/teams/{team_id}/matches", {"season": season}, 600, token)


AF_LEAGUE = {"PL": 39, "PD": 140, "SA": 135, "BL1": 78, "FL1": 61, "DED": 88,
             "PPL": 94, "CL": 2, "ELC": 40, "BSA": 71}


def emblem(code):
    return f"https://crests.football-data.org/{code}.png"


def week_matches(token):
    """前後数日の、主要大会の試合"""
    from datetime import timedelta
    today = datetime.utcnow().date()
    return fd_get("/matches", {"dateFrom": str(today - timedelta(days=3)),
                               "dateTo": str(today + timedelta(days=4))}, 600, token)


def stage_label(m):
    stage = STAGE_JA.get(m.get("stage"), m.get("stage") or "")
    md = m.get("matchday")
    if m.get("stage") in (None, "REGULAR_SEASON"):
        return f"第{md}節" if md else ""
    if md and m.get("stage") in ("LEAGUE_STAGE", "GROUP_STAGE"):
        return f"{stage} 第{md}節"
    return stage


def jst(utc):
    """'2026-12-13T15:00:00Z' → 日本時間の datetime"""
    try:
        d = datetime.fromisoformat(utc.replace("Z", "+00:00"))
        from datetime import timedelta, timezone
        return d.astimezone(timezone(timedelta(hours=9)))
    except (ValueError, AttributeError):
        return None


def score(m):
    ft = (m.get("score") or {}).get("fullTime") or {}
    if ft.get("home") is None:
        return "vs"
    s = f"{ft['home']} - {ft['away']}"
    pen = (m.get("score") or {}).get("penalties") or {}
    if pen.get("home") is not None:
        s += f"（PK {pen['home']}-{pen['away']}）"
    return s


def half(m):
    ht = (m.get("score") or {}).get("halfTime") or {}
    if ht.get("home") is None:
        return ""
    return f"前半 {ht['home']}-{ht['away']}"


def pos_group(p):
    p = (p or "").lower()
    if "goal" in p:
        return "GK"
    if "back" in p or "defen" in p:
        return "DF"
    if "midfield" in p:
        return "MF"
    if p:
        return "FW"
    return "その他"
