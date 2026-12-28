import datetime
import json
import os
import re
import unicodedata
import urllib.request

FIXTURE_SOURCES = {
    "Premier League": "eng.1",
    "La Liga": "esp.1",
    "Serie A": "ita.1",
    "Bundesliga": "ger.1",
    "Ligue 1": "fra.1",
    "Champions League": "uefa.champions",
    "Europa League": "uefa.europa",
    "Conference League": "uefa.europa.conf",
}

HISTORY_FILE = "history.json"
STATS_FILE = "stats.json"
PROJECTIONS_FILE = "football_1h_projections.json"

CLUB_STOPWORDS = {
    "fc", "afc", "cfc", "sc", "ac", "as", "rc", "rcd", "cd", "sd", "ud",
    "cf", "bv", "sv", "vfb", "fsv", "ssc", "us", "calcio", "de", "del",
    "la", "las", "el", "los", "club", "real", "atletico", "inter", "united",
    "city", "albion", "hotspur", "rovers", "wanderers", "athletic",
}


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


def normalize_team_name(name):
    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
    tokens = [t for t in text.split() if t and t not in CLUB_STOPWORDS]
    return " ".join(tokens) if tokens else text.strip()


def team_keys(name):
    raw = (name or "").strip().lower()
    norm = normalize_team_name(name)
    keys = {k for k in (raw, norm) if k}
    if norm:
        keys.add(norm.split()[0])
    return keys


def make_pick_id(pick):
    date_part = pick.get("kickoff_utc", "")[:10]
    home = pick.get("home", "").strip()
    away = pick.get("away", "").strip()
    return f"{date_part}|{home}|{away}"


def sync_new_picks(history):
    """Add any newly generated picks into history.json as pending."""
    projections = load_json(PROJECTIONS_FILE, [])
    existing_ids = {item["id"] for item in history}
    added = 0

    for p in projections:
        pid = make_pick_id(p)
        if pid not in existing_ids:
            history.append({
                "id": pid,
                "competition": p.get("competition", ""),
                "kickoff_utc": p.get("kickoff_utc", ""),
                "home": p.get("home", ""),
                "away": p.get("away", ""),
                "ht_draw_prob": p.get("ht_draw_prob", 0.0),
                "exp_1h_home_goals": p.get("exp_1h_home_goals", 0.0),
                "exp_1h_away_goals": p.get("exp_1h_away_goals", 0.0),
                "status": "pending",
                "ht_score": None,
                "ft_score": None,
            })
            existing_ids.add(pid)
            added += 1

    print(f"Synced {added} new picks to {HISTORY_FILE}.")
    return history


def fetch_finished_1h_scores(comp_name, date_yyyymmdd):
    """Fetch completed match 1H scores from ESPN scoreboard for a league & date."""
    slug = FIXTURE_SOURCES.get(comp_name)
    if not slug:
        return []

    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={date_yyyymmdd}&limit=100"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"Warning: could not fetch scores for {comp_name} on {date_yyyymmdd}: {e}")
        return []

    results = []
    for event in data.get("events", []):
        state = event.get("status", {}).get("type", {}).get("state", "")
        if state != "post":
            continue

        comps = event.get("competitions", [])
        if not comps:
            continue

        competitors = comps[0].get("competitors", [])
        home_name, away_name = "", ""
        home_ht, away_ht = None, None
        home_ft, away_ft = None, None

        for c in competitors:
            team_name = c.get("team", {}).get("displayName", "").strip()
            linescores = c.get("linescores", [])
            ht_val = int(linescores[0].get("value", 0)) if linescores else None
            ft_val = int(c.get("score", 0)) if c.get("score") is not None else None

            if c.get("homeAway") == "home":
                home_name = team_name
                home_ht = ht_val
                home_ft = ft_val
            elif c.get("homeAway") == "away":
                away_name = team_name
                away_ht = ht_val
                away_ft = ft_val

        if home_name and away_name and home_ht is not None and away_ht is not None:
            results.append({
                "home": home_name,
                "away": away_name,
                "ht_home": home_ht,
                "ht_away": away_ht,
                "ft_home": home_ft,
                "ft_away": away_ft,
            })

    return results


def match_score(item_home, item_away, games):
    h_keys = team_keys(item_home)
    a_keys = team_keys(item_away)

    for g in games:
        if g["home"].strip().lower() == item_home.strip().lower() and g["away"].strip().lower() == item_away.strip().lower():
            return g

    for g in games:
        gh = team_keys(g["home"])
        ga = team_keys(g["away"])
        if (h_keys & gh) and (a_keys & ga):
            return g
    return None


def grade_pending_picks(history):
    """Check ESPN results for pending picks whose kickoff has passed."""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    queries_needed = set()

    for item in history:
        if item.get("status") != "pending":
            continue
        kickoff_str = item.get("kickoff_utc", "")
        if not kickoff_str:
            continue
        try:
            ko = datetime.datetime.fromisoformat(kickoff_str.replace("Z", "+00:00"))
        except ValueError:
            continue

        if now_utc - ko >= datetime.timedelta(hours=2):
            for offset in (-1, 0, 1):
                day = (ko + datetime.timedelta(days=offset)).strftime("%Y%m%d")
                queries_needed.add((item["competition"], day))

    scoreboard_cache = {}
    for comp, date_str in queries_needed:
        scoreboard_cache[(comp, date_str)] = fetch_finished_1h_scores(comp, date_str)

    graded_count = 0
    for item in history:
        if item.get("status") != "pending":
            continue
        kickoff_str = item.get("kickoff_utc", "")
        try:
            ko = datetime.datetime.fromisoformat(kickoff_str.replace("Z", "+00:00"))
        except ValueError:
            continue

        candidate_games = []
        for offset in (0, -1, 1):
            day = (ko + datetime.timedelta(days=offset)).strftime("%Y%m%d")
            candidate_games.extend(scoreboard_cache.get((item["competition"], day), []))

        match_res = match_score(item.get("home", ""), item.get("away", ""), candidate_games)
        if match_res:
            ht_h = match_res["ht_home"]
            ht_a = match_res["ht_away"]
            item["ht_score"] = f"{ht_h}-{ht_a}"
            item["ft_score"] = f"{match_res['ft_home']}-{match_res['ft_away']}"
            item["status"] = "WON" if ht_h == ht_a else "LOST"
            graded_count += 1

    print(f"Graded {graded_count} completed matches.")
    return history


def build_stats(history):
    """Calculate verified hit-rate summary for the dashboard."""
    graded = [x for x in history if x.get("status") in ("WON", "LOST")]
    wins = sum(1 for x in graded if x["status"] == "WON")
    losses = sum(1 for x in graded if x["status"] == "LOST")
    total = len(graded)
    hit_rate = round((wins / total) * 100, 1) if total > 0 else 0.0

    high_conf = [x for x in graded if x.get("ht_draw_prob", 0) >= 50.0]
    hc_wins = sum(1 for x in high_conf if x["status"] == "WON")
    hc_total = len(high_conf)
    hc_rate = round((hc_wins / hc_total) * 100, 1) if hc_total > 0 else 0.0

    recent_results = sorted(
        graded, key=lambda x: x.get("kickoff_utc", ""), reverse=True
    )[:10]

    return {
        "updated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total_graded": total,
        "wins": wins,
        "losses": losses,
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

    history.sort(key=lambda x: x.get("kickoff_utc", ""), reverse=True)
    save_json(HISTORY_FILE, history)

    stats = build_stats(history)
    save_json(STATS_FILE, stats)
    print(f"Stats updated: {stats['wins']}/{stats['total_graded']} ({stats['hit_rate']}%)")


if __name__ == "__main__":
    main()
    
