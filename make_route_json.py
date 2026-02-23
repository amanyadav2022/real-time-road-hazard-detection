# make_route_json.py
# Usage: python make_route_json.py --gps imu_gps_log_2025-11-07_19-04-09.csv
import os, json, argparse, pandas as pd

p = argparse.ArgumentParser()
p.add_argument('--gps', required=True)
p.add_argument('--out', default=os.path.join('combined_outputs','route.json'))
args = p.parse_args()

df = pd.read_csv(args.gps)
lat_col = 'gps_lat_deg' if 'gps_lat_deg' in df.columns else 'lat'
lon_col = 'gps_lon_deg' if 'gps_lon_deg' in df.columns else 'lon'
df = df.dropna(subset=[lat_col, lon_col])

pts = df[[lat_col, lon_col]].round(7).values.tolist()
os.makedirs(os.path.dirname(args.out), exist_ok=True)
with open(args.out, 'w') as f:
    json.dump(pts, f)

print(f"Saved route with {len(pts)} points -> {args.out}")
