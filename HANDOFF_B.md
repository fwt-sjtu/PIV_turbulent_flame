# B 交接 · M0

- 复算见 [docs/FINAL.md](docs/FINAL.md)。读取 run/piv_validated.npz 和 run/calibration.npz。下游使用 valid_final 筛选 dx_px、dy_px，数组维度为组、行、列。实测掩膜与 valid_nmt 相等，旧版本筛选结果须重新生成。
- run/measurement_masks.npz 保存全幅四级掩膜、is_filled、is_nearest、roi_mask 及全幅 valid_count。坐标以左上为原点，x 向右、y 向下。物理速度 V 向上。
- run/regions.csv、pairs.csv、low_count.csv 分别为区域计数、各组计数、实测不足 25 次的复查点。sensitivity.csv 为参数对照。holdout.csv 为约 10% 实测点留出重建验证，随机种子 2026。
- reverse_flags.csv 为往返偏差超过 5 px 的复查点，reverse_pairs.csv 为各组计数。仅有四个有效反向邻点时才进行双线性插值。所有往返标记均不修改原始实测掩膜。
- 统计读取 run/PIV统计结果.npz 或 run/统计场.csv。结果摘要中的 filter_policy 应为 peak_nmt。
