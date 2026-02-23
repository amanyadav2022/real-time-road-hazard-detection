#!/usr/bin/env python3
"""
combine_maps.py (fixed)

Use:
  python combine_maps.py --gps imu_gps_log_2025-11-07_19-04-09.csv \
    --events ml_outputs/events_with_ml_labels.csv \
    --potholes pothole_outputs/pothole_candidates.csv \
    --out combined_outputs
"""
import argparse, os, math, pandas as pd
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
        except Exception:
            df['t_s'] = pd.to_numeric(df.index, errors='coerce').astype(float)
    return df

def write_kml(track_df, events_df, poth_df, out_path):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>']
    # track
    lines.append('<Placemark><name>Track</name><LineString><coordinates>')
    for _, r in track_df.iterrows():
        lat = r.get('gps_lat_deg'); lon = r.get('gps_lon_deg')
        if pd.isna(lat) or pd.isna(lon): 
            continue
        lines.append(f"{lon},{lat},0")
    lines.append('</coordinates></LineString></Placemark>')
    # bumps
    if events_df is not None and not events_df.empty:
        for _, r in events_df.iterrows():
            lat = r.get('lat'); lon = r.get('lon')
            if pd.isna(lat) or pd.isna(lon): continue
            ev_id = int(r.get('event_id', r.get('orig_index', -1)))
            lines.append(f'<Placemark><name>Bump_{ev_id}</name>'
                         f'<description>jerk_med={r.get("jerk_med","")}</description>'
                         f'<Point><coordinates>{lon},{lat},0</coordinates></Point></Placemark>')
    # potholes
    if poth_df is not None and not poth_df.empty:
        for _, r in poth_df.iterrows():
            lat = r.get('lat'); lon = r.get('lon')
            if pd.isna(lat) or pd.isna(lon): continue
            ev_id = int(r.get('event_id', -1))
            lines.append(f'<Placemark><name>Pothole_{ev_id}</name>'
                         f'<description>az_min={r.get("az_min","")}</description>'
                         f'<Point><coordinates>{lon},{lat},0</coordinates></Point></Placemark>')
    lines.append('</Document></kml>')
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write("\n".join(lines))

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--gps', required=True)
    p.add_argument('--events', required=True)
    p.add_argument('--potholes', required=True)
    p.add_argument('--out', default='combined_outputs')
    args = p.parse_args()

    os.makedirs(args.out, exist_ok=True)

    gps = pd.read_csv(args.gps)
    ev = pd.read_csv(args.events)
    poth = pd.read_csv(args.potholes)

    gps = ensure_times(gps)
    ev = ensure_times(ev)
    poth = ensure_times(poth)

    # ensure gps lat/lon columns exist (try common names)
    if 'gps_lat_deg' not in gps.columns and 'lat' in gps.columns:
        gps = gps.rename(columns={'lat':'gps_lat_deg', 'lon':'gps_lon_deg'})
    if 'gps_lat_deg' not in gps.columns or 'gps_lon_deg' not in gps.columns:
        # try other common names
        for c1,c2 in [('gps_lat','gps_lon'),('latitude','longitude')]:
            if c1 in gps.columns and c2 in gps.columns:
                gps = gps.rename(columns={c1:'gps_lat_deg', c2:'gps_lon_deg'})
                break

    # drop bad GPS rows (folium cannot handle NaNs)
    gps = gps.dropna(subset=['gps_lat_deg','gps_lon_deg']).reset_index(drop=True)

    # create folium map (try/except so KML still created even if folium missing)
    map_path = None
    try:
        import folium
        center = [float(gps['gps_lat_deg'].mean()), float(gps['gps_lon_deg'].mean())] if not gps.empty else [0,0]
        m = folium.Map(location=center, zoom_start=16)
        coords = gps[['gps_lat_deg','gps_lon_deg']].values.tolist()
        folium.PolyLine(coords, weight=3, color='blue').add_to(m)

        # speed breakers - ev may have 'is_bump_ml' as indicator; use 'orig_index' as id if event_id absent
        if 'is_bump_ml' in ev.columns:
            bumps = ev[ev['is_bump_ml']==1].copy()
        else:
            bumps = ev.copy()
        for _, r in bumps.iterrows():
            lat = r.get('lat'); lon = r.get('lon')
            if pd.isna(lat) or pd.isna(lon): continue
            ev_id = int(r.get('event_id', r.get('orig_index', -1)))
            popup = f"event={ev_id}<br>jerk={r.get('jerk_med','')}"
            folium.CircleMarker([lat,lon], radius=6, color='red', fill=True, popup=popup).add_to(m)

        # potholes
        for _, r in poth.iterrows():
            lat = r.get('lat'); lon = r.get('lon')
            if pd.isna(lat) or pd.isna(lon): continue
            ev_id = int(r.get('event_id', -1))
            popup = f"event={ev_id}<br>az_min={r.get('az_min','')}"
            folium.CircleMarker([lat,lon], radius=6, color='black', fill=True, popup=popup).add_to(m)

        map_path = os.path.join(args.out, 'combined_map.html')
        m.save(map_path)
        print('Saved combined map to', map_path)
    except Exception as e:
        print('Folium map creation failed:', e)

    # write KML (always)
    kml_path = os.path.join(args.out, 'combined.kml')
    try:
        write_kml(gps, ev if not ev.empty else None, poth if not poth.empty else None, kml_path)
        print('Saved combined KML to', kml_path)
    except Exception as e:
        print('KML export failed:', e)

    # merged CSV: adapt to missing columns
    merged = []
    if not ev.empty:
        bdf = ev.copy()
        # ensure event id column present
        if 'event_id' not in bdf.columns and 'orig_index' in bdf.columns:
            bdf['event_id'] = bdf['orig_index'].astype(int)
        # ensure lat/lon present
        for c in ['lat','lon','jerk_med','is_bump_ml']:
            if c not in bdf.columns:
                bdf[c] = ''
        bdf['type'] = bdf.apply(lambda r: 'bump' if str(r.get('is_bump_ml','0')) in ['1','True','true','1.0'] else 'candidate', axis=1)
        merged.append(bdf[['event_id','lat','lon','jerk_med','type']].assign(source='events'))
    if not poth.empty:
        pdf = poth.copy()
        if 'event_id' not in pdf.columns and 'orig_index' in pdf.columns:
            pdf['event_id'] = pdf['orig_index'].astype(int)
        for c in ['lat','lon','az_min']:
            if c not in pdf.columns:
                pdf[c] = ''
        pdf['type'] = 'pothole'
        merged.append(pdf[['event_id','lat','lon','az_min','type']].assign(source='potholes'))
    if merged:
        merged_df = pd.concat(merged, ignore_index=True, sort=False)
        out_csv = os.path.join(args.out, 'combined_events.csv')
        merged_df.to_csv(out_csv, index=False)
        print('Saved combined events CSV to', out_csv)

if __name__ == '__main__':
    main()
