"""核验 FFT 文件，输出 ROI 逐级计数和需复核的网格位置。"""
import argparse
import csv
from pathlib import Path
import numpy as np
from evaluation import ROI


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("raw", type=Path)
    ap.add_argument("--validated", type=Path)
    ap.add_argument("--review", type=Path)
    ap.add_argument("--predictor-peak-ratio", type=float, default=1.3)
    args = ap.parse_args()
    with np.load(args.raw, allow_pickle=False) as archive:
        d = dict(archive)
    for key, value in dict(pair_ids=np.arange(50), image_shape=[4096, 5120],
                           x_px=np.arange(32, 5120, 32), y_px=np.arange(32, 4096, 32),
                           coarse_window=128, coarse_step=64, fine_window=64,
                           fine_step=32, predictor_peak_ratio=args.predictor_peak_ratio).items():
        np.testing.assert_array_equal(d[key], value, err_msg=key)
    x, y = np.meshgrid(d["x_px"], d["y_px"])
    roi = (x >= ROI[0]) & (x < ROI[2]) & (y >= ROI[1]) & (y < ROI[3])
    v = d["valid_piv"]
    if v.dtype != bool or v.shape != (50, 127, 159):
        raise ValueError("valid_piv")
    for k in ("dx_px", "dy_px", "peak_ratio"):
        a = d[k]
        if a.shape != v.shape or not np.isfinite(a[v]).all() or not np.isnan(a[~v]).all():
            raise ValueError(k)
    q = v & (d["peak_ratio"] >= 1.3)
    masks = {"valid_piv": v, "Q": q}
    if args.validated:
        with np.load(args.validated) as out:
            for k in d:
                np.testing.assert_array_equal(d[k], out[k], err_msg=k)
            np.testing.assert_array_equal(out["valid_peak"], v & (d["peak_ratio"] >= out["peak_threshold"]))
            prev = v
            for k in ("valid_peak", "valid_nmt", "valid_final"):
                a = out[k]
                if a.shape != v.shape or a.dtype != bool or (a & ~prev).any():
                    raise ValueError(k)
                masks[k] = prev = a
    for k, a in masks.items():
        print(k, a[:, roi].sum(), "/", v[:, roi].size, f"{a[:, roi].mean():.4%}")
    if args.review:
        counts = {k: a.sum(axis=0) for k, a in masks.items()}
        with args.review.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["x_px", "y_px", *counts])
            for j, i in zip(*np.where(roi & (counts["Q"] < 25))):
                writer.writerow([int(x[j,i]), int(y[j,i]), *(a[j,i] for a in counts.values())])


if __name__ == "__main__":
    main()
