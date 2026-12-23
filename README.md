# 火焰图像二维 PIV 课程设计

[M0 正式参数、统计与复现](docs/FINAL.md) · 粗测预测和精测筛选均取 1.3。D11 为历史方案，复现时显式指定 --predictor-peak-ratio 1.1。

[新区整合、两套方法对照和复算说明](docs/COMPARISON.md) · 默认使用 PR #6 新区。

[步骤二交接与复现](STEP2_HANDOFF.md) · 历史 D11 粗测预测阈值 1.1，步骤三峰比默认 1.3。测试与复查脚本在 step2/。

本项目面向《测试原理与技术》课程设计，使用棋盘格图像完成相机标定，使用预处理后的双帧火焰实验图像计算二维速度场，并进一步生成速度统计结果。

[集成验收、两组运行命令及步骤二实验矩阵](docs/INTEGRATION.md) · [步骤三交接](STEP3_HANDOFF.md)

## 项目内容

- 棋盘格角点检测与相机标定
- 双帧图像 FFT 互相关测速
- 粗测预测、精测亚像素位移和相关峰质量计算
- 峰比和归一化中值检查，最终实测掩膜等于 valid_nmt
- 平均速度、RMS、湍动能和湍流强度统计

## 项目结构

```text
.
├── code/
│   ├── piv_analysis.py       # 命令行入口，串联各模块
│   ├── piv_core.py           # 2D PIV 互相关和位移计算
│   ├── piv_postprocess.py    # 有效性掩膜和矢量质量检查
│   ├── piv_results.py        # 标定、评价区域筛选和统计绘图
│   ├── check_integration.py  # 独立复算运行结果
│   ├── test_step3.py         # 后处理测试
│   ├── check_interfaces.py   # 合成交接样例与接口检查
│   ├── generate_report.py    # 课程设计报告生成脚本
│   └── requirements.txt      # Python 依赖
├── result/                   # M0 标定、全量位移、统计数据与结果图
├── docs/                     # 集成验收与方法说明
├── step2/                    # 步骤二验证和参数比较
├── .gitignore
├── README.md
└── COLLABORATION.md          # 三人协作分工、接口和约定
```

50 组实验图像不放入 GitHub。仓库 `result/` 提供本次 M0 正式运行结果与复核数据，`code/` 提供源码。课程报告、压缩提交包和组内讨论材料放在本地 `local_submission/`，并由 `.gitignore` 排除。三人使用各自电脑上的本地数据路径，具体约定见 [COLLABORATION.md](COLLABORATION.md)。

## 环境安装

建议使用 Python 3.10 或更新版本。

```powershell
python -m pip install -r code/requirements.txt
```

依赖包括 OpenCV、NumPy、SciPy、Matplotlib、Pillow 和 python-docx。

## 运行方式

命令参数要求传入本地目录。`--calib-dir` 直接指向包含棋盘格 PNG 的目录，`--experiment-dir` 直接指向包含 `exp_000.png` 至 `exp_099.png` 的目录。

```powershell
python code/piv_analysis.py run `
  --calib-dir "D:\本机数据\8bit标定图" `
  --experiment-dir "D:\本机数据\8bit实验图" `
  --output-dir "D:\本机结果\piv"
```

默认按 `(0,1)、(2,3)、...、(98,99)` 组成 50 组双帧。调试时可用 `--pairs 0 24` 只运行两组。

脚本使用指导书给出的双脉冲组内间隔 `Δt = 120 μs`。原始 TIFF 不作为 PIV 输入，实验输入应为已经去噪、均一和预处理的 8-bit 灰度图像。

## 说明

整幅图像用于互相关计算。统计阶段按窗口中心选取半开像素区域，`run` 和 `summarize` 默认使用 `[1800, 3304) × [192, 3900)`，可用 `--roi X0 Y0 X1 Y1` 覆盖。协作接口、掩膜含义和验收方法见 [COLLABORATION.md](COLLABORATION.md)。

## 复核已提交的正式结果

环境安装后，可验证结果文件中的统计量与有效性掩膜。

```powershell
python -m pip install -r code/requirements.txt
python code/test_step3.py
python code/check_integration.py result
```

正式统计采用峰比检验与 NMT 空间检验。`result/mad_diagnostic.npz` 仅记录可选时间离群标记，不参与正式掩膜。完整从预处理图像重算的命令见运行说明和 [docs/FINAL.md](docs/FINAL.md)。
