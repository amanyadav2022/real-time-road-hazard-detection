import pandas as pd, os
src = os.path.join('combined_outputs','hazards.csv')
dst = os.path.join('combined_outputs','hazards_filtered.csv')
df = pd.read_csv(src)
keep = df[df['type'].isin(['speed_breaker','pothole'])].copy()
keep.to_csv(dst, index=False)
print(f"Filtered {len(df)} → {len(keep)} rows\nSaved:", dst)
