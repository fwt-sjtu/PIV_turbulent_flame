"""Recompute reverse pairs using the forward configuration. Never reuse stale caches."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from dataclasses import asdict
import sys
import numpy as np
sys.path.insert(0, str(Path(__file__).parent / 'code'))
from piv_analysis import read_gray, measure_pair, PIVConfig, save_npz


def reverse(job):
    import cv2
    cv2.setNumThreads(1)
    i, cfg, root = job
    a = read_gray(root / f'exp_{2*i+1:03}.png')
    b = read_gray(root / f'exp_{2*i:03}.png')
    fields = measure_pair(a, b, cfg)
    fields.update(asdict(cfg), pair_id=i)
    save_npz(Path(f'rev/{i}.npz'), fields)
    print(i, flush=True)


if __name__ == '__main__':
    root = Path(sys.argv[1]) if len(sys.argv)>1 else Path('../data/8bit实验图')
    with np.load('run/piv_raw.npz') as raw:
        cfg = PIVConfig(**{k:raw[k].item() for k in asdict(PIVConfig())})
        ids = raw['pair_ids'].tolist()
    with ProcessPoolExecutor(6) as pool:
        list(pool.map(reverse, [(i,cfg,root) for i in ids]))
