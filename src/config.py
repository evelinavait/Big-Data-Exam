"""
Configuration constants for AIS Collision Detection.
"""

import math


# Geographic constraints
CENTER_LAT = 55.225000   # Near Bornholm, southern Baltic
CENTER_LON = 14.245000

RADIUS_NM  = 50          # nautical miles
RADIUS_KM  = RADIUS_NM * 1.852   # 92.6 km

# Pre-filter bounding box (cheaper than exact circle — eliminates >90 % of data fast)
# 1° lat ≈ 111 km;  1° lon ≈ 111 * cos(lat) km at this latitude
_LAT_DEG_PER_KM = 1.0 / 111.0
_LON_DEG_PER_KM = 1.0 / (111.0 * math.cos(math.radians(CENTER_LAT)))

LAT_MARGIN = RADIUS_KM * _LAT_DEG_PER_KM   # ~0.834°
LON_MARGIN = RADIUS_KM * _LON_DEG_PER_KM   # ~1.456°

BBOX_LAT_MIN = CENTER_LAT - LAT_MARGIN   # ≈ 54.39
BBOX_LAT_MAX = CENTER_LAT + LAT_MARGIN   # ≈ 56.06
BBOX_LON_MIN = CENTER_LON - LON_MARGIN   # ≈ 12.79
BBOX_LON_MAX = CENTER_LON + LON_MARGIN   # ≈ 15.70


# Time / data constraints

START_DATE = "2021-12-01"
END_DATE   = "2021-12-31"

# Path where the unzipped CSV files live 
DATA_PATH   = "/app/data"
OUTPUT_PATH = "/app/output"


# Vessel / movement filtering

# Keep only AIS mobile transponders — drop AtoN beacons and Base Stations
VALID_MOBILE_TYPES = {"Class A", "Class B"}

# Stationary vessels: excluded because they can appear "close" to each other
# without any collision (e.g. two ships moored side-by-side at a pier)
STATIONARY_NAV_STATUSES = {
    "Moored",
    "At anchor",
    "Not under command",
    "Aground",
    "Unknown value",          # treat unknown as possibly stationary (conservative)
}

# Speed Over Ground threshold (knots) — below this the vessel is treated as stationary
MIN_MOVING_SOG_KNOTS = 0.5


# GPS anomaly / noise filtering

# Latitude/Longitude sentinel values used by the data provider for "no fix"
GPS_NO_FIX_LAT = 91.0
GPS_NO_FIX_LON = 0.0

# Impossible speed: if the implied SOG between two consecutive records
# for the SAME vessel exceeds this, the newer record is an anomaly
MAX_REALISTIC_SOG_KNOTS = 50.0   # fastest vessels are ~45 kt (fast ferries)

# Maximum position jump in km between two consecutive AIS records for one vessel.
# Anything beyond this is almost certainly a GPS error, not real movement.
MAX_POS_JUMP_KM = MAX_REALISTIC_SOG_KNOTS * 1.852 / 60.0 * 5   # 5-min gap max ≈ 7.7 km


# Collision detection

# Time bucket width in seconds (coarser = fewer join buckets, but less precision)
TIME_BUCKET_SEC = 60   # 1-minute buckets

# Spatial grid cell size in degrees.

GRID_CELL_DEG = 0.02

# Distance threshold for "collision candidate" pairs (metres).
# We flag the pair with the global minimum distance as the collision.
COLLISION_CANDIDATE_M = 1_000   # 1 km — generous first pass

#
# Visualization

TRAJ_WINDOW_MIN = 10   # minutes before/after collision to visualise
