"""课程设计命令行入口，负责组合三个模块以及读写交接文件。"""

import argparse
from dataclasses import asdict
from pathlib import Path

import numpy as np

from piv_core import PIVConfig, measure_pair
from piv_postprocess import validate_vectors
from piv_results import (
    EVALUATION_ROI, calibrate_camera, plot_results, read_gray, save_results, summarize_fields,
)


def read_npz(path):
    with np.load(path, allow_pickle=False) as archive:
        return dict(archive)


def measure_pairs(experiment_dir, pair_ids, config):
    measured = []
    image_shape = None
    for pair_id in pair_ids:
        first = read_gray(experiment_dir / f"exp_{2 * pair_id:03d}.png")
        second = read_gray(experiment_dir / f"exp_{2 * pair_id + 1:03d}.png")
        if image_shape is not None and first.shape != image_shape:
            raise ValueError(f"第 {pair_id} 组的图像尺寸与第一组不同")
        image_shape = first.shape
        print(f"整图测速，双帧组 {pair_id:02d}", flush=True)
        measured.append(measure_pair(first, second, config))
    batch = {key: np.stack([pair[key] for pair in measured])
             for key in ("dx_px", "dy_px", "peak_ratio", "valid_piv")}
    batch.update({key: measured[0][key] for key in ("x_px", "y_px")})
    batch.update(pair_ids=np.asarray(pair_ids), image_shape=np.asarray(image_shape))
    batch.update({key: np.asarray(value) for key, value in asdict(config).items()})
    return batch


def save_npz(path, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **fields)


def add_measure_options(parser):
    parser.add_argument("--experiment-dir", type=Path, required=True,
                        help="直接包含 exp_000.png 等预处理实验图的本地目录")
    parser.add_argument("--pairs", type=int, nargs="+", default=list(range(50)),
                        help="零起始双帧组号，默认 0–49")
    config = PIVConfig()
    for name in ("coarse_window", "coarse_step", "fine_window", "fine_step", "predictor_peak_ratio"):
        value = getattr(config, name)
        parser.add_argument("--" + name.replace("_", "-"), type=type(value), default=value)


def add_validation_options(parser):
    parser.add_argument("--peak-threshold", type=float, default=1.3)
    parser.add_argument("--mad-factor", type=float, default=4.0)
    parser.add_argument("--median-threshold", type=float, default=2.0)


def add_summary_options(parser):
    parser.add_argument("--roi", type=int, nargs=4, default=EVALUATION_ROI,
                        metavar=("X0", "Y0", "X1", "Y1"),
                        help="按窗口中心选取的半开像素区域，默认 %(default)s")
    parser.add_argument("--no-plots", action="store_true")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    run = commands.add_parser("run", help="串联标定、整图测速、验证和统计")
    calibrate = commands.add_parser("calibrate", help="仅标定相机")
    measure = commands.add_parser("measure", help="仅计算步骤二的整图位移")
    validate = commands.add_parser("validate", help="仅运行步骤三质量检验")
    summary = commands.add_parser("summarize", help="仅裁剪、换算和统计")

    for command in (run, calibrate):
        command.add_argument("--calib-dir", type=Path, required=True,
                             help="直接包含普通标定图和外参标定帧 PNG 的本地目录")
    for command in (run, measure):
        add_measure_options(command)
    for command in (run, validate):
        add_validation_options(command)
    for command in (run, summary):
        add_summary_options(command)
    for command in (run, calibrate, summary):
        command.add_argument("--output-dir", type=Path, required=True)
    for command in (measure, validate):
        command.add_argument("--output", type=Path, required=True, help="输出 .npz 文件")
    validate.add_argument("--raw", type=Path, required=True)
    summary.add_argument("--validated", type=Path, required=True)
    summary.add_argument("--calibration", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.stage in ("run", "measure"):
        if len(set(args.pairs)) != len(args.pairs) or any(n < 0 or n > 49 for n in args.pairs):
            parser.error("--pairs 需要互不重复的 0–49 组号")
        config = PIVConfig(**{key: getattr(args, key) for key in asdict(PIVConfig())})
    if args.stage in ("measure", "validate") and args.output.suffix.lower() != ".npz":
        parser.error("--output 需要 .npz 扩展名")
    if args.stage in ("run", "calibrate"):
        _, scale = calibrate_camera(args.calib_dir, args.output_dir)
    if args.stage in ("run", "measure"):
        raw = measure_pairs(args.experiment_dir, args.pairs, config)
        path = args.output if args.stage == "measure" else args.output_dir / "piv_raw.npz"
        save_npz(path, raw)
    if args.stage in ("run", "validate"):
        if args.stage == "validate":
            raw = read_npz(args.raw)
        validated = validate_vectors(raw, args.peak_threshold, args.median_threshold, args.mad_factor)
        path = args.output if args.stage == "validate" else args.output_dir / "piv_validated.npz"
        save_npz(path, validated)
    if args.stage in ("run", "summarize"):
        if args.stage == "summarize":
            validated = read_npz(args.validated)
            scale = float(read_npz(args.calibration)["scale_mm_px"])
        fields, metrics = summarize_fields(validated, scale, args.roi)
        save_results(fields, metrics, args.output_dir)
        if not args.no_plots:
            plot_results(fields, metrics, args.output_dir)
        print(f"结果目录 {args.output_dir}")


if __name__ == "__main__":
    main()
