"""Load Danish AIS CSV files into Spark."""

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    StructType, StructField,
    StringType, DoubleType, FloatType, IntegerType, TimestampType
)
import logging
import os

logger = logging.getLogger(__name__)



# Explicit schema — avoids slow schema-inference on large files

AIS_SCHEMA = StructType([
    StructField("Timestamp",                     StringType(),  True),
    StructField("Type of mobile",                StringType(),  True),
    StructField("MMSI",                          StringType(),  True),   # keep as string; cast later
    StructField("Latitude",                      DoubleType(),  True),
    StructField("Longitude",                     DoubleType(),  True),
    StructField("Navigational status",           StringType(),  True),
    StructField("ROT",                           FloatType(),   True),
    StructField("SOG",                           FloatType(),   True),   # Speed Over Ground (knots)
    StructField("COG",                           FloatType(),   True),   # Course Over Ground
    StructField("Heading",                       FloatType(),   True),
    StructField("IMO",                           StringType(),  True),
    StructField("Callsign",                      StringType(),  True),
    StructField("Name",                          StringType(),  True),
    StructField("Ship type",                     StringType(),  True),
    StructField("Cargo type",                    StringType(),  True),
    StructField("Width",                         FloatType(),   True),
    StructField("Length",                        FloatType(),   True),
    StructField("Type of position fixing device",StringType(),  True),
    StructField("Draught",                       FloatType(),   True),
    StructField("Destination",                   StringType(),  True),
    StructField("ETA",                           StringType(),  True),
    StructField("Data source type",              StringType(),  True),
    StructField("A",                             FloatType(),   True),
    StructField("B",                             FloatType(),   True),
    StructField("C",                             FloatType(),   True),
    StructField("D",                             FloatType(),   True),
])


def load_ais_data(spark: SparkSession, data_path: str) -> "DataFrame":
    """Read AIS CSV files and return a typed Spark DataFrame."""
    csv_path = os.path.join(data_path, "*.csv")
    logger.info(f"Loading CSV files from: {csv_path}")

    # Read raw CSV files with the known schema.
    raw = (
        spark.read
        .option("header", "true")
        .option("sep", ",")
        .option("multiLine", "false")
        .option("encoding", "UTF-8")
        # Tell Spark to emit NULL rather than throw on type mismatch
        .option("mode", "PERMISSIVE")
        .option("columnNameOfCorruptRecord", "_corrupt_record")
        .schema(AIS_SCHEMA)
        .csv(csv_path)
    )


    if "_corrupt_record" in raw.columns:
        raw = raw.drop("_corrupt_record")

    if "# Timestamp" in raw.columns:
        raw = raw.withColumnRenamed("# Timestamp", "Timestamp")
    elif "Timestamp" not in raw.columns:
        raise RuntimeError(
            "AIS CSV header does not contain a Timestamp column. "
            f"Found columns: {raw.columns}"
        )

    # Parse timestamp strings into TimestampType.
    df = raw.withColumn(
        "Timestamp",
        F.to_timestamp(F.col("Timestamp"), "dd/MM/yyyy HH:mm:ss")
    )


    # 4. Cast MMSI to long integer; drop rows where it is not numeric

    df = (
        df
        .withColumn("MMSI", F.col("MMSI").cast("long"))
        .filter(F.col("MMSI").isNotNull())
    )
    # 5. Drop rows with null timestamps (malformed lines)

    df = df.filter(F.col("Timestamp").isNotNull())

    logger.info(f"Loaded raw AIS records: {df.count()} rows (approximate partition count: {df.rdd.getNumPartitions()})")
    return df


def get_spark_session(app_name: str = "AIS-Collision-Detection") -> SparkSession:

    spark = (
        SparkSession.builder
        .appName(app_name)
        .master("local[*]")                                    # use all cores
        .config("spark.driver.memory",                  "12g")
        .config("spark.driver.maxResultSize",           "4g")
        .config("spark.sql.shuffle.partitions",         "100")
        .config("spark.sql.files.maxPartitionBytes",    "134217728")  # 128 MB
        .config("spark.memory.fraction",                "0.8")
        .config("spark.memory.storageFraction",         "0.3")
        .config("spark.eventLog.enabled",                "false")
        .config("spark.eventLog.gcMetrics.enabled",     "false")
        .config("spark.eventLog.gcMetrics.youngGenerationGarbageCollectors", "G1 Young Generation")
        .config("spark.eventLog.gcMetrics.oldGenerationGarbageCollectors",   "G1 Old Generation")
        .config("spark.driver.extraJavaOptions",         "-XX:+UseG1GC")
        .config("spark.executor.extraJavaOptions",       "-XX:+UseG1GC")
        .config("spark.sql.adaptive.enabled",           "true")
        .config("spark.sql.adaptive.coalescePartitions.enabled", "true")
        .config("spark.ui.showConsoleProgress",         "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    return spark
