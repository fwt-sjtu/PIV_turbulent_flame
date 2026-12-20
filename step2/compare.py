import sys
from pathlib import Path

import numpy as np

ROI = (1800, 1300, 3304, 3900)


def load(path):
    with np.load(path) as z:
        ids = z["pair_ids"]
        x, y = np.meshgrid(z["x_px"], z["y_px"])
        roi = (x >= ROI[0]) & (x < ROI[2]) & (y >= ROI[1]) & (y < ROI[3])
        valid = z["valid_piv"]
        q = valid & (z["peak_ratio"] >= 1.3)
        return {
            "path": str(path), "ids": ids, "x": x, "y": y, "roi": roi,
            "valid": valid, "q": q,
            "q_pair": np.array([q[i][roi].sum() / roi.sum() for i in range(len(ids))]),
            "v_pair": np.array([valid[i][roi].sum() / roi.sum() for i in range(len(ids))]),
        }


def compare(paths):
    cur = paths[0]
    print("pair," + ",".join(
        [f"{Path(p['path']).stem}_Q" for p in paths]
        + [f"delta_{Path(p['path']).stem}_minus_{Path(cur['path']).stem}" for p in paths[1:]]
    ))
    for i, pid in enumerate(cur["ids"]):
        vals = []
        for p in paths:
            if len(p["ids"]) != len(cur["ids"]) or not np.array_equal(p["ids"], cur["ids"]):
                vals.append(np.nan)
            else:
                vals.append(p["q_pair"][i])
        deltas = [v - vals[0] for v in vals[1:]]
        print(",".join([str(pid)] + [f"{v:.6f}" for v in vals + deltas]))
    for cand in paths[1:]:
        if len(cand["ids"]) != len(cur["ids"]) or not np.array_equal(cand["ids"], cur["ids"]):
            print(f"pair ids differ, cannot pair compare {cand['path']}")
            continue
        d = cand["q_pair"] - cur["q_pair"]
        print(f"\n{Path(cand['path']).stem} vs {Path(cur['path']).stem}: "
              f"median_delta={np.median(d)*100:.3f} pp, "
              f"improved={(d > 0).sum()}/{len(d)}, "
              f"worse={(d < 0).sum()}/{len(d)}, "
              f"worst={d.min()*100:.3f} pp, best={d.max()*100:.3f} pp")
        for pid, a, b, dd in zip(cur["ids"], cur["q_pair"], cand["q_pair"], d):
            print(f"  pair {pid:2d}: cur_Q={a*100:.3f}% cand_Q={b*100:.3f}% delta={dd*100:+.3f} pp")

    # Spatial check on coordinate intersection.
    if len(paths) == 2:
        a, b = paths
        def keys(p):
            return np.round(p["x"], 6).astype(np.int64) * 10_000_000 + np.round(p["y"], 6).astype(np.int64)
        # structure-free pair-key intersection using complex keys
        def pair_keys(p):
            return np.round(p["x"], 6) + 1j * np.round(p["y"], 6)
        pa, pb = pair_keys(a), pair_keys(b)
        in_roi_a = a["roi"]
        in_roi_b = b["roi"]
        common_xy = np.intersect1d(pa[in_roi_a], pb[in_roi_b])
        print(f"\nspatial intersection: ROI centers A={int(in_roi_a.sum())}, B={int(in_roi_b.sum())}, "
              f"common={common_xy.size} ({common_xy.size / max(1, int(in_roi_a.sum()))*100:.2f}% of A ROI)")
        if common_xy.size:
            idxa = {v: k for k, v in enumerate(pa.ravel())}
            idxb = {v: k for k, v in enumerate(pb.ravel())}
            ia = np.array([idxa[v] for v in common_xy])
            ib = np.array([idxb[v] for v in common_xy])
            qa = a["q"].reshape(a["q"].shape[0], -1)[:, ia].sum(axis=1) / common_xy.size
            qb = b["q"].reshape(b["q"].shape[0], -1)[:, ib].sum(axis=1) / common_xy.size
            dc = qb - qa
            print(f"common-center Q: A={qa.mean()*100:.3f}% B={qb.mean()*100:.3f}%, "
                  f"median per-pair delta={np.median(dc)*100:.3f} pp, "
                  f"improved={(dc > 0).sum()}/{len(dc)}")
            if common_xy.size < 0.9 * int(in_roi_a.sum()):
                print("block comparison (4x4 over ROI, each file's own centers):")
                xedges = np.linspace(ROI[0], ROI[2], 5)
                yedges = np.linspace(ROI[1], ROI[3], 5)
                for by in range(4):
                    for bx in range(4):
                        def block_q(p):
                            m = p["roi"] & (p["x"] >= xedges[bx]) & (p["x"] < xedges[bx + 1]) \
                                & (p["y"] >= yedges[by]) & (p["y"] < yedges[by + 1])
                            n = int(m.sum())
                            return (p["q"][:, m].mean() if n else np.nan, n)
                        vqa, na = block_q(a)
                        vqb, nb = block_q(b)
                        print(f"  block(y={by},x={bx}): A={vqa*100:.2f}% (n={na}) "
                              f"B={vqb*100:.2f}% (n={nb}) delta={(vqb-vqa)*100:+.2f} pp")


if __name__ == "__main__":
    compare([load(Path(p)) for p in sys.argv[1:]])
