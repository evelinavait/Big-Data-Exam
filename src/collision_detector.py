"""Collision detection logic for the AIS pipeline."""

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window
import logging
from typing import Tuple, Optional
from dataclasses import dataclass

import config as cfg

logger = logging.getLogger(__name__)


@dataclass
class CollisionEvent:
    """Container for the detected collision result."""
    mmsi_a:     int
    mmsi_b:     int
    name_a:     str
    name_b:     str
    timestamp:  str      # ISO string
    latitude:   float    # midpoint between the two vessels
    longitude:  float
    distance_m: float
    sog_a:      float
    sog_b:      float


def _haversine_m(lat1, lon1, lat2, lon2):
    R = F.lit(6_371_000.0)
    phi1    = F.radians(lat1)
    phi2    = F.radians(lat2)
    dphi    = F.radians(lat2 - lat1)
    dlambda = F.radians(lon2 - lon1)
    a = (F.pow(F.sin(dphi / 2), 2)
         + F.cos(phi1) * F.cos(phi2) * F.pow(F.sin(dlambda / 2), 2))
    c = 2 * F.atan2(F.sqrt(a), F.sqrt(F.lit(1.0) - a))
    return R * c


def _add_buckets(df: DataFrame) -> DataFrame:
    df = df.withColumn(
        "time_bucket",
        (F.unix_timestamp("Timestamp") / cfg.TIME_BUCKET_SEC).cast("long")
    )
    df = df.withColumn(
        "grid_lat",
        F.floor(F.col("Latitude")  / cfg.GRID_CELL_DEG).cast("int")
    )
    df = df.withColumn(
        "grid_lon",
        F.floor(F.col("Longitude") / cfg.GRID_CELL_DEG).cast("int")
    )
    return df


def _explode_to_neighbours(df: DataFrame) -> DataFrame:
    # Build array of structs for the 3×3 neighbourhood
    offsets = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1)]
    neighbour_array = F.array(*[
        F.struct(
            (F.col("grid_lat") + F.lit(di)).alias("join_grid_lat"),
            (F.col("grid_lon") + F.lit(dj)).alias("join_grid_lon")
        )
        for di, dj in offsets
    ])
    df = df.withColumn("_cells", neighbour_array)
    df = df.withColumn("_cell",  F.explode("_cells")).drop("_cells")
    df = (df
          .withColumn("join_grid_lat", F.col("_cell.join_grid_lat"))
          .withColumn("join_grid_lon", F.col("_cell.join_grid_lon"))
          .drop("_cell"))
    return df


def find_collision(df: DataFrame) -> Optional[CollisionEvent]:
    logger.info("Adding time and spatial bucket columns …")
    df = _add_buckets(df)

    # Select only the columns we need; cache the reduced dataset
    cols_needed = [
        "MMSI", "Timestamp", "Latitude", "Longitude",
        "SOG", "COG", "Heading", "Name",
        "time_bucket", "grid_lat", "grid_lon"
    ]
    df = df.select(*cols_needed).cache()
    n_records = df.count()
    logger.info(f"Candidate records for join: {n_records:,}")


    # Side A: original (1 row per AIS record)
    # Side B: exploded to 9 neighbourhood cells per record

    side_a = df.alias("a")

    side_b_exploded = _explode_to_neighbours(df).alias("b")

    logger.info("Running spatial-temporal self-join …")
    joined = side_a.join(
        side_b_exploded,
        on=(
            (F.col("a.time_bucket")  == F.col("b.time_bucket"))   &
            (F.col("a.grid_lat")     == F.col("b.join_grid_lat"))  &
            (F.col("a.grid_lon")     == F.col("b.join_grid_lon"))  &
            # Enforce strict ordering to avoid (A,B) and (B,A) duplicates
            (F.col("a.MMSI") < F.col("b.MMSI"))
        ),
        how="inner"
    )

    # Compute exact haversine distance (native Spark functions, no UDF)
    joined = joined.withColumn(
        "distance_m",
        _haversine_m(
            F.col("a.Latitude"),  F.col("a.Longitude"),
            F.col("b.Latitude"),  F.col("b.Longitude")
        )
    )

    # Keep only pairs within the collision candidate threshold

    candidates = joined.filter(
        F.col("distance_m") <= cfg.COLLISION_CANDIDATE_M
    )

    logger.info("Finding global minimum distance pair …")
    closest = (
        candidates
        .orderBy("distance_m")
        .limit(1)
        .select(
            F.col("a.MMSI").alias("mmsi_a"),
            F.col("b.MMSI").alias("mmsi_b"),
            F.coalesce(F.col("a.Name"), F.lit("Unknown")).alias("name_a"),
            F.coalesce(F.col("b.Name"), F.lit("Unknown")).alias("name_b"),
            F.col("a.Timestamp").alias("timestamp"),
            ((F.col("a.Latitude")  + F.col("b.Latitude"))  / 2).alias("latitude"),
            ((F.col("a.Longitude") + F.col("b.Longitude")) / 2).alias("longitude"),
            F.col("distance_m"),
            F.coalesce(F.col("a.SOG"), F.lit(0.0)).alias("sog_a"),
            F.coalesce(F.col("b.SOG"), F.lit(0.0)).alias("sog_b"),
        )
    )

    rows = closest.collect()
    if not rows:
        logger.warning("No collision candidate pairs found — check your data and thresholds.")
        return None

    r = rows[0]
    event = CollisionEvent(
        mmsi_a     = int(r["mmsi_a"]),
        mmsi_b     = int(r["mmsi_b"]),
        name_a     = str(r["name_a"]).strip() or "Unknown",
        name_b     = str(r["name_b"]).strip() or "Unknown",
        timestamp  = str(r["timestamp"]),
        latitude   = float(r["latitude"]),
        longitude  = float(r["longitude"]),
        distance_m = float(r["distance_m"]),
        sog_a      = float(r["sog_a"]),
        sog_b      = float(r["sog_b"]),
    )
    return event


# Extracting +-10-minute trajectories

def get_trajectories(
    df: DataFrame,
    event: CollisionEvent,
    window_minutes: int = cfg.TRAJ_WINDOW_MIN
) -> Tuple[DataFrame, DataFrame]:
    """
    Extract the AIS positions for both vessels in the ±window_minutes window
    around the collision timestamp.

    Returns two Pandas DataFrames (one per vessel), sorted by timestamp.
    The data is small enough (≤ 20 rows per vessel at 1-min resolution) to
    collect to the driver.
    """
    from datetime import datetime, timedelta

    collision_ts = datetime.fromisoformat(event.timestamp)
    t_start = collision_ts - timedelta(minutes=window_minutes)
    t_end   = collision_ts + timedelta(minutes=window_minutes)

    traj_a = (
        df
        .filter(F.col("MMSI") == event.mmsi_a)
        .filter(F.col("Timestamp").between(
            F.lit(t_start.isoformat()).cast("timestamp"),
            F.lit(t_end.isoformat()).cast("timestamp")
        ))
        .select("Timestamp", "Latitude", "Longitude", "SOG", "COG", "Heading", "Name")
        .orderBy("Timestamp")
        .toPandas()
    )

    traj_b = (
        df
        .filter(F.col("MMSI") == event.mmsi_b)
        .filter(F.col("Timestamp").between(
            F.lit(t_start.isoformat()).cast("timestamp"),
            F.lit(t_end.isoformat()).cast("timestamp")
        ))
        .select("Timestamp", "Latitude", "Longitude", "SOG", "COG", "Heading", "Name")
        .orderBy("Timestamp")
        .toPandas()
    )

    return traj_a, traj_b


# Helper — look up vessel name from the full dataset (if not in event already)
def enrich_vessel_names(df: DataFrame, event: CollisionEvent) -> CollisionEvent:
    """
    Try to fill in vessel names from the full dataset if they were 'Unknown'
    or 'Undefined' in the closest-approach record.

    AIS vessels transmit their name in voyage-related messages which may not
    always coincide with the position report captured at the collision instant.
    This function scans all records for those MMSIs and picks the most frequent
    non-empty name.
    """
    def _best_name(mmsi: int) -> str:
        row = (
            df
            .filter(F.col("MMSI") == mmsi)
            .filter(
                F.col("Name").isNotNull() &
                (F.col("Name") != "") &
                (F.col("Name") != "Undefined") &
                (F.col("Name") != "Unknown")
            )
            .groupBy("Name")
            .count()
            .orderBy(F.col("count").desc())
            .limit(1)
            .collect()
        )
        return row[0]["Name"] if row else "Unknown"

    if event.name_a in ("Unknown", "Undefined", ""):
        event.name_a = _best_name(event.mmsi_a)
    if event.name_b in ("Unknown", "Undefined", ""):
        event.name_b = _best_name(event.mmsi_b)

    return event
