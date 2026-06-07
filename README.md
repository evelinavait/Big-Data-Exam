# Big-Data-Exam
Big Data Examination: Detection of Vessel Collisions. Detects the closest vessel pair (collision event) within a 50 nautical-mile radius of (55.225°N, 14.245°E) using Danish AIS data for December 2021, processed with Apache PySpark inside Docker.

---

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

---

## Quick start

### 1 – Get the data

The AIS data is **not** included in this repository.

1. Visit <https://aisdata.ais.dk/>
2. Select year **2021**, month **December** and download ZIP file.
3. Extract and place the `.csv` file(s) into the `./data/` folder.

The dataset format:

```
Timestamp,Type of mobile,MMSI,Latitude,Longitude,Navigational status,ROT,SOG,COG,Heading,IMO,Callsign,Name,Ship type,Cargo type,Width,Length,Type of position fixing device,Draught,Destination,ETA,Data source type,A,B,C,D
01/12/2021 00:00:00,Class A,244641000,54.997655,11.884402,Restricted maneuverability,0.0,0.0,257.9,303,Unknown,,,Undefined,,,,Undefined,,,,AIS,,,,
```

### 2 – Build & Run
#### Option A – Docker Compose

```bash
docker compose up --build
```

#### Option B – Docker CLI

```bash
# Build
docker build -t ais-collision-detector:latest .

# Run (mount data and output directories)
docker run --rm \
  -v "$(pwd)/data:/app/data:ro" \
  -v "$(pwd)/output:/app/output" \
  --shm-size=2g \
  ais-collision-detector:latest
```

Push to Docker Hub

- Step 1: Login:
`docker login`

After successful login, the note comes:
Authenticating with existing credentials...
Login Succeeded
- Step 2: Tag image
docker tag ais-collision evelinavait/ais-collision:1.0
- Step 3: Push
docker push evelinavait/ais-collision:1.0
---

## Methodology

### Data loading
PySpark reads all CSV files in `/data` in a single pass, using an explicit schema.

### Spatial Filter (two-stage)

1. **Bounding box** – cheap SQL filter on raw lat/lon columns (no UDF). Eliminates ~90% of rows instantly.  
2. **Haversine UDF** – precise great-circle distance for the remaining candidates.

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

---
## Outputs

After the container exits, output files appear in `./output/`:

| File | Content |
|---|---|
| `collision_report.txt` | MMSI numbers, vessel names, timestamp, coordinates |
| `collision_trajectory.png` | Map of both vessel tracks ±10 minutes |

```
__________________________________________________________
  COLLISION DETECTED
__________________________________________________________
  MMSI A   : <number>
  Name A   : <vessel name>
  MMSI B   : <number>
  Name B   : <vessel name>
  Timestamp: YYYY-MM-DD HH:MM:SS UTC
  Latitude : XX.XXXXXX
  Longitude: XX.XXXXXX
  Distance : XXX.X m
__________________________________________________________
```
---
