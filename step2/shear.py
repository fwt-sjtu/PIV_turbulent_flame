"""固定相同中心，以两档速度梯度比较 64 和 96 px 询问窗。"""
import cv2
import numpy as np
from piv_core import PIVConfig, measure_pair

print("seed,gradient,window,predictor,total,valid,rmse_px,bad_rate")
for seed in (11, 22, 33):
    rng = np.random.default_rng(seed)
    a = cv2.GaussianBlur((rng.random((768, 768)) < .02).astype("float32"), (9, 9), 1.1) * 1100
    for g in (.04, .08):
        b = cv2.warpAffine(a, np.float32([[1, g, 5 - g*384], [0, 1, 0]]),
                           (768, 768), flags=cv2.INTER_CUBIC)
        frames = [np.clip(t+20, 0, 255).round().astype("uint8") for t in (a, b)]
        for w, p in ((64, 1.1), (64, 1.3), (96, 1.1), (96, 1.3)):
            r = measure_pair(*frames, PIVConfig(128, 64, w, w//2, p))
            x, y = np.meshgrid(r["x_px"], r["y_px"])
            # 两种网格每 96 px 重合一次，排除补零影响。
            area = (x%96 == 0) & (y%96 == 0) & (x>=160) & (x<608) & (y>=160) & (y<608)
            ok = area & r["valid_piv"]
            e = np.hypot(r["dx_px"][ok] - (5+g*(y[ok]-384)), r["dy_px"][ok])
            print(seed, g, w, p, area.sum(), ok.sum(), np.sqrt(np.mean(e**2)), (e>1).mean(), sep=",")
