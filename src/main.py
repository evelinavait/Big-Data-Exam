"""Entry point for AIS collision detection."""

import os
import sys
import logging
import time
from datetime import datetime

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("main")

sys.path.insert(0, os.path.dirname(__file__))
import config as cfg
from data_loader import get_spark_session, load_ais_data
from preprocessor import preprocess
from collision_detector import find_collision, get_trajectories, enrich_vessel_names
from visualizer import plot_static, plot_interactive

SEPARATOR = "=" * 72


def print_banner():
    print(f"\n{SEPARATOR}")
    print("  AIS COLLISION DETECTION — December 2021, Baltic Sea")
    print(f"  Centre: {cfg.CENTER_LAT}°N  {cfg.CENTER_LON}°E   Radius: {cfg.RADIUS_NM} nm")
    print(SEPARATOR)


def print_result(event):
    print(f"\n{SEPARATOR}")
    print("  *** COLLISION DETECTED ***")
    print(SEPARATOR)
    print(f"  Vessel A")
    print(f"    MMSI  : {event.mmsi_a}")
    print(f"    Name  : {event.name_a}")
    print(f"    SOG   : {event.sog_a:.1f} knots at collision time")
    print()
    print(f"  Vessel B")
    print(f"    MMSI  : {event.mmsi_b}")
    print(f"    Name  : {event.name_b}")
    print(f"    SOG   : {event.sog_b:.1f} knots at collision time")
    print()
    print(f"  Event")
    print(f"    Timestamp          : {event.timestamp}")
    print(f"    Latitude           : {event.latitude:.6f} °N")
    print(f"    Longitude          : {event.longitude:.6f} °E")
    print(f"    Closest distance   : {event.distance_m:.1f} m")
    print(SEPARATOR)
    print()


def main():
    t0 = time.time()
    print_banner()

    if not os.path.isdir(cfg.DATA_PATH):
        logger.error(
            f"Data directory not found: {cfg.DATA_PATH}\n"
            "Mount your data folder with:\n"
            "  docker run -v /path/to/data:/app/data ..."
        )
        sys.exit(1)

    csv_files = [f for f in os.listdir(cfg.DATA_PATH) if f.endswith(".csv")]
    if not csv_files:
        logger.error(f"No CSV files found in {cfg.DATA_PATH}")
        sys.exit(1)

    logger.info(f"Found {len(csv_files)} CSV file(s) in {cfg.DATA_PATH}")

    os.makedirs(cfg.OUTPUT_PATH, exist_ok=True)

    # Start Spark 
    logger.info("Starting SparkSession …")
    spark = get_spark_session()

    # Load data
    logger.info("Loading AIS CSV files …")
    raw_df = load_ais_data(spark, cfg.DATA_PATH)

    #  Preprocess 
    logger.info("Preprocessing …")
    clean_df = preprocess(raw_df)

    # Cache the clean dataset — it will be queried multiple times below
    clean_df = clean_df.cache()
    n_clean = clean_df.count()
    logger.info(f"Clean records ready for collision detection: {n_clean:,}")

    if n_clean == 0:
        logger.error(
            "No records remain after preprocessing.  "
            "Check that your CSV files cover the period 2021-12-01 to 2021-12-31 "
            "and fall within the 50 nm radius."
        )
        sys.exit(1)

    # Detect collision 
    logger.info("Detecting collision event …")
    event = find_collision(clean_df)

    if event is None:
        logger.error(
            "No collision candidate pairs found.  "
            f"Try increasing COLLISION_CANDIDATE_M (currently {cfg.COLLISION_CANDIDATE_M} m)."
        )
        sys.exit(1)

    # Enrich vessel names 
    logger.info("Looking up vessel names …")
    event = enrich_vessel_names(clean_df, event)

    # Print results 
    print_result(event)

    # Extract trajectories 
    logger.info(f"Extracting ±{cfg.TRAJ_WINDOW_MIN}-min trajectories …")
    traj_a, traj_b = get_trajectories(clean_df, event)

    if traj_a.empty or traj_b.empty:
        logger.warning(
            "Trajectory data is sparse — visualization will show whatever "
            "points are available in the ±10-min window."
        )

    logger.info(
        f"  Vessel A ({event.name_a}): {len(traj_a)} position records in window"
    )
    logger.info(
        f"  Vessel B ({event.name_b}): {len(traj_b)} position records in window"
    )

    # Visualize
    logger.info("Generating visualizations …")
    png_path  = plot_static     (traj_a, traj_b, event, cfg.OUTPUT_PATH)
    html_path = plot_interactive(traj_a, traj_b, event, cfg.OUTPUT_PATH)

    # Write a JSON summary 
    import json
    summary = {
        "vessel_a": {"mmsi": event.mmsi_a, "name": event.name_a, "sog_at_collision_kt": event.sog_a},
        "vessel_b": {"mmsi": event.mmsi_b, "name": event.name_b, "sog_at_collision_kt": event.sog_b},
        "collision": {
            "timestamp":  event.timestamp,
            "latitude":   event.latitude,
            "longitude":  event.longitude,
            "distance_m": event.distance_m,
        },
        "outputs": {
            "static_map": png_path,
            "interactive_map": html_path,
        }
    }
    summary_path = os.path.join(cfg.OUTPUT_PATH, "collision_summary.json")
    with open(summary_path, "w") as fh:
        json.dump(summary, fh, indent=2, default=str)
    logger.info(f"Summary JSON saved → {summary_path}")

    elapsed = time.time() - t0
    logger.info(f"Pipeline completed in {elapsed:.1f} s")
    print(f"  Outputs written to: {cfg.OUTPUT_PATH}")
    print(f"    • collision_trajectory.png")
    print(f"    • collision_map.html  (open in browser)")
    print(f"    • collision_summary.json")
    print()

    spark.stop()


if __name__ == "__main__":
    main()
