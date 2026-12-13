"""SkillCorner オープンデータ（A-League 2024/25）の位置データから、選手ごとの走行距離・最高速度・スプリント・ヒートマップを計算"""
import json, math, os, sys, urllib.request

SRC = sys.argv[1]          # /tmp/sc/data/matches
OUT = sys.argv[2]          # 出力フォルダ
LFS = "https://media.githubusercontent.com/media/SkillCorner/opendata/master/data/matches/{0}/{0}_tracking_extrapolated.jsonl"
GX, GY = 16, 10
FPS = 10

for mid in sorted(os.listdir(SRC)):
    out_path = os.path.join(OUT, f"{mid}.json")
    if os.path.exists(out_path):
        continue
    meta = json.load(open(os.path.join(SRC, mid, f"{mid}_match.json")))
    L, W = meta["pitch_length"], meta["pitch_width"]
    pinfo = {p["id"]: p for p in meta["players"]}
    team_of = {p["id"]: p["team_id"] for p in meta["players"]}
    home_id = meta["home_team"]["id"]
    sides = meta.get("home_team_side") or ["left_to_right", "right_to_left"]

    tmp = f"/tmp/trk_{mid}.jsonl"
    urllib.request.urlretrieve(LFS.format(mid), tmp)

    st = {}  # pid -> dict
    hist = {}  # pid -> list of last positions (for 1s speed)
    with open(tmp) as f:
        for line in f:
            fr = json.loads(line)
            per = fr.get("period")
            if per not in (1, 2):
                continue
            home_ltr = sides[per - 1] == "left_to_right" if len(sides) >= per else True
            for pd in fr.get("player_data") or []:
                pid = pd.get("player_id")
                x, y = pd.get("x"), pd.get("y")
                if pid is None or x is None or y is None:
                    continue
                s = st.setdefault(pid, {"dist": 0.0, "top": 0.0, "hsr": 0.0, "spr": 0.0, "nspr": 0,
                                        "in_spr": 0, "frames": 0, "heat": [0] * (GX * GY)})
                h = hist.setdefault(pid, [])
                if h and (h[-1][2] != per or fr["frame"] - h[-1][3] > 2):
                    h.clear()
                if h:
                    step = math.hypot(x - h[-1][0], y - h[-1][1])
                    if step <= 1.3:  # 13 m/s を超える飛びはノイズとして除外
                        s["dist"] += step
                h.append((x, y, per, fr["frame"]))
                if len(h) > FPS + 1:
                    h.pop(0)
                if len(h) == FPS + 1:
                    v = math.hypot(x - h[0][0], y - h[0][1]) * 3.6  # km/h（1秒間の移動）
                    if v <= 37.5:
                        s["top"] = max(s["top"], v)
                        mps = v / 3.6 / FPS
                        if 19.8 <= v < 25.2:
                            s["hsr"] += mps
                        if v >= 25.2:
                            s["spr"] += mps
                            s["in_spr"] += 1
                            if s["in_spr"] == FPS // 2:  # 0.5秒以上続いたら1回
                                s["nspr"] += 1
                        else:
                            s["in_spr"] = 0
                s["frames"] += 1
                # ヒートマップ：自チームが常に左→右に攻める向きにそろえる
                ltr = home_ltr if team_of.get(pid) == home_id else not home_ltr
                hx, hy = (x, y) if ltr else (-x, -y)
                gx = min(GX - 1, max(0, int((hx + L / 2) / L * GX)))
                gy = min(GY - 1, max(0, int((hy + W / 2) / W * GY)))
                s["heat"][gy * GX + gx] += 1
    os.remove(tmp)

    players = {}
    for pid, s in st.items():
        p = pinfo.get(pid)
        if not p:
            continue
        mins = ((p.get("playing_time") or {}).get("total") or {}).get("minutes_played") or s["frames"] / FPS / 60
        if mins < 5:
            continue
        mx = max(s["heat"]) or 1
        players[str(pid)] = {
            "name": f'{p.get("first_name","")} {p.get("last_name","")}'.strip(), "short": p.get("short_name"),
            "team_id": p["team_id"], "number": p.get("number"),
            "pos": ((p.get("player_role") or {}).get("acronym")),
            "minutes": round(mins, 1), "distance": round(s["dist"]), "top_speed": round(s["top"], 1),
            "sprints": s["nspr"], "hsr_m": round(s["hsr"]), "sprint_m": round(s["spr"]),
            "heat": [round(c / mx * 99) for c in s["heat"]],
        }
    out = {"id": meta["id"], "date": meta["date_time"],
           "home": {"id": home_id, "name": meta["home_team"]["name"], "short": meta["home_team"]["short_name"]},
           "away": {"id": meta["away_team"]["id"], "name": meta["away_team"]["name"], "short": meta["away_team"]["short_name"]},
           "score": [meta.get("home_team_score"), meta.get("away_team_score")],
           "round": (meta.get("competition_round") or {}).get("name"),
           "stadium": (meta.get("stadium") or {}).get("name"),
           "players": players}
    json.dump(out, open(out_path, "w"), ensure_ascii=False)
    print("done", mid, len(players), flush=True)
