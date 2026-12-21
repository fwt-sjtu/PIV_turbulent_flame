import csv, sys
from pathlib import Path
import numpy as np
from evaluation import ROI

for path in map(Path, sys.argv[1:]):
    with np.load(path) as z:
        ids = z["pair_ids"]
        x,y = np.meshgrid(z["x_px"], z["y_px"])
        roi = (x>=ROI[0])&(x<ROI[2])&(y>=ROI[1])&(y<ROI[3])
        valid = z["valid_piv"]
        assert roi.any() and valid.dtype == bool and valid.shape == (len(ids), *x.shape)
        for key in ("dx_px","dy_px","peak_ratio"):
            a = z[key]
            assert a.shape == valid.shape and np.isfinite(a[valid]).all(), key
            assert np.isnan(a[~valid]).all(), key
        v = valid[:,roi]
        p = z["peak_ratio"][:,roi]
        q = v & (p>=1.3)
        rows = [["pair","N","valid","Q_count","valid_piv_fraction","Q","P10","P50","P90","cover1","cover2"]]
        for i,label in enumerate([*ids,"all"]):
            k = slice(None) if label=="all" else slice(i,i+1)
            m = v[k]
            peaks = p[k][m]
            pct = np.percentile(peaks,[10,50,90]) if peaks.size else [np.nan]*3
            count = m.sum(axis=0)
            rows.append([label,m.size,m.sum(),q[k].sum(),m.mean(),q[k].mean(),*pct,
                         (count>=1).mean(),(count>=2).mean()])
        with path.with_suffix(".csv").open("w",newline="",encoding="utf-8-sig") as f:
            csv.writer(f).writerows(rows)
        print(path.name,rows[-1])
