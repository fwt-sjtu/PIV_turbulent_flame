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


def temporal_mask(dx, dy, valid, factor=4.0):
    """沿双帧组轴应用现有的 可调倍数 MAD 时间筛选。"""
    if not np.isfinite(factor) or factor <= 0:
        raise ValueError("MAD factor must be positive and finite")
    accepted = valid.copy()
    for component in (dx, dy):
        measured = np.where(valid, component, np.nan)
        median = nanmedian(measured, axis=0)
        deviation = np.abs(measured - median)
        mad = nanmedian(deviation, axis=0)
        accepted &= deviation <= factor * np.maximum(mad, 0.5)
    return accepted


def validate_vectors(raw, peak_threshold=1.3, median_threshold=2.0, mad_factor=4.0):
    """返回原始场和逐级收紧的掩膜。数组轴顺序为双帧组、y、x。"""
    if not (np.isfinite(peak_threshold) and peak_threshold >= 1):
        raise ValueError("峰比阈值须为不小于 1 的有限数")
    if not (np.isfinite(median_threshold) and median_threshold > 0):
        raise ValueError("归一化中值阈值须为正的有限数")
    dx, dy = raw["dx_px"], raw["dy_px"]
    if dx.ndim != 3 or min(dx.shape) < 1 or any(
            raw[k].shape != dx.shape for k in ("dy_px", "valid_piv", "peak_ratio")):
        raise ValueError("Expected matching nonempty (pair, y, x) arrays")
    if raw["valid_piv"].dtype != bool:
        raise TypeError("valid_piv must be boolean")
    valid_peak = (raw["valid_piv"] & np.isfinite(dx) & np.isfinite(dy)
                  & np.isfinite(raw["peak_ratio"]) & (raw["peak_ratio"] >= peak_threshold))
    valid_nmt = np.stack([
        normalized_median_mask(u, v, mask, median_threshold)
        for u, v, mask in zip(dx, dy, valid_peak)
    ])
    final = temporal_mask(dx, dy, valid_nmt, mad_factor)
    display = build_display(dx, dy, final)
    return {**raw, **display, "temporal_mad_factor": np.asarray(mad_factor),
            "mad_floor_px": np.asarray(0.5), "nmt_offset_px": np.asarray(0.5), "peak_threshold": np.asarray(peak_threshold),
            "median_threshold": np.asarray(median_threshold), "valid_peak": valid_peak,
            "valid_nmt": valid_nmt, "valid_final": final}

def fill_frame(values, mask, linear=True):
    """Interpolate on the regular PIV grid. Empty frames stay missing."""
    from scipy.interpolate import LinearNDInterpolator
    from scipy.spatial import QhullError, cKDTree

    result = np.where(mask[..., None], values, np.nan).astype(float)
    points = np.argwhere(mask)
    holes = np.argwhere(~mask)
    nearest = np.zeros_like(mask)
    if not len(points) or not len(holes):
        return result, nearest
    samples = values[mask]
    if linear and len(points) >= 3:
        try:
            result[~mask] = LinearNDInterpolator(points, samples)(holes)
        except QhullError:  # collinear sample locations
            pass
    nearest = ~mask & ~np.isfinite(result).all(axis=-1)
    if nearest.any():
        ids = cKDTree(points).query(np.argwhere(nearest))[1]
        result[nearest] = samples[ids]
    return result, nearest


def build_display(dx, dy, final):
    """Display only. Never change raw displacements or promote inferred samples."""
    from scipy.ndimage import gaussian_filter

    filled = np.full((*final.shape, 2), np.nan, dtype=np.float32)
    nearest = np.zeros_like(final)
    for i, mask in enumerate(final):
        values = np.stack((dx[i], dy[i]), axis=-1)
        filled[i], nearest[i] = fill_frame(values, mask)
    smooth = gaussian_filter(filled, sigma=(0, 0.8, 0.8, 0))
    return dict(is_filled=~final & np.isfinite(filled).all(axis=-1),
                is_nearest=nearest, dx_filled_px=filled[..., 0], dy_filled_px=filled[..., 1],
                dx_smooth_px=smooth[..., 0], dy_smooth_px=smooth[..., 1],
                smooth_sigma_grid=np.asarray(0.8))
