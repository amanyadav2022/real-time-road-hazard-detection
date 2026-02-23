# 🚗 Real-Time Road Hazard Detection  
### Driving Data Logger & Annotation App (GPS + IMU)

**Authors:** Aman Yadav (M24EET002), Shashank Moreshwar Kore (M24EET017)  
**Institute:** IIT Jodhpur  
**Acronym:** DDLAA  

---
## 🖥️ Live System Demo

<img src="live_map_demo.png" width="900">

## 📌 Overview

This project implements a **low-cost driving data logger** and **real-time road hazard detection system** using synchronized **GPS + IMU sensors**.

The system detects:

- Speed breakers  
- Potholes  
- Turns  
- Sudden braking events  
- Roundabouts  

It provides **live geofenced hazard alerts** and **interactive map visualization** through an MQTT + Flask dashboard.

To ensure robust performance under noisy GPS conditions, sensor signals are stabilized using:

- Median filtering  
- Exponential Weighted Moving Average (EWMA)  
- Circular (Angular) EWMA for heading smoothing  
- Physical acceleration clamping  

### 📍 Field Validation (IIT Jodhpur Campus)

- Hazard alerts trigger **40–80 meters before obstacles**
- Stable speed and heading estimation under GPS jitter
- Accurate recognition of roundabout loops
- Event timestamps aligned with ground-truth observations

---

## 🚀 Key Features

- GPS + IMU synchronized data logging  
- Robust speed filtering pipeline (Median → EWMA → Acceleration Clamp)  
- Circular EWMA heading smoothing (wrap-safe at 0°/360°)  
- Vertical jerk–based hazard detection  
- Semantic motion events:
  - Turns  
  - Sudden braking  
  - Stationary detection  
  - Roundabout completion  
- MQTT-based real-time streaming  
- Interactive dashboard (Leaflet map + event panel)  
- Auto-generated hazard map and route visualization  
- Reproducible analysis figures for reporting  

---

## 📁 Repository Structure

```
real-time-road-hazard-detection/

├── monitor_server.py              # Flask + Socket.IO dashboard + MQTT client
├── sim_publisher.py               # Replays CSV via MQTT
├── filter_hazards.py              # Generates hazards_filtered.csv
├── make_route_json.py             # Produces route.json
├── log_imu_gps.py                 # Raspberry Pi data logger

├── combined_outputs/
│   ├── hazards_filtered.csv
│   └── route.json

├── figures/
│   ├── fig_architecture.png
│   ├── fig_speed_all.png
│   ├── fig_heading.png
│   ├── fig_jerk_hist.png
│   ├── fig_jerk_event.png
│   ├── map_clean.png
│   ├── map_hazards.png
│   └── dash_approach_sb.png

├── templates/
│   └── index.html

├── detected_speed_breakers_cleaned.csv
├── requirements.txt
└── README.md
```

---

## 🔧 Installation

### 1️⃣ Create Virtual Environment

```bash
python -m venv venv
```
Activate:

Windows
```
venv\Scripts\activate
```
Install dependencies:
```
pip install -r requirements.txt
```
## 📡 MQTT Broker Setup

This project uses MQTT for real-time streaming between the data logger and the dashboard.

You can choose one of the following options:

---

### ✅ Option 1 — Public MQTT Broker (Quick Demo)

Use the public EMQX broker:

```
broker.emqx.io
```

No installation required.

When running the simulator:

```bash
python sim_publisher.py --csv <your_drive_log.csv> --broker broker.emqx.io --rate 5
```

---

### ✅ Option 2 — Local Mosquitto Broker (Recommended for Development)

#### Install Mosquitto

**Windows**
1. Download from: https://mosquitto.org/download/
2. Install and run the service

**Linux**
```bash
sudo apt update
sudo apt install mosquitto mosquitto-clients
```

Start the broker:

```bash
sudo systemctl start mosquitto
```

Default local broker address:

```
localhost
```

Run simulator using local broker:

```bash
python sim_publisher.py --csv <your_drive_log.csv> --broker localhost --rate 5
```

---

### 🔎 Default MQTT Port

```
1883
```

If using custom port:

```bash
python sim_publisher.py --csv <your_drive_log.csv> --broker localhost --port 1883 --rate 5
```
## ▶️ Quick Start (Demo Mode)

Follow these steps to run the complete pipeline locally.

---

### 🔹 Step 1 — Generate Hazards & Route Files

```bash
python filter_hazards.py
python make_route_json.py
```

This creates:

- `hazards_filtered.csv`
- `route.json`

---

### 🔹 Step 2 — Start the Dashboard Server

```bash
python monitor_server.py
```

Open in your browser:

```
http://localhost:5000
```

---

### 🔹 Step 3 — Simulate Drive Data (MQTT Publisher)

```bash
python sim_publisher.py --csv <your_drive_log.csv> --broker broker.emqx.io --rate 5
```

---

## 🖥️ What You Will See

- Live vehicle pointer on map  
- Blue trajectory path  
- Real-time hazard alerts  
  - Example: “Approaching speed breaker (82 m)”  
- Event logs:
  - Roundabout detection  
  - Sudden braking  
  - Hazard passed confirmation  

---

### ✅ Demo Flow Summary

Data → Filtering → Hazard Detection → MQTT → Dashboard → Live Map Alerts
