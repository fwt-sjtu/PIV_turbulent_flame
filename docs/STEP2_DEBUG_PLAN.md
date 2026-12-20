> 历史开发计划。当前默认值和运行方式见 [集成说明](INTEGRATION.md)。

# 步骤二独立调试计划 · 2D PIV

**先回答三个问题。** 已知粒子移动多少时，程序能否算对？真实图像中的矢量在哪一步丢失？换参数后，增加的矢量有多少证据支持？按这个顺序做，每次只改变一个因素。

工作范围见 [三人协作说明](../COLLABORATION.md)。只在 [piv_core.py](../code/piv_core.py) 修正已复现的算法问题。测试脚本和实验输出先放在本机 `local_artifacts/step2/`。以下样本划分、时间和判定阈值是本轮建议，开跑前记下，均非指导书硬性要求。

## 第一轮 · 留下可比较的起点（约 30 分钟，另计机器运行时间）

在仓库根目录打开 PowerShell。以下各段沿用同一会话。本机目录变动时只改第一行。

```powershell
$experiment = (Resolve-Path "../../data/8bit实验图").Path
$out = "local_artifacts/step2"
New-Item -ItemType Directory -Force -Path $out | Out-Null
git status -sb
git rev-parse HEAD | Set-Content "$out/version.txt"
Get-FileHash code/piv_core.py | Format-List | Out-File "$out/core-before.txt"
python -m pip freeze | Set-Content "$out/environment.txt"
0..99 | ForEach-Object {
    $file = Join-Path $experiment ("exp_{0:D3}.png" -f $_)
    if (!(Test-Path -LiteralPath $file)) { throw "缺图 $file" }
}
python code/check_interfaces.py --output-dir "$out/example"
python code/piv_analysis.py measure --help
```

- 核对分支 `step2_core` 和已有改动。有未提交修改就另存差异，避免后续无法恢复起点。只读预处理后的 8-bit 灰度 PNG。第 n 组按 2n、2n+1 的顺序配对，组号 24 对应 048、049。
- 接口检查中，已知平移 (5.25, −7.5) 的有效率应超过 50%，两个分量的中位数分别距真值不超过 0.3 px，空白图不能有有效点。若失败，保留堆栈，先按第二轮定位。若仅下游断言失败，按文末的协作边界处理。
- 整幅 5120×4096 计算。统计只取中心落在 `1800 ≤ x < 3304, 1300 ≤ y < 3900` 的窗口。不要给 measure 传 ROI。位移以 px 计，x 向右、y 向下。120 μs 和物理纵轴反向在速度换算时使用。

定义一个重复使用的命令。五个数依次为粗窗、粗步长、精窗、精步长、粗测预测峰比下限。每次使用新名称，防止覆盖。

```powershell
function Invoke-PivTrial {
    param([string]$Name, [array]$Config, [int[]]$Ids)
    $path = "$out/$Name.npz"
    if (Test-Path $path) { throw "结果已存在，请换名称 $Name" }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    python code/piv_analysis.py measure --experiment-dir "$experiment" --pairs @Ids `
        --coarse-window $Config[0] --coarse-step $Config[1] `
        --fine-window $Config[2] --fine-step $Config[3] `
        --predictor-peak-ratio $Config[4] --output "$path"
    if ($LASTEXITCODE -ne 0) { throw "计算失败 $Name" }
    $timer.Stop()
    [pscustomobject]@{name=$Name; config=$Config -join '/'; pairs=$Ids -join ' ';
        seconds=$timer.Elapsed.TotalSeconds; core=(Get-FileHash code/piv_core.py).Hash} |
        Export-Csv "$out/runs.csv" -Append -NoTypeInformation -Encoding UTF8
}
$base = @(128,64,64,32,1.3)
$quick = @(0,24)
$train = @(0,8,16,24,32,40)
$hold = @(4,12,20,28,36,44)
Invoke-PivTrial before $base $quick
```

用附录统计 before。先记录两组各自的分子和分母，再打开第 0 组看掩膜。历史版本的 17.42% 涉及不同掩膜处理，不作为本轮参照。若原程序无法运行，保留报错，修好后建立首个可运行基准。

## 第二轮 · 沿着一个窗口检查算法（约 2–3 小时）

先用小图。建议在本地写 `test_core.py`，用 `$env:PYTHONPATH = (Resolve-Path code).Path` 后执行 `python "$out/test_core.py"`。从 piv_core 导入下表函数。每行写一个独立断言，失败时打印输入、期望值、实际值和网格行列。当前分支已有多项保护，能通过就保留。

| 顺序 | 如何构造和检查 | 通过条件与失败定位 |
|---|---|---|
| 1. FFT 方向和零点 | 给 correlation_peak 输入同一块随机粒子图，再分别向右移 5、向上移 4，交换两帧复测 | 零移峰在补零并滚动后的 (W,W)。分别测得 (+5,0)、(0,−4)，互换后近似反号。先查 B×conj(A)、行列顺序和减 W |
| 2. 粗测掩膜 | 在 measure_pair 的 predict_offsets 调用处断点，找无效点、低峰比点和合格点，必要时模拟粗网格 | 仅 coarse_valid 为真且峰比 ≥ 预测阈值的点供预测。恰好 1.3 时按默认值纳入 |
| 3. 插值污染 | 3×3 粗网格均为 (4,−2)，中心设无效，分别填 NaN 和 999 | 两次预测均为 (4,−2)。检查最近有效邻点填补，原掩膜保持不变 |
| 4. 边缘与全无效 | 精网格查询点放在粗网格四角之外，再把所有粗点设无效 | 常量场边缘保持常量。全无效时返回 None，精测从零偏移重新相关，不能自动判有效 |
| 5. 整数偏移回加 | 给 measure_grid 内部窗口传 (3.6,−2.4)，在断点看第二帧起点和残差 | 实际偏移 (4,−2) 加残差。若多出约 0.4 px，查是否加回浮点预测。移出图像的窗必须无效 |
| 6. 峰位置限制 | 单独测 W=64 的相关峰，沿两轴分别检查绝对滞后 15、16、17。可用模拟相关面隔离误匹配 | 清晰的 15 可通过，达到 16 即拒绝。整数峰和拟合值都查。约束作用于本级残差，不能拿两级总位移套用 |
| 7. 亚像素拟合 | 调用 parabolic_offset，输入 (1,3,1)、(2,2,2)、(3,2,3) 和近乎平顶的峰 | 第一项为 0，其余返回 NaN。任一方向拟合失败，整支矢量无效 |
| 8. 无纹理和低对比 | 全黑、常灰、仅一帧常灰、灰度 100±1 的独立噪声各测一次 | 常量窗全部无效。记录弱纹理误匹配和峰比，不能凭低方差直接断言没有运动 |
| 9. 输出独立性 | 检查主峰周围 11×11 是否在找次峰前排除。构造两个相隔超过 5 px 的近等高峰 | 合法主峰可有低峰比。valid_piv 不叠加精测峰比筛选。无效处位移和峰比为 NaN，有效处均有限 |
| 10. 端到端 | 运行第三轮粒子测试和 check_interfaces.py | 同时检查误差和有效数量。若单窗正确、两级失败，优先查预测和窗口偏移 |

**定位真实数据损失。** 在本地调试副本或调试器里分别计数粗测和精测。按最先失败的原因把每个窗口归入越界、无纹理、非正峰、整数峰超限、拟合失败、拟合后超限、成功之一。每级在自己的 ROI 网格内核对总数。粗测成功中另记被预测阈值排除的数量。精测成功中另记低峰比数量，两项都不要重复加进失败总数。

画同一组的灰度底图、粗测预测来源、精测失败原因和峰比四张图，共用图像坐标，框出 ROI。若整条边失效，先看第二帧窗是否越界。若暗区集中失败，抽取 3 个失败窗和 3 个相邻成功窗，保存 A/B 窗、相关面和两个峰的位置。若计算成功很多但峰比低，优先检查重复纹理和次峰，保留原始掩膜。

每修一个问题，先保留必然失败的最小样例，改一处后重跑该样例和全套断言。用 `Invoke-PivTrial after $base $quick` 和 before 作同位置对照，列出新增有效、丢失有效、两次均有效三类数量。没有发现缺陷时直接保留 before。此后冻结算法版本，参数比较全部使用同一版本。

## 第三轮 · 用已知位移检验精度（约 1–2 小时）

把下面内容保存为 `$out/synthetic.py`，在同一会话执行。先跑默认参数。之后每组候选都用相同三份粒子图。内部中心统一留边 160 px，避免补零边界影响主评分。边缘另外按第二轮检查。

```python
import sys
import cv2
import numpy as np
from piv_core import PIVConfig, measure_pair

c, cs, f, fs, p = sys.argv[1:]
cfg = PIVConfig(int(c), int(cs), int(f), int(fs), float(p))
print("seed,u,v,noise,total,valid,coverage,bias_x,bias_y,rmse,bad_rate")
for seed in (11, 22, 33):
    rng = np.random.default_rng(seed)
    a = cv2.GaussianBlur((rng.random((768, 768)) < 0.02).astype("float32"), (9,9), 1.1) * 1100
    for u,v,s in [(0,0,0),(5,-4,0),(-5,4,0),(5.25,-7.5,0),(20,-12,0),(5.25,-7.5,8)]:
        b = cv2.warpAffine(a, np.float32([[1,0,u],[0,1,v]]), (768,768), flags=cv2.INTER_CUBIC)
        frames = [np.clip(t + 20 + rng.normal(0,s,t.shape),0,255).round().astype("uint8") for t in (a,b)]
        r = measure_pair(*frames, cfg)
        x,y = np.meshgrid(r["x_px"],r["y_px"])
        area = (x>=160)&(x<608)&(y>=160)&(y<608)
        ok = area & r["valid_piv"]
        ex,ey = r["dx_px"][ok]-u, r["dy_px"][ok]-v
        e = np.hypot(ex,ey)
        stats = (ex.mean(),ey.mean(),np.sqrt(np.mean(e**2)),(e>1).mean()) if e.size else [np.nan]*4
        print(seed,u,v,s,area.sum(),ok.sum(),ok.sum()/area.sum(),*stats,sep=",")
```

```powershell
$env:PYTHONPATH = (Resolve-Path code).Path
python "$out/synthetic.py" @base | Set-Content "$out/synthetic_base.csv" -Encoding UTF8
```

- 每行独立看。coverage 是有效数除以区域总数。偏差、矢量 RMSE 和误匹配率均只在有效点计算，误匹配定义为欧氏误差 > 1 px。没有有效点即失败。
- 前四种无噪声平移要求每个种子覆盖率 ≥ 90%，各轴绝对偏差 ≤ 0.2 px，RMSE ≤ 0.5 px，误匹配率 ≤ 2%。若基准都过不了，先复核真值、图像方向和粒子密度，再回第二轮。记录失败值，不临时放宽门槛。
- 后两种考查大位移预测和抗噪性。按工况分别取三个种子的中位数。与同版本基准相比，覆盖率下降超过 5 个百分点、误匹配率上升超过 2 个百分点或 RMSE 增加超过 0.2 px，任一出现就暂不入选。
- 若大窗占优，再加剪切测试。把仿射矩阵第一行改为 `[1,0.04,5-0.04*384]`，第二行用 `[0,1,0]`。真值改为每个中心的 `5+0.04*(y[ok]-384)` 和 0。按同样方式比较误差，检查大窗口是否损失局部变化。均匀平移本身不能证明湍流细节保留良好。

## 第四轮 · 只让通过合成测试的参数进入真实图比较

先用 before 的总秒数除以 2 估算每组耗时。每种新网格先跑 0、24 两组计时，再补 8、16、32、40 组或直接重跑六组。机器负载尽量一致，同一时刻只跑一个配置。所有排行都用相同的六组。不要因某组图不好看而删组。

| 轮次 | 比较对象 | 保持不变的条件 |
|---|---|---|
| A 粗窗 | 128/64、256/128，斜杠表示窗宽/步长 | 精窗 64/32，预测阈值 1.3 |
| B 精窗 | 32/16、64/32、96/48、128/64 | 固定 A 的优胜粗窗和阈值。精窗必须小于粗窗。128/64 只和粗窗 256 下的 64/32 对比 |
| C 重叠 | 将优胜精窗步长从窗宽的 1/2 降到 1/4，再固定优胜精步长，单独对粗窗做同样比较 | 窗宽不变。重叠率 = 1 − 步长/窗宽。增加采样密度不会缩小询问窗 |
| D 预测 | 1.1、1.3、1.5 | 固定 C 的窗口和步长，评价时精测峰比参照线始终为 1.3 |
| E 复核 | 用另一档粗窗复测优胜精窗和预测阈值，跳过非法组合 | 检查前面逐轮筛选是否漏掉明显的组合效应 |

每轮保留基准和优胜配置，已有相同版本、参数、组号的结果可复用。以下以 A 轮为例，先看合成 CSV，过关再执行对应真实图命令。

```powershell
$a256 = @(256,128,64,32,1.3)
python "$out/synthetic.py" @a256 | Set-Content "$out/synthetic_A256.csv" -Encoding UTF8
Invoke-PivTrial A128 $base $train
Invoke-PivTrial A256 $a256 $train
python "$out/score.py" "$out/A128.npz" "$out/A256.npz"
```

**每轮怎么选**

1. 使用附录脚本，按组看计算成功率和“计算成功且峰比 ≥ 1.3”的比例。后者记为 Q，分母仍是所有 ROI 窗。Q 仅用于步骤二横向比较。两种阈值即使数值相同，作用也不同。预测阈值决定哪些粗点参与预测，Q 不回写任何掩膜。
2. 对每个候选计算六个逐组差值 Q候选 − Q当前，取中位数。优先选中位增益最大、至少 4 组改善且最差一组降幅不超过 5 个百分点的方案。增益不足 1 个百分点视为接近，先选合成 RMSE 较低者，差距小于 0.05 px 时优先较小精窗，再选耗时短者。若无明确收益，保留当前配置。
3. 网格变化时另做空间复核。用坐标交集取双方共有中心，在相同中心重算 Q 并记录点数。不要按行列下标直接相减。若交集稀少，再把 ROI 等分为 4×4 块，按各自中心统计每块 Q，查看增益是否只在局部。若两种比较结论相反，暂缓换参，查掩膜图和局部纹理。
4. 对最终候选与基准，在 0、24 组交换输入再算一次。对每个正向有效中心 x，在 x+d正 处双线性插值反向位移，仅当四邻均有效且未越界时使用。报告可比较点占正向有效点比例和 ‖d正+d反‖ 的中位数、P90。若支持率下降超过 5 个百分点或 P90 恶化超过 0.2 px，先看异常区，暂保留基准。正反一致也不能代替真值。
5. 固定唯一候选后，基准和候选各跑一次 `$hold`。要求 Q 差值中位数 ≥ 0、至少 4 组不下降且任一组降幅 ≤ 5 个百分点。失败就回退基准并记录原因。留出组用过后不能继续当作未见数据。若另起一轮调参，重新划分未使用的验证组。

**何时再扩展算法。** 当前命令只支持两级、Hann 加窗、去均值 FFT 互相关和三点抛物线。若大位移常失败，在本地用 measure_grid 无预测作单级对照，再试 256→128→64 三级。若边缘纹理被削弱，固定所有窗口对照矩形窗与 Hann。若亮度差异明显，再试按每个滞后重叠区能量归一化的互相关，检查零能量和小重叠区。每次只换一种算法，重新走合成和真实图验证。上述扩展需要另写本地实验代码，现有命令无对应开关。

## 第五轮 · 定稿与交接

将胜出配置按五个数写入 $winner。下面从 runs.csv 按实验名称读取，把 A128 换成实际选定名称。先跑留出组，判定通过后再执行全量命令。回退时令 `$winner = $base`。

```powershell
$row = Import-Csv "$out/runs.csv" | Where-Object name -eq 'A128'
if (!$row) { throw "未找到配置" }
$winner = $row.config -split '/'
Invoke-PivTrial hold_base $base $hold
Invoke-PivTrial hold_candidate $winner $hold
python "$out/score.py" "$out/hold_base.npz" "$out/hold_candidate.npz"
```

```powershell
Invoke-PivTrial piv_raw $winner (0..49)
python "$out/score.py" "$out/piv_raw.npz"
python code/check_interfaces.py --output-dir "$out/example_final"
git status -sb
```

- [ ] 核对 pair_ids 顺序 0–49，image_shape 为 (4096,5120)，x_px、y_px 为一维中心坐标，dx_px、dy_px、peak_ratio、valid_piv 均为 (50,ny,nx)。抽看 Q 最低、中间、最高三组的位移场与掩膜，确认有效零位移没有被误删。
- [ ] 给成员 B 准备 piv_raw.npz、配置、版本、命令和逐组表。若网格改变，提醒 B、C 重算下游掩膜和统计，旧网格结果不能混用。大文件留在本机。
- [ ] 为报告 5.1 节整理一张算法流程图、一张已知位移误差表、一张相同 ROI 的参数对比表、同组修正前后掩膜图。每行记录配置、组号、窗口数、计算成功率、Q、峰比分位数、合成 RMSE、每组秒数、取舍理由。用 C 确认的 mm/px 分别乘精窗宽度和步长得到物理尺寸。明确哪些验证支持精度，哪些只反映覆盖。
- [ ] 若原配置胜出，写清尝试过哪些参数、改进不足在哪里。不要为了展示提升改分母、用插值冒充实测或事后挑选图像对。

**何时暂停。** 若 valid_piv 正常而损失发生在 valid_peak、valid_nmt 或 valid_final，先把相同原始文件和异常组号交 B 定位，再由 C 统一统计。若要改 ROI、坐标或掩膜定义，先写下受影响字段、原因和新旧结果能否比较，暂停相关实验。三人确认定义后，依次更新接口测试、重跑步骤二、重算后处理、复核统计。单纯的物理尺度更新只影响物理解释，像素调试可继续。

## 附录 · 第一次跑完 before 就用的统计脚本

保存为 `local_artifacts/step2/score.py`。运行 `python "$out/score.py" "$out/before.npz"`。脚本在同目录生成同名 CSV，重跑会更新该表。比例为 0–1，峰比分位数只取计算成功点。最后一行为汇总，至少一次、两次覆盖率按网格位置统计，仅同样本数量时比较。

```python
import csv, sys
from pathlib import Path
import numpy as np

for path in map(Path, sys.argv[1:]):
    with np.load(path) as z:
        ids = z["pair_ids"]
        x,y = np.meshgrid(z["x_px"], z["y_px"])
        roi = (x>=1800)&(x<3304)&(y>=1300)&(y<3900)
        valid = z["valid_piv"]
        assert roi.any() and valid.dtype == bool and valid.shape == (len(ids), *x.shape)
        for key in ("dx_px","dy_px","peak_ratio"):
            a = z[key]
            assert a.shape == valid.shape and np.isfinite(a[valid]).all(), key
            assert np.isnan(a[~valid]).all(), key
        v = valid[:,roi]
        p = z["peak_ratio"][:,roi]
        q = v & (p>=1.3)
        rows = [["pair","N","valid","Q_count","valid_piv_fraction","Q","P10","P50","P90","cover1","cover2"]]
        for i,label in enumerate([*ids,"all"]):
            k = slice(None) if label=="all" else slice(i,i+1)
            m = v[k]
            peaks = p[k][m]
            pct = np.percentile(peaks,[10,50,90]) if peaks.size else [np.nan]*3
            count = m.sum(axis=0)
            rows.append([label,m.size,m.sum(),q[k].sum(),m.mean(),q[k].mean(),*pct,
                         (count>=1).mean(),(count>=2).mean()])
        with path.with_suffix(".csv").open("w",newline="",encoding="utf-8-sig") as f:
            csv.writer(f).writerows(rows)
        print(path.name,rows[-1])
```
