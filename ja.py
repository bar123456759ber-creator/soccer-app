"""
日本語化のための辞書と、選手名・チーム名などの日本語名を探す仕組み。

API-Football は英語でしかデータを返さないので、
  1. よく出る言葉（リーグ名・国名・節など）は辞書で置き換え
  2. 選手名・チーム名・スタジアム名などは Wikidata（Wikipedia のデータベース）で日本語名を検索
という二段構えで日本語にする。見つからないものは英語のまま表示する。
一度調べた名前は保存しておくので、2回目からはすぐに表示される。
"""

import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

CACHE_DIR = Path(__file__).parent / ".cache" / "ja"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

WD_API = "https://www.wikidata.org/w/api.php"
UA = {"User-Agent": "personal-soccer-data-app/1.0 (Streamlit; personal use)"}

ENABLED = True  # サイドバーのスイッチで切り替え

# ------------------------------------------------------------ 辞書 ----

LEAGUE_JA = {
    "Premier League": "プレミアリーグ", "La Liga": "ラ・リーガ", "Serie A": "セリエA",
    "Bundesliga": "ブンデスリーガ", "Ligue 1": "リーグ・アン", "Eredivisie": "エールディヴィジ",
    "Primeira Liga": "プリメイラ・リーガ", "Championship": "チャンピオンシップ",
    "2. Bundesliga": "ブンデスリーガ2部", "Serie B": "セリエB", "Segunda División": "ラ・リーガ2部",
    "Ligue 2": "リーグ・ドゥ", "Premiership": "スコティッシュ・プレミアシップ",
    "UEFA Champions League": "UEFAチャンピオンズリーグ", "UEFA Europa League": "UEFAヨーロッパリーグ",
    "UEFA Europa Conference League": "UEFAカンファレンスリーグ",
    "UEFA Conference League": "UEFAカンファレンスリーグ", "UEFA Super Cup": "UEFAスーパーカップ",
    "FA Cup": "FAカップ", "League Cup": "リーグカップ", "EFL Cup": "リーグカップ",
    "Community Shield": "コミュニティ・シールド", "Copa del Rey": "コパ・デル・レイ",
    "Super Cup": "スーパーカップ", "Supercopa de España": "スーペルコパ",
    "DFB Pokal": "DFBポカール", "Super Cup Germany": "DFLスーパーカップ",
    "Coppa Italia": "コッパ・イタリア", "Super Coppa": "スーペルコッパ",
    "Coupe de France": "クープ・ドゥ・フランス", "Trophée des Champions": "トロフェ・デ・シャンピオン",
    "KNVB Beker": "KNVBカップ", "Taça de Portugal": "タッサ・デ・ポルトガル",
    "Friendlies Clubs": "クラブ親善試合", "Club Friendlies": "クラブ親善試合", "Friendlies": "国際親善試合",
    "World Cup": "ワールドカップ", "FIFA Club World Cup": "FIFAクラブワールドカップ",
    "Euro Championship": "EURO（欧州選手権）", "UEFA Nations League": "UEFAネーションズリーグ",
    "Copa America": "コパ・アメリカ", "Africa Cup of Nations": "アフリカネーションズカップ",
    "Asian Cup": "AFCアジアカップ", "J1 League": "J1リーグ",
    "World Cup - Qualification Europe": "W杯欧州予選",
    "World Cup - Qualification Asia": "W杯アジア予選",
    "World Cup - Qualification South America": "W杯南米予選",
    "Euro Championship - Qualification": "EURO予選", "Olympics Men": "オリンピック",
}

COUNTRY_JA = {
    "England": "イングランド", "Scotland": "スコットランド", "Wales": "ウェールズ",
    "Northern Ireland": "北アイルランド", "Ireland": "アイルランド", "Republic of Ireland": "アイルランド",
    "Spain": "スペイン", "Germany": "ドイツ", "Italy": "イタリア", "France": "フランス",
    "Netherlands": "オランダ", "Portugal": "ポルトガル", "Belgium": "ベルギー",
    "Switzerland": "スイス", "Austria": "オーストリア", "Denmark": "デンマーク", "Sweden": "スウェーデン",
    "Norway": "ノルウェー", "Finland": "フィンランド", "Iceland": "アイスランド", "Poland": "ポーランド",
    "Czech Republic": "チェコ", "Czechia": "チェコ", "Slovakia": "スロバキア", "Hungary": "ハンガリー",
    "Croatia": "クロアチア", "Serbia": "セルビア", "Slovenia": "スロベニア",
    "Bosnia and Herzegovina": "ボスニア・ヘルツェゴビナ", "Montenegro": "モンテネグロ",
    "North Macedonia": "北マケドニア", "Albania": "アルバニア", "Kosovo": "コソボ",
    "Greece": "ギリシャ", "Turkey": "トルコ", "Türkiye": "トルコ", "Romania": "ルーマニア",
    "Bulgaria": "ブルガリア", "Ukraine": "ウクライナ", "Russia": "ロシア", "Georgia": "ジョージア",
    "Armenia": "アルメニア", "Israel": "イスラエル", "Luxembourg": "ルクセンブルク",
    "Brazil": "ブラジル", "Argentina": "アルゼンチン", "Uruguay": "ウルグアイ", "Colombia": "コロンビア",
    "Chile": "チリ", "Ecuador": "エクアドル", "Paraguay": "パラグアイ", "Peru": "ペルー",
    "Venezuela": "ベネズエラ", "Bolivia": "ボリビア", "Mexico": "メキシコ", "USA": "アメリカ",
    "United States": "アメリカ", "Canada": "カナダ", "Jamaica": "ジャマイカ", "Costa Rica": "コスタリカ",
    "Panama": "パナマ", "Honduras": "ホンジュラス",
    "Japan": "日本", "Korea Republic": "韓国", "South Korea": "韓国", "China": "中国",
    "China PR": "中国", "Australia": "オーストラリア", "Iran": "イラン", "Saudi Arabia": "サウジアラビア",
    "Qatar": "カタール", "Uzbekistan": "ウズベキスタン", "New Zealand": "ニュージーランド",
    "Morocco": "モロッコ", "Algeria": "アルジェリア", "Tunisia": "チュニジア", "Egypt": "エジプト",
    "Senegal": "セネガル", "Nigeria": "ナイジェリア", "Ghana": "ガーナ", "Cameroon": "カメルーン",
    "Côte d'Ivoire": "コートジボワール", "Ivory Coast": "コートジボワール", "Mali": "マリ",
    "Guinea": "ギニア", "Burkina Faso": "ブルキナファソ", "Gabon": "ガボン", "DR Congo": "コンゴ民主共和国",
    "Congo DR": "コンゴ民主共和国", "Congo": "コンゴ共和国", "South Africa": "南アフリカ",
    "Angola": "アンゴラ", "Cape Verde": "カーボベルデ", "Cape Verde Islands": "カーボベルデ",
    "Guinea-Bissau": "ギニアビサウ", "Gambia": "ガンビア", "Zambia": "ザンビア", "Benin": "ベナン",
    "Togo": "トーゴ", "Equatorial Guinea": "赤道ギニア", "Mozambique": "モザンビーク",
    "Suriname": "スリナム", "Curaçao": "キュラソー", "World": "世界",
}

TEAM_JA = {
    # プレミアリーグ
    "Arsenal": "アーセナル", "Aston Villa": "アストン・ヴィラ", "Bournemouth": "ボーンマス",
    "Brentford": "ブレントフォード", "Brighton": "ブライトン", "Burnley": "バーンリー",
    "Chelsea": "チェルシー", "Crystal Palace": "クリスタル・パレス", "Everton": "エヴァートン",
    "Fulham": "フラム", "Ipswich": "イプスウィッチ", "Leeds": "リーズ", "Leicester": "レスター",
    "Liverpool": "リヴァプール", "Luton": "ルートン", "Manchester City": "マンチェスター・シティ",
    "Manchester United": "マンチェスター・ユナイテッド", "Newcastle": "ニューカッスル",
    "Nottingham Forest": "ノッティンガム・フォレスト", "Sheffield Utd": "シェフィールド・ユナイテッド",
    "Southampton": "サウサンプトン", "Sunderland": "サンダーランド", "Tottenham": "トッテナム",
    "West Ham": "ウェストハム", "Wolves": "ウルヴァーハンプトン",
    # ラ・リーガ
    "Real Madrid": "レアル・マドリード", "Barcelona": "バルセロナ", "Atletico Madrid": "アトレティコ・マドリード",
    "Athletic Club": "アスレティック・ビルバオ", "Villarreal": "ビジャレアル", "Real Betis": "レアル・ベティス",
    "Real Sociedad": "レアル・ソシエダ", "Sevilla": "セビージャ", "Valencia": "バレンシア",
    "Girona": "ジローナ", "Osasuna": "オサスナ", "Celta Vigo": "セルタ", "Rayo Vallecano": "ラージョ・バジェカーノ",
    "Mallorca": "マジョルカ", "Getafe": "ヘタフェ", "Alaves": "アラベス", "Las Palmas": "ラス・パルマス",
    "Espanyol": "エスパニョール", "Leganes": "レガネス", "Valladolid": "バジャドリード",
    "Granada CF": "グラナダ", "Cadiz": "カディス", "Almeria": "アルメリア", "Levante": "レバンテ",
    "Elche": "エルチェ", "Oviedo": "オビエド",
    # ブンデスリーガ
    "Bayern München": "バイエルン・ミュンヘン", "Bayern Munich": "バイエルン・ミュンヘン",
    "Borussia Dortmund": "ボルシア・ドルトムント", "Bayer Leverkusen": "バイエル・レバークーゼン",
    "RB Leipzig": "RBライプツィヒ", "Eintracht Frankfurt": "アイントラハト・フランクフルト",
    "VfB Stuttgart": "シュトゥットガルト", "SC Freiburg": "フライブルク", "VfL Wolfsburg": "ヴォルフスブルク",
    "Borussia Mönchengladbach": "ボルシアMG", "Werder Bremen": "ヴェルダー・ブレーメン",
    "1899 Hoffenheim": "ホッフェンハイム", "1. FC Heidenheim": "ハイデンハイム", "FSV Mainz 05": "マインツ",
    "FC Augsburg": "アウクスブルク", "Union Berlin": "ウニオン・ベルリン", "FC St. Pauli": "ザンクトパウリ",
    "Holstein Kiel": "ホルシュタイン・キール", "VfL Bochum": "ボーフム", "1. FC Köln": "ケルン",
    "Hamburger SV": "ハンブルガーSV", "SV Darmstadt 98": "ダルムシュタット",
    # セリエA
    "Inter": "インテル", "AC Milan": "ACミラン", "Juventus": "ユヴェントス", "Napoli": "ナポリ",
    "AS Roma": "ローマ", "Lazio": "ラツィオ", "Atalanta": "アタランタ", "Fiorentina": "フィオレンティーナ",
    "Bologna": "ボローニャ", "Torino": "トリノ", "Udinese": "ウディネーゼ", "Genoa": "ジェノア",
    "Como": "コモ", "Lecce": "レッチェ", "Cagliari": "カリアリ", "Empoli": "エンポリ", "Parma": "パルマ",
    "Verona": "ヴェローナ", "Monza": "モンツァ", "Venezia": "ヴェネツィア", "Sassuolo": "サッスオーロ",
    "Salernitana": "サレルニターナ", "Frosinone": "フロジノーネ", "Pisa": "ピサ", "Cremonese": "クレモネーゼ",
    # リーグ・アン
    "Paris Saint Germain": "パリ・サンジェルマン", "Marseille": "マルセイユ", "Monaco": "モナコ",
    "Lille": "リール", "Lyon": "リヨン", "Nice": "ニース", "Lens": "ランス", "Rennes": "レンヌ",
    "Stade Brestois 29": "ブレスト", "Brest": "ブレスト", "Strasbourg": "ストラスブール",
    "Toulouse": "トゥールーズ", "Reims": "スタッド・ランス", "Nantes": "ナント", "Montpellier": "モンペリエ",
    "Auxerre": "オセール", "Angers": "アンジェ", "Saint Etienne": "サンテティエンヌ", "Le Havre": "ル・アーヴル",
    "Lorient": "ロリアン", "Metz": "メス", "Paris FC": "パリFC",
    # その他の主なクラブ
    "Ajax": "アヤックス", "PSV Eindhoven": "PSV", "Feyenoord": "フェイエノールト", "AZ Alkmaar": "AZ",
    "Twente": "トゥウェンテ", "Benfica": "ベンフィカ", "FC Porto": "ポルト", "Sporting CP": "スポルティング",
    "SC Braga": "ブラガ", "Celtic": "セルティック", "Rangers": "レンジャーズ",
    "Galatasaray": "ガラタサライ", "Fenerbahce": "フェネルバフチェ", "Club Brugge KV": "クラブ・ブルッヘ",
    "Shakhtar Donetsk": "シャフタール・ドネツク", "Red Bull Salzburg": "ザルツブルク",
}

ROUND_EXACT = {
    "Round of 32": "ラウンド32", "Round of 16": "ラウンド16", "Quarter-finals": "準々決勝",
    "Semi-finals": "準決勝", "Final": "決勝", "3rd Place Final": "3位決定戦",
    "Knockout Round Play-offs": "決勝トーナメント・プレーオフ", "Play-offs": "プレーオフ",
    "Preliminary Round": "予備予選", "Relegation Round": "残留争い",
}

VAR_JA = {
    "Goal cancelled": "ゴール取り消し", "Goal Disallowed": "ゴール取り消し", "Goal confirmed": "ゴール確定",
    "Penalty confirmed": "PK確定", "Penalty cancelled": "PK取り消し", "Card upgrade": "カード変更",
    "Card reviewed": "カード確認",
}

KIND_WORDS = {
    "player": ("football player", "footballer", "soccer player", "サッカー選手", "フットボール選手"),
    "coach": ("football manager", "football coach", "manager", "footballer", "football player",
              "監督", "サッカー選手", "指導者"),
    "team": ("football club", "football team", "soccer club", "soccer team",
             "サッカークラブ", "サッカーチーム", "フットボールクラブ", "代表"),
    "venue": ("stadium", "arena", "ground", "スタジアム", "競技場", "アリーナ"),
    "league": ("league", "cup", "competition", "tournament", "championship",
               "リーグ", "カップ", "大会", "選手権", "杯"),
    "referee": ("referee", "審判"),
}

# ------------------------------------------------------- キャッシュ ----

_MEM = {}
_LOCK = threading.Lock()


def _path(key):
    return CACHE_DIR / (hashlib.md5(json.dumps(key, ensure_ascii=False).encode()).hexdigest() + ".json")


def _get(key):
    k = json.dumps(key, ensure_ascii=False)
    with _LOCK:
        if k in _MEM:
            return _MEM[k]
    p = _path(key)
    if p.exists():
        try:
            val = json.loads(p.read_text(encoding="utf-8"))["v"]
        except Exception:
            return None
        with _LOCK:
            _MEM[k] = val
        return val
    return None


def _set(key, val):
    with _LOCK:
        _MEM[json.dumps(key, ensure_ascii=False)] = val
    try:
        _path(key).write_text(json.dumps({"v": val, "t": time.time()}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------- Wikidata 検索 ----

def wikidata(text, kind, initial=None):
    """Wikidata で text を探し、種類（選手・クラブなど）が合う最初の項目の日本語名を返す。
    見つからなければ空文字。"""
    if not text:
        return ""
    key = ("wd", kind, text, initial or "")
    hit = _get(key)
    if hit is not None:
        return hit
    try:
        r = requests.get(WD_API, headers=UA, timeout=8, params={
            "action": "wbsearchentities", "search": text, "language": "en", "uselang": "ja",
            "type": "item", "limit": 20 if initial else 8, "format": "json",
        })
        items = r.json().get("search", [])
    except Exception:
        return ""  # 通信エラーは保存しない（次回また試す）

    words = KIND_WORDS[kind]
    result = ""
    for it in items:
        disp = it.get("display") or {}
        desc = ((disp.get("description") or {}).get("value") or it.get("description") or "").lower()
        if not any(w in desc for w in words):
            continue
        if initial:  # 「B. Saka」のような省略名：頭文字と名字が合うものだけ
            en = ((it.get("match") or {}).get("text") or it.get("label") or "")
            if not en.startswith(initial) or text.lower() not in en.lower():
                continue
        label = disp.get("label") or {}
        if label.get("language") == "ja":
            result = label.get("value", "")
        break
    _set(key, result)
    return result


def wikidata_en(text, kind):
    """日本語の名前（例：サカ、三笘薫）から英語名を探す。検索に使う。見つからなければ空文字。"""
    if not text:
        return ""
    key = ("wd_en", kind, text)
    hit = _get(key)
    if hit is not None:
        return hit
    try:
        r = requests.get(WD_API, headers=UA, timeout=8, params={
            "action": "wbsearchentities", "search": text, "language": "ja", "uselang": "en",
            "type": "item", "limit": 10, "format": "json",
        })
        items = r.json().get("search", [])
    except Exception:
        return ""
    words = KIND_WORDS[kind]
    result = ""
    for it in items:
        disp = it.get("display") or {}
        desc = ((disp.get("description") or {}).get("value") or it.get("description") or "").lower()
        if not any(w in desc for w in words):
            continue
        label = (disp.get("label") or {}).get("value") or it.get("label") or ""
        if label and all(ord(c) < 0x250 for c in label):  # ラテン文字の名前だけ使う
            result = label
        break
    _set(key, result)
    return result


WD_CLASS = {
    "player": "haswbstatement:P106=Q937857",   # 職業：サッカー選手
    "team": "haswbstatement:P31=Q476028",      # サッカークラブ
}


def wikidata_search_en(text, kind, limit=3):
    """日本語の一部（例：サカ、三笘）からでも探せる全文検索。英語名の候補を返す。"""
    if not text:
        return []
    key = ("wd_s", kind, text, limit)
    hit = _get(key)
    if hit is not None:
        return hit
    try:
        r = requests.get(WD_API, headers=UA, timeout=8, params={
            "action": "query", "list": "search", "srsearch": f"{text} {WD_CLASS[kind]}",
            "srnamespace": 0, "srlimit": limit, "format": "json",
        })
        ids = [x["title"] for x in r.json().get("query", {}).get("search", [])]
        names = []
        if ids:
            r2 = requests.get(WD_API, headers=UA, timeout=8, params={
                "action": "wbgetentities", "ids": "|".join(ids), "props": "labels",
                "languages": "en", "format": "json",
            })
            ents = r2.json().get("entities", {})
            for i in ids:
                lab = ((ents.get(i) or {}).get("labels") or {}).get("en")
                if lab and lab.get("value"):
                    names.append(lab["value"])
    except Exception:
        return []
    _set(key, names)
    return names


def prefetch(fn, args_list):
    """たくさんの名前をまとめて（並行して）調べておく"""
    if not ENABLED or not args_list:
        return
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(lambda a: fn(*a), args_list))


# ---------------------------------------------------- 変換の関数 ----

_ABBR = re.compile(r"^([A-ZÀ-Ý])\.\s*(.+)$")


def player(pid, name, full=None):
    """選手名を日本語に。pid（選手ID）ごとに結果を覚えておく。"""
    if not ENABLED or not name:
        return name or ""
    key = ("pid", pid)
    hit = _get(key) if pid else None
    if hit:
        return hit
    if hit == "" and not full:
        return name

    res = ""
    m = _ABBR.match(name)
    if m:
        res = wikidata(m.group(2), "player", initial=m.group(1))
    else:
        res = wikidata(name, "player")
    if not res and full and full.strip() and full.strip() != name:
        res = wikidata(full.strip(), "player")
    if pid and (res or full):
        _set(key, res)
    return res or name


def coach(name):
    if not ENABLED or not name:
        return name or ""
    m = _ABBR.match(name)
    res = wikidata(m.group(2), "coach", initial=m.group(1)) if m else wikidata(name, "coach")
    return res or name


def team(name):
    if not ENABLED or not name:
        return name or ""
    if name in TEAM_JA:
        return TEAM_JA[name]
    if name in COUNTRY_JA:  # 代表チーム
        return COUNTRY_JA[name] + "代表"
    return wikidata(name, "team") or name


def league(name):
    if not ENABLED or not name:
        return name or ""
    return LEAGUE_JA.get(name) or wikidata(name, "league") or name


def country(name):
    if not ENABLED or not name:
        return name or ""
    return COUNTRY_JA.get(name, name)


def venue(name):
    if not ENABLED or not name:
        return name or ""
    return wikidata(name, "venue") or name


def referee(text):
    """「Michael Oliver, England」→「マイケル・オリヴァー（イングランド）」"""
    if not ENABLED or not text:
        return text or ""
    name, _, ctry = text.partition(",")
    name, ctry = name.strip(), ctry.strip()
    ja_name = wikidata(name, "referee") or name
    return f"{ja_name}（{country(ctry)}）" if ctry else ja_name


def round_name(r):
    if not r:
        return ""
    if not ENABLED:
        return r
    if r in ROUND_EXACT:
        return ROUND_EXACT[r]
    for pat, fmt in (
        (r"^Regular Season - (\d+)$", "第{}節"),
        (r"^League Stage - (\d+)$", "リーグフェーズ 第{}節"),
        (r"^Group Stage - (\d+)$", "グループステージ 第{}節"),
        (r"^Group [A-Z] - (\d+)$", "グループステージ 第{}節"),
        (r"^(\d+)(?:st|nd|rd|th) Qualifying Round$", "予選{}回戦"),
        (r"^(\d+)(?:st|nd|rd|th) Round$", "{}回戦"),
        (r"^Round (\d+)$", "{}回戦"),
    ):
        m = re.match(pat, r)
        if m:
            return fmt.format(m.group(1))
    return r


def var_detail(d):
    if not ENABLED:
        return d
    return VAR_JA.get(d, d)
