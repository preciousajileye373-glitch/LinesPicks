import datetime
import json
import os
import urllib.request

PROJECTIONS_FILE = "projections.json"
HISTORY_FILE = "basketball_history.json"
STATS_FILE = "basketball_stats.json"
CALIBRATION_FILE = "basketball_calibration.json"

EUROLEAGUE_GAMES_URLS = [
    "https://api-live.euroleague.net/v2/competitions/E/seasons/E2026/games",
    "https://api-live.euroleague.net/v2/games?seasonCode=E2026",
]


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def normalize_league(name):
    val = str(name or "").strip().upper().replace("EUROULEAGUE", "EUROLEAGUE")
    return val or "EUROLEAGUE"


def normalize_team(name):
    return " ".join(str(name or "").upper().strip().split())


def make_pick_id(card):
    tip = str(card.get("tipoff_utc") or "")[:10]
    league = normalize_league(card.get("league"))
    home = normalize_team(card.get("home_team"))
    away = normalize_team(card.get("away_team"))
    return f"{league}|{tip}|{home}|{away}"


def sync_new_picks(history):
    """Queue new non-PASS picks from projections.json as pending."""
    proj_data = load_json(PROJECTIONS_FILE, {})
    cards = proj_data.get("cards", proj_data if isinstance(proj_data, list) else [])
    existing_ids = {item.get("id") for item in history if isinstance(item, dict)}
    added = 0

    for c in cards:
        if not isinstance(c, dict):
            continue
        signal = str(c.get("signal") or "PASS").upper().strip()
        if signal == "PASS":
            continue

        pid = make_pick_id(c)
        if pid in existing_ids:
            continue

        direction = "OVER" if "OVER" in signal else ("UNDER" if "UNDER" in signal else "")
        if not direction:
            continue

        history.append({
            "id": pid,
            "league": normalize_league(c.get("league")),
            "home_team": c.get("home_team", ""),
            "away_team": c.get("away_team", ""),
            "tipoff_utc": c.get("tipoff_utc", ""),
            "proj_1h": float(c.get("proj_1h", 0.0)),
            "line_1h": float(c.get("line_1h", 82.5)),
            "signal": signal,
            "direction": direction,
            "confidence": str(c.get("confidence") or "LOW").upper().strip(),
            "status": "pending",
            "actual_1h": None,
            "actual_ft": None,
            "error_1h": None,
        })
        existing_ids.add(pid)
        added += 1

    print(f"Synced {added} new basketball picks into {HISTORY_FILE}.")
    return history


def _extract_1h_total(game_obj):
    """Attempt to extract first-half combined points from EuroLeague game payload."""
    # Direct 1H / Q1+Q2 / period score keys if present
    for h_key, a_key in [
        ("homeFirstHalf", "awayFirstHalf"),
        ("firstHalfHome", "firstHalfAway"),
        ("q1Home", "q1Away"),
    ]:
        if game_obj.get(h_key) is not None and game_obj.get(a_key) is not None:
            try:
                base = float(game_obj[h_key]) + float(game_obj[a_key])
                if h_key == "q1Home":
                    q2_h = float(game_obj.get("q2Home", 0) or 0)
                    q2_a = float(game_obj.get("q2Away", 0) or 0)
                    return base + q2_h + q2_a
                return base
            except (TypeError, ValueError):
                pass

    # Check nested periods / quarters list if exposed by API
    periods = game_obj.get("periods") or game_obj.get("quarters") or []
    if isinstance(periods, list) and len(periods) >= 2:
        try:
            total_1h = 0.0
            found = 0
            for p in periods[:2]:
                if isinstance(p, dict):
                    hp = p.get("home") if p.get("home") is not None else p.get("local")
                    ap = p.get("away") if p.get("away") is not None else p.get("road")
                    if hp is not None and ap is not None:
                        total_1h += float(hp) + float(ap)
                        found += 1
            if found == 2:
                return total_1h
        except (TypeError, ValueError):
            pass

    return None


def fetch_finished_euroleague_results():
    """Fetch finished EuroLeague games and return lookup by (home_norm, away_norm)."""
    for url in EUROLEAGUE_GAMES_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "LinesPicks/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"Warning fetching EuroLeague results from {url}: {e}")
            continue

        games = raw.get("data", raw) if isinstance(raw, dict) else raw
        if not isinstance(games, list):
            continue

        results = {}
        for g in games:
            if not isinstance(g, dict):
                continue
            played = g.get("played")
            is_played = g.get("isPlayed")
            status = str(g.get("status") or "").lower()
            h_ft = g.get("homeScore")
            a_ft = g.get("awayScore")

            finished = (
                played is True
                or is_played is True
                or status in {"played", "finished", "final", "closed"}
                or (h_ft is not None and a_ft is not None)
            )
            if not finished:
                continue

            h_obj = g.get("local") or g.get("homeTeam") or g.get("home") or {}
            a_obj = g.get("road") or g.get("awayTeam") or g.get("away") or {}
            h_club = h_obj.get("club") if isinstance(h_obj, dict) else {}
            a_club = a_obj.get("club") if isinstance(a_obj, dict) else {}

            home_name = (h_club.get("name") or h_club.get("abbreviatedName") or "") if isinstance(h_club, dict) else ""
            away_name = (a_club.get("name") or a_club.get("abbreviatedName") or "") if isinstance(a_club, dict) else ""
            if not home_name or not away_name:
                continue

            actual_ft = None
            if h_ft is not None and a_ft is not None:
                try:
                    actual_ft = round(float(h_ft) + float(a_ft), 1)
                except (TypeError, ValueError):
                    actual_ft = None

            actual_1h = _extract_1h_total(g)
            results[(normalize_team(home_name), normalize_team(away_name))] = {
                "actual_1h": actual_1h,
                "actual_ft": actual_ft,
            }

        return results

    return {}


def grade_pending_picks(history):
    """Grade pending basketball picks once tipoff has passed and final scores exist."""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    has_pending_ready = False

    for item in history:
        if item.get("status") != "pending":
            continue
        tip_str = str(item.get("tipoff_utc") or "")
        if not tip_str:
            has_pending_ready = True
            continue
        try:
            tip = datetime.datetime.fromisoformat(tip_str.replace("Z", "+00:00"))
            if tip.tzinfo is None:
                tip = tip.replace(tzinfo=datetime.timezone.utc)
            if now_utc - tip >= datetime.timedelta(hours=2):
                has_pending_ready = True
        except ValueError:
            has_pending_ready = True

    if not has_pending_ready:
        print("No pending basketball games past grading buffer yet.")
        return history

    el_results = fetch_finished_euroleague_results()
    graded_count = 0

    for item in history:
        if item.get("status") != "pending":
            continue
        league = normalize_league(item.get("league"))
        if league != "EUROLEAGUE":
            continue

        h_key = normalize_team(item.get("home_team"))
        a_key = normalize_team(item.get("away_team"))
        res = el_results.get((h_key, a_key))
        if not res:
            continue

        actual_1h = res.get("actual_1h")
        actual_ft = res.get("actual_ft")
        if actual_1h is None:
            # 1H period breakdown wasn't present in this payload; wait or skip grading 1H line
            continue

        line_1h = float(item.get("line_1h", 82.5))
        proj_1h = float(item.get("proj_1h", line_1h))
        direction = str(item.get("direction") or "").upper()

        if actual_1h > line_1h:
            outcome = "OVER"
        elif actual_1h < line_1h:
            outcome = "UNDER"
        else:
            outcome = "PUSH"

        if outcome == "PUSH":
            status = "PUSH"
        elif outcome == direction:
            status = "WON"
        else:
            status = "LOST"

        item["actual_1h"] = round(float(actual_1h), 1)
        item["actual_ft"] = actual_ft
        item["error_1h"] = round(float(actual_1h) - proj_1h, 2)
        item["status"] = status
        graded_count += 1

    print(f"Graded {graded_count} basketball picks.")
    return history


def build_calibration(history, min_samples=3, max_shift=3.5):
    """Compute bounded per-league 1H bias adjustment (actual_1h - proj_1h)."""
    by_league = {}
    for item in history:
        if item.get("status") not in ("WON", "LOST", "PUSH"):
            continue
        if item.get("error_1h") is None:
            continue
        lg = normalize_league(item.get("league"))
        by_league.setdefault(lg, []).append(float(item["error_1h"]))

    leagues_cal = {}
    for lg, errs in by_league.items():
        recent = errs[-25:]
        n = len(recent)
        mean_err = sum(recent) / n if n else 0.0
        # Gentle 0.5x damping and strict clamp to protect against variance
        raw_shift = 0.5 * mean_err
        clamped_shift = max(-max_shift, min(max_shift, raw_shift))
        leagues_cal[lg] = {
            "samples": n,
            "mean_error_1h": round(mean_err, 2),
            "bias_1h_adj": round(clamped_shift, 2) if n >= min_samples else 0.0,
        }

    return {
        "updated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "min_samples": min_samples,
        "max_shift": max_shift,
        "leagues": leagues_cal,
    }


def build_stats(history):
    graded = [x for x in history if x.get("status") in ("WON", "LOST")]
    wins = sum(1 for x in graded if x["status"] == "WON")
    losses = sum(1 for x in graded if x["status"] == "LOST")
    total = len(graded)
    hit_rate = round((wins / total) * 100, 1) if total > 0 else 0.0

    high_conf = [x for x in graded if str(x.get("confidence", "")).upper() == "HIGH"]
    hc_wins = sum(1 for x in high_conf if x["status"] == "WON")
    hc_total = len(high_conf)
    hc_rate = round((hc_wins / hc_total) * 100, 1) if hc_total > 0 else 0.0

    recent_results = sorted(
        [x for x in history if x.get("status") in ("WON", "LOST", "PUSH")],
        key=lambda x: x.get("tipoff_utc", ""),
        reverse=True,
    )[:15]

    return {
        "updated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total_graded": total,
        "wins": wins,
        "losses": losses,
        "pushes": sum(1 for x in history if x.get("status") == "PUSH"),
        "hit_rate": hit_rate,
        "high_conf_graded": hc_total,
        "high_conf_wins": hc_wins,
        "high_conf_hit_rate": hc_rate,
        "pending_count": sum(1 for x in history if x.get("status") == "pending"),
        "recent_results": recent_results,
    }


def main():
    history = load_json(HISTORY_FILE, [])
    history = sync_new_picks(history)
    history = grade_pending_picks(history)

    history.sort(key=lambda x: x.get("tipoff_utc", ""), reverse=True)
    save_json(HISTORY_FILE, history)

    calibration = build_calibration(history)
    save_json(CALIBRATION_FILE, calibration)

    stats = build_stats(history)
    save_json(STATS_FILE, stats)
    print(f"Basketball stats: {stats['wins']}W-{stats['losses']}L ({stats['hit_rate']}%)")


if __name__ == "__main__":
    main()
