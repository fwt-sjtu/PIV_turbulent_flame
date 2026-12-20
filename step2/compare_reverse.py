import sys
from pathlib import Path

import numpy as np

ROI = (1800, 1300, 3304, 3900)


def stats(forward_path, reverse_path):
    with np.load(forward_path) as fz, np.load(reverse_path) as rz:
        f_ids = fz["pair_ids"]
        r_ids = rz["pair_ids"]
        fx, fy = np.meshgrid(fz["x_px"], fz["y_px"])
        assert np.array_equal(fz["x_px"], rz["x_px"]) and np.array_equal(fz["y_px"], rz["y_px"])
        x_px, y_px = fz["x_px"], fz["y_px"]
        nx, ny = x_px.size, y_px.size
        rows = []
        all_err = []
        for pid in [p for p in f_ids if p in set(r_ids.tolist())]:
            fi = int(np.where(f_ids == pid)[0][0])
            ri = int(np.where(r_ids == pid)[0][0])
            vf = fz["valid_piv"][fi]
            vr = rz["valid_piv"][ri]
            dxf, dyf = fz["dx_px"][fi], fz["dy_px"][fi]
            dxr, dyr = rz["dx_px"][ri], rz["dy_px"][ri]
            roi = (fx >= ROI[0]) & (fx < ROI[2]) & (fy >= ROI[1]) & (fy < ROI[3])
            sel = roi & vf
            ys, xs = np.where(sel)
            xq = fx[ys, xs] + dxf[ys, xs]
            yq = fy[ys, xs] + dyf[ys, xs]
            ix = np.searchsorted(x_px, xq, side="right") - 1
            iy = np.searchsorted(y_px, yq, side="right") - 1
            inb = (ix >= 0) & (ix < nx - 1) & (iy >= 0) & (iy < ny - 1)
            ix = np.where(inb, ix, 0)
            iy = np.where(inb, iy, 0)
            dxstep = x_px[ix + 1] - x_px[ix]
            dystep = y_px[iy + 1] - y_px[iy]
            tx = (xq - x_px[ix]) / np.where(np.abs(dxstep) > 1e-12, dxstep, 1.0)
            ty = (yq - y_px[iy]) / np.where(np.abs(dystep) > 1e-12, dystep, 1.0)
            # Plan: only four reverse neighbours must be valid and in bounds.
            ok4 = (inb & (tx >= 0) & (tx <= 1) & (ty >= 0) & (ty <= 1)
                   & vr[iy, ix] & vr[iy, ix + 1] & vr[iy + 1, ix] & vr[iy + 1, ix + 1])
            ix = ix[ok4]; iy = iy[ok4]
            tx = tx[ok4]; ty = ty[ok4]
            ys = ys[ok4]; xs = xs[ok4]
            dxr_v = (1 - ty) * ((1 - tx) * dxr[iy, ix] + tx * dxr[iy, ix + 1]) \
                + ty * ((1 - tx) * dxr[iy + 1, ix] + tx * dxr[iy + 1, ix + 1])
            dyr_v = (1 - ty) * ((1 - tx) * dyr[iy, ix] + tx * dyr[iy, ix + 1]) \
                + ty * ((1 - tx) * dyr[iy + 1, ix] + tx * dyr[iy + 1, ix + 1])
            err = np.hypot(dxf[ys, xs] + dxr_v, dyf[ys, xs] + dyr_v)
            all_err.append(err)
            rows.append({
                "pid": int(pid), "forward_valid": int(sel.sum()),
                "comparable": int(err.size), "support": float(err.size / max(1, sel.sum())),
                "median": float(np.median(err)) if err.size else np.nan,
                "p90": float(np.percentile(err, 90)) if err.size else np.nan,
                "mean": float(np.mean(err)) if err.size else np.nan,
            })
        err_all = np.concatenate(all_err) if all_err else np.array([])
        combined = {
            "forward_valid": sum(r["forward_valid"] for r in rows),
            "comparable": sum(r["comparable"] for r in rows),
            "support": (sum(r["comparable"] for r in rows)
                        / max(1, sum(r["forward_valid"] for r in rows))),
            "median": float(np.median(err_all)) if err_all.size else np.nan,
            "p90": float(np.percentile(err_all, 90)) if err_all.size else np.nan,
            "mean": float(np.mean(err_all)) if err_all.size else np.nan,
        }
    return rows, combined


if __name__ == "__main__":
    base_rows, base_comb = stats(sys.argv[1], sys.argv[2])
    cand_rows, cand_comb = stats(sys.argv[3], sys.argv[4])
    print("base forward:", Path(sys.argv[1]).name)
    print("base reverse:", Path(sys.argv[2]).name)
    print("cand forward:", Path(sys.argv[3]).name)
    print("cand reverse:", Path(sys.argv[4]).name)
    for label, rows, comb in (("base", base_rows, base_comb), ("cand", cand_rows, cand_comb)):
        for r in rows:
            print(f"  {label} pair {r['pid']:2d}: forward_valid={r['forward_valid']} "
                  f"comparable={r['comparable']} support={r['support']*100:.2f}% "
                  f"median={r['median']:.4f}px P90={r['p90']:.4f}px mean={r['mean']:.4f}px")
        print(f"  {label} combined: forward_valid={comb['forward_valid']} comparable={comb['comparable']} "
              f"support={comb['support']*100:.2f}% median={comb['median']:.4f}px "
              f"P90={comb['p90']:.4f}px mean={comb['mean']:.4f}px")
    for rb, rc in zip(base_rows, cand_rows):
        sup_drop = (rb["support"] - rc["support"]) * 100
        p90_worse = rc["p90"] - rb["p90"]
        ok = sup_drop <= 5.0 and p90_worse <= 0.2
        print(f"  compare pair {rb['pid']:2d}: support_drop={sup_drop:+.3f}pp "
              f"P90_worse={p90_worse:+.4f}px {'PASS' if ok else 'FAIL'}")
    sup_drop = (base_comb["support"] - cand_comb["support"]) * 100
    p90_worse = cand_comb["p90"] - base_comb["p90"]
    ok = sup_drop <= 5.0 and p90_worse <= 0.2
    print(f"  compare combined: support_drop={sup_drop:+.3f}pp "
          f"P90_worse={p90_worse:+.4f}px {'PASS' if ok else 'FAIL'}")
