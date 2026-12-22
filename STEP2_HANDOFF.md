> 历史记录。本文的时间筛选及统计数值不适用于 M0。当前复算请参见仓库 docs/FINAL.md。

# 步骤二交接单 · D11

[正式参数、统计与复现](docs/FINAL.md) · 粗测预测和精测筛选均取 1.3。D11 为历史方案，复现时显式指定 --predictor-peak-ratio 1.1。

[新区整合、两套方法对照和复算说明](docs/COMPARISON.md) · 默认使用 PR #6 新区。

解压到独立目录，在含 code 和 step2 的目录打开 PowerShell。组员已有分支时，只需将包内 local_artifacts/step2/piv_raw.npz 放到自己仓库的同名位置，保留各自开发中的代码。原始图像和标定文件由各人本地保管。

## B 可以直接开始

下面使用包内代码和 50 组整图位移，无须图像或标定文件。已有依赖时可跳过安装。请选用尚未使用的输出文件名。

```powershell
python -m pip install -r code/requirements.txt
$d = "local_artifacts/step2"
python step2/verify.py "$d/piv_raw.npz"
python code/piv_analysis.py validate --raw "$d/piv_raw.npz" --output "$d/B_validated.npz"
python step2/verify.py "$d/piv_raw.npz" --validated "$d/B_validated.npz" --review "$d/B_review.csv"
```

接收时可运行 `Get-FileHash "$d/piv_raw.npz"`，与包内 SHA256SUMS.txt 对应行核对。verify 会检查组号、参数、网格、有限值与掩膜，传入后处理文件时还会核对原始字段和掩膜包含关系。

| ROI 验收项 | 数量 / 190350 | 比例 |
|---|---:|---:|
| 步骤二成功 | 189967 | 99.7988% |
| 步骤二成功且精测峰比 ≥ 1.3，记作 Q | 184259 | 96.8001% |
| 当前默认 NMT 后 | 183500 | 96.4014% |
| 当前默认时间筛选后 | 171932 | 90.3241% |

后两行供联调比对，正式筛选由 B 决定。第 0、24 组可比较的 7551 个正向有效点中，有 12 个精测峰比 ≥ 1.3 且正反向误差超过 5 px。见包内 evidence/reverse_review.csv，建议检查对应邻域和掩膜变化，不能仅据此删点。时间筛选要用完整 50 组。

## C 统计前核对

下列 ROI 和点数用于复现本交接单的历史验收。当前统计默认区域见 [集成说明](docs/INTEGRATION.md#当前统计默认区域)。

使用 B 以本版原始场生成的 validated 文件及本机标定。数组顺序为组、行、列，形状 (50,127,159)。位移从偶数帧指向下一帧，单位 px，右和下为正。换算物理速度时使用 120 μs，纵轴翻转一次。整幅图计算，临时 ROI 按中心取 [1800,3304) × [1300,3900)，每组 3807 点。

包内 evidence/review.csv 列出 Q 通过次数不足 25 的 12 个点。位置 (1824,3872) 为 0 次。该清单只是复查提示。请按 B 最终 valid_final 逐点统计实测样本数，区分缺测与零速度，单独记录插值。正式统计不混用旧版掩膜。

## 参数选择与报告依据

粗测 128/64、精测 64/32（窗宽/步长，px），两级均为 50% 重叠。去均值后加 Hann 窗，采用补零 FFT 互相关和三点抛物线拟合。粗点计算成功且峰比 ≥ 1.1 时参与预测，预测填补只用于移动精测窗。精测返回独立的 valid_piv 与 peak_ratio。

- 筛选组 0、8、16、24、32、40。精窗 32、64、96 在预测阈值 1.3 下的 Q 分别为 82.66%、96.68%、97.38%。96 窗每组仅有 1674 个 ROI 中心。提高重叠率的收益小，耗时增加。
- 剪切真值为 dx = 5 + g(y−384)，dy = 0。三个种子，每次取 25 个共同中心，均有效。g 为 0.04 时，64 与 96 窗的 RMSE 中位数分别为 0.069 和 0.077 px，g 为 0.08 时分别为 0.162 和 0.212 px。结合采样密度选 64 窗。合成误差仅适用于测试工况。
- 预测阈值从 1.3 改为 1.1，筛选组达到 Q 条件的矢量增加 30 个，留出组 4、12、20、28、36、44 合计减少 2 个。留出组中 4 组提高，两方案表现接近。沿用已完成全量计算的 1.1，未认定其显著更优。
- 全量文件以原版本显式传入 1.1 生成。交接代码仅将核心默认值同步为 1.1。第 0、24 组用新默认值重算，位移、峰比和掩膜逐项一致。参数表的源码哈希对应全量计算时的版本。

## A 复现与回归

在根目录执行。只用已预处理 PNG。重算默认覆盖 0–49 组，输出与交付文件分开。包内 evidence 保存参数表、逐组结果、合成测试和复查清单。

```powershell
$env:PYTHONPATH = (Resolve-Path code).Path
$d = "local_artifacts/step2"
$images = "D:\本机数据\8bit实验图"
python step2/test_core.py
python step2/synthetic.py 128 64 64 32 1.1
python step2/shear.py
python code/piv_analysis.py measure --experiment-dir "$images" --output "$d/rebuilt.npz"
python step2/score.py "$d/rebuilt.npz"
python code/piv_analysis.py measure --experiment-dir "$images" --pairs 0 24 --predictor-peak-ratio 1.3 --output "$d/base.npz"
python code/piv_analysis.py measure --experiment-dir "$images" --pairs 0 24 --output "$d/current.npz"
python step2/compare.py "$d/base.npz" "$d/current.npz"
python step2/run_reverse.py "$images" "$d/r13.npz" --config 128 64 64 32 1.3
python step2/run_reverse.py "$images" "$d/r11.npz" --config 128 64 64 32 1.1
python step2/compare_reverse.py "$d/base.npz" "$d/r13.npz" "$d/current.npz" "$d/r11.npz"
```

复现其他配置时按参数表的 config 五列，依次指定 --coarse-window、--coarse-step、--fine-window、--fine-step、--predictor-peak-ratio，按 pairs 指定相同组号。score 在输入文件旁更新同名 CSV。
