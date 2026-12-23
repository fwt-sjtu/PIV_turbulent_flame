"""生成可重复的交接样例，并检查三模块的接口。"""

import argparse
from pathlib import Path

import cv2
import numpy as np

from piv_analysis import save_npz
from piv_core import measure_pair
from piv_postprocess import validate_vectors
from piv_results import summarize_fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("work/example"))
    args = parser.parse_args()

    rng = np.random.default_rng(42)
    first = cv2.GaussianBlur(rng.integers(0, 256, (256, 288), dtype=np.uint8), (5, 5), 0.9)
    transform = np.float32([[1, 0, 5.25], [0, 1, -7.5]])
    second = cv2.warpAffine(first, transform, (288, 256))
    pair = measure_pair(first, second)
    valid = pair["valid_piv"]
    np.testing.assert_((np.mean(valid) > 0.5), "合成平移的测速覆盖过低")
    np.testing.assert_allclose(np.median(pair["dx_px"][valid]), 5.25, atol=0.3)
    np.testing.assert_allclose(np.median(pair["dy_px"][valid]), -7.5, atol=0.3)
    blank = np.zeros_like(first)
    np.testing.assert_(not measure_pair(blank, blank)["valid_piv"].any())

    shape = (5, 5, 5)
    raw = {"x_px": np.arange(24, 104, 16), "y_px": np.arange(24, 104, 16),
           "pair_ids": np.arange(shape[0]), "image_shape": np.array([128, 128]),
           "dx_px": np.full(shape, 4.), "dy_px": np.full(shape, -6.),
           "peak_ratio": np.full(shape, 2.), "valid_piv": np.ones(shape, dtype=bool)}
    # 注入三个不同阶段的缺陷，检查被剔除的样本不会再进入统计。
    raw["valid_piv"][0, 0, 0] = False
    raw["peak_ratio"][0, 1, 1] = 1.1
    raw["dx_px"][0, 2, 2] = 30
    raw["dx_px"][1, :, :] = 15
    validated = validate_vectors(raw)
    expected = raw["valid_piv"].copy()
    expected[0, 1, 1] = False
    expected[0, 2, 2] = False
    # A coherent large displacement is a measured fluctuation.
    np.testing.assert_array_equal(validated["valid_final"], expected)
    np.testing.assert_(not validated["valid_peak"][0, 1, 1])
    np.testing.assert_(not validated["valid_nmt"][0, 2, 2])
    np.testing.assert_(validated["valid_nmt"][1].all())
    fields, summary = summarize_fields(validated, 0.012, (16, 16, 96, 96))
    np.testing.assert_array_equal(fields["valid_count"], expected.sum(axis=0))
    measured = np.where(expected, raw["dx_px"] * 0.1, np.nan)
    np.testing.assert_allclose(fields["U"], np.nanmean(measured, axis=0))
    np.testing.assert_allclose(fields["V"], 0.6)
    np.testing.assert_allclose(fields["Urms"], np.nanstd(measured, axis=0), atol=1e-12)
    np.testing.assert_allclose(summary["有效矢量平均占比"], expected.mean())

    save_npz(args.output_dir / "piv_raw.npz", raw)
    save_npz(args.output_dir / "piv_validated.npz", validated)
    save_npz(args.output_dir / "calibration.npz", {"scale_mm_px": np.asarray(0.012)})
    print(f"合成平移、空窗、掩膜与速度换算检查通过。样例目录 {args.output_dir}")


if __name__ == "__main__":
    main()
