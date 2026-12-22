> 历史记录。本文的时间筛选及统计数值不适用于 M0。当前复算请参见仓库 docs/FINAL.md。

# 集成版验收与步骤二复现

[正式参数、统计与复现](FINAL.md) · 粗测预测和精测筛选均取 1.3。D11 为历史方案，复现时显式指定 --predictor-peak-ratio 1.1。

从 main 3bfba04 依次合入 #4 fd2e9e9、#2 8b245d0、#3 ed3c4cd，保留原提交。依据指导书第 5、6 节和第 7 节基本任务 1–5、进阶统计计算，做小样本功能验收。报告、全量统计和最终物理解释另行处理。

## 当前统计默认区域

`run` 和 `summarize` 默认使用 `[1800,3304) × [192,3900)` px，可用 `--roi X0 Y0 X1 Y1` 覆盖。该范围由第 0、10、20、30、40、49 组真实双帧的整图测速验证，按标定尺度约为 18.01 mm × 44.39 mm。选区图和区域、边界对照数据见本地 `local_artifacts/roi_validation_70a7e54/`。

## 从仓库根目录复现两组验收

按本机情况修改两个输入目录。运行前选择新的输出目录。输入为 8-bit 预处理 PNG。组号 0 和 24 对应 000/001 和 048/049。

```powershell
$env:PYTHONPATH = (Resolve-Path code).Path
python step2/test_core.py
python code/test_step3.py
python code/check_interfaces.py --output-dir local_artifacts/merged_check
$d = "local_artifacts/merged_smoke"
python code/piv_analysis.py run --calib-dir "../../data/8bit标定图" --experiment-dir "../../data/8bit实验图" --pairs 0 24 --roi 1800 1300 3304 3900 --output-dir $d
python code/check_integration.py $d
```

步骤二 D11 为粗 128/64、精 64/32、预测峰比 1.1。B 的峰比 1.3、NMT 2、MAD 4（下限 0.5 px）。线性插值、最近邻回退及高斯平滑仅供显示。C 取中心落在 [1800,3304) × [1300,3900) 的原始实测样本，组内间隔 120 μs，物理 V 向上。只有一个样本时保留均值，RMS 缺测。参考速度为至少两次有效的网格点的竖直均值场空间均值，非正时 I 缺测。该定义为本版主流速度约定。

本机 8 张参与标定，007、008、011 未完整识别，外参另用。重投影 RMSE 0.7291 px。统一尺度 0.01197185 mm/px，水平和竖直尺度分别为 0.011895、0.012028，存在方向差异。ROI 内有效数依次为 7605、7346、7312、7312，分母 7614。0、1、2 次实测的点数为 22、258、3527。参考速度 2.2675 m/s。两组无法检验时间离群筛选的实际效果，也不足以估计稳定湍流统计。历史交接单的 50 组数字不属于本轮验收。

## 步骤二实验矩阵与预期

下表为整合前实测的六组 Q 百分数，供相同数据复现时对照。本次不重复选参。Q 为 valid_piv 且精测峰比 ≥ 1.3 的数量除以 ROI 全部窗口数。各行从 A128 独立改变所列变量，窗宽变化时保持 50% 重叠。

|方案|改变项|历史 Q (%)|
|---|---|---:|
|A128|128/64、64/32、预测 1.3|96.68|
|A256|粗窗 256/128|96.57|
|B32|精窗 32/16|82.66|
|B96|精窗 96/48|97.38|
|Cfine|精步长 16|96.74|
|Ccoarse|粗步长 32|96.90|
|D11|预测 1.1，集成默认|96.81|
|D15|预测 1.5|96.69|
|E256|粗窗 256/128 且预测 1.1|96.54|

每行使用 measure，固定 --pairs 0 8 16 24 32 40，整图计算。显式指定全部五个参数。以 A128 和 D11 为例，其他行按表替换，输出分别命名。

```powershell
$images = "../../data/8bit实验图"
python code/piv_analysis.py measure --experiment-dir $images --pairs 0 8 16 24 32 40 --coarse-window 128 --coarse-step 64 --fine-window 64 --fine-step 32 --predictor-peak-ratio 1.3 --output "$d/A128.npz"
python code/piv_analysis.py measure --experiment-dir $images --pairs 0 8 16 24 32 40 --coarse-window 128 --coarse-step 64 --fine-window 64 --fine-step 32 --predictor-peak-ratio 1.1 --output "$d/D11.npz"
python step2/score.py "$d/A128.npz" "$d/D11.npz"
python step2/compare.py "$d/A128.npz" "$d/D11.npz"
python step2/synthetic.py 128 64 64 32 1.1
python step2/shear.py
```

同步记录计算成功率、共同中心 Q、每组时间、合成 RMSE 和误匹配率。留出 4、12、20、28、36、44 组只复核 A128/D11，另存文件。历史 D11 筛选多 30 点，留出少 2 点，预期两者接近。32 窗易降低 Q，96 窗 Q 略高但中心少。剪切梯度 0.08 时 64/96 窗历史 RMSE 中位数 0.162/0.212 px。加密网格预计增加耗时。合成结果不代表真实误差。详见 [步骤二交接](../STEP2_HANDOFF.md) 与 [步骤三交接](../STEP3_HANDOFF.md)。
