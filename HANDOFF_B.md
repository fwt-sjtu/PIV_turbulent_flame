# 成员 B · D11 全量后处理复核

[正式参数、统计与复现](docs/FINAL.md) · 粗测预测和精测筛选均取 1.3。D11 为历史方案，复现时显式指定 --predictor-peak-ratio 1.1。

[新区整合、两套方法对照和复算说明](docs/COMPARISON.md) · 默认使用 PR #6 新区。

主分支 70a7e54，采用 PR #6（30284f4）的统计范围。复核脚本显式使用半开区域 [1800,3304) × [192,3900)，不修改共享模块默认值。建议在独立副本中执行，避免覆盖已有数据。原始图像、缓存和结果只在本地保存。

## 复现
从仓库根目录执行。将两个 8-bit PNG 文件夹放到仓库上一级的 data 下。若使用交接包内 run/piv_raw.npz 和 run/calibration.npz，跳过标定与测速。reverse.py 使用 rev/ 缓存，数据或参数改变时请换用空目录。

~~~powershell
python -m pip install -r code/requirements.txt
python code/test_step3.py
python code/check_interfaces.py --output-dir local_artifacts/check
python code/piv_analysis.py calibrate --calib-dir ../data/8bit标定图 --output-dir run
python code/piv_analysis.py measure --experiment-dir ../data/8bit实验图 --output run/piv_raw.npz
python reverse.py
python smoke.py
python code/step3_review.py prepare audit compare
python code/step3_figures.py
python code/check_integration.py run
~~~

## 验收与交接

- D11 粗窗 128/64、精窗 64/32、预测峰比 1.1。精测峰比 1.3，空间阈值 2，时间 4 倍 MAD。默认参数不变。
- 新区 50 × 5452 = 272600。互相关、峰比、空间和时间筛选依次保留 272162、265930、265146、251189 个样本，累计通过率为 99.84%、97.55%、97.27%、92.15%。旧区为 171932/190350。六组对照复现 87.00% 和 87.71%。
- 下游从 run/piv_validated.npz 读取 valid_final 和原始 dx_px、dy_px。21411 个填充值只用于显示。19 个网格实测少于 25 次，其中 (1824,3872) 无实测，统计保留缺测。
- 4.5 倍有效率 93.58%，新增样本的往返偏差第 90 百分位为 0.362 px，4 倍组为 0.196 px。往返偏差只作一致性检查。保留 4 倍基准并报告敏感性。
- run/regions.csv、pairs.csv、sensitivity.csv、reverse.csv、holdout.csv 分别记录区域、逐组、阈值、往返和留出重建对照。step2/verify.py 默认新区，旧区需设 PIV_ROI=old。请勿提交 run、rev、smoke2、smoke6 或原始图片。
