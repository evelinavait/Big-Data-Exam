"""Visualize AIS collision trajectories."""

import os
import math
import logging
from datetime import datetime, timedelta

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.lines as mlines
import folium
from folium.plugins import AntPath

import config as cfg
from collision_detector import CollisionEvent

logger = logging.getLogger(__name__)

COLOUR_A_PRE  = "#1565C0"
COLOUR_A_POST = "#42A5F5"
COLOUR_B_PRE  = "#B71C1C"
COLOUR_B_POST = "#EF9A9A"
COLOUR_COLLISION = "#FFD600"


def _split_trajectory(df: pd.DataFrame, collision_ts: datetime) -> tuple:
    """Split a trajectory into pre- and post-collision halves."""
    df["Timestamp"] = pd.to_datetime(df["Timestamp"])
    pre  = df[df["Timestamp"] <= collision_ts].copy()
    post = df[df["Timestamp"] >= collision_ts].copy()
    return pre, post


# ---------------------------------------------------------------------------
# 1.  Static matplotlib figure
# ---------------------------------------------------------------------------
def plot_static(
    traj_a: pd.DataFrame,
    traj_b: pd.DataFrame,
    event:  CollisionEvent,
    output_dir: str = cfg.OUTPUT_PATH
) -> str:
    """
    Draw a clean static map with both vessel trajectories.

    Returns the path to the saved PNG file.
    """
    os.makedirs(output_dir, exist_ok=True)
    collision_ts = datetime.fromisoformat(event.timestamp)

    fig, ax = plt.subplots(figsize=(12, 10), dpi=150)
    fig.patch.set_facecolor("#1a1a2e")
    ax.set_facecolor("#0d1b2a")

    # --- Grid and labels ---
    ax.grid(color="#2a4a6b", linestyle="--", linewidth=0.5, alpha=0.7)
    ax.set_xlabel("Longitude (°E)", color="white", fontsize=11)
    ax.set_ylabel("Latitude (°N)",  color="white", fontsize=11)
    ax.tick_params(colors="white")
    for spine in ax.spines.values():
        spine.set_edgecolor("#2a4a6b")

    # --- Helper: draw one vessel ---
    def _draw_vessel(traj, colour_pre, colour_post, label, marker):
        pre, post = _split_trajectory(traj.copy(), collision_ts)

        if len(pre) >= 2:
            ax.plot(pre["Longitude"], pre["Latitude"],
                    color=colour_pre, linewidth=2.5, zorder=3, label=f"{label} (pre)")
            ax.scatter(pre["Longitude"], pre["Latitude"],
                       color=colour_pre, s=25, zorder=4, alpha=0.8)

        if len(post) >= 2:
            ax.plot(post["Longitude"], post["Latitude"],
                    color=colour_post, linewidth=2.5, linestyle="--", zorder=3,
                    label=f"{label} (post)")
            ax.scatter(post["Longitude"], post["Latitude"],
                       color=colour_post, s=25, zorder=4, alpha=0.8)

        # Direction arrows (annotate every 3rd point)
        combined = pd.concat([pre, post]).drop_duplicates("Timestamp").sort_values("Timestamp")
        for i in range(2, len(combined) - 1, 3):
            dx = combined.iloc[i+1]["Longitude"] - combined.iloc[i]["Longitude"]
            dy = combined.iloc[i+1]["Latitude"]  - combined.iloc[i]["Latitude"]
            ax.annotate("",
                xy=(combined.iloc[i+1]["Longitude"], combined.iloc[i+1]["Latitude"]),
                xytext=(combined.iloc[i]["Longitude"], combined.iloc[i]["Latitude"]),
                arrowprops=dict(arrowstyle="->", color="white", lw=0.8),
                zorder=5
            )

        # Start marker
        if len(combined):
            ax.scatter(combined.iloc[0]["Longitude"], combined.iloc[0]["Latitude"],
                       color=colour_pre, s=120, marker=marker, zorder=6,
                       edgecolors="white", linewidths=0.8)

    _draw_vessel(traj_a, COLOUR_A_PRE, COLOUR_A_POST,
                 f"MMSI {event.mmsi_a} ({event.name_a})", "^")
    _draw_vessel(traj_b, COLOUR_B_PRE, COLOUR_B_POST,
                 f"MMSI {event.mmsi_b} ({event.name_b})", "s")

    # --- Collision point ---
    ax.scatter(event.longitude, event.latitude,
               color=COLOUR_COLLISION, s=400, marker="*", zorder=10,
               edgecolors="white", linewidths=1.0,
               label=f"Closest approach ({event.distance_m:.0f} m)")

    ax.annotate(
        f"  Collision\n  {event.timestamp[:16]}\n  dist={event.distance_m:.0f} m",
        xy=(event.longitude, event.latitude),
        color=COLOUR_COLLISION, fontsize=8, zorder=11,
        bbox=dict(boxstyle="round,pad=0.3", fc="#1a1a2e", ec=COLOUR_COLLISION, lw=0.8)
    )

    # --- Centre circle reference (50 nm boundary indicator) ---
    # Draw a subtle cross at the analysis centre
    ax.axhline(cfg.CENTER_LAT, color="#ffffff20", lw=0.5)
    ax.axvline(cfg.CENTER_LON, color="#ffffff20", lw=0.5)
    ax.scatter(cfg.CENTER_LON, cfg.CENTER_LAT,
               color="white", s=60, marker="+", zorder=2, alpha=0.4)

    # --- Title and legend ---
    ax.set_title(
        f"AIS Collision Event — Baltic Sea\n"
        f"{event.name_a} (MMSI {event.mmsi_a})  ×  {event.name_b} (MMSI {event.mmsi_b})\n"
        f"Time: {event.timestamp[:19]}   Closest approach: {event.distance_m:.0f} m",
        color="white", fontsize=11, pad=12
    )

    legend = ax.legend(
        loc="upper left",
        facecolor="#1a1a2e", edgecolor="#2a4a6b",
        labelcolor="white", fontsize=8
    )

    plt.tight_layout()
    out_path = os.path.join(output_dir, "collision_trajectory.png")
    plt.savefig(out_path, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    logger.info(f"Static plot saved → {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# 2.  Interactive Folium / Leaflet HTML map
# ---------------------------------------------------------------------------
def plot_interactive(
    traj_a: pd.DataFrame,
    traj_b: pd.DataFrame,
    event:  CollisionEvent,
    output_dir: str = cfg.OUTPUT_PATH
) -> str:
    """
    Build an interactive Folium map with both vessel trajectories and
    save it as an HTML file.

    Returns the path to the saved HTML file.
    """
    os.makedirs(output_dir, exist_ok=True)
    collision_ts = datetime.fromisoformat(event.timestamp)

    m = folium.Map(
        location=[event.latitude, event.longitude],
        zoom_start=12,
        tiles="CartoDB dark_matter"
    )

    # Add OpenSeaMap overlay for nautical context
    folium.TileLayer(
        tiles="https://tiles.openseamap.org/seamark/{z}/{x}/{y}.png",
        attr="OpenSeaMap contributors",
        name="Sea Marks",
        overlay=True,
        control=True,
        opacity=0.7
    ).add_to(m)

    def _add_vessel_track(traj, name, mmsi, colour_pre, colour_post):
        traj["Timestamp"] = pd.to_datetime(traj["Timestamp"])
        pre  = traj[traj["Timestamp"] <= collision_ts]
        post = traj[traj["Timestamp"] >= collision_ts]

        def _coords(df):
            return [[row["Latitude"], row["Longitude"]] for _, row in df.iterrows()]

        # Pre-collision track — solid
        if len(pre) >= 2:
            folium.PolyLine(
                _coords(pre),
                color=colour_pre, weight=3, opacity=0.9,
                tooltip=f"{name} (MMSI {mmsi}) — pre-collision"
            ).add_to(m)

        # Post-collision track — dashed via AntPath
        if len(post) >= 2:
            AntPath(
                _coords(post),
                color=colour_post, weight=3, opacity=0.8,
                delay=800,
                tooltip=f"{name} (MMSI {mmsi}) — post-collision"
            ).add_to(m)

        # Individual position markers
        for _, row in traj.iterrows():
            ts_str = str(row["Timestamp"])[:19]
            colour = colour_pre if row["Timestamp"] <= collision_ts else colour_post
            folium.CircleMarker(
                location=[row["Latitude"], row["Longitude"]],
                radius=4,
                color=colour, fill=True, fill_opacity=0.8,
                popup=folium.Popup(
                    f"<b>{name}</b><br>MMSI: {mmsi}<br>"
                    f"Time: {ts_str}<br>"
                    f"SOG: {row.get('SOG', '?')} kt<br>"
                    f"COG: {row.get('COG', '?')}°",
                    max_width=200
                )
            ).add_to(m)

    _add_vessel_track(traj_a, event.name_a, event.mmsi_a, COLOUR_A_PRE, COLOUR_A_POST)
    _add_vessel_track(traj_b, event.name_b, event.mmsi_b, COLOUR_B_PRE, COLOUR_B_POST)

    # --- Collision star marker ---
    folium.Marker(
        location=[event.latitude, event.longitude],
        icon=folium.Icon(color="orange", icon="exclamation-sign", prefix="glyphicon"),
        popup=folium.Popup(
            f"<b>⚠ Closest Approach / Collision</b><br>"
            f"Time: {event.timestamp[:19]}<br>"
            f"Distance: {event.distance_m:.0f} m<br>"
            f"Lat: {event.latitude:.6f}°N<br>"
            f"Lon: {event.longitude:.6f}°E<br>"
            f"<br><b>Vessel A:</b> {event.name_a} (MMSI {event.mmsi_a})<br>"
            f"SOG: {event.sog_a:.1f} kt<br>"
            f"<br><b>Vessel B:</b> {event.name_b} (MMSI {event.mmsi_b})<br>"
            f"SOG: {event.sog_b:.1f} kt",
            max_width=280
        ),
        tooltip="⚠ Collision Point — click for details"
    ).add_to(m)

    # --- Legend (HTML overlay) ---
    legend_html = f"""
    <div style="position:fixed;bottom:30px;left:30px;z-index:9999;
                background:#1a1a2e;border:1px solid #2a4a6b;border-radius:8px;
                padding:12px 16px;color:white;font-family:monospace;font-size:12px;">
      <b>AIS Collision — Dec 2021</b><br><br>
      <span style="color:{COLOUR_A_PRE}">&#9644;</span>
        {event.name_a} (MMSI {event.mmsi_a}) pre<br>
      <span style="color:{COLOUR_A_POST}">&#9644;</span>
        {event.name_a} post<br>
      <span style="color:{COLOUR_B_PRE}">&#9644;</span>
        {event.name_b} (MMSI {event.mmsi_b}) pre<br>
      <span style="color:{COLOUR_B_POST}">&#9644;</span>
        {event.name_b} post<br>
      <span style="color:{COLOUR_COLLISION}">&#9733;</span>
        Closest approach ({event.distance_m:.0f} m)<br>
      <br>
      <small>Window: ±{cfg.TRAJ_WINDOW_MIN} min</small>
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))

    folium.LayerControl().add_to(m)

    out_path = os.path.join(output_dir, "collision_map.html")
    m.save(out_path)
    logger.info(f"Interactive map saved → {out_path}")
    return out_path
