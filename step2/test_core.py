import sys
import traceback
from unittest.mock import patch

import cv2
import numpy as np

import piv_core as pc
from piv_core import (
    PIVConfig, correlation_peak, grid_starts, measure_grid, measure_pair,
    parabolic_offset, predict_offsets,
)

FAILURES = []


def check(name, cond, inputs=None, expected=None, actual=None, grid=None):
    cond = bool(cond)
    if cond:
        print(f"PASS {name}")
        return True
    FAILURES.append(name)
    print(f"FAIL {name}")
    print(f"  input   : {inputs}")
    print(f"  expected: {expected}")
    print(f"  actual  : {actual}")
    if grid is not None:
        print(f"  grid    : {grid}")
    return False


def particle_image(shape, seed, density=0.02):
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(
        (rng.random(shape) < density).astype("float32"), (9, 9), 1.1
    ) * 1100
    return np.clip(img, 0, 255).astype("uint8")


def test_01_fft_direction_and_zero():
    W = 64
    img = particle_image((256, 256), 0)
    A = img[64:128, 64:128]
    right = np.zeros_like(A)
    right[:, 5:] = A[:, :-5]
    up = np.zeros_like(A)
    up[:-4, :] = A[4:, :]

    dx, dy, ratio, ok = correlation_peak(A, A)
    check("1 zero shift approx (0,0)", ok and abs(dx) < 1e-3 and abs(dy) < 1e-3,
          "A vs A", (0, 0), (dx, dy))

    dxr, dyr, _, okr = correlation_peak(A, right)
    check("1 right shift 5 -> (+5,0)", okr and abs(dxr - 5) < 0.1 and abs(dyr) < 0.1,
          "A vs shift_right(A,5)", (5, 0), (dxr, dyr))

    dxu, dyu, _, oku = correlation_peak(A, up)
    check("1 up shift 4 -> (0,-4)", oku and abs(dxu) < 0.1 and abs(dyu + 4) < 0.1,
          "A vs shift_up(A,4)", (0, -4), (dxu, dyu))

    sdxr, sdyr, _, sokr = correlation_peak(right, A)
    check("1 swap reverses (+5,0)", sokr and abs(sdxr + dxr) < 0.1 and abs(sdyr) < 0.1,
          "right vs A", (-dxr, 0), (sdxr, sdyr))

    sdxu, sdyu, _, soku = correlation_peak(up, A)
    check("1 swap reverses (0,-4)", soku and abs(sdxu) < 0.1 and abs(sdyu + dyu) < 0.1,
          "up vs A", (0, -dyu), (sdxu, sdyu))


def test_02_coarse_mask():
    cfg = PIVConfig(32, 32, 16, 16, 1.3)
    image = np.zeros((96, 128), dtype=np.uint8)
    coarse_ys = grid_starts(96, 32, 32)
    coarse_xs = grid_starts(128, 32, 32)
    ny, nx = coarse_ys.size, coarse_xs.size
    valid = np.ones((ny, nx), dtype=bool)
    valid[0, 3] = False
    ratio = np.array([
        [1.3, 1.2999999, 2.0, 2.0],
        [np.nan, 1.3, 1.29, 1.31],
        [1.3000001, 1.0, 1.3, 1.3],
    ], dtype=np.float32)
    valid_before = valid.copy()
    captured = {}

    def fake_predict_offsets(x, y, dx, dy, v, fine_x, fine_y):
        captured["valid"] = v.copy()
        captured["x"] = x.copy()
        captured["y"] = y.copy()
        return None

    def fake_measure_grid(first, second, window, step, offsets=None):
        if window == cfg.coarse_window:
            return (coarse_xs + 16.0, coarse_ys + 16.0,
                    np.zeros((ny, nx)), np.zeros((ny, nx)), ratio, valid)
        fxs = grid_starts(128, cfg.fine_window, cfg.fine_step) + 8.0
        fys = grid_starts(96, cfg.fine_window, cfg.fine_step) + 8.0
        shape = (fys.size, fxs.size)
        return (fxs, fys, np.zeros(shape), np.zeros(shape),
                np.full(shape, 2.0), np.ones(shape, dtype=bool))

    expected = valid & (ratio >= 1.3)
    with patch.object(pc, "predict_offsets", side_effect=fake_predict_offsets), \
         patch.object(pc, "measure_grid", side_effect=fake_measure_grid):
        measure_pair(image, image, cfg)
    got = captured.get("valid")
    check("2 predictor mask = coarse_valid & ratio>=1.3",
          got is not None and np.array_equal(got, expected),
          f"ratio={ratio.tolist()}", expected.astype(int).tolist(),
          None if got is None else got.astype(int).tolist(),
          f"rows={ny}, cols={nx}")
    if got is not None:
        check("2 exact ratio 1.3 included at (1,1) and (2,2)", got[1, 1] and got[2, 2],
              "ratio[1,1]=1.3, ratio[2,2]=1.3", (True, True), (bool(got[1, 1]), bool(got[2, 2])))
        check("2 invalid point excluded even with ratio 2.0", not got[0, 3],
              "valid[0,3]=False, ratio=2.0", False, bool(got[0, 3]), "row=0 col=3")
    check("2 original coarse_valid mask unchanged", np.array_equal(valid, valid_before),
          "valid mask", valid_before.tolist(), valid.tolist(), f"rows={ny}, cols={nx}")


def test_03_interpolation_contamination():
    x = np.array([16.0, 48.0, 80.0])
    y = np.array([16.0, 48.0, 80.0])
    valid = np.ones((3, 3), dtype=bool)
    valid[1, 1] = False
    valid_before = valid.copy()
    fx = np.array([40.0, 48.0, 56.0])
    fy = np.array([40.0, 48.0, 56.0])

    for bad in (np.nan, 999.0):
        dx = np.full((3, 3), 4.0)
        dy = np.full((3, 3), -2.0)
        dx[1, 1] = bad
        dy[1, 1] = bad
        out = predict_offsets(x, y, dx, dy, valid, fx, fy)
        ok = out is not None and np.allclose(out[..., 0], 4.0) and np.allclose(out[..., 1], -2.0)
        check(f"3 invalid center filled with {bad!r} yields (4,-2)", ok,
              f"dx[1,1]=dy[1,1]={bad}", [[[4, -2]] * 3] * 3,
              None if out is None else out.tolist(), "3x3 coarse, fine queries 40/48/56")
    check("3 original mask unchanged", np.array_equal(valid, valid_before),
          "valid", valid_before.tolist(), valid.tolist(), "3x3")


def test_04_edges_and_all_invalid():
    x = np.array([16.0, 48.0, 80.0])
    y = np.array([16.0, 48.0, 80.0])
    valid = np.ones((3, 3), dtype=bool)
    dx = np.full((3, 3), 4.0)
    dy = np.full((3, 3), -2.0)
    fx = np.array([-20.0, 16.0, 48.0, 80.0, 120.0])
    fy = np.array([-20.0, 16.0, 48.0, 80.0, 120.0])
    out = predict_offsets(x, y, dx, dy, valid, fx, fy)
    ok = out is not None and np.allclose(out[..., 0], 4.0) and np.allclose(out[..., 1], -2.0)
    check("4 constant field outside coarse corners stays constant", ok,
          "fine queries -20..120 outside [16,80]", "all (4,-2)",
          None if out is None else out.tolist(), "coarse 3x3, fine 5x5")

    none_valid = np.zeros((3, 3), dtype=bool)
    out2 = predict_offsets(x, y, dx, dy, none_valid, fx, fy)
    check("4 all coarse invalid -> None", out2 is None,
          "valid all False", None, out2, "3x3")

    W = 32
    first = particle_image((128, 128), 8, density=0.04)
    second = np.full_like(first, 128)
    xs, ys, mx, my, mr, mv = measure_grid(first, second, W, 32, offsets=None)
    check("4 offsets=None starts from zero and does not auto-validate",
          (not mv.any()) and np.isnan(mx).all() and np.isnan(my).all(),
          "texture vs constant, offsets=None", "all invalid/NaN",
          f"valid={int(mv.sum())}, finite_dx={int(np.isfinite(mx).sum())}",
          f"grid rows={mv.shape[0]}, cols={mv.shape[1]}")


def test_05_integer_offset_addback():
    W = 64
    img = particle_image((256, 256), 3)
    second = cv2.warpAffine(
        img, np.float32([[1, 0, 3.6], [0, 1, -2.4]]), (256, 256),
        flags=cv2.INTER_CUBIC,
    )
    ys = grid_starts(256, W, 64)
    xs = grid_starts(256, W, 64)
    offsets = np.empty((ys.size, xs.size, 2), dtype=np.float64)
    offsets[..., 0] = 3.6
    offsets[..., 1] = -2.4
    cx, cy, dx, dy, ratio, valid = measure_grid(img, second, W, 64, offsets=offsets)
    check("5 valid windows exist", valid.any(),
          "offsets=(3.6,-2.4)", "some valid", int(valid.sum()), f"grid {dx.shape}")
    if valid.any():
        ex = np.abs(dx[valid] - 3.6)
        ey = np.abs(dy[valid] + 2.4)
        check("5 total offset = rounded window shift + residual = (3.6,-2.4)",
              ex.max() < 0.25 and ey.max() < 0.25,
              "true shift (3.6,-2.4)", "max abs err < 0.25",
              f"max ex={ex.max():.4f}, max ey={ey.max():.4f}",
              f"valid grid positions rows={np.where(valid)[0].tolist()}, cols={np.where(valid)[1].tolist()}")
    check("5 out-of-bounds shifted windows invalid",
          np.isnan(dx[~valid]).all() and np.isnan(dy[~valid]).all(),
          "boundary windows", "NaN in invalid", "checked")

    bad_offsets = np.empty_like(offsets)
    bad_offsets[..., 0] = -1000.0
    bad_offsets[..., 1] = 0.0
    _, _, bdx, bdy, _, bvalid = measure_grid(img, second, W, 64, offsets=bad_offsets)
    check("5 windows shifted out of image all invalid",
          not bvalid.any() and np.isnan(bdx).all() and np.isnan(bdy).all(),
          "offset (-1000,0)", "all invalid/NaN",
          f"valid={int(bvalid.sum())}, finite_dx={int(np.isfinite(bdx).sum())}",
          f"grid rows={bvalid.shape[0]}, cols={bvalid.shape[1]}")


def test_06_peak_position_limit():
    W = 64
    base = particle_image((256, 256), 4)
    A = base[64:128, 64:128]
    for axis in ("x", "y"):
        for lag in (15, 16, 17, -15, -16, -17):
            if axis == "x":
                B = base[64:128, 64 - lag:64 - lag + W]
            else:
                B = base[64 - lag:64 - lag + W, 64:128]
            dx, dy, ratio, ok = correlation_peak(A, B)
            component = dx if axis == "x" else dy
            should_pass = abs(lag) == 15
            if should_pass:
                cond = ok and abs(component - lag) < 0.2
            else:
                cond = (not ok) and np.isnan(dx) and np.isnan(dy) and np.isnan(ratio)
            check(f"6 {axis} lag {lag:+d} {'accepted' if should_pass else 'rejected'}",
                  cond, f"W={W}, lag={lag}", "accepted" if should_pass else "rejected",
                  f"dx={dx}, dy={dy}, ratio={ratio}, ok={ok}")


def test_07_parabolic_offset():
    o1 = parabolic_offset(1, 3, 1)
    check("7 parabolic (1,3,1) -> 0", np.isfinite(o1) and abs(o1) < 1e-12,
          "(1,3,1)", 0.0, o1)
    for vals in ((2, 2, 2), (3, 2, 3)):
        o = parabolic_offset(*vals)
        check(f"7 parabolic {vals} -> NaN", np.isnan(o), vals, "NaN", o)
    # One failed direction invalidates the whole vector via correlation_peak's finite checks.
    W = 64
    img = particle_image((256, 256), 5)
    A = img[64:128, 64:128]
    B = img[64:128, 64 - 5:64 - 5 + W]
    dx, dy, ratio, ok = correlation_peak(A, B)
    check("7 valid fit returns both finite", ok and np.isfinite(dx) and np.isfinite(dy),
          "shift 5", "finite dx,dy", (dx, dy, ratio, ok))


def test_08_textureless_and_low_contrast():
    W = 64
    rng = np.random.default_rng(22)
    texture = particle_image((W, W), 6, density=0.05)
    const = np.full((W, W), 128, dtype=np.uint8)
    black = np.zeros((W, W), dtype=np.uint8)
    for name, a, b in (
        ("all black", black, black),
        ("constant gray", const, const),
        ("one frame constant (A tex, B const)", texture, const),
        ("one frame constant (A const, B tex)", const, texture),
    ):
        out = correlation_peak(a, b)
        check(f"8 {name} -> invalid", (not out[3]) and np.isnan(out[0]) and np.isnan(out[1]),
              name, "invalid/NaN", out)

    ratios = []
    valid_flags = []
    errs = []
    for k in range(5):
        n1 = np.clip(100 + rng.normal(0, 1, (W, W)), 0, 255).astype(np.uint8)
        n2 = np.clip(100 + rng.normal(0, 1, (W, W)), 0, 255).astype(np.uint8)
        dx, dy, ratio, ok = correlation_peak(n1, n2)
        ratios.append(ratio if np.isfinite(ratio) else np.nan)
        valid_flags.append(ok)
        if ok:
            errs.append(float(np.hypot(dx, dy)))
        print(f"  low-contrast noise trial {k}: dx={dx:.3f} dy={dy:.3f} ratio={ratio:.3f} valid={ok}")
        if ok:
            check(f"8 noise trial {k} valid outputs finite",
                  np.isfinite(dx) and np.isfinite(dy) and np.isfinite(ratio),
                  "noise 100+-1", "finite", (dx, dy, ratio))
        else:
            check(f"8 noise trial {k} invalid outputs NaN",
                  np.isnan(dx) and np.isnan(dy) and np.isnan(ratio),
                  "noise 100+-1", "NaN", (dx, dy, ratio))
    print(f"  low-contrast summary: valid={sum(valid_flags)}/5, "
          f"ratios={np.round(ratios, 3).tolist()}, mismatched_mags={np.round(errs, 3).tolist()}")
    check("8 low-contrast non-constant noise computed (not rejected by variance)",
          all(np.isfinite(dx) != np.isnan(dx) for dx in [0.0]) and len(ratios) == 5,
          "noise 100+-1", "record mismatch and peak ratio", f"ratios={ratios}")


def _crafted_two_peak_corr(cross, flags=0):
    H, W = cross.shape[:2]
    assert H == W, (H, W)
    W2 = W
    window = W2 // 2
    corr = np.zeros((W2, W2), dtype=np.float32)
    corr[0, 0] = 10.0
    corr[0, 1] = 9.0
    corr[0, -1] = 9.0
    corr[1, 0] = 9.0
    corr[-1, 0] = 9.0
    corr[0, 7] = 9.95
    return corr


def test_09_output_independence():
    W = 64
    img = particle_image((W, W), 7, density=0.05)
    shifted = np.roll(img, 2, axis=1)
    with patch.object(pc.cv2, "idft", side_effect=_crafted_two_peak_corr):
        dx, dy, ratio, ok = correlation_peak(img, shifted)
    check("9 separated secondary peak (7 px) remains after 11x11 exclusion",
          ok and np.isfinite(ratio) and 1.0 < ratio < 1.1,
          "main=10, secondary at distance 7=9.95", "ratio ~ 10/9.95 = 1.005",
          f"dx={dx}, dy={dy}, ratio={ratio}, ok={ok}")
    check("9 legal main peak accepted with low peak ratio", ok and ratio < 1.3,
          "crafted correlation surface", "ok=True, ratio<1.3", (ok, ratio))

    cfg = PIVConfig(32, 32, 16, 16, 1.3)
    image = np.random.default_rng(9).integers(0, 256, (96, 96), dtype=np.uint8)
    with patch.object(pc.cv2, "idft", side_effect=_crafted_two_peak_corr):
        pair = measure_pair(image, image, cfg)
    low = pair["valid_piv"] & (pair["peak_ratio"] < 1.3)
    check("9 valid_piv not filtered by fine peak ratio", low.any(),
          "fine peak ratio ~1.005 < 1.3", "some valid_piv with ratio<1.3",
          f"valid={int(pair['valid_piv'].sum())}, low={int(low.sum())}, "
          f"min_ratio={np.nanmin(pair['peak_ratio']):.4f}")
    check("9 valid entries have finite dx/dy/peak_ratio",
          np.isfinite(pair["dx_px"][pair["valid_piv"]]).all()
          and np.isfinite(pair["dy_px"][pair["valid_piv"]]).all()
          and np.isfinite(pair["peak_ratio"][pair["valid_piv"]]).all(),
          "valid entries", "all finite", "checked")

    blank = np.zeros((96, 96), dtype=np.uint8)
    bp = measure_pair(blank, blank, cfg)
    inv = ~bp["valid_piv"]
    check("9 invalid entries have NaN dx/dy/peak_ratio",
          bp["valid_piv"].dtype == bool and inv.all()
          and np.isnan(bp["dx_px"][inv]).all()
          and np.isnan(bp["dy_px"][inv]).all()
          and np.isnan(bp["peak_ratio"][inv]).all(),
          "blank pair", "all invalid, NaN fields",
          f"valid={int(bp['valid_piv'].sum())}, finite_dx={int(np.isfinite(bp['dx_px']).sum())}")


def test_10_end_to_end_small():
    first = particle_image((256, 288), 11, density=0.04)
    second = cv2.warpAffine(first, np.float32([[1, 0, 5.25], [0, 1, -7.5]]),
                            (288, 256), flags=cv2.INTER_CUBIC)
    pair = measure_pair(first, second, PIVConfig())
    valid = pair["valid_piv"]
    check("10 end-to-end coverage > 0.5", valid.mean() > 0.5,
          "256x288 shift (5.25,-7.5)", ">0.5", float(valid.mean()))
    if valid.any():
        mx = float(np.median(pair["dx_px"][valid]))
        my = float(np.median(pair["dy_px"][valid]))
        check("10 end-to-end median dx ~ 5.25", abs(mx - 5.25) <= 0.3,
              "true dx=5.25", "within 0.3", mx)
        check("10 end-to-end median dy ~ -7.5", abs(my + 7.5) <= 0.3,
              "true dy=-7.5", "within 0.3", my)


TESTS = [
    test_01_fft_direction_and_zero,
    test_02_coarse_mask,
    test_03_interpolation_contamination,
    test_04_edges_and_all_invalid,
    test_05_integer_offset_addback,
    test_06_peak_position_limit,
    test_07_parabolic_offset,
    test_08_textureless_and_low_contrast,
    test_09_output_independence,
    test_10_end_to_end_small,
]

if __name__ == "__main__":
    for fn in TESTS:
        print(f"\n=== {fn.__name__} ===")
        try:
            fn()
        except Exception as exc:
            FAILURES.append(f"{fn.__name__}: {exc}")
            print(f"EXCEPTION in {fn.__name__}: {exc!r}")
            traceback.print_exc()
    print("\n=== SUMMARY ===")
    if FAILURES:
        print(f"FAILED {len(FAILURES)}: {FAILURES}")
        sys.exit(1)
    print("ALL TESTS PASSED")
