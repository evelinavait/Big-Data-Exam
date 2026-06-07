"""Preprocess raw AIS Spark data for collision detection."""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.window import Window
import logging

import config as cfg

logger = logging.getLogger(__name__)

# Metres per degree of latitude (nearly constant globally)
_M_PER_DEG_LAT = 110_540.0
# Metres per degree of longitude at the centre latitude
import math as _math
_M_PER_DEG_LON = 111_320.0 * _math.cos(_math.radians(cfg.CENTER_LAT))


def _haversine_m(lat1, lon1, lat2, lon2):
    """
    Returns a Spark Column expression for the haversine distance in **metres**
    between two lat/lon pairs.  Uses only built-in Spark functions so there is
    no UDF serialisation overhead.
    """
    R = F.lit(6_371_000.0)
    phi1     = F.radians(lat1)
    phi2     = F.radians(lat2)
    dphi     = F.radians(lat2 - lat1)
    dlambda  = F.radians(lon2 - lon1)
    a = (
        F.pow(F.sin(dphi   / 2), 2)
        + F.cos(phi1) * F.cos(phi2) * F.pow(F.sin(dlambda / 2), 2)
    )
    c = 2 * F.atan2(F.sqrt(a), F.sqrt(F.lit(1.0) - a))
    return R * c


def filter_geographic_area(df: DataFrame) -> DataFrame:
    df = df.filter(
        (F.col("Latitude")  >= cfg.BBOX_LAT_MIN) &
        (F.col("Latitude")  <= cfg.BBOX_LAT_MAX) &
        (F.col("Longitude") >= cfg.BBOX_LON_MIN) &
        (F.col("Longitude") <= cfg.BBOX_LON_MAX)
    )

    # -- 2. Exact 50 nm haversine filter -------------------------------------
    dist_from_centre = _haversine_m(
        F.lit(cfg.CENTER_LAT), F.lit(cfg.CENTER_LON),
        F.col("Latitude"),     F.col("Longitude")
    )
    df = df.filter(dist_from_centre <= F.lit(cfg.RADIUS_KM * 1_000.0))

    return df


def filter_valid_gps(df: DataFrame) -> DataFrame:
    df = df.filter(
        # Reject no-fix sentinel
        (F.col("Latitude")  != cfg.GPS_NO_FIX_LAT)  &
        ~((F.col("Latitude") == cfg.GPS_NO_FIX_LAT) & (F.col("Longitude") == cfg.GPS_NO_FIX_LON)) &
        # Reject impossible coordinate values
        (F.col("Latitude")  >= -90.0)  & (F.col("Latitude")  <= 90.0)  &
        (F.col("Longitude") >= -180.0) & (F.col("Longitude") <= 180.0) &
        # Both must be non-null
        F.col("Latitude").isNotNull()  &
        F.col("Longitude").isNotNull()
    )
    return df


def filter_mobile_vessels(df: DataFrame) -> DataFrame:
    df = df.filter(F.col("Type of mobile").isin(list(cfg.VALID_MOBILE_TYPES)))
    return df


def filter_moving_vessels(df: DataFrame) -> DataFrame:
    stationary_statuses = list(cfg.STATIONARY_NAV_STATUSES)

    df = df.filter(
        # Must either have a clearly "underway" nav status, OR have meaningful SOG
        (~F.col("Navigational status").isin(stationary_statuses))
        |
        (F.col("SOG") >= cfg.MIN_MOVING_SOG_KNOTS)
    )

    # Hard floor: always require SOG > threshold (handles miscoded nav status)
    df = df.filter(
        F.col("SOG").isNotNull() & (F.col("SOG") >= cfg.MIN_MOVING_SOG_KNOTS)
    )

    return df

# Filter GPS anomalies
def filter_gps_anomalies(df: DataFrame) -> DataFrame:
    w = Window.partitionBy("MMSI").orderBy("Timestamp")

    df = df.withColumn("_prev_lat",  F.lag("Latitude").over(w))
    df = df.withColumn("_prev_lon",  F.lag("Longitude").over(w))
    df = df.withColumn("_prev_ts",   F.lag("Timestamp").over(w))

    # Time gap in hours between this record and the previous one for this vessel
    df = df.withColumn(
        "_dt_hours",
        (F.unix_timestamp("Timestamp") - F.unix_timestamp("_prev_ts")) / 3_600.0
    )

    # Implied speed: haversine distance ÷ time gap, converted to knots
    # (distance in metres → ÷ 1852 → nautical miles → ÷ hours → knots)
    df = df.withColumn(
        "_implied_sog_kt",
        F.when(
            F.col("_dt_hours") > 0,
            _haversine_m(
                F.col("_prev_lat"), F.col("_prev_lon"),
                F.col("Latitude"),  F.col("Longitude")
            ) / 1_852.0 / F.col("_dt_hours")
        ).otherwise(F.lit(0.0))
    )

    # Keep record if:
    #   • it is the first record for this vessel (prev values are null), OR
    #   • the implied speed is within the physically plausible range
    df = df.filter(
        F.col("_prev_lat").isNull()
        | (F.col("_implied_sog_kt") <= cfg.MAX_REALISTIC_SOG_KNOTS)
    )

    # Drop helper columns
    df = df.drop("_prev_lat", "_prev_lon", "_prev_ts", "_dt_hours", "_implied_sog_kt")

    return df


def filter_time_range(df: DataFrame) -> DataFrame:
    """
    Step 7: restrict to the configured date range.
    """
    df = df.filter(
        (F.col("Timestamp") >= F.to_timestamp(F.lit(cfg.START_DATE), "yyyy-MM-dd"))
        & (F.col("Timestamp") <  F.date_add(F.to_date(F.lit(cfg.END_DATE), "yyyy-MM-dd"), 1))
    )
    return df


def preprocess(df: DataFrame) -> DataFrame:
    logger.info("Step 1/6: Geographic area filter")
    df = filter_geographic_area(df)

    logger.info("Step 2/6: Valid GPS filter")
    df = filter_valid_gps(df)

    logger.info("Step 3/6: Time range filter (December 2021)")
    df = filter_time_range(df)

    logger.info("Step 4/6: Mobile vessel type filter")
    df = filter_mobile_vessels(df)

    logger.info("Step 5/6: Moving vessel filter")
    df = filter_moving_vessels(df)

    # Cache here — the anomaly filter needs a full sort per MMSI.
    # Caching avoids re-reading and re-filtering the CSVs for that pass.
    logger.info("Caching filtered dataset before anomaly detection …")
    df = df.cache()
    _count = df.count()
    logger.info(f"  Records after steps 1-5: {_count:,}")

    logger.info("Step 6/6: GPS anomaly / noise filter")
    df = filter_gps_anomalies(df)

    return df
