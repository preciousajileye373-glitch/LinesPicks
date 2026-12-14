import json
from datetime import datetime, timezone, timedelta
import joblib
import numpy as np
import pandas as pd
import requests

BUNDLE_PATH = "euroleague_pro_bundle.joblib"
MASTER_CSV_PATH = "multi_league_1h_ft_master.csv"
CALIBRATION_PATH = "basketball_calibration.json"
OUTPUT_JSON_PATH = "projections.json"
WINDOW_DAYS = 4

# Fallback slate used only if live fixture feed returns no upcoming games
FALLBACK_SLATE = [
    {"league": "EUROLEAGUE", "home": "ANADOLU EFES", "away": "VALENCIA BASKET", "line_1h": 82.5},
    {"league": "EUROLEAGUE", "home": "FENERBAHCE", "away": "CRVENA ZVEZDA", "line_1h": 82.5},
    {"league": "EUROLEAGUE", "home": "HAPOEL TEL AVIV", "away": "OLIMPIA MILANO", "line_1h": 82.5},
    {"league": "EUROLEAGUE", "home": "BAYERN MUNICH", "away": "PARIS BASKETBALL", "line_1h": 82.5},
    {"league": "EUROLEAGUE", "home": "REAL MADRID", "away": "BARCELONA", "line_1h": 82.5},
]


def normalize_league(name):
    val = str(name or "").strip().upper().replace("EUROULEAGUE", "EUROLEAGUE")
    return val or "EUROLEAGUE"


def load_calibration(path=CALIBRATION_PATH):
    """Load per-league 1H bias adjustments if available."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("leagues"), dict):
            return data["leagues"]
    except FileNotFoundError:
        pass
    except Exception as exc:
        print(f"Warning reading {path}: {exc}")
    return {}


def get_league_bias_adj(cal_leagues, league):
    lg = normalize_league(league)
    entry = cal_leagues.get(lg)
    if isinstance(entry, dict):
        try:
            return float(entry.get("bias_1h_adj", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def load_bundle_and_history():
    bundle = joblib.load(BUNDLE_PATH)
    model = bundle.get("model")
    features = bundle.get(
        "features",
        ["h_l5_pts", "a_l5_pts", "h_l5_allowed", "a_l5_allowed", "avg_l5_pace"],
    )
    teams = bundle.get("teams", [])

    # Support both v2 team_history and pro bundle hist structures
    raw_hist = bundle.get("team_history") or bundle.get("hist") or {}
    normalized_hist = {}

    for key, entries in raw_hist.items():
        if isinstance(key, tuple) and len(key) == 2:
            _, team_name = key
        else:
            team_name = str(key)
        t_key = team_name.upper().strip()
        cleaned = []
        for item in entries or []:
            pts = item.get("pts", item.get("p1"))
            allowed = item.get("all", item.get("a1"))
            pace = item.get("pace", 74.0)
            if pts is not None and allowed is not None:
                cleaned.append({
                    "pts": float(pts),
                    "all": float(allowed),
                    "pace": float(pace),
                })
        if cleaned:
            normalized_hist.setdefault(t_key, []).extend(cleaned)

    # Also supplement from multi_league_1h_ft_master.csv if available
    try:
        df = pd.read_csv(MASTER_CSV_PATH)
        for _, r in df.iterrows():
            h = str(r.get("home_team", "")).upper().strip()
            a = str(r.get("away_team", "")).upper().strip()
            h_1h = r.get("h_1h", r.get("home_1h"))
            a_1h = r.get("a_1h", r.get("away_1h"))
            pace = r.get("est_pace", 74.0)
            if h and a and pd.notna(h_1h) and pd.notna(a_1h):
                normalized_hist.setdefault(h, []).append({
                    "pts": float(h_1h),
                    "all": float(a_1h),
                    "pace": float(pace) if pd.notna(pace) else 74.0,
                })
                normalized_hist.setdefault(a, []).append({
                    "pts": float(a_1h),
                    "all": float(h_1h),
                    "pace": float(pace) if pd.notna(pace) else 74.0,
                })
                if h not in teams:
                    teams.append(h)
                if a not in teams:
                    teams.append(a)
    except Exception as exc:
        print(f"Warning reading {MASTER_CSV_PATH}: {exc}")

    teams = sorted({str(t).upper().strip() for t in teams if str(t).strip()})
    return model, features, normalized_hist, teams


def fetch_upcoming_euroleague_games(seasoncode="E2026"):
    urls = [
        f"https://api-live.euroleague.net/v2/competitions/E/seasons/{seasoncode}/games",
        f"https://api-live.euroleague.net/v2/games?seasonCode={seasoncode}",
    ]
    for url in urls:
        try:
            resp = requests.get(url, timeout=20)
            if resp.status_code != 200:
                continue
            data = resp.json()
            games = data.get("data", data) if isinstance(data, dict) else data
            if not isinstance(games, list):
                continue

            upcoming = []
            for g in games:
                if not isinstance(g, dict):
                    continue
                played = g.get("played")
                is_played = g.get("isPlayed")
                status = str(g.get("status") or "").lower()
                home_score = g.get("homeScore")
                away_score = g.get("awayScore")
                if (
                    played is True
                    or is_played is True
                    or status in {"played", "finished", "final", "closed"}
                    or (home_score is not None and away_score is not None)
                ):
                    continue

                h_obj = g.get("local") or g.get("homeTeam") or g.get("home") or {}
                a_obj = g.get("road") or g.get("awayTeam") or g.get("away") or {}
                h_club = h_obj.get("club") if isinstance(h_obj, dict) else {}
                a_club = a_obj.get("club") if isinstance(a_obj, dict) else {}

                home_name = (
                    (h_club.get("name") or h_club.get("abbreviatedName") or "")
                    if isinstance(h_club, dict)
                    else ""
                )
                away_name = (
                    (a_club.get("name") or a_club.get("abbreviatedName") or "")
                    if isinstance(a_club, dict)
                    else ""
                )

                if not home_name or not away_name:
                    continue

                tipoff_raw = g.get("date") or g.get("startDate") or g.get("utcDate") or ""
                tipoff_str = str(tipoff_raw).strip()

                dt = None
                if tipoff_str:
                    try:
                        dt = datetime.fromisoformat(tipoff_str.replace("Z", "+00:00"))
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        if dt < datetime.now(timezone.utc):
                            continue
                    except ValueError:
                        dt = None

                upcoming.append(
                    {
                        "league": "EUROLEAGUE",
                        "home": str(home_name).strip(),
                        "away": str(away_name).strip(),
                        "tipoff_utc": dt.isoformat() if dt else tipoff_str,
                        "line_1h": 82.5,
                    }
                )

            upcoming.sort(key=lambda item: item.get("tipoff_utc") or "9999")
            print("DEBUG_UPCOMING_LEN:", len(upcoming))
            return upcoming

        except Exception as e:
            print("DEBUG_FETCH_ERR:", url, e)
            continue

    return []


def match_team_name(query_name, known_teams, hist):
    q = query_name.upper().strip()
    candidates = sorted(set(known_teams) | set(hist.keys()))
    exact = [t for t in candidates if t == q]
    if exact:
        return exact[0]
    contains = [t for t in candidates if q in t or t in q]
    return contains[0] if contains else q


def compute_l5_features(team_name, hist):
    recent = hist.get(team_name, [])[-5:]
    if not recent:
        return 40.0, 40.0, 74.0
    pts = float(np.mean([x["pts"] for x in recent]))
    allowed = float(np.mean([x["all"] for x in recent]))
    pace = float(np.mean([x["pace"] for x in recent]))
    return pts, allowed, pace


def build_projections():
    model, features, hist, teams = load_bundle_and_history()
    cal_leagues = load_calibration()
    slate = fetch_upcoming_euroleague_games()
    cards = []

    for idx, game in enumerate(slate, start=1):
        tipoff_str = str(game.get("tipoff_utc") or "").strip()
        if tipoff_str:
            try:
                dt = datetime.fromisoformat(tipoff_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                now_utc = datetime.now(timezone.utc)
                if dt < now_utc or dt > now_utc + timedelta(days=WINDOW_DAYS):
                    continue
            except ValueError:
                pass

        league = normalize_league(game.get("league", "EUROLEAGUE"))
        h_matched = match_team_name(game["home"], teams, hist)
        a_matched = match_team_name(game["away"], teams, hist)
        if not h_matched or not a_matched or h_matched == a_matched:
            continue

        h_pts, h_all, h_pac = compute_l5_features(h_matched, hist)
        a_pts, a_all, a_pac = compute_l5_features(a_matched, hist)

        feature_row = pd.DataFrame([{
            "h_l5_pts": h_pts,
            "a_l5_pts": a_pts,
            "h_l5_allowed": h_all,
            "a_l5_allowed": a_all,
            "avg_l5_pace": 0.5 * (h_pac + a_pac),
        }])

        if model is not None:
            ordered_cols = [c for c in features if c in feature_row.columns]
            raw_pred_1h = float(model.predict(feature_row[ordered_cols])[0])
        else:
            raw_pred_1h = float(round(0.5 * ((h_pts + a_all) + (a_pts + h_all)), 1))

        bias_adj = get_league_bias_adj(cal_leagues, league)
        pred_1h = round(raw_pred_1h + bias_adj, 1)

        line_1h = float(game.get("line_1h", 82.5))
        edge_1h = round(pred_1h - line_1h, 1)

        if abs(edge_1h) >= 3.0:
            signal = f"STRONG {'OVER' if edge_1h > 0 else 'UNDER'}"
            confidence = "HIGH"
        elif abs(edge_1h) >= 1.5:
            signal = f"LEAN {'OVER' if edge_1h > 0 else 'UNDER'}"
            confidence = "MEDIUM"
        else:
            signal = "PASS"
            confidence = "LOW"

        ft_home = round(h_pts + a_all, 1)
        ft_away = round(a_pts + h_all, 1)
        ft_total = round(ft_home + ft_away, 1)

        if signal == "PASS":
            ft_lean = "PASS"
            pick = f"No bet ({h_matched} vs {a_matched})"
        else:
            ft_lean = "OVER" if "OVER" in signal else "UNDER"
            pick = f"1H {signal} ({round(line_1h, 1)})"

        cards.append({
            "id": f"{league.lower()}-{idx}-{h_matched[:6]}-{a_matched[:6]}",
            "league": league,
            "home_team": h_matched,
            "away_team": a_matched,
            "matchup": f"{h_matched} vs {a_matched}",
            "tipoff_utc": game.get("tipoff_utc", ""),
            "proj_1h": pred_1h,
            "bias_adj_1h": round(bias_adj, 2),
            "line_1h": round(line_1h, 1),
            "edge_1h": edge_1h,
            "signal": signal,
            "confidence": confidence,
            "ft_total": ft_total,
            "ft_home": ft_home,
            "ft_away": ft_away,
            "ft_lean": ft_lean,
            "pick": pick,
        })

    output = {
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "count": len(cards),
        "cards": cards,
    }

    with open(OUTPUT_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Wrote {len(cards)} projection cards to {OUTPUT_JSON_PATH}")


if __name__ == "__main__":
    build_projections()
                               
