# 步骤三交接

从仓库根目录执行。输入为步骤二的全幅 NPZ，保留原始位移、网格坐标与组号。

~~~powershell
python code/check_interfaces.py --output-dir local_artifacts/check
python code/test_step3.py
python code/piv_analysis.py validate --raw local_artifacts/step2/piv_raw.npz --output local_artifacts/piv_validated.npz
~~~

基准沿用峰比 1.3、空间中值阈值 2.0、时间检验 4 倍 MAD（下限 0.5 px）。可用 --mad-factor 调整，最终参数待统一实验基准后确认。

valid_piv → valid_peak → valid_nmt → valid_final 逐级收紧。统计仅使用 valid_final 为真的原始 dx_px、dy_px，轴顺序为组、行、列。is_filled 为实际填充位置，is_nearest 是最近邻回退子集。全空帧保持缺测。dx_filled_px、dy_filled_px 为线性插值与最近邻回退结果，dx_smooth_px、dy_smooth_px 另做逐帧高斯平滑，仅供展示。填充不增加有效样本数。
