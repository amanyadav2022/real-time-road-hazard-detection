# monitor_server.py
# pip install flask flask-socketio geopy paho-mqtt
import os, json, math, threading, time
import pandas as pd
from flask import Flask, render_template, jsonify
from flask_socketio import SocketIO
import paho.mqtt.client as mqtt

# --- files & broker ---
HAZARDS_CSV = os.path.join('combined_outputs', 'hazards_filtered.csv')  # speed_breaker + pothole only
ROUTE_JSON  = os.path.join('combined_outputs', 'route.json')            # trained path (built by make_route_json.py)
MQTT_BROKER = os.environ.get('MQTT_BROKER', 'broker.emqx.io')           # allow override via env
MQTT_TOPIC  = 'vehicle/+/sensor'

# --- geofence ---
GEOFENCE_M = 60.0   # UI alerts target distance (meters)

# --- app setup ---
app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

# --- load hazards once ---
haz_cols = ['event_id', 'lat', 'lon', 'type']
haz = pd.read_csv(HAZARDS_CSV) if os.path.exists(HAZARDS_CSV) else pd.DataFrame(columns=haz_cols)
missing = [c for c in haz_cols if c not in haz.columns]
for c in missing: haz[c] = pd.NA
print(f"[monitor] hazards loaded: {len(haz)} from {HAZARDS_CSV}")

def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dl   = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dl/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

# --- MQTT callbacks ---
def on_connect(client, userdata, flags, rc):
    print("MQTT connected:", rc)
    client.subscribe(MQTT_TOPIC)

def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode('utf-8'))
    except Exception as e:
        print("Bad payload:", e)
        return

    lat = float(payload.get('lat', 0.0))
    lon = float(payload.get('lon', 0.0))

    near = []
    if len(haz):
        # send hazards within max(geofence, 120m) so the client can track & mark "passed"
        send_radius = max(GEOFENCE_M, 120.0)
        for _, r in haz.iterrows():
            if pd.isna(r['lat']) or pd.isna(r['lon']):
                continue
            d = haversine_m(lat, lon, float(r['lat']), float(r['lon']))
            if d <= send_radius:
                near.append({
                    'event_id': int(r['event_id']),
                    'type':     str(r['type']),
                    'dist_m':   float(d),
                    'lat':      float(r['lat']),
                    'lon':      float(r['lon']),
                })

    payload['near_hazards'] = near
    socketio.emit('sensor_update', payload)

def mqtt_worker():
    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(MQTT_BROKER, 1883, 60)
    client.loop_forever()

# --- HTTP routes ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/route')
def route():
    try:
        with open(ROUTE_JSON, 'r') as f:
            pts = json.load(f)  # list of [lat, lon]
    except Exception:
        pts = []
    return jsonify(pts)

@app.route('/health')
def health():
    return jsonify(status="ok", hazards=len(haz), geofence_m=GEOFENCE_M, broker=MQTT_BROKER)

# --- main ---
if __name__ == '__main__':
    t = threading.Thread(target=mqtt_worker, daemon=True)
    t.start()
    socketio.run(app, host='0.0.0.0', port=5000)
