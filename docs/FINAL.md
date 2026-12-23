# M0 统计与复现

本地基线为 GitHub 99c0b8c。此版保留峰比及空间归一化中值检验，正式流程不计算时间离群阈值。valid_final 与 valid_nmt 完全相同。请从原始位移重新运行 validate，旧的筛选结果、缓存、摘要与本版文件不可混用。

在包根目录执行。run 已包含原始位移和标定参数。以完整包复核时可先运行 check_integration，再按需运行后续命令。重算会更新同名文件，建议保留原包。

~~~powershell
python -m pip install -r code/requirements.txt
python code/test_step3.py
python code/check_interfaces.py --output-dir local_artifacts/check
python code/check_integration.py run
python step2/verify.py run/piv_raw.npz --validated run/piv_validated.npz
python code/step3_review.py prepare audit compare
python code/step3_figures.py
python smoke.py
~~~

只从源码运行时，先准备标定、预处理图片及两向位移。原始 PNG 不包含在包内。reverse.py 按正向 NPZ 记录的参数重新生成全部反向文件，compare 校验组号、参数与坐标。无反向数据时可将 compare 改为 thresholds，仅进行阈值对照。

~~~powershell
python code/piv_analysis.py calibrate --calib-dir ../data/8bit标定图 --output-dir run
python code/piv_analysis.py measure --experiment-dir ../data/8bit实验图 --output run/piv_raw.npz
python reverse.py ../data/8bit实验图
~~~

两级窗宽／步长 128/64 和 64/32 px，粗预测和精测峰比均为 1.3。空间阈值 2.0，稳定项 0.5 px。按中心取 [1800,3304) × [192,3900)。标定尺度 0.01197185274 mm/px，间隔 120 μs。50 组共 272600 点次，互相关成功 272198，峰比通过 265923，空间通过 265139，实测比例 97.2630%。7461 个填充值仅用于展示。

空间平均 U、V 为 −0.11784、2.34001 m/s。平均水平、竖直 RMS 为 0.24317 和 0.21004 m/s。面内平均 k 为 0.06193 m²/s²。参考速度为 5450 个至少两次实测点的平均 V，取 2.34031 m/s。平均 Iu 为 10.39%。各位置按总体标准差计算，缺测不补零。一处零样本、一处单样本不计算波动统计。

敏感性表只改变峰比或空间门限。反向往返误差和低样本数仅供诊断，不作为删点依据。所有 run、rev、smoke2、smoke6 数据均只在组内交接。

可选复核命令 `python code/step3_review.py mad` 从 run 读取 M0 结果，单独写入 `run/mad_diagnostic.npz`。其中 mad4_flag 仅标记通过 NMT 且超过 4 倍 MAD 的点，不改变统计或显示。完整 50 组在统计区内标记 13938 点。
