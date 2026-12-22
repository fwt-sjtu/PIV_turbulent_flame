# 三人协作说明

[正式参数、统计与复现](docs/FINAL.md) · 粗测预测和精测筛选均取 1.3。D11 为历史方案，复现时显式指定 --predictor-peak-ratio 1.1。

[步骤二交接与复现](STEP2_HANDOFF.md) · 历史 D11 粗测预测阈值 1.1，步骤三峰比默认 1.3。测试与复查脚本在 step2/。

本文件只记录并行开发所需的分工、接口和共同约定。根目录 `README.md` 负责项目介绍和基本运行说明。

## 共同约定

### 数据路径

实验数据不上传 GitHub。每个人在本机保存数据，并在命令中填写自己的路径。

- 标定目录直接包含 12 张 PNG，其中普通棋盘格图和文件名包含“外参”的标定帧都在同一目录。
- 实验目录直接包含 `exp_000.png` 至 `exp_099.png`。
- 实验图必须使用已经去噪、均一和预处理的 8-bit 图像。
- 原始 TIFF 只作本地存档，不能作为本项目的 PIV 输入。

### 计算区域和评价区域

- 计算区域使用完整的 5120×4096 图像。这样窗口边界、粗测预测和不同窗口参数可以在同一输入范围内比较。
- `run` 和 `summarize` 默认使用半开像素范围 `[1800, 3304) × [192, 3900)`，可用 `--roi X0 Y0 X1 Y1` 覆盖。
- 评价区域按询问窗中心判断是否纳入统计。
- 结果摘要记录实际使用的 ROI 边界和物理尺寸。复现历史实验时，显式使用该实验记录的 ROI。

### 坐标、单位和时间

- 图像原点在左上角。
- x 向右为正，y 向下为正。
- 步骤二输出 `dx_px`、`dy_px`，单位是像素，表示 A 帧到 B 帧的位移。
- 速度换算使用指导书的 `120 μs` 组内间隔。
- 物理速度定义为 `U = dx / Δt`，`V = -dy / Δt`，其中 V 向上为正。

### 有效性指标

不同参数实验统一使用以下指标，并报告各阶段分母。

- `valid_piv_fraction` 是步骤二成功完成相关计算的比例。
- `valid_peak_fraction` 是通过峰比门限后的比例。
- `valid_nmt_fraction` 是通过归一化中值检查后的比例。
- `valid_final_fraction` 是通过峰比和空间 NMT 检查的实测比例，等于 valid_nmt_fraction。
- 共同分母是“图像对数 × 评价区域内窗口中心数”。
- 空间覆盖率以评价区域内网格点数为分母，另行报告至少有一个和至少有两个有效样本的网格比例。
- 合成图像报告位移 RMSE、x/y 偏差和错误匹配率。
- 真实图像报告峰比分布、阶段性有效率、运行时间和窗口对应的物理宽度、网格间距。
- 插值填补的矢量单独计数，不能作为原始实测有效矢量计入有效率。

## 模块和接口

### 成员 A负责步骤二：`code/piv_core.py`

入口函数为 `measure_pair(first, second, config)`。

- 输入是两张同尺寸的二维 `uint8` 灰度图和 `PIVConfig`。
- 输出包含 `x_px`、`y_px`、`dx_px`、`dy_px`、`peak_ratio` 和 `valid_piv`。
- 互相关使用粗测窗口预测精测窗口，位移采用亚像素拟合。
- 输出整图网格，评价区域在统计阶段选取。

成员 A需要完成算法检查、合成位移验证和窗口、步长、重叠率等参数对比。

### 成员 B负责步骤三：`code/piv_postprocess.py`

入口函数为 `validate_vectors(raw, peak_threshold=1.3, median_threshold=2.0, mad_factor=4.0)`。

- 输入是步骤二输出的 `piv_raw.npz`。
- 输出保留原始位移和峰比，并添加 `valid_peak`、`valid_nmt` 和 `valid_final`。
- 掩膜只能逐级收紧，必须满足 `valid_final = valid_nmt ⊆ valid_peak ⊆ valid_piv`。
- 需要比较峰比阈值、归一化中值阈值、插值和平滑方案。

### 成员 C负责步骤一、四、五：`code/piv_results.py`

入口函数包括 `calibrate_camera(calib_dir, output_dir)` 和 `summarize_fields(validated, scale_mm_px, roi, dt_s, *, reference_min_samples=2)`。

- 标定模块输出 `calibration.npz`，其中包含 `scale_mm_px`。
- 统计模块读取 `piv_validated.npz`，按窗口中心选取评价区域。
- 统计只使用 `valid_final` 的实测样本，并输出均值、RMS、湍动能、湍流强度和有效样本数。
- 负责复核尺度、坐标方向、ROI 和最终报告数值。

### 命令行交接

```powershell
# 成员 A 输出步骤二文件
python code/piv_analysis.py measure `
  --experiment-dir "D:\本机数据\8bit实验图" `
  --pairs 0 24 `
  --output "D:\本机结果\piv_raw.npz"

# 成员 B 读取步骤二文件并输出质量掩膜
python code/piv_analysis.py validate `
  --raw "D:\本机结果\piv_raw.npz" `
  --output "D:\本机结果\piv_validated.npz"

# 成员 C 读取标定结果和掩膜结果生成统计
python code/piv_analysis.py summarize `
  --validated "D:\本机结果\piv_validated.npz" `
  --calibration "D:\本机结果\calibration.npz" `
  --roi 1800 192 3304 3900 `
  --output-dir "D:\本机结果\summary"
```

成员 B 和成员 C 可以先运行合成交接检查，不依赖真实大图。

```powershell
python code/check_interfaces.py
```

## 并行开发目标

| 成员 | 目标 | 交付内容 |
|---|---|---|
| A | 修正 FFT 方向、粗测预测、亚像素拟合和边界处理，完成参数实验 | `piv_core.py`、合成实验结果、真实图像参数对比表 |
| B | 修正逐级掩膜传递，比较后处理阈值和插值影响 | `piv_postprocess.py`、阶段性质量统计、掩膜图 |
| C | 复核标定、ROI、单位和统计结果，完成最终联调 | `piv_results.py`、最终统计图、报告更新 |

三人从同一分支版本创建个人分支。每个 Pull Request 需要说明修改的模块、运行命令、输入数据路径类型、阶段性有效率和对上下游接口的影响。合并前至少由另一名成员运行 `check_interfaces.py`，并用两组真实双帧完成串联检查。

## 本地文件

`local_artifacts/` 存放阶段性结果图、NPZ、CSV、运行中间文件和调试输出，已加入 `.gitignore`，不上传 GitHub。需要复核时可以在本地重新生成，或通过组内约定的方式单独传递。
