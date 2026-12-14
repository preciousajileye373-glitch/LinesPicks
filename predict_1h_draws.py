import datetime
import json
import math
import unicodedata
import urllib.request
import pandas as pd

HISTORICAL_LEAGUES = {
    "Premier League": [
        "https://www.football-data.co.uk/mmz4281/2526/E0.csv",
        "https://www.football-data.co.uk/mmz4281/2627/E0.csv",
    ],
    "La Liga": [
        "https://www.football-data.co.uk/mmz4281/2526/SP1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/SP1.csv",
    ],
    "Serie A": [
        "https://www.football-data.co.uk/mmz4281/2526/I1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/I1.csv",
    ],
    "Bundesliga": [
        "https://www.football-data.co.uk/mmz4281/2526/D1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/D1.csv",
    ],
    "Ligue 1": [
        "https://www.football-data.co.uk/mmz4281/2526/F1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/F1.csv",
    ],
    "Eredivisie": [
        "https://www.football-data.co.uk/mmz4281/2526/N1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/N1.csv",
    ],
    "Primeira Liga": [
        "https://www.football-data.co.uk/mmz4281/2526/P1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/P1.csv",
    ],
    "Belgian Pro League": [
        "https://www.football-data.co.uk/mmz4281/2526/B1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/B1.csv",
    ],
    "Turkish Super Lig": [
        "https://www.football-data.co.uk/mmz4281/2526/T1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/T1.csv",
    ],
    "Scottish Premiership": [
        "https://www.football-data.co.uk/mmz4281/2526/SC0.csv",
        "https://www.football-data.co.uk/mmz4281/2627/SC0.csv",
    ],
    "Super League Greece": [
        "https://www.football-data.co.uk/mmz4281/2526/G1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/G1.csv",
    ],
    "Championship": [
        "https://www.football-data.co.uk/mmz4281/2526/E1.csv",
        "https://www.football-data.co.uk/mmz4281/2627/E1.csv",
    ],
    "Segunda Division": [
        "https://www.football-data.co.uk/mmz4281/2526/SP2.csv",
        "https://www.football-data.co.uk/mmz4281/2627/SP2.csv",
    ],
    "Serie B": [
        "https://www.football-data.co.uk/mmz4281/2526/I2.csv",
        "https://www.football-data.co.uk/mmz4281/2627/I2.csv",
    ],
    "2. Bundesliga": [
        "https://www.football-data.co.uk/mmz4281/2526/D2.csv",
        "https://www.football-data.co.uk/mmz4281/2627/D2.csv",
    ],
    "Ligue 2": [
        "https://www.football-data.co.uk/mmz4281/2526/F2.csv",
        "https://www.football-data.co.uk/mmz4281/2627/F2.csv",
    ],
}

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

COMPETITION_FACTORS = {
    "Premier League": 1.00,
    "La Liga": 1.00,
    "Serie A": 1.00,
    "Bundesliga": 1.00,
    "Ligue 1": 1.00,
    "Champions League": 0.96,
    "Europa League": 0.98,
    "Conference League": 0.99,
}

MIN_DRAW_PROB = 42.0
MIN_1H_XG = 0.14
PRIOR_WEIGHT = 4.0

TEAM_ALIASES = {
    # England
    "Hull City": "Hull",
    "Cardiff City": "Cardiff",
    "Swansea City": "Swansea",
    "Stoke City": "Stoke",
    "Norwich City": "Norwich",
    "Coventry City": "Coventry",
    "Bristol City": "Bristol City",
    "Birmingham City": "Birmingham",
    "Sheffield United": "Sheffield United",
    "Sheffield Wednesday": "Sheffield Weds",
    "West Bromwich Albion": "West Brom",
    "Queens Park Rangers": "QPR",
    "Blackburn Rovers": "Blackburn",
    "Preston North End": "Preston",
    "Luton Town": "Luton",
    "Burnley FC": "Burnley",
    "Sunderland AFC": "Sunderland",
    "Middlesbrough FC": "Middlesbrough",
    "Brighton & Hove Albion": "Brighton",
    "Brighton and Hove Albion": "Brighton",
    "Manchester United": "Man United",
    "Manchester City": "Man City",
    "Newcastle United": "Newcastle",
    "Nottingham Forest": "Nott'm Forest",
    "Tottenham Hotspur": "Tottenham",
    "West Ham United": "West Ham",
    "Wolverhampton Wanderers": "Wolves",
    "AFC Bournemouth": "Bournemouth",
    "Leeds United": "Leeds",
    "Leicester City": "Leicester",
    "Ipswich Town": "Ipswich",
    # Italy
    "Atalanta BC": "Atalanta",
    "AC Milan": "Milan",
    "Inter Milan": "Inter",
    "Internazionale": "Inter",
    "AS Roma": "Roma",
    "SS Lazio": "Lazio",
    "Hellas Verona": "Verona",
    "AC Monza": "Monza",
    # Spain
    "Atlético Madrid": "Ath Madrid",
    "Atletico Madrid": "Ath Madrid",
    "Athletic Club": "Ath Bilbao",
    "Athletic Bilbao": "Ath Bilbao",
    "Real Betis": "Betis",
    "Real Sociedad": "Sociedad",
    "Celta Vigo": "Celta",
    "Rayo Vallecano": "Vallecano",
    "Deportivo Alavés": "Alaves",
    "RCD Espanyol": "Espanol",
    "RCD Mallorca": "Mallorca",
    # Germany
    "Bayern Munich": "Bayern Munich",
    "Borussia Dortmund": "Dortmund",
    "Bayer Leverkusen": "Leverkusen",
    "RB Leipzig": "RB Leipzig",
    "Eintracht Frankfurt": "Ein Frankfurt",
    "VfB Stuttgart": "Stuttgart",
    "SC Freiburg": "Freiburg",
    "Borussia Mönchengladbach": "M'gladbach",
    "VfL Wolfsburg": "Wolfsburg",
    "1. FSV Mainz 05": "Mainz",
    "FC Augsburg": "Augsburg",
    "1. FC Union Berlin": "Union Berlin",
    "SV Werder Bremen": "Werder Bremen",
    "TSG Hoffenheim": "Hoffenheim",
    "1. FC Heidenheim 1846": "Heidenheim",
    "FC St. Pauli": "St Pauli",
    # France
    "Paris Saint-Germain": "Paris SG",
    "Olympique de Marseille": "Marseille",
    "Olympique Lyonnais": "Lyon",
    "AS Monaco": "Monaco",
    "LOSC Lille": "Lille",
    "OGC Nice": "Nice",
    "RC Lens": "Lens",
    "Stade Rennais": "Rennes",
    "Stade Brestois 29": "Brest",
    "RC Strasbourg Alsace": "Strasbourg",
    "FC Nantes": "Nantes",
    "Toulouse FC": "Toulouse",
    "AJ Auxerre": "Auxerre",
    "Angers SCO": "Angers",
    "Le Havre AC": "Le Havre",
    "AS Saint-Étienne": "St Etienne",
    "Montpellier HSC": "Montpellier",
    "Stade de Reims": "Reims",
    # Netherlands, Portugal, Belgium, Turkey, Scotland, Greece
    "Ajax Amsterdam": "Ajax",
    "AFC Ajax": "Ajax",
    "PSV Eindhoven": "PSV",
    "Feyenoord Rotterdam": "Feyenoord",
    "AZ Alkmaar": "AZ Alkmaar",
    "FC Twente": "Twente",
    "FC Utrecht": "Utrecht",
    "Go Ahead Eagles": "Go Ahead Eagles",
    "FC Porto": "Porto",
    "Sporting CP": "Sp Lisbon",
    "Sporting Lisbon": "Sp Lisbon",
    "SL Benfica": "Benfica",
    "SC Braga": "Sp Braga",
    "Vitória SC": "Guimaraes",
    "Vitoria Guimaraes": "Guimaraes",
    "Club Brugge KV": "Club Brugge",
    "RSC Anderlecht": "Anderlecht",
    "Union Saint-Gilloise": "St. Gilloise",
    "Royale Union Saint-Gilloise": "St. Gilloise",
    "KAA Gent": "Gent",
    "KRC Genk": "Genk",
    "Standard Liège": "Standard",
    "Galatasaray SK": "Galatasaray",
    "Fenerbahçe SK": "Fenerbahce",
    "Fenerbahce": "Fenerbahce",
    "Beşiktaş JK": "Besiktas",
    "Besiktas": "Besiktas",
    "Trabzonspor": "Trabzonspor",
    "İstanbul Başakşehir": "Buyuksehyr",
    "Celtic FC": "Celtic",
    "Rangers FC": "Rangers",
    "Heart of Midlothian": "Hearts",
    "Aberdeen FC": "Aberdeen",
    "Olympiacos FC": "Olympiakos",
    "Olympiacos": "Olympiakos",
    "Panathinaikos FC": "Panathinaikos",
    "PAOK FC": "PAOK",
    "PAOK Salonika": "PAOK",
    "AEK Athens": "AEK",
    "AEK Athens FC": "AEK",
}

TOP_TIER_LEAGUES = {
    "Premier League",
    "La Liga",
    "Serie A",
    "Bundesliga",
    "Ligue 1",
    "Eredivisie",
    "Primeira Liga",
    "Belgian Pro League",
    "Turkish Super Lig",
    "Scottish Premiership",
    "Super League Greece",
}


def strip_accents_lower(text):
    normalized = unicodedata.normalize("NFD", str(text or ""))
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return " ".join(without_marks.lower().split())


NORMALIZED_ALIASES = {strip_accents_lower(k): v for k, v in TEAM_ALIASES.items()}


def normalize_team(name):
    cleaned = " ".join(str(name or "").split())
    if not cleaned:
        return ""
    return NORMALIZED_ALIASES.get(strip_accents_lower(cleaned), cleaned)


def smooth_rate(raw_sum, count, baseline_avg, prior_weight=PRIOR_WEIGHT):
    if count <= 0:
        return 1.0
    smoothed_avg = (raw_sum + prior_weight * baseline_avg) / (count + prior_weight)
    return float(smoothed_avg / baseline_avg)


def poisson_prob(k, lam):
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


def calculate_1h_draw_prob(home_1h_xg, away_1h_xg, rho=-0.12):
    prob_draw = 0.0
    for goals in range(4):
        p = poisson_prob(goals, home_1h_xg) * poisson_prob(goals, away_1h_xg)
        if goals == 0:
            p *= (1 - home_1h_xg * away_1h_xg * rho)
        elif goals == 1:
            p *= (1 - rho)
        prob_draw += p
    return round(prob_draw * 100, 1)


def build_ratings():
    team_stats = {}
    league_averages = {}

    for league_name, urls in HISTORICAL_LEAGUES.items():
        frames = []
        for url in urls:
            try:
                part = pd.read_csv(url)
                part = part.dropna(subset=["HomeTeam", "AwayTeam", "HTHG", "HTAG"])
                if not part.empty:
                    frames.append(part)
            except Exception as e:
                print(f"Warning: could not load {league_name} CSV ({url}): {e}")

        if not frames:
            continue

        df = pd.concat(frames, ignore_index=True)

        avg_home_1h = float(df["HTHG"].mean())
        avg_away_1h = float(df["HTAG"].mean())
        league_averages[league_name] = {
            "avg_home_1h": avg_home_1h,
            "avg_away_1h": avg_away_1h,
        }

        teams = set(df["HomeTeam"]).union(set(df["AwayTeam"]))
        for team in teams:
            clean_name = normalize_team(team)
            home_games = df[df["HomeTeam"] == team]
            away_games = df[df["AwayTeam"] == team]

            h_count = len(home_games)
            a_count = len(away_games)

            home_att = smooth_rate(float(home_games["HTHG"].sum()), h_count, avg_home_1h)
            home_def = smooth_rate(float(home_games["HTAG"].sum()), h_count, avg_away_1h)
            away_att = smooth_rate(float(away_games["HTAG"].sum()), a_count, avg_away_1h)
            away_def = smooth_rate(float(away_games["HTHG"].sum()), a_count, avg_home_1h)

            if clean_name in team_stats and team_stats[clean_name]["league"] in TOP_TIER_LEAGUES:
                continue

            team_stats[clean_name] = {
                "league": league_name,
                "home_att_1h": round(home_att, 3),
                "home_def_1h": round(home_def, 3),
                "away_att_1h": round(away_att, 3),
                "away_def_1h": round(away_def, 3),
            }

    if league_averages:
        overall_home_1h = sum(v["avg_home_1h"] for v in league_averages.values()) / len(league_averages)
        overall_away_1h = sum(v["avg_away_1h"] for v in league_averages.values()) / len(league_averages)
    else:
        overall_home_1h, overall_away_1h = 0.65, 0.50

    return team_stats, overall_home_1h, overall_away_1h


def fetch_upcoming_fixtures(days_ahead=7):
    today = datetime.datetime.now(datetime.timezone.utc).date()
    seen_events = set()
    fixtures = []

    for offset in range(days_ahead + 1):
        day_str = (today + datetime.timedelta(days=offset)).strftime("%Y%m%d")
        for comp_name, slug in FIXTURE_SOURCES.items():
            url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={day_str}&limit=100"
            try:
                req = urllib.request.Request(url)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as e:
                print(f"Warning: could not fetch {comp_name} on {day_str}: {e}")
                continue

            for event in data.get("events", []):
                event_id = event.get("id")
                if event_id in seen_events:
                    continue
                seen_events.add(event_id)

                status = event.get("status", {}).get("type", {}).get("state", "")
                if status != "pre":
                    continue

                competitions = event.get("competitions", [])
                if not competitions:
                    continue

                competitors = competitions[0].get("competitors", [])
                home_team = ""
                away_team = ""
                for c in competitors:
                    if c.get("homeAway") == "home":
                        home_team = c.get("team", {}).get("displayName", "")
                    elif c.get("homeAway") == "away":
                        away_team = c.get("team", {}).get("displayName", "")

                if home_team and away_team:
                    fixtures.append({
                        "competition": comp_name,
                        "kickoff_utc": event.get("date", ""),
                        "home": home_team,
                        "away": away_team,
                    })

    return fixtures


def run_model():
    team_stats, base_home_1h, base_away_1h = build_ratings()
    fixtures = fetch_upcoming_fixtures(days_ahead=7)

    with open("fixtures.json", "w", encoding="utf-8") as f:
        json.dump(fixtures, f, indent=2, ensure_ascii=False)

    high_prob_picks = []
    for game in fixtures:
        comp = game["competition"]
        comp_factor = COMPETITION_FACTORS.get(comp, 1.0)
        home = normalize_team(game["home"])
        away = normalize_team(game["away"])

        h_stats = team_stats.get(home, {
            "home_att_1h": 1.0,
            "home_def_1h": 1.0,
            "away_att_1h": 1.0,
            "away_def_1h": 1.0,
        })
        a_stats = team_stats.get(away, {
            "home_att_1h": 1.0,
            "home_def_1h": 1.0,
            "away_att_1h": 1.0,
            "away_def_1h": 1.0,
        })

        raw_home_1h = h_stats["home_att_1h"] * a_stats["away_def_1h"] * base_home_1h * comp_factor
        raw_away_1h = a_stats["away_att_1h"] * h_stats["home_def_1h"] * base_away_1h * comp_factor

        exp_home_1h = max(MIN_1H_XG, raw_home_1h)
        exp_away_1h = max(MIN_1H_XG, raw_away_1h)

        draw_prob = calculate_1h_draw_prob(exp_home_1h, exp_away_1h)

        if draw_prob >= MIN_DRAW_PROB:
            high_prob_picks.append({
                "competition": comp,
                "kickoff_utc": game["kickoff_utc"],
                "home": game["home"],
                "away": game["away"],
                "exp_1h_home_goals": round(exp_home_1h, 2),
                "exp_1h_away_goals": round(exp_away_1h, 2),
                "ht_draw_prob": draw_prob,
            })

    high_prob_picks.sort(key=lambda x: x["ht_draw_prob"], reverse=True)

    with open("team_1h_ratings.json", "w", encoding="utf-8") as f:
        json.dump(team_stats, f, indent=2, ensure_ascii=False)

    with open("football_1h_projections.json", "w", encoding="utf-8") as f:
        json.dump(high_prob_picks, f, indent=2, ensure_ascii=False)

    print(f"Scanned {len(fixtures)} upcoming matches -> kept {len(high_prob_picks)} high-probability 1H draws (>= {MIN_DRAW_PROB}%).")


if __name__ == "__main__":
    run_model()
