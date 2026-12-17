"""步骤三。逐级验证整图位移，保留每个阶段的有效性掩膜。"""

import warnings

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def nanmedian(values, axis):
    # 空邻域和全缺测位置保留 NaN，供后续掩膜处理。
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered", category=RuntimeWarning)
        return np.nanmedian(values, axis=axis)


def neighbor_values(field):
    padded = np.pad(field, 1, constant_values=np.nan)
    windows = sliding_window_view(padded, (3, 3))
    return windows[..., (0, 0, 0, 1, 1, 2, 2, 2), (0, 1, 2, 0, 2, 0, 1, 2)]


def normalized_median_mask(dx, dy, valid, threshold):
    nx = neighbor_values(np.where(valid, dx, np.nan))
    ny = neighbor_values(np.where(valid, dy, np.nan))
    mx, my = nanmedian(nx, axis=-1), nanmedian(ny, axis=-1)
    center_error = np.hypot(dx - mx, dy - my)
    neighbor_error = np.hypot(nx - mx[..., None], ny - my[..., None])
    normalized = center_error / (nanmedian(neighbor_error, axis=-1) + 0.5)
    # 少于三个有效邻点时证据不足，沿用前一级判定。
    return valid & ((np.isfinite(nx).sum(axis=-1) < 3) | (normalized <= threshold))


def temporal_mask(dx, dy, valid):
    """沿双帧组轴应用现有的 4×MAD 时间筛选。"""
    accepted = valid.copy()
    for component in (dx, dy):
        measured = np.where(valid, component, np.nan)
        median = nanmedian(measured, axis=0)
        deviation = np.abs(measured - median)
        mad = nanmedian(deviation, axis=0)
        accepted &= deviation <= 4 * np.maximum(mad, 0.5)
    return accepted


def validate_vectors(raw, peak_threshold=1.3, median_threshold=2.0):
    """返回原始场和逐级收紧的掩膜。数组轴顺序为双帧组、y、x。"""
    if not (np.isfinite(peak_threshold) and peak_threshold >= 1):
        raise ValueError("峰比阈值须为不小于 1 的有限数")
    if not (np.isfinite(median_threshold) and median_threshold > 0):
        raise ValueError("归一化中值阈值须为正的有限数")
    dx, dy = raw["dx_px"], raw["dy_px"]
    valid_peak = (raw["valid_piv"] & np.isfinite(dx) & np.isfinite(dy)
                  & (raw["peak_ratio"] >= peak_threshold))
    valid_nmt = np.stack([
        normalized_median_mask(u, v, mask, median_threshold)
        for u, v, mask in zip(dx, dy, valid_peak)
    ])
    return {**raw, "peak_threshold": np.asarray(peak_threshold),
            "median_threshold": np.asarray(median_threshold), "valid_peak": valid_peak,
            "valid_nmt": valid_nmt, "valid_final": temporal_mask(dx, dy, valid_nmt)}
