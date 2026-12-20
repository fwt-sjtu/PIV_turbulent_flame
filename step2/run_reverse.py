import argparse
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

from piv_core import PIVConfig, measure_pair
from piv_results import read_gray


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment_dir", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--pairs", type=int, nargs="+", default=[0, 24])
    ap.add_argument("--config", nargs=5, type=float, required=True,
                    help="coarse_window coarse_step fine_window fine_step predictor_peak_ratio")
    args = ap.parse_args()
    c, cs, f, fs, p = args.config
    cfg = PIVConfig(int(c), int(cs), int(f), int(fs), float(p))
    measured = []
    for pid in args.pairs:
        first = read_gray(args.experiment_dir / f"exp_{2 * pid:03d}.png")
        second = read_gray(args.experiment_dir / f"exp_{2 * pid + 1:03d}.png")
        print(f"reverse {pid:02d}: B -> A", flush=True)
        measured.append(measure_pair(second, first, cfg))
    batch = {key: np.stack([m[key] for m in measured])
             for key in ("dx_px", "dy_px", "peak_ratio", "valid_piv")}
    batch.update({key: measured[0][key] for key in ("x_px", "y_px")})
    batch.update(pair_ids=np.asarray(args.pairs))
    batch.update({key: np.asarray(value) for key, value in asdict(cfg).items()})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.output, **batch)


if __name__ == "__main__":
    main()
