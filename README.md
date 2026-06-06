# Big-Data-Exam
Big Data Examination: Detection of Vessel Collisions. Detects the closest vessel pair (collision event) within a 50 nautical-mile radius of (55.225°N, 14.245°E) using Danish AIS data for December 2021, processed with Apache PySpark inside Docker.

---

## Project layout

    ais_collision/    
        src/
            collision_detection.py  # Main PySpark pipeline.
            download_data.py        # AIS data downloader.
        Dockerfile
        docker-compose.yml
        requirements.txt
        README.md
        data/
        output/
            collision_trajectory.png
            index.md                # The documentation homepage.
            index.html              # The documentation .html file.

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
