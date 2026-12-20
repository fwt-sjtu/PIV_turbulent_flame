import sys
import cv2
import numpy as np
from piv_core import PIVConfig, measure_pair

c, cs, f, fs, p = sys.argv[1:]
cfg = PIVConfig(int(c), int(cs), int(f), int(fs), float(p))
print("seed,u,v,noise,total,valid,coverage,bias_x,bias_y,rmse,bad_rate")
for seed in (11, 22, 33):
    rng = np.random.default_rng(seed)
    a = cv2.GaussianBlur((rng.random((768, 768)) < 0.02).astype("float32"), (9,9), 1.1) * 1100
    for u,v,s in [(0,0,0),(5,-4,0),(-5,4,0),(5.25,-7.5,0),(20,-12,0),(5.25,-7.5,8)]:
        b = cv2.warpAffine(a, np.float32([[1,0,u],[0,1,v]]), (768,768), flags=cv2.INTER_CUBIC)
        frames = [np.clip(t + 20 + rng.normal(0,s,t.shape),0,255).round().astype("uint8") for t in (a,b)]
        r = measure_pair(*frames, cfg)
        x,y = np.meshgrid(r["x_px"],r["y_px"])
        area = (x>=160)&(x<608)&(y>=160)&(y<608)
        ok = area & r["valid_piv"]
        ex,ey = r["dx_px"][ok]-u, r["dy_px"][ok]-v
        e = np.hypot(ex,ey)
        stats = (ex.mean(),ey.mean(),np.sqrt(np.mean(e**2)),(e>1).mean()) if e.size else [np.nan]*4
        print(seed,u,v,s,area.sum(),ok.sum(),ok.sum()/area.sum(),*stats,sep=",")
