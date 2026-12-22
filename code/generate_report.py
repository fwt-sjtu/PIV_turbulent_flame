from pathlib import Path
import json
from docx import Document
from docx.shared import Inches, Pt
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image
import tempfile

ROOT=Path(__file__).resolve().parents[1]
import argparse
parser = argparse.ArgumentParser()
parser.add_argument('--template', type=Path, required=True)
parser.add_argument('--results', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
TEMPLATE, RESULTS, OUT = args.template, args.results, args.output
if TEMPLATE.resolve() == OUT.resolve():
    parser.error('输出不能覆盖模板')
OUT.parent.mkdir(parents=True, exist_ok=True)
cal=json.loads((RESULTS/'标定参数.json').read_text(encoding='utf-8'))
res=json.loads((RESULTS/'结果摘要.json').read_text(encoding='utf-8'))
if res.get('filter_policy') != 'peak_nmt':
    parser.error('请使用本版重新生成统计结果')
K=cal['相机内参矩阵_px']; d=cal['畸变系数_k1_k2_p1_p2_k3']

x0,y0,x1,y1=res["有效区域_px_xyxy"]
if res["pair_ids"] != list(range(50)):
    parser.error("正式报告需要完整的 50 组")
content={
'2 粒子图像测速（PIV）系统的功能': [
'本系统以单台相机记录的双脉冲灰度图像为输入，通过棋盘格相机标定建立像素尺度，再对每组 A、B 图像进行窗口互相关。系统输出每个询问窗的亚像素位移、速度矢量、相关峰比和质量标记。',
'本次分析使用已去噪、亮度均一并预处理的 8-bit 实验图，不读取实验原始图像。100 张图按 (0,1)、(2,3)…(98,99) 配成 50 组。速度使用同组脉冲间隔 Δt=120 μs。曝光时间和帧率元数据不用于替代组内脉冲间隔。',
'系统同时生成标定参数、角点识别图、平均速度与 RMS 场、面内湍动能、湍流强度、矢量图、CSV 网格数据和可复现计算脚本。'],
'3 数据处理流程总体设计': [
'整幅图像上进行粗测、窗口偏移与精测。经峰比和空间中值检验后，按询问窗中心选取统计区域。仅用有效实测矢量计算统计量。',
'图像坐标以左上角为原点，x 向右、y 向下。输出物理速度定义为 U 向右为正、V 向上为正，因此图像竖直位移换算到 V 时取负号。'],
'4 相机标定模块设计': [
'标定板有 6×5 个内角点，格距 4 mm。外参帧单独用于尺度计算。'],
'4.1棋盘格角点识别': [
f'普通标定图中有 {cal["成功标定图数"]} 张检测到完整的 30 个内角点。角点按行列顺序与世界坐标 (4i,4j,0) mm 对应。'],
'4.2 张正友相机标定': [
'将多姿态平面棋盘格角点对应关系输入 cv2.calibrateCamera，以重投影误差最小化同时估计内参和五参数畸变模型。内参矩阵为：',
f'fx={K[0][0]:.3f} px，fy={K[1][1]:.3f} px，主点 cx={K[0][2]:.3f} px、cy={K[1][2]:.3f} px。',
f'畸变系数按 (k1,k2,p1,p2,k3) 顺序为 ({d[0]:.6g}, {d[1]:.6g}, {d[2]:.6g}, {d[3]:.6g}, {d[4]:.6g})。全局 RMS 重投影误差为 {cal["全局重投影RMSE_px"]:.4f} px。单图误差见“结果/标定参数.json”。',
'标定误差受角点定位、棋盘格姿态覆盖范围和镜头模型影响。外参标定帧不参与内参拟合，避免其与标定姿态帧用途混淆。'],
'4.3激光平面分辨率换算': [
f'在外参标定帧中，对相邻角点间距用已知 4 mm 棋盘格边长换算，水平尺度中位数为 {cal["外参帧水平尺度_mm_px_中位数"]:.6f} mm/px，竖直尺度中位数为 {cal["外参帧垂直尺度_mm_px_中位数"]:.6f} mm/px，综合尺度取 {cal["外参帧尺度_mm_px_中位数"]:.6f} mm/px。两方向差异约 {abs(cal["外参帧水平尺度_mm_px_中位数"]-cal["外参帧垂直尺度_mm_px_中位数"])/cal["外参帧尺度_mm_px_中位数"]*100:.2f}%，本项目近似采用均匀尺度。',
'尺度误差主要来自外参帧角点定位、标定板与激光片光共面程度、相机视轴与激光平面夹角，以及均匀尺度近似。'],
'5 二维速度场求解模块设计': [
f'统计区域为 [{x0},{x1}) × [{y0},{y1}) px，宽 {res["有效区域宽度_mm"]:.2f} mm，高 {res["有效区域高度_mm"]:.2f} mm。'],
'5.1	互相关测速模块设计': [
f'粗窗及步长为 {res["coarse_window"]}/{res["coarse_step"]} px，粗测预测峰比下限 {res["predictor_peak_ratio"]}。对有效预测插值，平移第二帧窗口后用 {res["fine_window"]}/{res["fine_step"]} px 精测。两级均采用去均值、Hann 加窗、FFT 互相关与三点抛物线拟合。实际整数偏移加精测残差得到位移。',
f'位移乘以 {res["scale_mm_px"]:.8f} mm/px，再换算为米并除以组内间隔 {res["成对图像间隔_s"]*1e6:.0f} μs。'],
'5.2	后处理（去噪声）模块设计': [
f'排除主峰周围 11×11 邻域后寻找次峰。峰比门限 {res["峰比门限"]}，归一化中值门限 {res["归一化中值门限"]}，通过两项检验的实测矢量直接参与统计，保留间歇脉动。线性插值、最近邻回退及 σ={res["smooth_sigma_grid"]} 的高斯平滑仅用于显示。'],
'5.3	有效区域裁剪分析': [
'采用半开边界。扩展上部区域以保留有效测量，边缘低样本点结合有效样本图解释。'],
'6 湍流统计与结果分析': [
f'峰比检验后占比 {res["valid_peak_fraction"]:.3%}，最终实测比例 {res["valid_final_fraction"]:.3%}。至少两个有效样本的网格占比 {res["至少有两个有效样本的网格比例"]:.3%}。'],
'6.1	平均速度场与脉动速度': [
f'50 组有效样本的空间平均 U 为 {res["平均U_m_s"]:.3f} m/s，空间平均 V 为 {res["平均V_m_s"]:.3f} m/s（V 向上为正）。至少两次实测位置的平均竖直速度空间均值为 {res["参考速度_m_s"]:.3f} m/s。矢量图表现为明显向上主流，方向与浮升火焰流动的预期一致。',
'瞬时脉动定义为瞬时速度减去时间平均速度。局部有效样本较少处的脉动统计不确定性较大，建议结合质量检查图和有效样本比例图解释局部分布。'],
'6.2	脉动强度（RMS）与湍流强度': [
f'区域平均水平和竖直脉动 RMS 分别为 {res["平均Urms_m_s"]:.3f} m/s、{res["平均Vrms_m_s"]:.3f} m/s。面内湍动能按 k=0.5(u_rms²+v_rms²) 计算，区域平均为 {res["平均湍动能_m2_s2"]:.3f} m²/s²。以主流参考速度归一化，定义 Iu=u_rms/Uref，区域平均为 {res["平均湍流强度"]:.3f}。参考速度和时间间隔定义均列于结果摘要文件。'],
'8 总结及体会': [
f'本实验共处理 {res["双帧组数"]} 组双帧。平均速度与脉动场按逐点有效样本统计。',
'空间一致的误匹配仍可能影响脉动统计，局部缺测和尺度近似也会影响结果。建议结合阈值敏感性和有效样本数解释湍流指标。',
'标定和有效区域均依据现有图像数据完成。小组信息栏保持模板原样留空，待小组填写。']
}

# 兼容模板使用自定义段落样式，同时为新增正文保留模板字号、中文字体和段落格式。
def copy_run_appearance(source_run, target_run):
    if source_run is None:
        return
    target_run.bold=False
    target_run.italic=False
    target_run.underline=source_run.underline
    if source_run.font.name:
        target_run.font.name=source_run.font.name
    if source_run.font.size:
        target_run.font.size=source_run.font.size
    target_run._element.get_or_add_rPr().get_or_add_rFonts().set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia', source_run.font.name or '宋体')

def add_after(anchor, text=None, image=None, style=None):
    paragraph = Document_obj.add_paragraph(style=style or anchor.style)
    paragraph.paragraph_format.left_indent=anchor.paragraph_format.left_indent
    paragraph.paragraph_format.first_line_indent=anchor.paragraph_format.first_line_indent
    paragraph.paragraph_format.space_before=anchor.paragraph_format.space_before
    paragraph.paragraph_format.space_after=anchor.paragraph_format.space_after
    paragraph.paragraph_format.line_spacing=anchor.paragraph_format.line_spacing
    if text is not None:
        run=paragraph.add_run(text)
        copy_run_appearance(anchor.runs[0] if anchor.runs else None,run)
    if image:
        paragraph.alignment=WD_ALIGN_PARAGRAPH.CENTER
        
        image_path=Path(image)
        preview=Path(tempfile.gettempdir())/(image_path.stem+'_report.jpg')
        with Image.open(image_path) as source:
            source.thumbnail((1800, 1400))
            source.convert('RGB').save(preview,format='JPEG',quality=88,optimize=True)
        paragraph.add_run().add_picture(str(preview),width=Inches(6.0))
    anchor._p.addnext(paragraph._p)
    return paragraph

Document_obj=Document(TEMPLATE)
headings={p.text.strip():p for p in Document_obj.paragraphs if p.text.strip()}
for heading, paragraphs in content.items():
    if heading not in headings:
        raise ValueError(f'模板缺少章节标题：{heading}')
    heading_paragraph=headings[heading]
    placeholder=heading_paragraph._p.getnext()
    while placeholder is not None and not (placeholder.tag.endswith('}p') and ''.join(placeholder.itertext()).strip()):
        placeholder=placeholder.getnext()
    if placeholder is None:
        raise ValueError(f'章节缺少内容占位段：{heading}')
    from docx.text.paragraph import Paragraph as ParagraphType
    anchor=ParagraphType(placeholder,heading_paragraph._parent)
    source_run=anchor.runs[0] if anchor.runs else None
    anchor.text=paragraphs[0]
    if source_run is not None and anchor.runs:
        copy_run_appearance(source_run,anchor.runs[0])
        anchor.runs[0].bold=False
    for text in paragraphs[1:]:
        anchor=add_after(anchor,text=text)

# 在相关章节中嵌入代表性结果图及图注。
def insert_figure_after(heading, image_name, caption):
    h=headings[heading]
    anchor=h._p.getnext()
    while anchor is not None:
        text=''.join(anchor.itertext()).strip()
        if text.startswith('（') or not text:
            anchor=anchor.getnext(); continue
        # 章节内容已插入，按下一标题前最后一段定位。
        break
    # 从当前章标题沿文档结构行进到下一章标题，取章节内最后一个正文段。
    current=h._p
    next_heading=headings.get('7 小组成员分工') if heading.startswith('6.') else None
    if heading=='4.1棋盘格角点识别':
        next_heading=headings['4.2 张正友相机标定']
    elif heading=='5.3\t有效区域裁剪分析':
        next_heading=headings['6 湍流统计与结果分析']
    elif heading=='6.2\t脉动强度（RMS）与湍流强度':
        next_heading=headings['7 小组成员分工']
    if next_heading:
        node=current.getnext()
        last=None
        while node is not None and node is not next_heading._p:
            if node.tag.endswith('}p'):
                last=node
            node=node.getnext()
        if last is None:
            last=current
        parent=ParagraphType(last,Document_obj._body)
        figure=add_after(parent,image=RESULTS/image_name)
        cap=add_after(figure,text=caption)
        cap.alignment=WD_ALIGN_PARAGRAPH.CENTER

insert_figure_after('4.1棋盘格角点识别','外参帧角点识别.png','图 1 外参标定帧中的 30 个棋盘格内角点')
insert_figure_after('5.3\t有效区域裁剪分析','平均速度矢量图.png','图 2 平均速度矢量图，背景为平均速度模')
insert_figure_after('6.2\t脉动强度（RMS）与湍流强度','水平RMS.png','图 3 水平速度脉动 RMS 分布')
# 进阶任务结果与质量诊断图独立插入，图像和数值文件均一并交付。
sec6=headings['6 湍流统计与结果分析']
node=sec6._p.getnext(); last=None
while node is not None and node is not headings['7 小组成员分工']._p:
    if node.tag.endswith('}p'): last=node
    node=node.getnext()
if last is not None:
    anchor=ParagraphType(last,Document_obj._body)
    figure=add_after(anchor,image=RESULTS/'湍动能.png')
    cap=add_after(figure,text='图 4 面内湍动能分布')
    cap.alignment=WD_ALIGN_PARAGRAPH.CENTER
    figure=add_after(cap,image=RESULTS/'湍流强度.png')
    cap=add_after(figure,text='图 5 湍流强度分布')
    cap.alignment=WD_ALIGN_PARAGRAPH.CENTER

# 按用户要求，分组和组员栏保持模板留白。
for para in Document_obj.paragraphs:
    if para.text.strip()=='（各组自行填写内容）' and para._p.getprevious() is not None:
        previous=''.join(para._p.getprevious().itertext()).strip()
        if previous.startswith('7'):
            para.text=''

Document_obj.core_properties.title='基于计算机视觉的二维速度场粒子图像测速技术（PIV）课程设计报告'
Document_obj.core_properties.subject='测试原理与技术 2026 年课程设计'
Document_obj.save(OUT)
print(OUT)
