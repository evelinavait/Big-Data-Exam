# Detection of Vessel Collisions

Here is presented documentation for **Big Data Examination: Detection of Vessel Collisions**.

**Author**: Evelina Vaitkevičiūtė

[**Code Repository**, Link to GitHub repository: https://github.com/evelinavait/Big-Data-Exam.git](https://github.com/evelinavait/Big-Data-Exam.git)


## Technical requirements

- **Language**: Python 3.12.9
- **Framework**: Big data processing framework (e.g., Apache Spark/PySpark).
- **Environment**: Docker.


## Commands

* `docker compose build` - Build Docker Image.
* `docker compose up` - Run Using Docker Compose.


## Project layout

    ais_collision/    
        src/
            main.py               # Main PySpark pipeline.
            config.py             # Configuration file.
            data_loader.py        # Data loader file.
            preprocessor.py       # Data preprocessing.
            collision_detector.py # Collision detection process.
            visualizer.py         # File for visualization.
        Dockerfile
        docker-compose.yml
        requirements.txt
        README.md
        data/
            aisdk-2021-12-*.csv
        output/
            index.md              # The documentation homepage.
            index.html            # The documentation .html file.


## Objective

!!! Objective
    Identify two vessels that have collided (or experienced the closest possible physical proximity indicating a collision) within a specified marine area. Visualize their respective trajectories 10 minutes prior to and 10 minutes following the time of collision.


## Data Source

The provided dataset [Danish AIS Data](http://aisdata.ais.dk/) contains raw Automatic Identification System (AIS) records, which include details such as MMSI (Maritime Mobile Service Identity), timestamps, latitude, longitude, and navigational status.

- **Timeframe**: December 1, 2021, to December 31, 2021.

- **Geographic Area**: Vessels operating within a 50-nautical-mile (nm) radius of a center coordinate located at Latitude: 55.225000, Longitude: 14.245000.

* `CENTER_LAT          = 55.225000`
* `CENTER_LON          = 14.245000`
* `RADIUS_NM           = 50.0`

- **Vessel State**: Looking specifically for moving vessels that intersect in time and space, resulting in a collision. Implemented logic to identify and filter out stationary vessels (e.g., ships at anchor or safely docked adjacent to one another).

## Methodology

AIS data frequently contains errors. Therefore, this has been taken into account and GPS anomalies and data noise have been filtered out.


This section provides a methodology for defining and excluding data noise, verifying the collision, and any insights regarding the dataset or computational strategy.

### Data loading
PySpark reads all CSV files in `/data` in a single pass, using an explicit schema.

### Spatial Filter (two-stage)

The analysis was defined using filtering:

- Centre latitude: 55.225° N
- Centre longitude: 14.245° E
- Radius: 50 nautical miles

To improve performance, a two-stage geographic filter was applied:

1. **Bounding-box**
2. **Exact haversine distance**

The bounding-box filter removes the majority of irrelevant records using simple arithmetic comparisons, while the haversine calculation ensures that only vessels within the target radius are obtained.

### Noise / GPS Anomaly Removal

Several steps were applied to improve data quality.

#### Invalid GPS Positions

Records containing known AIS "no fix" sentinel values were removed:

- Latitude = 91.0
- Longitude = 0.0

Additional checks removed coordinates outside physically possible ranges.

#### Non-Mobile Objects

Only mobile AIS transponders were retained: Class A and Class B. The following were excluded:

- Base stations
- Aids to Navigation (AtoN)

#### Stationary Vessels

Stationary vessels may appear close together without representing a collision event. Records were removed when:

- Navigational status indicated moored or anchored vessels
- Speed Over Ground (SOG) was below 0.5 knots

#### GPS Anomaly Detection

AIS sometimes contains sudden position jumps caused by GPS errors. For each vessel:

- Records were ordered by timestamp.
- Distance between consecutive positions was calculated.
- Implied vessel speed was estimated.

Records implying speeds above 50 knots were classified as GPS anomalies and removed.

### Collision Detection

To reduce complexity, methods below were used.

- Time Bucketing. AIS records were grouped into one-minute intervals. only vessels reporting within the same time bucket were compared.

- Spatial Grid Bucketing. The analysis was divided into 0.02° grid cells. Each position was expanded into its own cell plus eight neighbouring cells.
This ensured that vessels near cell boundaries were not missed.

- Distance Computation. After filtering candidate pairs, exact haversine distances were computed. Pairs separated by more than 1000 metres were discarded.

The globally minimum vessel separation was selected as the collision candidate.

Collision verification was based on: minimum observed separation distance, temporal proximity, vessel trajectories before and after the event, vessel movement status.

## Conclusion

The project demonstrates a Spark-based workflow for large-scale AIS trajectory analysis. Using geographic filtering, anomaly removal, and spatial-temporal indexing, it is possible to identify collasion of vessels and visualize their trajectories while maintaining scalable performance on large maritime datasets.

## Declaration of Tool Usage

In the preparation of this project, exam task, the following tools were utilised to support the writing and editing process:

- *Grammarly* -- used for grammar, spelling, and style checks to enhance the clarity and readability of the text for report.
- *Claude* -- used for documentation convertion to .html file report, for code improvement.

All content presented in this project task is the result of the author’s original work, with the above tools serving as supplementary tools.