"""步骤二。对整帧双脉冲灰度图像进行两级互相关测速。"""

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import distance_transform_edt


@dataclass(frozen=True)
class PIVConfig:
    coarse_window: int = 128
    coarse_step: int = 64
    fine_window: int = 64
    fine_step: int = 32
    predictor_peak_ratio: float = 1.1

    def __post_init__(self):
        if not 8 <= self.fine_window < self.coarse_window:
            raise ValueError("窗口大小须满足 8 ≤ 精测窗 < 粗测窗")
        if not (0 < self.coarse_step <= self.coarse_window
                and 0 < self.fine_step <= self.fine_window):
            raise ValueError("网格步长须大于零且不超过窗口大小")
        if not np.isfinite(self.predictor_peak_ratio) or self.predictor_peak_ratio <= 1:
            raise ValueError("粗测预测峰比阈值须为大于 1 的有限数")


@lru_cache(maxsize=8)
def hann(window):
    return cv2.createHanningWindow((window, window), cv2.CV_32F)


def parabolic_offset(left, peak, right):
    curvature = float(left) - 2 * peak + float(right)
    if curvature >= -max(1e-12, abs(peak) * 1e-7):
        return np.nan
    return 0.5 * (float(left) - float(right)) / curvature


def correlation_peak(first, second):
    """返回 dx、dy、峰比和计算有效性。位移沿图像轴，单位为 px。"""
    window = first.shape[0]
    a = (first.astype(np.float32) - np.mean(first)) * hann(window)
    b = (second.astype(np.float32) - np.mean(second)) * hann(window)
    if not np.any(a) or not np.any(b):
        return np.nan, np.nan, np.nan, False
    a = cv2.copyMakeBorder(a, 0, window, 0, window, cv2.BORDER_CONSTANT, value=0)
    b = cv2.copyMakeBorder(b, 0, window, 0, window, cv2.BORDER_CONSTANT, value=0)
    fa = cv2.dft(a, flags=cv2.DFT_COMPLEX_OUTPUT)
    fb = cv2.dft(b, flags=cv2.DFT_COMPLEX_OUTPUT)
    # B * conj(A) 的峰位置直接表示 A 到 B 的位移。
    cross = cv2.mulSpectrums(fb, fa, 0, conjB=True)
    corr = cv2.idft(cross, flags=cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT)
    corr = np.roll(corr, (window, window), axis=(0, 1))
    py, px = np.unravel_index(corr.argmax(), corr.shape)
    peak = float(corr[py, px])
    lag_x, lag_y = px - window, py - window
    limit = window / 4
    if peak <= 0 or max(abs(lag_x), abs(lag_y)) >= limit:
        return np.nan, np.nan, np.nan, False

    dx = lag_x + parabolic_offset(corr[py, px - 1], peak, corr[py, px + 1])
    dy = lag_y + parabolic_offset(corr[py - 1, px], peak, corr[py + 1, px])
    if not np.isfinite(dx) or not np.isfinite(dy) or max(abs(dx), abs(dy)) >= limit:
        return np.nan, np.nan, np.nan, False

    # 次峰计算排除主峰周围 11×11 区域。
    corr[max(0, py - 5):py + 6, max(0, px - 5):px + 6] = -np.inf
    ratio = peak / max(float(corr.max()), 1e-12)
    return dx, dy, ratio, True


def grid_starts(length, window, step):
    starts = list(range(0, length - window + 1, step))
    if starts[-1] != length - window:
        starts.append(length - window)
    return np.asarray(starts)


def measure_grid(first, second, window, step, offsets=None):
    ys = grid_starts(first.shape[0], window, step)
    xs = grid_starts(first.shape[1], window, step)
    shape = (ys.size, xs.size)
    dx = np.full(shape, np.nan, dtype=np.float32)
    dy = np.full_like(dx, np.nan)
    ratio = np.full_like(dx, np.nan)
    valid = np.zeros(shape, dtype=bool)
    for row, y in enumerate(ys):
        for col, x in enumerate(xs):
            shift_x, shift_y = (0, 0) if offsets is None else offsets[row, col]
            bx, by = int(round(x + shift_x)), int(round(y + shift_y))
            if bx < 0 or by < 0 or bx + window > second.shape[1] or by + window > second.shape[0]:
                continue
            u, v, peak_ratio, accepted = correlation_peak(
                first[y:y + window, x:x + window], second[by:by + window, bx:bx + window]
            )
            # 加回第二帧询问窗的实际整数位移。
            dx[row, col], dy[row, col] = (bx - x) + u, (by - y) + v
            ratio[row, col], valid[row, col] = peak_ratio, accepted
    return xs + window / 2, ys + window / 2, dx, dy, ratio, valid


def predict_offsets(x, y, dx, dy, valid, fine_x, fine_y):
    if not valid.any():
        # 整帧粗测没有可靠预测时，精测从零偏移开始。
        return None
    nearest = distance_transform_edt(~valid, return_distances=False, return_indices=True)
    query_y, query_x = np.meshgrid(
        np.clip(fine_y, y[0], y[-1]), np.clip(fine_x, x[0], x[-1]), indexing="ij"
    )
    query = np.stack((query_y, query_x), axis=-1)
    return np.stack([
        RegularGridInterpolator((y, x), field[tuple(nearest)])(query)
        for field in (dx, dy)
    ], axis=-1)


def measure_pair(first, second, config=PIVConfig()):
    """生成同网格的整图位移、相关峰比和计算有效性掩膜。"""
    if first.ndim != 2 or first.shape != second.shape:
        raise ValueError("两帧输入须为同形状的二维灰度图")
    if first.dtype != np.uint8 or second.dtype != np.uint8:
        raise ValueError("PIV 输入须为 8-bit 灰度图")
    if min(first.shape) <= config.coarse_window:
        raise ValueError("图像高度和宽度须大于粗测窗")
    cx, cy, cu, cv, coarse_ratio, coarse_valid = measure_grid(
        first, second, config.coarse_window, config.coarse_step
    )
    fine_x = grid_starts(first.shape[1], config.fine_window, config.fine_step) + config.fine_window / 2
    fine_y = grid_starts(first.shape[0], config.fine_window, config.fine_step) + config.fine_window / 2
    offsets = predict_offsets(
        cx, cy, cu, cv, coarse_valid & (coarse_ratio >= config.predictor_peak_ratio), fine_x, fine_y
    )
    x_px, y_px, dx, dy, ratio, valid = measure_grid(
        first, second, config.fine_window, config.fine_step, offsets
    )
    return {"x_px": x_px, "y_px": y_px, "dx_px": dx, "dy_px": dy,
            "peak_ratio": ratio, "valid_piv": valid}
