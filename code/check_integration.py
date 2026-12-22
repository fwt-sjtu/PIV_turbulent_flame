"""复核 run 输出，不调用原统计函数。用法见 docs/INTEGRATION.md。"""
import json
import sys
from pathlib import Path
import numpy as np


def check(folder):
    def load(name):
        with np.load(folder / name) as data:
            return dict(data)

    raw = load("piv_raw.npz")
    data = load("piv_validated.npz")
    fields = load("PIV统计结果.npz")
    summary = json.loads((folder / "结果摘要.json").read_text(encoding="utf8"))
    eq = np.testing.assert_array_equal
    for key in raw:
        eq(raw[key], data[key])
    eq(fields["pair_ids"], raw["pair_ids"])
    eq(summary["pair_ids"], raw["pair_ids"])
    x, y = np.meshgrid(raw["x_px"], raw["y_px"])
    x0, y0, x1, y1 = summary["有效区域_px_xyxy"]
    roi = (x >= x0) & (x < x1) & (y >= y0) & (y < y1)
    eq(np.unique(x[roi]), fields["x_px"])
    eq(np.unique(y[roi]), fields["y_px"])
    eq(data["valid_final"], data["valid_nmt"])
    eq(summary["filter_policy"], "peak_nmt")
    prev = raw["valid_piv"]
    eq(data["valid_peak"], prev & np.isfinite(raw["dx_px"]) & np.isfinite(raw["dy_px"]) & np.isfinite(raw["peak_ratio"]) & (raw["peak_ratio"] >= data["peak_threshold"]))
    for key in ("valid_piv", "valid_peak", "valid_nmt", "valid_final"):
        mask = data[key]
        eq((mask & ~prev).any(), False)
        np.testing.assert_allclose(summary[key + "_fraction"], mask[:, roi].mean())
        print(key, mask[:, roi].sum(), mask[:, roi].size)
        prev = mask
    eq((data["is_filled"] & prev).any(), False)
    eq((data["is_nearest"] & ~data["is_filled"]).any(), False)
    valid = prev[:, roi]
    count = valid.sum(axis=0)
    eq(fields["valid_count"].ravel(), count)
    scale = float(load("calibration.npz")["scale_mm_px"])
    eq(summary["成对图像间隔_s"], 120e-6)
    # 逐点取实测样本，用总体标准差独立复核 RMS。
    def compare(key, value):
        np.testing.assert_allclose(fields[key].ravel(), np.ravel(value), atol=2e-6, rtol=2e-6)

    means, rms = {}, {}
    for name, key, sign in (("U", "dx_px", 1), ("V", "dy_px", -1)):
        speed = raw[key][:, roi].astype(float) * sign * scale / 0.12
        compare("instant_" + name.lower(), np.where(valid, speed, np.nan))
        series = [v[m] for v, m in zip(speed.T, valid.T)]
        means[name] = np.array([v.mean() if v.size else np.nan for v in series])
        rms[name] = np.array([v.std() if v.size >= 2 else np.nan for v in series])
        compare(name, means[name])
        compare(name + "rms", rms[name])
    compare("k", (rms["U"]**2 + rms["V"]**2) / 2)
    candidates = means["V"][count >= summary["参考速度最低有效样本数"]]
    ref = candidates.mean() if candidates.size else np.nan
    if ref > 0:
        np.testing.assert_allclose(summary["参考速度_m_s"], ref, rtol=2e-6)
    else:
        eq(summary["参考速度_m_s"], None)
    compare("I", rms["U"] / (ref if ref > 0 else np.nan))
    print("PASS", np.bincount(count))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
