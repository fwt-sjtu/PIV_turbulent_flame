"""二维火焰图像 PIV 分析。运行前请在项目根目录安装 opencv-python、numpy、scipy、matplotlib、Pillow、python-docx。"""
from pathlib import Path
import json, re
import cv2
import numpy as np
from PIL import Image
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import distance_transform_edt, generic_filter, gaussian_filter
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parents[1]
CALIB_DIR = ROOT / "8bit标定图" / "8bit标定图"
EXPERIMENT_DIR = ROOT / "8bit实验图" / "8bit实验图"
OUTPUT_DIR = ROOT / "结果"
OUTPUT_DIR.mkdir(exist_ok=True)
BOARD = (6, 5)                  # 棋盘格内角点列数、行数
SQUARE_MM = 4.0
PAIR_DT_S = 120e-6              # 按指导书使用组内双脉冲间隔
ROI = (1800, 1300, 3304, 3900) # x0, y0, x1, y1，18.05 mm 视场宽度
COARSE_WINDOW, COARSE_STEP = 128, 64
FINE_WINDOW, FINE_STEP = 64, 32

# 自动选择可用的中文字体，确保图中的中文标签正常显示。
for candidate in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC"):
    if any(candidate.lower() in f.name.lower() for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.sans-serif"] = [candidate]
        break
plt.rcParams["axes.unicode_minus"] = False
_HANNING_WINDOWS = {}


def read_gray(path):
    """通过 Pillow 读图以兼容 Windows 下的中文路径。"""
    return np.asarray(Image.open(path).convert("L"))


def chessboard_points():
    points = np.zeros((BOARD[0] * BOARD[1], 3), np.float32)
    points[:, :2] = np.mgrid[0:BOARD[0], 0:BOARD[1]].T.reshape(-1, 2) * SQUARE_MM
    return points


def calibrate_camera():
    """检测完整棋盘格并用张正友法标定，外参帧只用于激光面尺度。"""
    pattern = chessboard_points()
    object_points, image_points, names = [], [], []
    external_corners = None
    corner_examples = []
    for path in sorted(CALIB_DIR.glob("*.png")):
        image = read_gray(path)
        found, corners = cv2.findChessboardCornersSB(
            image, BOARD, cv2.CALIB_CB_NORMALIZE_IMAGE | cv2.CALIB_CB_EXHAUSTIVE
        )
        if not found or corners is None or len(corners) != len(pattern):
            print(f"跳过未完整识别的标定图：{path.name}")
            continue
        corners = corners.astype(np.float32)
        if "外参" in path.stem:
            external_corners = corners.copy()
        else:
            object_points.append(pattern.copy())
            image_points.append(corners)
            names.append(path.name)
            if len(corner_examples) < 2:
                corner_examples.append((image, corners.copy(), path.name))
    if len(object_points) < 3:
        raise RuntimeError("完整识别的普通棋盘格不足 3 张，无法标定")
    height, width = image.shape
    rms, camera, distortion, rotations, translations = cv2.calibrateCamera(
        object_points, image_points, (width, height), None, None
    )
    per_view = []
    for obj, observed, rv, tv, name in zip(object_points, image_points, rotations, translations, names):
        projected, _ = cv2.projectPoints(obj, rv, tv, camera, distortion)
        error = np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - observed.reshape(-1, 2)) ** 2, axis=1)))
        per_view.append({"文件": name, "重投影RMSE_px": float(error)})

    if external_corners is None:
        raise RuntimeError("未检测到外参标定帧的 30 个内角点")
    grid = external_corners.reshape(BOARD[1], BOARD[0], 2)
    horizontal_mm_px = SQUARE_MM / np.linalg.norm(np.diff(grid, axis=1), axis=2)
    vertical_mm_px = SQUARE_MM / np.linalg.norm(np.diff(grid, axis=0), axis=2)
    scale = float(np.median(np.r_[horizontal_mm_px.ravel(), vertical_mm_px.ravel()]))
    metrics = {
        "图像尺寸_px": [width, height], "成功标定图数": len(names), "外参帧角点数": 30,
        "相机内参矩阵_px": camera.tolist(), "畸变系数_k1_k2_p1_p2_k3": distortion.ravel().tolist(),
        "全局重投影RMSE_px": float(rms), "各图重投影误差": per_view,
        "外参帧尺度_mm_px_中位数": scale,
        "外参帧水平尺度_mm_px_中位数": float(np.median(horizontal_mm_px)),
        "外参帧垂直尺度_mm_px_中位数": float(np.median(vertical_mm_px)),
        "PIV有效区域像素边界_xyxy": list(ROI),
        "PIV区域物理宽度_mm": (ROI[2] - ROI[0]) * scale,
        "双脉冲间隔_s": PAIR_DT_S,
    }
    np.savez(OUTPUT_DIR / "calibration.npz", camera=camera, distortion=distortion,
             scale_mm_px=scale, rms=rms)
    (OUTPUT_DIR / "标定参数.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    # 保存有角点编号叠加的中间结果图，便于人工核验检测顺序。
    for image, corners, name in corner_examples:
        view = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        cv2.drawChessboardCorners(view, BOARD, corners, True)
        Image.fromarray(view[:, :, ::-1]).save(OUTPUT_DIR / f"角点识别_{Path(name).stem}.png")
    external = cv2.cvtColor(read_gray(next(CALIB_DIR.glob("*外参*.png"))), cv2.COLOR_GRAY2BGR)
    cv2.drawChessboardCorners(external, BOARD, external_corners, True)
    Image.fromarray(external[:, :, ::-1]).save(OUTPUT_DIR / "外参帧角点识别.png")
    return metrics, scale


def correlation_peak(first, second):
    """FFT 互相关、峰值比和三点抛物线亚像素拟合。"""
    window = first.shape[0]
    taper = _HANNING_WINDOWS.get(window)
    if taper is None:
        taper = cv2.createHanningWindow((window, window), cv2.CV_32F)
        _HANNING_WINDOWS[window] = taper
    a = (first.astype(np.float32) - np.mean(first)) * taper
    b = (second.astype(np.float32) - np.mean(second)) * taper
    pad = (2 * window, 2 * window)
    a = cv2.copyMakeBorder(a, 0, window, 0, window, cv2.BORDER_CONSTANT, value=0)
    b = cv2.copyMakeBorder(b, 0, window, 0, window, cv2.BORDER_CONSTANT, value=0)
    fa = cv2.dft(a, flags=cv2.DFT_COMPLEX_OUTPUT)
    fb = cv2.dft(b, flags=cv2.DFT_COMPLEX_OUTPUT)
    cross_power = cv2.mulSpectrums(fa, fb, 0, conjB=True)
    corr_unshifted = cv2.idft(cross_power, flags=cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT)
    corr = np.roll(corr_unshifted, (window, window), axis=(0, 1))
    peak_y, peak_x = np.unravel_index(np.argmax(corr), corr.shape)
    peak = float(corr[peak_y, peak_x])
    excluded = corr.copy()
    excluded[max(0, peak_y - 5):peak_y + 6, max(0, peak_x - 5):peak_x + 6] = -np.inf
    second_peak = float(np.max(excluded))
    ratio = peak / max(second_peak, 1e-12)
    center = (pad[0] // 2, pad[1] // 2)

    def offset(left, middle, right):
        denominator = left - 2.0 * middle + right
        if abs(denominator) < 1e-12:
            return 0.0
        return float(np.clip(0.5 * (left - right) / denominator, -1.0, 1.0))

    sub_x = offset(corr[peak_y, peak_x - 1], peak, corr[peak_y, peak_x + 1])
    sub_y = offset(corr[peak_y - 1, peak_x], peak, corr[peak_y + 1, peak_x])
    # conj(A) * B 的峰值位移与第二帧粒子位移方向相反，因此取负号。
    dx, dy = center[1] - peak_x - sub_x, center[0] - peak_y - sub_y
    # 搜索位移限定在询问窗的四分之一内，超限矢量按无效峰处理。
    valid = ratio >= 1.3 and abs(dx) <= window / 4 and abs(dy) <= window / 4
    return dx, dy, ratio, valid


def grid_starts(length, window, step):
    starts = list(range(0, length - window + 1, step))
    if not starts or starts[-1] != length - window:
        starts.append(length - window)
    return starts


def measure_grid(first, second, window, step, offsets=None):
    ys, xs = grid_starts(first.shape[0], window, step), grid_starts(first.shape[1], window, step)
    dx = np.full((len(ys), len(xs)), np.nan)
    dy = np.full_like(dx, np.nan)
    ratio = np.zeros_like(dx)
    valid = np.zeros_like(dx, dtype=bool)
    for row, y in enumerate(ys):
        for col, x in enumerate(xs):
            shift_x, shift_y = (0, 0) if offsets is None else offsets[row, col]
            bx, by = int(round(x + shift_x)), int(round(y + shift_y))
            if bx < 0 or by < 0 or bx + window > second.shape[1] or by + window > second.shape[0]:
                continue
            u, v, peak_ratio, accepted = correlation_peak(
                first[y:y + window, x:x + window], second[by:by + window, bx:bx + window]
            )
            dx[row, col], dy[row, col] = shift_x + u, shift_y + v
            ratio[row, col], valid[row, col] = peak_ratio, accepted
    centers_x = np.asarray(xs, float) + window / 2
    centers_y = np.asarray(ys, float) + window / 2
    return centers_x, centers_y, dx, dy, ratio, valid


def nan_median(values):
    """供滑动邻域使用的忽略无效矢量的中值。"""
    finite = values[np.isfinite(values)]
    return float(np.median(finite)) if finite.size else np.nan


def normalized_median_filter(u, v, peak_valid):
    """按每个分量的局部中值及局部残差中值剔除孤立矢量。"""
    valid = peak_valid.copy()
    for component in (u, v):
        field = np.where(valid, component, np.nan)
        local_median = generic_filter(field, nan_median, size=3, mode="nearest")
        residual = np.abs(field - local_median)
        local_residual = generic_filter(residual, nan_median, size=3, mode="nearest")
        normalized_residual = residual / (local_residual + 0.5)
        valid &= np.isfinite(normalized_residual) & (normalized_residual <= 2.0)
    return valid


def process_pairs(scale):
    x0, y0, x1, y1 = ROI
    files = sorted(EXPERIMENT_DIR.glob("exp_*.png"), key=lambda p: int(re.search(r"(\d+)$", p.stem).group(1)))
    if len(files) != 100:
        raise RuntimeError(f"预期 100 张已处理实验图，实际找到 {len(files)} 张")
    sample = read_gray(files[0])
    roi_w, roi_h = x1 - x0, y1 - y0
    if x1 > sample.shape[1] or y1 > sample.shape[0]:
        raise ValueError("有效区域超出图像边界")
    x_grid = np.asarray(grid_starts(roi_w, FINE_WINDOW, FINE_STEP), float) + FINE_WINDOW / 2
    y_grid = np.asarray(grid_starts(roi_h, FINE_WINDOW, FINE_STEP), float) + FINE_WINDOW / 2
    shape = (len(y_grid), len(x_grid))
    all_u, all_v = [], []
    all_ratio = []
    for pair_index in range(50):
        first = read_gray(files[2 * pair_index])[y0:y1, x0:x1]
        second = read_gray(files[2 * pair_index + 1])[y0:y1, x0:x1]
        cx, cy, cu, cv, _, _ = measure_grid(first, second, COARSE_WINDOW, COARSE_STEP)
        coarse_x, coarse_y = np.meshgrid(cx, cy)
        fine_x, fine_y = np.meshgrid(x_grid, y_grid)
        interp_x = RegularGridInterpolator((cy, cx), cu, bounds_error=False, fill_value=0.0)
        interp_y = RegularGridInterpolator((cy, cx), cv, bounds_error=False, fill_value=0.0)
        query = np.column_stack((fine_y.ravel(), fine_x.ravel()))
        offsets = np.column_stack((interp_x(query), interp_y(query))).reshape(shape + (2,))
        _, _, u, v, peak_ratio, valid = measure_grid(first, second, FINE_WINDOW, FINE_STEP, offsets)
        # 峰比检验结合局部归一化中值检验，平滑只作用于最终统计场。
        valid = normalized_median_filter(u, v, valid)
        all_u.append(u)
        all_v.append(v)
        all_ratio.append(peak_ratio)
        if pair_index % 10 == 0:
            print(f"已处理 {pair_index + 1}/50 组双帧")
    u_px, v_px = np.asarray(all_u), np.asarray(all_v)
    ratios = np.asarray(all_ratio)
    # 汇总 50 组瞬时场，对每个时空位置按峰比及中值滤波规则去除离群值。
    valid = np.isfinite(u_px) & np.isfinite(v_px) & (ratios >= 1.3)
    med_u = np.nanmedian(np.where(valid, u_px, np.nan), axis=0)
    med_v = np.nanmedian(np.where(valid, v_px, np.nan), axis=0)
    mad_u = np.nanmedian(np.abs(np.where(valid, u_px, np.nan) - med_u), axis=0)
    mad_v = np.nanmedian(np.abs(np.where(valid, v_px, np.nan) - med_v), axis=0)
    valid &= (np.abs(u_px - med_u) <= 4.0 * np.maximum(mad_u, 0.5))
    valid &= (np.abs(v_px - med_v) <= 4.0 * np.maximum(mad_v, 0.5))
    u_px[~valid], v_px[~valid] = np.nan, np.nan
    mean_u_px = np.nanmean(u_px, axis=0)
    mean_v_px = np.nanmean(v_px, axis=0)
    rms_u_px = np.sqrt(np.nanmean((u_px - mean_u_px) ** 2, axis=0))
    rms_v_px = np.sqrt(np.nanmean((v_px - mean_v_px) ** 2, axis=0))
    # 图像 v 轴向下，报告将物理 V 轴定义为向上。
    conversion = (scale / 1000.0) / PAIR_DT_S
    U = gaussian_filter(mean_u_px * conversion, 0.7)
    V = gaussian_filter(-mean_v_px * conversion, 0.7)
    Urms = gaussian_filter(rms_u_px * conversion, 0.7)
    Vrms = gaussian_filter(rms_v_px * conversion, 0.7)
    turbulence_k = 0.5 * (Urms ** 2 + Vrms ** 2)
    reference = float(np.nanmedian(np.hypot(U, V)))
    turbulence_intensity = np.hypot(Urms, Vrms) / max(reference, 1e-12)
    valid_fraction = np.mean(np.isfinite(u_px), axis=0)
    result = {"x_px": x0 + x_grid, "y_px": y0 + y_grid, "U": U, "V": V,
              "Urms": Urms, "Vrms": Vrms, "k": turbulence_k,
              "I": turbulence_intensity, "valid_fraction": valid_fraction,
              "instant_u": u_px * conversion, "instant_v": -v_px * conversion,
              "ratios": ratios}
    np.savez_compressed(OUTPUT_DIR / "PIV统计结果.npz", **result)
    np.savetxt(OUTPUT_DIR / "统计场.csv",
               np.column_stack([np.meshgrid(x0 + x_grid, y0 + y_grid)[0].ravel(),
                                np.meshgrid(x0 + x_grid, y0 + y_grid)[1].ravel(),
                                U.ravel(), V.ravel(), Urms.ravel(), Vrms.ravel(),
                                turbulence_k.ravel(), turbulence_intensity.ravel(),
                                valid_fraction.ravel()]),
               delimiter=",", header="x_px,y_px,U_m_s,V_m_s,Urms_m_s,Vrms_m_s,k_m2_s2,I,valid_fraction", comments="")
    quality = {
        "双帧组数": 50, "有效区域_px_xyxy": list(ROI),
        "有效区域宽度_mm": (x1 - x0) * scale, "有效区域高度_mm": (y1 - y0) * scale,
        "有效矢量平均占比": float(np.mean(valid_fraction)),
        "平均U_m_s": float(np.nanmean(U)), "平均V_m_s": float(np.nanmean(V)),
        "参考速度_m_s": reference,
        "平均Urms_m_s": float(np.nanmean(Urms)), "平均Vrms_m_s": float(np.nanmean(Vrms)),
        "平均湍动能_m2_s2": float(np.nanmean(turbulence_k)),
        "平均湍流强度": float(np.nanmean(turbulence_intensity)),
        "成对图像间隔_s": PAIR_DT_S,
    }
    (OUTPUT_DIR / "结果摘要.json").write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    return result, quality


def plot_results(result, quality):
    xx, yy = np.meshgrid(result["x_px"], result["y_px"])
    extent = [result["x_px"].min(), result["x_px"].max(), result["y_px"].max(), result["y_px"].min()]
    for key, title, label, filename in [
        ("U", "平均水平速度 U", "U (m/s)", "平均水平速度.png"),
        ("V", "平均竖直速度 V（向上为正）", "V (m/s)", "平均竖直速度.png"),
        ("Urms", "水平脉动速度 RMS", "u_rms (m/s)", "水平RMS.png"),
        ("Vrms", "竖直脉动速度 RMS", "v_rms (m/s)", "竖直RMS.png"),
        ("k", "面内湍动能", "k (m²/s²)", "湍动能.png"),
        ("I", "湍流强度", "I", "湍流强度.png"),
    ]:
        fig, ax = plt.subplots(figsize=(9, 6), constrained_layout=True)
        field = result[key]
        missing = ~np.isfinite(field)
        if np.any(missing):
            nearest = distance_transform_edt(missing, return_distances=False, return_indices=True)
            field = field[tuple(nearest)]
        image = ax.imshow(field, extent=extent, cmap="viridis", aspect="auto")
        fig.colorbar(image, ax=ax, label=label)
        ax.set(title=title, xlabel="图像 x (px)", ylabel="图像 y (px)")
        fig.savefig(OUTPUT_DIR / filename, dpi=180)
        plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 7), constrained_layout=True)
    x0, y0, x1, y1 = ROI
    first_frame = read_gray(EXPERIMENT_DIR / "exp_000.png")[y0:y1, x0:x1]
    background = ax.imshow(first_frame, extent=extent, cmap="gray", alpha=0.82, aspect="auto")
    stride = max(1, len(result["x_px"]) // 22)
    vectors = ax.quiver(xx[::stride, ::stride], yy[::stride, ::stride],
                        result["U"][::stride, ::stride], result["V"][::stride, ::stride],
                        color="deepskyblue", scale=100, width=0.0025)
    ax.set(title="平均速度矢量场（图像坐标显示）", xlabel="图像 x (px)", ylabel="图像 y (px)")
    ax.quiverkey(vectors, 0.88, 0.97, 2.0, "2 m/s", labelpos="E", coordinates="axes")
    fig.savefig(OUTPUT_DIR / "平均速度矢量图.png", dpi=180)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    axes[0].plot(np.arange(1, 51), np.nanmean(result["instant_u"], axis=(1, 2)), label="U")
    axes[0].plot(np.arange(1, 51), np.nanmean(result["instant_v"], axis=(1, 2)), label="V")
    axes[0].set(xlabel="双帧组序号", ylabel="空间平均速度 (m/s)", title="瞬时场速度均值")
    axes[0].legend()
    axes[1].hist(result["ratios"].ravel(), bins=40, color="slateblue")
    axes[1].axvline(1.3, color="red", linestyle="--", label="峰比阈值 1.3")
    axes[1].set(xlabel="相关峰比", ylabel="矢量数", title="相关峰质量分布")
    axes[1].legend()
    fig.savefig(OUTPUT_DIR / "中间结果与质量检查.png", dpi=180)
    plt.close(fig)


def main():
    metrics, scale = calibrate_camera()
    print(f"标定 RMS={metrics['全局重投影RMSE_px']:.4f} px, 尺度={scale:.6f} mm/px")
    result, quality = process_pairs(scale)
    plot_results(result, quality)
    print(json.dumps(quality, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
