# livegame.py
import streamlit as st
import pandas as pd
import time
import requests
import json
from typing import Dict, Any, Optional, Tuple
from dataclasses import dataclass
import logging
import altair as alt
from datetime import datetime, date

# ==============================================================
# CONFIG & DATACLASSES
# ==============================================================
@dataclass
class TeamConfig:
    id: str
    name: str
    short_name: str
    logo_url: str
    color_primary: str
    color_secondary: str
    season_stats: Dict[str, float]

# ----- Game: BC vs CCSU – 2025-11-11 -----
GAME_DATE = date(2025, 11, 11)
HOME = TeamConfig(
    id="103",
    name="Boston College Eagles",
    short_name="BC",
    logo_url="https://a.espncdn.com/i/teamlogos/ncaa/500/103.png",
    color_primary="#880C2C",
    color_secondary="#CDB87D",
    season_stats={
        "PPG": 77.0, "RPG": 49.5, "APG": 11.0, "SPG": 7.0, "BPG": 4.5, "TOPG": 9.5,
        "FG%": 42.6, "3P%": 26.8, "FT%": 55.8
    }
)
AWAY = TeamConfig(
    id="2115",
    name="Central Connecticut Blue Devils",
    short_name="CCSU",
    logo_url="https://a.espncdn.com/i/teamlogos/ncaa/500/2115.png",
    color_primary="#0033A0",
    color_secondary="#FFFFFF",
    season_stats={
        "PPG": 83.0, "RPG": 49.0, "APG": 20.0, "SPG": 5.0, "BPG": 4.5, "TOPG": 9.5,
        "FG%": 45.5, "3P%": 29.6, "FT%": 72.0
    }
)
TEAMS = {HOME.id: HOME, AWAY.id: AWAY}
PERIOD_LENGTHS = {1: 1200, 2: 1200}
OT_LENGTH = 300
logging.basicConfig(level=logging.ERROR)

# ==============================================================
# CUSTOM CSS
# ==============================================================
def inject_custom_css():
    st.markdown(
        """
        <style>
        .stApp {background-color: #f8f9fa;}
        h1, h2, h3, h4 {font-family: 'Arial', sans-serif; font-weight: 700;}
        .team-name {font-size: 1.4rem; font-weight: bold; margin: 0;}
        .score {font-size: 3.5rem; font-weight: 900; margin: 0; line-height: 1;}
        .clock {font-size: 1.8rem; font-weight: bold; color: #343a40;}
        .leader-card {
            background: white; padding: 12px; border-radius: 12px;
            box-shadow: 0 3px 6px rgba(0,0,0,0.1); text-align: center;
            height: 100%;
        }
        .stButton > button {
            background-color: #1f77b4; color: white; border: none;
            padding: 10px 20px; border-radius: 6px; font-weight: bold;
        }
        .stButton > button:hover {background-color: #1a5d8c;}
        .shot-make {fill: #2ca02c; stroke: #1a7a1a; stroke-width: 2;}
        .shot-miss {fill: #d62728; stroke: #a11b1b; stroke-width: 2;}
        </style>
        """,
        unsafe_allow_html=True
    )

# ==============================================================
# DATA FETCHING (Pure Python ESPN API)
# ==============================================================
@st.cache_data(ttl=25, show_spinner=False)
def fetch_game_id(date_obj: date) -> Optional[str]:
    """Auto-find game ID for the date."""
    try:
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={date_obj.strftime('%Y%m%d')}&limit=100"
        resp = requests.get(url)
        data = resp.json()
        for event in data.get("events", []):
            comp = event["competitions"][0]["competitors"]
            if any(c["id"] == HOME.id for c in comp) and any(c["id"] == AWAY.id for c in comp):
                return event["id"]
        return None
    except:
        return "401812644"  # Fallback

GAME_ID = fetch_game_id(GAME_DATE) or "401812644"

def fetch_espn_json(endpoint: str, game_id: str) -> Dict:
    """Helper: Fetch ESPN JSON."""
    url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={game_id}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    resp = requests.get(url, headers=headers)
    return resp.json() if resp.status_code == 200 else {}

@st.cache_data(ttl=25, show_spinner=False)
def fetch_game_data(game_id: str) -> Optional[Dict[str, Any]]:
    try:
        summary = fetch_espn_json("", game_id)
        if not summary or "header" not in summary:
            return None

        # Header/Status (safe access)
        header = summary.get("header", {})
        comp = header.get("competitions", [{}])[0]
        status_entry = comp.get("status", {})
        status = status_entry.get("type", {}).get("name", "STATUS_SCHEDULED")
        clock = status_entry.get("displayClock", "")
        period = status_entry.get("period", 0)
        competitors = comp.get("competitors", [])
        home_score = int(competitors[0].get("score", 0)) if competitors else 0
        away_score = int(competitors[1].get("score", 0)) if len(competitors) > 1 else 0

        # Box Score (flatten players)
        box_players = []
        boxscore_teams = summary.get("boxscore", {}).get("teams", [])
        for team_box in boxscore_teams:
            team = team_box["team"]
            team_id = team["id"]
            team_name = (
                team.get("shortDisplayName") or
                team.get("displayName") or
                team.get("abbreviation") or
                "Unknown Team"
            )
            players = team_box.get("players", [])
            for player_entry in players:
                athlete = player_entry["athlete"]
                row = {"team": team_name, "team_id": team_id, "player": athlete["displayName"]}
                if "statistics" in player_entry and player_entry["statistics"]:
                    stats = player_entry["statistics"][0]
                    stat_names = stats.get("keys", [])  # Sometimes keys and values
                    stat_values = stats.get("stats", [])
                    for name, value in zip(stat_names, stat_values):
                        row[name] = value
                box_players.append(row)
        box_df = pd.DataFrame(box_players)

        # PBP (flatten plays)
        pbp_plays = []
        plays = summary.get("plays", [])
        for play in plays:
            row = {
                "half": play.get("period", {}).get("number", 1),
                "secs_left_half": play.get("clock", {}).get("value", 0),
                "home_score": play.get("homeScore", 0),
                "away_score": play.get("awayScore", 0),
                "play_desc": play.get("text", ""),
                "type_text": play.get("type", {}).get("text", ""),
                "shooting_play": play.get("shootingPlay", False),
                "shot_x": play.get("coordinate", {}).get("x"),
                "shot_y": play.get("coordinate", {}).get("y"),
                "player": play.get("participants", [{}])[0].get("athlete", {}).get("displayName", ""),
                "team": play.get("team", {}).get("shortDisplayName", "")
            }
            pbp_plays.append(row)
        pbp_df = pd.DataFrame(pbp_plays)

        info = {
            "home_id": competitors[0]["id"] if competitors else HOME.id,
            "away_id": competitors[1]["id"] if len(competitors) > 1 else AWAY.id,
            "home_score": home_score,
            "away_score": away_score
        }

        return {
            "header": {"status": {"type": {"name": status}, "displayClock": clock, "period": period}},
            "info": info,
            "box_df": box_df,
            "pbp_df": pbp_df,
            "leaders": []
        }
    except Exception as e:
        st.error(f"Fetch failed: {e}")
        logging.exception("fetch_game_data")
        return None

@st.cache_data(ttl=300)
def fetch_betting_odds():
    return {
        "spread": "BC -12.5",
        "over_under": "148.5",
        "moneyline": {"BC": "-800", "CCSU": "+550"}
    }

# ==============================================================
# PARSERS (unchanged from last version)
# ==============================================================
def safe_team_stats(df: pd.DataFrame, team_name: str) -> Dict[str, Any]:
    zeros = {k: 0 for k in ["FG_MADE","FG_ATT","3PT_MADE","3PT_ATT","FT_MADE","FT_ATT",
                            "OREB","DREB","REB","AST","TO","STL","BLK","PF","PTS",
                            "FG%","3P%","FT%"]}
    if df.empty or "team" not in df.columns:
        return zeros
    team_rows = df[df["team"] == team_name]
    if team_rows.empty:
        return zeros

    stats = {
        "FG_MADE": int(team_rows.get("FG", 0).sum() or team_rows.get("fgm", 0).sum()),
        "FG_ATT": int(team_rows.get("FGA", 0).sum() or team_rows.get("fga", 0).sum()),
        "3PT_MADE": int(team_rows.get("3PT", 0).sum() or team_rows.get("tpm", 0).sum()),
        "3PT_ATT": int(team_rows.get("3PA", 0).sum() or team_rows.get("tpa", 0).sum()),
        "FT_MADE": int(team_rows.get("FT", 0).sum() or team_rows.get("ftm", 0).sum()),
        "FT_ATT": int(team_rows.get("FTA", 0).sum() or team_rows.get("fta", 0).sum()),
        "OREB": int(team_rows.get("OREB", 0).sum() or team_rows.get("oreb", 0).sum()),
        "DREB": int(team_rows.get("DREB", 0).sum() or team_rows.get("dreb", 0).sum()),
        "REB": int(team_rows.get("REB", 0).sum() or team_rows.get("reb", 0).sum()),
        "AST": int(team_rows.get("AST", 0).sum() or team_rows.get("ast", 0).sum()),
        "TO": int(team_rows.get("TO", 0).sum() or team_rows.get("to", 0).sum()),
        "STL": int(team_rows.get("STL", 0).sum() or team_rows.get("stl", 0).sum()),
        "BLK": int(team_rows.get("BLK", 0).sum() or team_rows.get("blk", 0).sum()),
        "PF": int(team_rows.get("PF", 0).sum() or team_rows.get("pf", 0).sum()),
        "PTS": int(team_rows.get("PTS", 0).sum() or team_rows.get("pts", 0).sum()),
    }
    stats["FG%"] = round(stats["FG_MADE"] / max(stats["FG_ATT"], 1) * 100, 1)
    stats["3P%"] = round(stats["3PT_MADE"] / max(stats["3PT_ATT"], 1) * 100, 1)
    stats["FT%"] = round(stats["FT_MADE"] / max(stats["FT_ATT"], 1) * 100, 1)
    for p in ("FG", "3PT", "FT"):
        stats[p] = f"{stats[f'{p}_MADE']}-{stats[f'{p}_ATT']}"
    return stats

def compute_possessions(team: Dict, opp: Dict) -> float:
    fga = team["FG_ATT"]; fta = team["FT_ATT"]; fgm = team["FG_MADE"]
    orb = team["OREB"]; to = team["TO"]; opp_dreb = opp["DREB"]
    poss = fga + 0.4 * fta - 1.07 * (orb / max(orb + opp_dreb, 1)) * (fga - fgm) + to
    return max(poss, 1.0)

def compute_advanced_metrics(home: Dict, away: Dict) -> Tuple[Dict, Dict]:
    hp = compute_possessions(home, away)
    ap = compute_possessions(away, home)
    def metrics(t: Dict, o: Dict, p: float) -> Dict:
        fga, fta, fgm, tpm = t["FG_ATT"], t["FT_ATT"], t["FG_MADE"], t["3PT_MADE"]
        ast, to, orb, dreb = t["AST"], t["TO"], t["OREB"], t["DREB"]
        return {
            "off_eff": round(t["PTS"] / p * 100, 1),
            "def_eff": round(o["PTS"] / p * 100, 1),
            "efg": round((fgm + 0.5 * tpm) / max(fga, 1) * 100, 1),
            "ts_pct": round(t["PTS"] / (2 * (fga + 0.44 * fta)) * 100, 1) if (fga + 0.44 * fta) else 0.0,
            "to_pct": round(to / p * 100, 1),
            "orb_pct": round(orb / max(orb + o["DREB"], 1) * 100, 1),
            "drb_pct": round(dreb / max(dreb + o["OREB"], 1) * 100, 1),
            "ftr": round(fta / max(fga, 1) * 100, 1),
            "ast_pct": round(ast / max(fgm, 1) * 100, 1),
            "ast_rate": round(ast / p * 100, 1),
            "poss": round(p, 1)
        }
    return metrics(home, away, hp), metrics(away, home, ap)

def build_score_progression(pbp_df: pd.DataFrame) -> pd.DataFrame:
    if pbp_df.empty:
        return pd.DataFrame([{"Time (min)": 0.0, HOME.name: 0, AWAY.name: 0}])
    rows = []
    for _, r in pbp_df.iterrows():
        half = r["half"]
        secs_left = r["secs_left_half"]
        elapsed = sum(PERIOD_LENGTHS.get(h, OT_LENGTH) for h in range(1, half))
        elapsed += PERIOD_LENGTHS.get(half, OT_LENGTH) - secs_left
        rows.append({
            "Time (min)": round(elapsed / 60.0, 1),
            HOME.name: r["home_score"],
            AWAY.name: r["away_score"]
        })
    return pd.DataFrame(rows)

def compute_quarter_scores(pbp_df: pd.DataFrame) -> Dict[str, Dict[int, int]]:
    if pbp_df.empty:
        return {HOME.name: {}, AWAY.name: {}}
    scores = {HOME.name: {1: 0, 2: 0}, AWAY.name: {1: 0, 2: 0}}
    prev_h, prev_a = 0, 0
    for _, r in pbp_df.iterrows():
        if r['half'] == 1:
            scores[HOME.name][1] = r['home_score']
            scores[AWAY.name][1] = r['away_score']
        elif r['half'] == 2:
            scores[HOME.name][2] = r['home_score'] - prev_h
            scores[AWAY.name][2] = r['away_score'] - prev_a
        prev_h, prev_a = r['home_score'], r['away_score']
    return scores

def compute_leaders(box_df: pd.DataFrame) -> list:
    leaders = []
    for stat, col in [("Points", "PTS"), ("Rebounds", "REB"), ("Assists", "AST")]:
        if col not in box_df.columns or box_df[col].sum() == 0:
            continue
        top = box_df.nlargest(1, col)
        if top.empty:
            continue
        top = top.iloc[0]
        leaders.append({
            "name": stat,
            "leaders": [{
                "athlete": {"displayName": top.get("player", "N/A"), "team": {"shortDisplayName": top.get("team", "N/A")}},
                "displayValue": str(int(top[col]))
            }]
        })
    return leaders

# ==============================================================
# UI COMPONENTS
# ==============================================================
def draw_court():
    court = pd.DataFrame({
        'x': [0, 500, 500, 0, 0],
        'y': [0, 0, 470, 470, 0]
    })
    lines = alt.Chart(court).mark_line(color='#333', strokeWidth=2).encode(x='x:Q', y='y:Q')
    return lines

def display_shot_chart(pbp_df: pd.DataFrame):
    st.subheader("Live Shot Chart")
    shots = pbp_df[pbp_df["shooting_play"] == True].copy()
    shots = shots.dropna(subset=["shot_x", "shot_y"])

    if shots.empty:
        st.info("No shot locations yet — appears when game is televised with tracking.")
        return

    # Scale ESPN 0–100 to 500×470 px
    shots["x_plot"] = shots["shot_x"] * 5
    shots["y_plot"] = shots["shot_y"] * 4.7

    # Classify
    shots["result"] = shots["type_text"].apply(lambda x: "Make" if "Made" in str(x) else "Miss")
    shots["type"] = shots["type_text"].apply(lambda x: "3PT" if "Three" in str(x) else "2PT")
    shots["distance"] = ((shots["shot_x"] - 25)**2 + (shots["shot_y"] - 5.25)**2)**0.5  # Approx from hoop

    # Filter by team
    team_filter = st.selectbox("Filter Shots By:", ["All", HOME.short_name, AWAY.short_name])
    if team_filter != "All":
        shots = shots[shots["team"] == team_filter]

    points = alt.Chart(shots).mark_circle(size=100, opacity=0.8).encode(
        x=alt.X('x_plot:Q', scale=alt.Scale(domain=[0, 500])),
        y=alt.Y('y_plot:Q', scale=alt.Scale(domain=[0, 470])),
        color=alt.Color('result:N', scale=alt.Scale(domain=['Make', 'Miss'], range=['#2ca02c', '#d62728'])),
        shape=alt.Shape('type:N', scale=alt.Scale(domain=['2PT', '3PT'], range=['circle', 'triangle-up'])),
        tooltip=['player', 'type_text', 'shot_x', 'shot_y', 'result', alt.Tooltip('distance:Q', title='Distance')]
    ).properties(width=500, height=470)

    chart = (draw_court() + points).properties(
        title=f"Live Shots ({len(shots)} total) — Distance from Hoop Shown on Hover"
    ).configure_axis(grid=False, labels=False, title=None)

    st.altair_chart(chart, use_container_width=True)

    # Quick stats
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("FG Made", len(shots[shots["result"] == "Make"]))
    with col2:
        st.metric("FG Att", len(shots))
    with col3:
        st.metric("eFG%", f"{len(shots[shots['result']=='Make']) / max(len(shots),1) * 100:.0f}%")

def display_score_header(data: Dict):
    info = data.get("info", {})
    status = data["header"]["status"]["type"]["name"]
    home_score = info.get("home_score", 0)
    away_score = info.get("away_score", 0)
    clock = data["header"]["status"].get("displayClock", "")
    period = data["header"]["status"].get("period", 0)

    col1, col2, col3 = st.columns([3, 2, 3])
    with col1:
        st.image(HOME.logo_url, width=100)
        st.markdown(f"<h1 class='score' style='color:{HOME.color_primary};'>{home_score}</h1>", unsafe_allow_html=True)
        st.markdown(f"<p class='team-name' style='color:{HOME.color_secondary}'>{HOME.short_name}</p>", unsafe_allow_html=True)
    with col2:
        if status == "STATUS_IN_PROGRESS" and clock:
            st.markdown(f"<div class='clock'>{clock} Q{period}</div>", unsafe_allow_html=True)
        elif status == "STATUS_SCHEDULED":
            st.markdown("<h2 style='text-align:center'>7:00 PM ET</h2>", unsafe_allow_html=True)
        else:
            st.markdown("<h2 style='text-align:center'>FINAL</h2>", unsafe_allow_html=True)
    with col3:
        st.image(AWAY.logo_url, width=100)
        st.markdown(f"<h1 class='score' style='color:{AWAY.color_primary};'>{away_score}</h1>", unsafe_allow_html=True)
        st.markdown(f"<p class='team-name' style='color:{AWAY.color_secondary}'>{AWAY.short_name}</p>", unsafe_allow_html=True)
    
    if status == "STATUS_SCHEDULED":
        st.info("Game not started – season averages shown.")
    elif status == "STATUS_FINAL":
        st.success("Game over – final stats below.")
    else:
        st.success("Live game in progress")

    if status != "STATUS_SCHEDULED" and not data["pbp_df"].empty:
        q_scores = compute_quarter_scores(data["pbp_df"])
        q1_h, q2_h = q_scores[HOME.name].get(1, 0), q_scores[HOME.name].get(2, 0)
        q1_a, q2_a = q_scores[AWAY.name].get(1, 0), q_scores[AWAY.name].get(2, 0)
        quarters = pd.DataFrame([
            ["H1", q1_h, q1_a],
            ["H2", q2_h, q2_a],
            ["Total", home_score, away_score]
        ], columns=["", HOME.short_name, AWAY.short_name])
        st.dataframe(quarters, use_container_width=True, hide_index=True)

def display_live_box_score(home_stats: Dict, away_stats: Dict, status: str):
    st.subheader("Live Box Score")
    keys = ["FG", "3PT", "FT", "PTS", "REB", "OREB", "DREB", "AST", "TO", "STL", "BLK", "PF"]
    rows = [[k.replace("3PT","3P"), home_stats.get(k, "0-0" if k in ("FG","3PT","FT") else "0"), away_stats.get(k, "0-0" if k in ("FG","3PT","FT") else "0")] for k in keys]
    st.dataframe(pd.DataFrame(rows, columns=["Stat", HOME.short_name, AWAY.short_name]), use_container_width=True, hide_index=True)
    
    pct = [["FG%", f"{home_stats.get('FG%',0):.1f}%", f"{away_stats.get('FG%',0):.1f}%"],
           ["3P%", f"{home_stats.get('3P%',0):.1f}%", f"{away_stats.get('3P%',0):.1f}%"],
           ["FT%", f"{home_stats.get('FT%',0):.1f}%", f"{away_stats.get('FT%',0):.1f}%"]]
    st.dataframe(pd.DataFrame(pct, columns=["", HOME.short_name, AWAY.short_name]), use_container_width=True, hide_index=True)
    
    if status == "STATUS_SCHEDULED":
        st.subheader("Season Averages")
        all_keys = sorted(set(HOME.season_stats) | set(AWAY.season_stats))
        sea = [[k, f"{HOME.season_stats.get(k,0):.1f}", f"{AWAY.season_stats.get(k,0):.1f}"] for k in all_keys]
        st.dataframe(pd.DataFrame(sea, columns=["Stat", HOME.short_name, AWAY.short_name]), use_container_width=True, hide_index=True)

def display_player_stats(box_df: pd.DataFrame, team_cfg: TeamConfig):
    st.subheader(f"{team_cfg.name} – Player Stats")
    if "team" not in box_df.columns or box_df.empty:
        st.info("No player stats yet.")
        return
    df = box_df[box_df["team"] == team_cfg.name].copy()
    if df.empty:
        st.info("No player stats yet.")
        return
    df["FG"] = df.apply(lambda r: f"{int(r.get('FG', r.get('fgm', 0)))}-{int(r.get('FGA', r.get('fga', 0)))}", axis=1)
    df["3PT"] = df.apply(lambda r: f"{int(r.get('3PT', r.get('tpm', 0)))}-{int(r.get('3PA', r.get('tpa', 0)))}", axis=1)
    df["FT"] = df.apply(lambda r: f"{int(r.get('FT', r.get('ftm', 0)))}-{int(r.get('FTA', r.get('fta', 0)))}", axis=1)
    cols = ["player","MIN","FG","3PT","FT","OREB","DREB","REB","AST","STL","BLK","TO","PF","PTS"]
    available_cols = [c for c in cols if c in df.columns]
    if available_cols:
        df = df[available_cols]
    st.dataframe(df, use_container_width=True, hide_index=True)

def display_last_plays(pbp_df: pd.DataFrame):
    st.subheader("Recent Plays")
    if pbp_df.empty:
        st.info("Play-by-play will appear when the game starts.")
        return
    recent = pbp_df.tail(20)
    for _, r in recent[::-1].iterrows():
        clock = f"{int(r['secs_left_half'] // 60):02d}:{int(r['secs_left_half'] % 60):02d}"
        txt = add_emoji(r["play_desc"])
        st.markdown(f"**Q{r['half']} {clock}** – {txt}")

def add_emoji(txt: str) -> str:
    txt_lower = txt.lower()
    emojis = {
        "three": "🧺", "3-pt": "🧺", "3-point": "🧺",
        "free throw": "🆓", "dunk": "💥", "block": "🛡️",
        "steal": "🕵️", "rebound": "↩️", "turnover": "❌", "foul": "🚨"
    }
    for key, emoji in emojis.items():
        if key in txt_lower:
            return f"{emoji} {txt}"
    return txt

def display_leaders(leaders: list):
    st.subheader("Game Leaders")
    if not leaders:
        st.info("Leaders appear during the game.")
        return
    cols = st.columns(len(leaders))
    for col, lead in zip(cols, leaders):
        with col:
            st.markdown('<div class="leader-card">', unsafe_allow_html=True)
            st.markdown(f"**{lead['name']}**")
            l = lead["leaders"][0]
            ath = l["athlete"]
            st.write(f"*{ath['displayName']}* ({ath['team']['shortDisplayName']})")
            st.markdown(f"<h3 style='margin:0;text-align:center'>{l['displayValue']}</h3>", unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)

def display_advanced_metrics(home_adv: Dict, away_adv: Dict, pace: Optional[float]):
    rows = []
    for m in ["off_eff","def_eff","efg","ts_pct","to_pct","orb_pct","drb_pct","ftr","ast_pct","ast_rate","poss"]:
        label = m.replace("_"," ").title().replace("Efg","eFG%").replace("Ts Pct","TS%").replace("To Pct","TO%").replace("Orb Pct","ORB%").replace("Drb Pct","DRB%").replace("Ftr","FTR").replace("Ast Pct","AST%").replace("Ast Rate","AST Rate")
        rows.append([label, f"{home_adv[m]:.1f}", f"{away_adv[m]:.1f}"])
    if pace:
        rows.append(["Pace", f"{pace:.1f}", f"{pace:.1f}"])
    st.dataframe(pd.DataFrame(rows, columns=["Metric", HOME.short_name, AWAY.short_name]), use_container_width=True, hide_index=True)

def display_betting_odds(odds: Dict):
    st.subheader("Betting Odds")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Spread", odds["spread"])
    with col2:
        st.metric("Over/Under", odds["over_under"])
    with col3:
        st.metric("Moneyline BC", odds["moneyline"]["BC"])
        st.metric("Moneyline CCSU", odds["moneyline"]["CCSU"])

def display_score_chart(chart_df: pd.DataFrame):
    if chart_df.empty:
        st.info("Score chart updates as plays occur.")
        return
    melted = chart_df.melt(id_vars="Time (min)", var_name="Team", value_name="Score")
    chart = alt.Chart(melted).mark_line(point=True).encode(
        x="Time (min):Q",
        y="Score:Q",
        color=alt.Color("Team:N", scale=alt.Scale(domain=[HOME.name, AWAY.name], range=[HOME.color_primary, AWAY.color_primary])),
        tooltip=["Time (min)", "Team", "Score"]
    ).properties(width="container", height=400).interactive()
    st.altair_chart(chart, use_container_width=True)

# ==============================================================
# MAIN APP
# ==============================================================
def main():
    st.set_page_config(page_title="BC vs CCSU – Live Dashboard", layout="wide", page_icon="Basketball")
    inject_custom_css()
    st.title("Boston College Eagles vs Central Connecticut Blue Devils")
    st.markdown("### Real-Time Game Analytics & Insights")

    with st.sidebar:
        st.header("Controls")
        if st.button("Refresh Now"):
            st.cache_data.clear()
            st.rerun()
        auto = st.checkbox("Auto-refresh (25s)", True)
        st.caption(f"Game ID: `{GAME_ID}` | Date: {GAME_DATE.strftime('%Y-%m-%d')}")
        st.caption("Data: ESPN Public API")

    # --- TRY TO FETCH LIVE DATA ---
    raw_data = fetch_game_data(GAME_ID)
    odds = fetch_betting_odds()

    # --- PRE-GAME MODE: ALWAYS SHOW UNTIL LIVE DATA ---
    now = datetime.now()
    tipoff = datetime(GAME_DATE.year, GAME_DATE.month, GAME_DATE.day, 19, 0)  # 7:00 PM ET

    is_pregame = (
        not raw_data or
        raw_data.get("header", {}).get("status", {}).get("type", {}).get("name") == "STATUS_SCHEDULED" or
        (raw_data["pbp_df"].empty and raw_data["box_df"].empty)
    )

    if is_pregame:
        st.markdown("## Pregame Showdown")
        st.markdown(f"**Tip-off:** 7:00 PM ET | **Location:** Conte Forum, Chestnut Hill, MA")

        # --- TEAM LOGOS + COUNTDOWN ---
        col1, col2, col3 = st.columns([1, 2, 1])
        with col1:
            st.image(HOME.logo_url, width=120)
            st.markdown(f"<p style='text-align:center; color:{HOME.color_primary}; font-weight:bold; font-size:1.2rem'>{HOME.short_name}</p>", unsafe_allow_html=True)
        with col2:
            if now < tipoff:
                time_left = tipoff - now
                mins = time_left.seconds // 60
                secs = time_left.seconds % 60
                st.markdown(f"<h1 style='text-align:center; color:#1f77b4'>{mins:02d}:{secs:02d}</h1>", unsafe_allow_html=True)
                st.markdown("<p style='text-align:center; font-weight:bold'>UNTIL TIP-OFF</p>", unsafe_allow_html=True)
            else:
                st.markdown("<h2 style='text-align:center; color:#d62728'>WAITING FOR LIVE DATA...</h2>", unsafe_allow_html=True)
        with col3:
            st.image(AWAY.logo_url, width=120)
            st.markdown(f"<p style='text-align:center; color:{AWAY.color_primary}; font-weight:bold; font-size:1.2rem'>{AWAY.short_name}</p>", unsafe_allow_html=True)

        # --- SEASON STATS COMPARISON ---
        st.markdown("### Season Averages")
        stats_df = pd.DataFrame([
            ["PPG", f"{HOME.season_stats['PPG']:.1f}", f"{AWAY.season_stats['PPG']:.1f}"],
            ["RPG", f"{HOME.season_stats['RPG']:.1f}", f"{AWAY.season_stats['RPG']:.1f}"],
            ["APG", f"{HOME.season_stats['APG']:.1f}", f"{AWAY.season_stats['APG']:.1f}"],
            ["SPG", f"{HOME.season_stats['SPG']:.1f}", f"{AWAY.season_stats['SPG']:.1f}"],
            ["BPG", f"{HOME.season_stats['BPG']:.1f}", f"{AWAY.season_stats['BPG']:.1f}"],
            ["TOPG", f"{HOME.season_stats['TOPG']:.1f}", f"{AWAY.season_stats['TOPG']:.1f}"],
            ["FG%", f"{HOME.season_stats['FG%']:.1f}%", f"{AWAY.season_stats['FG%']:.1f}%"],
            ["3P%", f"{HOME.season_stats['3P%']:.1f}%", f"{AWAY.season_stats['3P%']:.1f}%"],
            ["FT%", f"{HOME.season_stats['FT%']:.1f}%", f"{AWAY.season_stats['FT%']:.1f}%"],
        ], columns=["Stat", HOME.short_name, AWAY.short_name])

        def highlight_better(row):
            try:
                h = float(str(row[HOME.short_name]).rstrip('%'))
                a = float(str(row[AWAY.short_name]).rstrip('%'))
                is_bad_stat = row["Stat"] == "TOPG"
                if is_bad_stat:
                    home_better = h < a
                    away_better = a < h
                else:
                    home_better = h > a
                    away_better = a > h
                home_color = '#d4edda' if home_better else ('#f8d7da' if away_better else '')
                away_color = '#d4edda' if away_better else ('#f8d7da' if home_better else '')
                home_style = f'background-color: {home_color};' if home_color else ''
                away_style = f'background-color: {away_color};' if away_color else ''
                return ['', home_style, away_style]
            except:
                return ['', '', '']

        styled = stats_df.style.apply(highlight_better, axis=1)
        st.dataframe(styled, use_container_width=True, hide_index=True)

        # --- BETTING ODDS ---
        st.markdown("### Betting Odds")
        display_betting_odds(odds)

        # --- AUTO-REFRESH ---
        if auto:
            time.sleep(25)
            st.rerun()
        return

    # --- LIVE GAME: FULL DASHBOARD ---
    data = raw_data
    status = data["header"]["status"]["type"]["name"]
    box_df, pbp_df = data["box_df"], data["pbp_df"]
    live_home = safe_team_stats(box_df, HOME.name)
    live_away = safe_team_stats(box_df, AWAY.name)
    data["leaders"] = compute_leaders(box_df)
    home_adv, away_adv = compute_advanced_metrics(live_home, live_away)

    # Pace
    pace = None
    if status == "STATUS_IN_PROGRESS" and not pbp_df.empty:
        last = pbp_df.iloc[-1]
        elapsed = sum(PERIOD_LENGTHS.get(h, OT_LENGTH) for h in range(1, last["half"])) + \
                  PERIOD_LENGTHS.get(last["half"], OT_LENGTH) - last["secs_left_half"]
        mins = max(elapsed / 60.0, 1)
        pace = round(40 * ((home_adv["poss"] + away_adv["poss"]) / 2) / mins, 1)

    display_score_header(data)
    
    tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
        "Play-by-Play", "Box Score", "Players", "Advanced", "Chart", "Odds", "Shot Chart"
    ])

    with tab1: display_last_plays(pbp_df)
    with tab2: display_live_box_score(live_home, live_away, status)
    with tab3:
        c1, c2 = st.columns(2)
        with c1: display_player_stats(box_df, HOME)
        with c2: display_player_stats(box_df, AWAY)
    with tab4:
        if live_home["FG_ATT"] or live_away["FG_ATT"]:
            display_advanced_metrics(home_adv, away_adv, pace)
            display_leaders(data["leaders"])
        else:
            st.info("Advanced metrics available once shots are attempted.")
    with tab5: display_score_chart(build_score_progression(pbp_df))
    with tab6: display_betting_odds(odds)
    with tab7: display_shot_chart(pbp_df)

    if auto and status == "STATUS_IN_PROGRESS":
        time.sleep(25)
        st.rerun()

if __name__ == "__main__":
    main()