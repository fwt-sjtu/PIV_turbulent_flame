"""步骤一、四、五。标定、评价区域筛选、物理量转换和统计。"""

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

BOARD = (6, 5)
SQUARE_MM = 4.0
PAIR_DT_S = 120e-6
EVALUATION_ROI = (1800, 192, 3304, 3900)


def read_gray(path):
    """通过 Pillow 读图以兼容 Windows 下的中文路径。"""
    with Image.open(path) as image:
        return np.asarray(image.convert("L"))


def chessboard_points():
    points = np.zeros((BOARD[0] * BOARD[1], 3), np.float32)
    points[:, :2] = np.mgrid[0:BOARD[0], 0:BOARD[1]].T.reshape(-1, 2) * SQUARE_MM
    return points


def calibrate_camera(calib_dir, output_dir):
    """检测完整棋盘格并用张正友法标定，外参帧只用于激光面尺度。"""
    paths = sorted(calib_dir.glob("*.png"))
    if not paths:
        raise ValueError(f"没有找到棋盘格 PNG：{calib_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    image_shape = read_gray(paths[0]).shape
    pattern = chessboard_points()
    object_points, image_points, names = [], [], []
    external_corners = external_path = None
    corner_examples = []
    for path in paths:
        image = read_gray(path)
        if image.shape != image_shape:
            raise ValueError(f"标定图尺寸不一致：{path}")
        found, corners = cv2.findChessboardCornersSB(
            image, BOARD, cv2.CALIB_CB_NORMALIZE_IMAGE | cv2.CALIB_CB_EXHAUSTIVE
        )
        if not found or corners is None or len(corners) != len(pattern):
            print(f"跳过未完整识别的标定图：{path.name}")
            continue
        corners = corners.astype(np.float32)
        if "外参" in path.stem:
            external_corners, external_path = corners.copy(), path
        else:
            object_points.append(pattern.copy())
            image_points.append(corners)
            names.append(path.name)
            if len(corner_examples) < 2:
                corner_examples.append((image, corners.copy(), path.name))
    if len(object_points) < 3:
        raise RuntimeError("完整识别的普通棋盘格不足 3 张，无法标定")
    height, width = image_shape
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
    }
    np.savez(output_dir / "calibration.npz", camera=camera, distortion=distortion,
             scale_mm_px=scale, rms=rms)
    (output_dir / "标定参数.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    # 保存有角点编号叠加的中间结果图，便于人工核验检测顺序。
    for image, corners, name in corner_examples:
        view = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        cv2.drawChessboardCorners(view, BOARD, corners, True)
        Image.fromarray(view[:, :, ::-1]).save(output_dir / f"角点识别_{Path(name).stem}.png")
    external = cv2.cvtColor(read_gray(external_path), cv2.COLOR_GRAY2BGR)
    cv2.drawChessboardCorners(external, BOARD, external_corners, True)
    Image.fromarray(external[:, :, ::-1]).save(output_dir / "外参帧角点识别.png")
    return metrics, scale


def roi_selection(x_px, y_px, roi):
    x0, y0, x1, y1 = roi
    if not (0 <= x0 < x1 and 0 <= y0 < y1):
        raise ValueError("ROI 须为非空矩形，顺序为 x0 y0 x1 y1")
    xs = (x_px >= x0) & (x_px < x1)
    ys = (y_px >= y0) & (y_px < y1)
    if not xs.any() or not ys.any():
        raise ValueError("ROI 未覆盖任何测速网格中心")
    return ys, xs


def masked_moments(values, valid, count):
    mean = np.divide(np.where(valid, values, 0).sum(axis=0, dtype=np.float64), count,
                     out=np.full(count.shape, np.nan), where=count > 0)
    residual = np.where(valid, values - mean, 0)
    variance = np.divide(np.sum(residual ** 2, axis=0), count,
                         out=np.full(count.shape, np.nan), where=count >= 2)
    return mean, np.sqrt(variance)


def require_m0(data):
    if (data.get("filter_policy") != "peak_nmt" or
            not np.array_equal(data["valid_final"], data["valid_nmt"])):
        raise ValueError("M0 requires peak_nmt and valid_final == valid_nmt. Revalidate the raw file.")


def summarize_fields(validated, scale_mm_px, roi=EVALUATION_ROI, dt_s=PAIR_DT_S,
                     *, reference_min_samples=2):
    """统计 ROI 内的实测速度，参考速度取满足样本数门槛的竖直均值场的空间均值。"""
    if not (np.isfinite(scale_mm_px) and scale_mm_px > 0 and np.isfinite(dt_s) and dt_s > 0):
        raise ValueError("标定尺度和组内时间间隔须为正的有限数")
    if (isinstance(reference_min_samples, (bool, np.bool_))
            or not isinstance(reference_min_samples, (int, np.integer))
            or reference_min_samples < 1):
        raise ValueError("参考速度的最低有效样本数须为正整数")
    ys, xs = roi_selection(validated["x_px"], validated["y_px"], roi)
    if "image_shape" in validated and np.any(np.asarray(roi)[[3, 2]] > validated["image_shape"]):
        raise ValueError("ROI 超出原图")
    def crop(field):
        return validated[field][:, ys, :][:, :, xs]

    require_m0(validated)
    valid = crop("valid_final")
    count = valid.sum(axis=0)
    factor = scale_mm_px / (1000 * dt_s)
    u = np.where(valid, crop("dx_px") * factor, np.nan)
    v = np.where(valid, -crop("dy_px") * factor, np.nan)
    U, Urms = masked_moments(u, valid, count)
    V, Vrms = masked_moments(v, valid, count)
    reference_grid = (count >= reference_min_samples) & np.isfinite(V)
    reference = None
    intensity = np.full_like(Urms, np.nan)
    if reference_grid.any():
        candidate = float(V[reference_grid].mean())
        if np.isfinite(candidate) and candidate > 0:
            reference = candidate
            intensity = Urms / reference
    fields = {"x_px": validated["x_px"][xs], "y_px": validated["y_px"][ys],
              "pair_ids": validated["pair_ids"], "U": U, "V": V, "Urms": Urms, "Vrms": Vrms,
              "k": 0.5 * (Urms ** 2 + Vrms ** 2), "I": intensity,
              "valid_count": count, "valid_fraction": valid.mean(axis=0),
              "instant_u": u, "instant_v": v, "ratios": crop("peak_ratio")}
    x0, y0, x1, y1 = roi
    summary = {"filter_policy": "peak_nmt", "双帧组数": valid.shape[0], "有效区域_px_xyxy": list(roi),
               "有效区域宽度_mm": (x1 - x0) * scale_mm_px,
               "有效区域高度_mm": (y1 - y0) * scale_mm_px,
               "每阶段共同分母_图像对乘网格点": valid.size,
               "有效矢量平均占比": float(valid.mean()),
               "至少有一个有效样本的网格比例": float((count > 0).mean()),
               "至少有两个有效样本的网格比例": float((count >= 2).mean()),
               "参考速度_m_s": reference,
               "参考速度最低有效样本数": int(reference_min_samples),
               "参考速度候选网格点数": int(reference_grid.sum()),
               "成对图像间隔_s": dt_s,
               "峰比门限": float(validated["peak_threshold"]),
               "归一化中值门限": float(validated["median_threshold"])}
    # 记录实际传入的上下游参数，兼容没有新增字段的旧样例。
    for key in ("coarse_window", "coarse_step", "fine_window", "fine_step",
                "predictor_peak_ratio",
                "nmt_offset_px", "smooth_sigma_grid"):
        if key in validated:
            summary[key] = np.asarray(validated[key]).item()
    summary["scale_mm_px"] = float(scale_mm_px)
    summary["pair_ids"] = np.asarray(validated["pair_ids"]).tolist()
    for key in ("valid_piv", "valid_peak", "valid_nmt", "valid_final"):
        summary[key + "_fraction"] = float(crop(key).mean())
    for key, label in {
        "U": "平均U_m_s", "V": "平均V_m_s", "Urms": "平均Urms_m_s", "Vrms": "平均Vrms_m_s",
        "k": "平均湍动能_m2_s2", "I": "平均湍流强度"
    }.items():
        finite = fields[key][np.isfinite(fields[key])]
        summary[label] = float(finite.mean()) if finite.size else None
    return fields, summary


def save_results(fields, summary, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(output_dir / "PIV统计结果.npz", **fields)
    xx, yy = np.meshgrid(fields["x_px"], fields["y_px"])
    columns = [xx, yy] + [fields[key] for key in
                          ("U", "V", "Urms", "Vrms", "k", "I", "valid_fraction", "valid_count")]
    np.savetxt(output_dir / "统计场.csv", np.column_stack([c.ravel() for c in columns]),
               delimiter=",", header="x_px,y_px,U_m_s,V_m_s,Urms_m_s,Vrms_m_s,k_m2_s2,I,valid_fraction,valid_count",
               comments="")
    (output_dir / "结果摘要.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


def plot_results(fields, summary, output_dir):
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import Patch

    fonts = {font.name for font in font_manager.fontManager.ttflist}
    for candidate in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC"):
        if candidate in fonts:
            plt.rcParams["font.sans-serif"] = [candidate]
            break
    plt.rcParams["axes.unicode_minus"] = False
    x, y = fields["x_px"], fields["y_px"]
    def edges(centers):
        if centers.size == 1:
            return centers + np.array([-0.5, 0.5])
        gaps = np.diff(centers) / 2
        return np.r_[centers[0] - gaps[0], centers[:-1] + gaps, centers[-1] + gaps[-1]]

    missing_color = "lightgray"
    cmap = plt.get_cmap("viridis").with_extremes(bad=missing_color)

    def plot_field(ax, field):
        masked_field = np.ma.masked_invalid(field)
        plot = ax.pcolormesh(edges(x), edges(y), masked_field, shading="flat", cmap=cmap)
        if np.ma.getmaskarray(masked_field).any():
            ax.legend(handles=[Patch(facecolor=missing_color, label="无有效统计值")])
        ax.invert_yaxis()
        ax.set(xlabel="图像 x (px)", ylabel="图像 y (px)")
        return plot

    for key, title, unit in (
        ("U", "平均水平速度", "m/s"), ("V", "平均竖直速度", "m/s"),
        ("Urms", "水平RMS", "m/s"), ("Vrms", "竖直RMS", "m/s"),
        ("k", "湍动能", "m²/s²"), ("I", "湍流强度", r"$I_u$（无量纲）"),
        ("valid_fraction", "有效样本比例", "1"),
    ):
        fig, ax = plt.subplots(figsize=(8, 6), layout="constrained")
        fig.colorbar(plot_field(ax, fields[key]), ax=ax, label=unit)
        ax.set_title(title)
        fig.savefig(output_dir / f"{title}.png", dpi=160)
        plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 6), layout="constrained")
    fig.colorbar(plot_field(ax, np.hypot(fields["U"], fields["V"])), ax=ax, label="m/s")
    stride = (slice(None, max(1, y.size // 22)), slice(None, max(1, x.size // 22)))
    xx, yy = np.meshgrid(x, y)
    arrows = ax.quiver(xx[stride], yy[stride], fields["U"][stride], fields["V"][stride],
                       color="white", scale=100)
    ax.quiverkey(arrows, 0.87, 0.95, 2, "2 m/s", labelpos="E")
    ax.set_title("平均速度矢量场")
    fig.savefig(output_dir / "平均速度矢量图.png", dpi=160)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    ratios = fields["ratios"]
    ax.hist(ratios[np.isfinite(ratios)], bins=40)
    ax.axvline(summary["峰比门限"], linestyle="--", color="tab:red")
    ax.set(xlabel="相关峰比", ylabel="窗口数")
    fig.savefig(output_dir / "中间结果与质量检查.png", dpi=160)
    plt.close(fig)
