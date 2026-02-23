"""
ml_bump_detector.py

Usage (example):
  python ml_bump_detector.py --input imu_gps_log.csv --events pipeline_outputs/detected_speed_breakers.csv --out outputs_ml

This script loads a trained model 'bump_model.pkl' (created by the training step),
extracts features for candidate events, predicts bump/not-bump, and saves cleaned outputs.

Requires: pandas, numpy, scikit-learn, folium (optional)
"""

import argparse, os, pickle, math, pandas as pd, numpy as np

def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    phi1 = math.radians(lat1); phi2 = math.radians(lat2)
    dphi = math.radians(lat2-lat1); dl = math.radians(lon2-lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dl/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def ensure_times(df):
    if 't_s' not in df.columns or df['t_s'].isna().all() or df['t_s'].std()==0:
        try:
            df['wall_dt'] = pd.to_datetime(df['wall_iso_ts'], utc=True)
            df['t_s'] = (df['wall_dt'].astype('int64')/1e9).astype(float)
        except:
            df['t_s'] = np.arange(len(df)).astype(float)
    return df

def extract_features_for_event(df, gps_df, t_ev, window=1.5):
    win = df[(df['t_s'] >= t_ev - window) & (df['t_s'] <= t_ev + window)].copy()
    if win.empty:
        return None
    feat = {}
    feat['acc_mean'] = win['acc_mag'].mean()
    feat['acc_std'] = win['acc_mag'].std()
    feat['acc_max'] = win['acc_mag'].max()
    feat['acc_min'] = win['acc_mag'].min()
    feat['az_max'] = win['imu_az_g'].max()
    feat['az_min'] = win['imu_az_g'].min()
    center_idx = (win['t_s'] - t_ev).abs().idxmin()
    feat['jerk_center'] = float(df.loc[center_idx,'jerk']) if center_idx in df.index else win['jerk'].iloc[len(win)//2]
    feat['jerk_max'] = win['jerk'].max()
    feat['jerk_mean'] = win['jerk'].mean()
    before = win[win['t_s'] < t_ev]['imu_az_g']
    after = win[win['t_s'] > t_ev]['imu_az_g']
    feat['az_sym'] = (after.sum() - before.sum()) / (abs(after.sum())+abs(before.sum())+1e-6)
    thr = 0.5 * feat['jerk_max'] if feat['jerk_max']>0 else 0.0
    feat['spike_width'] = int((win['jerk'] > thr).sum())
    feat['noise_before'] = before.std() if not before.empty else 0.0
    feat['noise_after'] = after.std() if not after.empty else 0.0
    if not gps_df.empty:
        nearest_idx = (gps_df['t_s'] - t_ev).abs().idxmin()
        if 'speed_m_s' in gps_df.columns:
            feat['speed_kmh'] = float(gps_df.loc[nearest_idx].get('speed_m_s',0.0) * 3.6)
        else:
            if nearest_idx>0:
                lat1, lon1 = gps_df.loc[nearest_idx-1, ['gps_lat_deg','gps_lon_deg']]
                lat2, lon2 = gps_df.loc[nearest_idx, ['gps_lat_deg','gps_lon_deg']]
                dt = gps_df.loc[nearest_idx,'t_s'] - gps_df.loc[nearest_idx-1,'t_s']
                dist = haversine_m(lat1, lon1, lat2, lon2)
                feat['speed_kmh'] = (dist / dt) * 3.6 if dt>0 else 0.0
            else:
                feat['speed_kmh'] = 0.0
    else:
        feat['speed_kmh'] = 0.0
    return feat

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--input','-i', required=True, help='IMU+GPS CSV path')
    p.add_argument('--events','-e', required=True, help='Detected events CSV (candidates)')
    p.add_argument('--model','-m', default='bump_model.pkl', help='Trained model pickle')
    p.add_argument('--out','-o', default='ml_outputs', help='Output folder')
    args = p.parse_args()

    df = pd.read_csv(args.input)
    df = ensure_times(df)
    for c in ['imu_ax_g','imu_ay_g','imu_az_g']:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0.0)
        else:
            df[c] = 0.0
    df['acc_mag'] = (df['imu_ax_g']**2 + df['imu_ay_g']**2 + df['imu_az_g']**2)**0.5
    df = df.sort_values('t_s').reset_index(drop=True)
    df['dt'] = df['t_s'].diff().fillna(0.01)
    df.loc[df['dt']<=0,'dt'] = 0.01
    df['acc_diff'] = df['acc_mag'].diff().fillna(0.0)
    df['jerk'] = (df['acc_diff'].abs() / df['dt']).fillna(0.0)

    gps_df = df[(df.get('gps_fix',0)==1) & df['gps_lat_deg'].notna() & df['gps_lon_deg'].notna()].copy().reset_index(drop=True)

    events = pd.read_csv(args.events)
    # if events have lat/lon but no t_s, match by nearest GPS
    if 't_s' not in events.columns or events['t_s'].isna().all():
        t_s_list = []
        for _,r in events.iterrows():
            lat = r.get('lat'); lon = r.get('lon')
            if pd.isna(lat) or pd.isna(lon):
                t_s_list.append(np.nan)
                continue
            dists = gps_df.apply(lambda row: haversine_m(lat, lon, row['gps_lat_deg'], row['gps_lon_deg']), axis=1)
            min_idx = dists.idxmin()
            t_s_list.append(gps_df.loc[min_idx,'t_s'])
        events['t_s'] = t_s_list

    # load model
    with open(args.model,'rb') as f:
        model_name, model, feature_cols = pickle.load(f)

    feats = []
    for _,r in events.iterrows():
        f = extract_features_for_event(df, gps_df, r['t_s'], window=1.5)
        if f is None:
            f = {c:0.0 for c in feature_cols}
        # ensure order
        feat_vector = [f.get(c,0.0) for c in feature_cols]
        feats.append(feat_vector)

    feat_df = pd.DataFrame(feats, columns=feature_cols)
    preds = model.predict(feat_df)
    events['is_bump_ml'] = preds.astype(int)
    os.makedirs(args.out, exist_ok=True)
    out_csv = os.path.join(args.out, 'events_with_ml_labels.csv')
    events.to_csv(out_csv, index=False)

    # save kml and html optional
    try:
        import folium
        center = [gps_df['gps_lat_deg'].mean(), gps_df['gps_lon_deg'].mean()] if not gps_df.empty else [0,0]
        m = folium.Map(location=center, zoom_start=16)
        if not gps_df.empty:
            coords = gps_df[['gps_lat_deg','gps_lon_deg']].values.tolist()
            folium.PolyLine(coords, weight=3).add_to(m)
        for i,r in events.iterrows():
            if not pd.isna(r.get('lat')) and not pd.isna(r.get('lon')):
                color = 'red' if int(r['is_bump_ml'])==1 else 'blue'
                folium.CircleMarker([r['lat'], r['lon']], radius=5, popup=f"ml={int(r['is_bump_ml'])}", tooltip=str(i), color=color, fill=True).add_to(m)
        html_path = os.path.join(args.out,'bump_map_ml.html')
        m.save(html_path)
    except Exception:
        html_path = None

    print("Saved ML-labeled events to", out_csv)
    if html_path:
        print("Saved ML map to", html_path)

if __name__ == '__main__':
    main()
