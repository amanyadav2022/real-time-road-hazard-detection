# sim_publisher.py
# Simulate a vehicle by publishing IMU+GPS rows from a CSV to MQTT.
# pip install paho-mqtt pandas numpy

import time, json, argparse, math, sys
import pandas as pd
import numpy as np
import paho.mqtt.client as mqtt

def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def bearing_deg(lat1, lon1, lat2, lon2):
    y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2))
         - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(math.radians(lon2 - lon1)))
    brng = (math.degrees(math.atan2(y, x)) + 360) % 360
    return brng

def moving_avg(x, n):
    if n <= 1: return x
    return np.convolve(x, np.ones(n)/n, mode='same')

def build_client(args):
    client = mqtt.Client()
    if args.username or args.password:
        client.username_pw_set(args.username or "", args.password or "")
    if args.tls:
        client.tls_set()  # uses system certs
    client.connect(args.broker, args.port, 60)
    client.loop_start()
    return client

def main():
    ap = argparse.ArgumentParser(description="Replay IMU+GPS CSV to MQTT for dashboard testing.")
    ap.add_argument("--csv", default="imu_gps_log_2025-11-07_19-04-09.csv", help="input CSV")
    ap.add_argument("--broker", default="test.mosquitto.org", help="MQTT broker host/IP")
    ap.add_argument("--port", type=int, default=1883, help="MQTT broker port")
    ap.add_argument("--username", default=None, help="MQTT username")
    ap.add_argument("--password", default=None, help="MQTT password")
    ap.add_argument("--tls", action="store_true", help="enable TLS")
    ap.add_argument("--topic", default="vehicle/rpi01/sensor", help="MQTT topic")
    ap.add_argument("--device-id", default="rpi01", help="device id in payload")
    ap.add_argument("--rate", type=float, default=5.0, help="publish rate in Hz (when not following t_s)")
    ap.add_argument("--follow-time", action="store_true", help="pace playback using t_s deltas instead of fixed --rate")
    ap.add_argument("--speed-mult", type=float, default=1.0, help="speed up/slow down when --follow-time is set")
    ap.add_argument("--loop", action="store_true", help="loop playback forever")
    ap.add_argument("--start-index", type=int, default=0, help="start row index (after GPS dropna)")
    ap.add_argument("--end-index", type=int, default=None, help="end row index (exclusive)")
    ap.add_argument("--qos", type=int, default=0, choices=[0,1,2], help="MQTT QoS")
    ap.add_argument("--retain", action="store_true", help="MQTT retain flag")
    ap.add_argument("--smooth", type=int, default=1, help="moving average window for speed/heading (samples)")
    ap.add_argument("--start-delay", type=float, default=0.0, help="seconds to wait before starting playback")
    args = ap.parse_args()

    # Load CSV
    try:
        df = pd.read_csv(args.csv)
    except Exception as e:
        print(f"Failed to read CSV: {e}")
        sys.exit(1)

    # Ensure required columns
    if 't_s' not in df.columns or df['t_s'].isna().all():
        # fallback from wall time or create synthetic timeline
        if 'wall_iso_ts' in df.columns:
            ts = pd.to_datetime(df['wall_iso_ts'], errors='coerce', utc=True).astype('int64')/1e9
            if ts.isna().all():
                ts = np.arange(len(df), dtype=float)
        else:
            ts = np.arange(len(df), dtype=float)
        df['t_s'] = ts.astype(float)

    # Drop rows without GPS
    gps_lat_col = 'gps_lat_deg' if 'gps_lat_deg' in df.columns else ('lat' if 'lat' in df.columns else None)
    gps_lon_col = 'gps_lon_deg' if 'gps_lon_deg' in df.columns else ('lon' if 'lon' in df.columns else None)
    if not gps_lat_col or not gps_lon_col:
        print("CSV must contain gps_lat_deg/gps_lon_deg or lat/lon columns.")
        sys.exit(1)
    df = df.dropna(subset=[gps_lat_col, gps_lon_col]).reset_index(drop=True)
    if len(df) < 2:
        print("Not enough GPS rows after dropna.")
        sys.exit(1)

    # Compute speed/heading if missing
    if 'speed_kmh' not in df.columns:
        spd = [0.0]
        for i in range(1, len(df)):
            dt = max(1e-3, float(df.loc[i,'t_s']) - float(df.loc[i-1,'t_s']))
            d = haversine_m(float(df.loc[i-1, gps_lat_col]), float(df.loc[i-1, gps_lon_col]),
                            float(df.loc[i,   gps_lat_col]), float(df.loc[i,   gps_lon_col]))
            spd.append((d/dt)*3.6)
        df['speed_kmh'] = spd
    if 'heading_deg' not in df.columns:
        hdg = [0.0]
        for i in range(1, len(df)):
            hdg.append(bearing_deg(float(df.loc[i-1, gps_lat_col]), float(df.loc[i-1, gps_lon_col]),
                                   float(df.loc[i,   gps_lat_col]), float(df.loc[i,   gps_lon_col])))
        df['heading_deg'] = hdg

    # Smooth speed/heading (optional)
    if args.smooth > 1:
        df['speed_kmh']   = moving_avg(df['speed_kmh'].to_numpy(), args.smooth)
        df['heading_deg'] = moving_avg(df['heading_deg'].to_numpy(), args.smooth)

    # IMU defaults
    for c in ['imu_ax_g','imu_ay_g','imu_az_g']:
        if c not in df.columns:
            df[c] = 0.0
    df['acc_mag'] = np.sqrt(df['imu_ax_g']**2 + df['imu_ay_g']**2 + df['imu_az_g']**2)

    # Subrange
    start = max(0, int(args.start_index))
    end = int(args.end_index) if args.end_index is not None else len(df)
    end = max(min(end, len(df)), start+1)
    df = df.iloc[start:end].reset_index(drop=True)

    # MQTT
    client = build_client(args)

    # pacing
    fixed_period = 1.0 / max(0.1, args.rate)

    if args.start_delay > 0:
        time.sleep(args.start_delay)

    try:
        while True:
            t0_wall = time.time()
            t0_log  = float(df.loc[0,'t_s'])
            for i, r in df.iterrows():
                payload = {
                    "device_id": args.device_id,
                    "t_s": float(r['t_s']),
                    "lat": float(r[gps_lat_col]),
                    "lon": float(r[gps_lon_col]),
                    "speed_kmh": float(r.get('speed_kmh', 0.0)),
                    "heading_deg": float(r.get('heading_deg', 0.0)),
                    "acc_ax_g": float(r.get('imu_ax_g', 0.0)),
                    "acc_ay_g": float(r.get('imu_ay_g', 0.0)),
                    "acc_az_g": float(r.get('imu_az_g', 1.0)),
                    "acc_mag":  float(r.get('acc_mag', 1.0))
                }
                client.publish(args.topic, json.dumps(payload), qos=args.qos, retain=args.retain)

                if args.follow_time:
                    # pace according to t_s, sped up/slowed by speed_mult
                    if i < len(df)-1:
                        dt_log = float(df.loc[i+1,'t_s']) - float(r['t_s'])
                        dt_log = max(0.0, dt_log) / max(1e-6, args.speed_mult)
                        time.sleep(dt_log)
                else:
                    time.sleep(fixed_period)

            if not args.loop:
                break
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()

if __name__ == "__main__":
    main()
