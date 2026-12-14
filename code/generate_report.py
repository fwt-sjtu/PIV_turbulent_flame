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
TEMPLATE=ROOT/'2026年课程设计报告模板_授课老师郑聿韬.docx'
RESULTS=ROOT/'结果'
OUT=ROOT/'课程设计报告_PIV.docx'
cal=json.loads((RESULTS/'标定参数.json').read_text(encoding='utf-8'))
res=json.loads((RESULTS/'结果摘要.json').read_text(encoding='utf-8'))
K=cal['相机内参矩阵_px']; d=cal['畸变系数_k1_k2_p1_p2_k3']

content={
'2 粒子图像测速（PIV）系统的功能': [
'本系统以单台相机记录的双脉冲灰度图像为输入，通过棋盘格相机标定建立像素尺度，再对每组 A、B 图像进行窗口互相关。系统输出每个询问窗的亚像素位移、速度矢量、相关峰比和质量标记。',
'本次分析使用已去噪、亮度均一并预处理的 8-bit 实验图，不读取实验原始图像。100 张图按 (0,1)、(2,3)…(98,99) 配成 50 组。速度使用同组脉冲间隔 Δt=120 μs。曝光时间和帧率元数据不用于替代组内脉冲间隔。',
'系统同时生成标定参数、角点识别图、平均速度与 RMS 场、面内湍动能、湍流强度、矢量图、CSV 网格数据和可复现计算脚本。'],
'3 数据处理流程总体设计': [
'处理流程为：读取 11 张普通棋盘格图并检测 6×5 内角点，采用张正友法拟合相机内参和畸变；对外参标定帧检测内角点并由 4 mm 格距计算激光平面尺度；对实验图按双帧配对并裁剪有效区域；先以 128×128 窗粗测位移，再以 64×64 窗和 50% 重叠率精测残余位移；进行相关峰比检验、局部归一化中值检验、无效点填补及平滑；最后对 50 组速度场作时间统计。',
'图像坐标以左上角为原点，x 向右、y 向下。输出物理速度定义为 U 向右为正、V 向上为正，因此图像竖直位移换算到 V 时取负号。'],
'4 相机标定模块设计': [
'标定板为 6×5 个内角点，单格边长 4 mm。采用 OpenCV 的对称棋盘格检测接口并检查返回角点数为 30；完整检测图像参与标定。检测失败的 calib_007、calib_008、calib_011 未用于内参拟合。外参标定帧单独用于尺度计算。'],
'4.1棋盘格角点识别': [
'对每张 5120×4096 灰度标定图执行全分辨率角点检测。8 张普通标定图均检测到完整 30 个角点，并将角点叠加图保存于“结果”目录供人工核验。角点按行列顺序与世界坐标 (4i,4j,0) mm 对应。'],
'4.2 张正友相机标定': [
'将多姿态平面棋盘格角点对应关系输入 cv2.calibrateCamera，以重投影误差最小化同时估计内参和五参数畸变模型。内参矩阵为：',
f'fx={K[0][0]:.3f} px，fy={K[1][1]:.3f} px，主点 cx={K[0][2]:.3f} px、cy={K[1][2]:.3f} px。',
f'畸变系数按 (k1,k2,p1,p2,k3) 顺序为 ({d[0]:.6g}, {d[1]:.6g}, {d[2]:.6g}, {d[3]:.6g}, {d[4]:.6g})。全局 RMS 重投影误差为 {cal["全局重投影RMSE_px"]:.4f} px。单图误差见“结果/标定参数.json”。',
'标定误差受角点定位、棋盘格姿态覆盖范围和镜头模型影响。外参标定帧不参与内参拟合，避免其与标定姿态帧用途混淆。'],
'4.3激光平面分辨率换算': [
f'在外参标定帧中，对相邻角点间距用已知 4 mm 棋盘格边长换算，水平尺度中位数为 {cal["外参帧水平尺度_mm_px_中位数"]:.6f} mm/px，竖直尺度中位数为 {cal["外参帧垂直尺度_mm_px_中位数"]:.6f} mm/px，综合尺度取 {cal["外参帧尺度_mm_px_中位数"]:.6f} mm/px。两方向差异约 {abs(cal["外参帧水平尺度_mm_px_中位数"]-cal["外参帧垂直尺度_mm_px_中位数"])/cal["外参帧尺度_mm_px_中位数"]*100:.2f}%，本项目近似采用均匀尺度。',
'尺度误差主要来自外参帧角点定位、标定板与激光片光共面程度、相机视轴与激光平面夹角，以及均匀尺度近似。'],
'5 二维速度场求解模块设计': [
'实验图原始尺寸为 5120×4096 像素。根据约 18 mm 的有效流场宽度和外参帧尺度，选取 x=1800…3304 px、y=1300…3900 px 的矩形区域，物理宽度约 18.01 mm、高度约 31.13 mm。该范围依据火焰图像中粒子/纹理分布估计，顶部无明显有效纹理的区域予以裁除。裁剪边界及采用依据保存在结果摘要中。'],
'5.1	互相关测速模块设计': [
'每组图像首先以 128×128 像素窗、64 像素步长估计粗位移。将粗位移插值到 64×64 像素精测网格，并将第二帧询问窗按粗位移平移后计算残余位移。精测步长 32 像素，即 50% 重叠。窗内减去均值并乘 Hann 窗，随后用 FFT 互相关求峰值，采用峰值左右与上下三点抛物线拟合亚像素修正。互相关符号用已知合成平移进行验证。',
'总像素位移乘以 0.011972 mm/px 并除以 120 μs，换算为 m/s。使用组内时间间隔而非视频帧率对应的 1/36 s。'],
'5.2	后处理（去噪声）模块设计': [
'相关峰比定义为最高峰与排除主峰 11×11 邻域后的次高峰之比。峰比小于 1.3 的矢量标记为无效；随后对 U、V 分量分别计算 3×3 邻域中值和局部残差中值，归一化残差超过 2 的点剔除。50 组场采用时间中值与 MAD 进一步去除离群值。统计场以高斯滤波 σ=0.7 个网格点平滑，绘图缺测像素仅用最近邻补齐。'],
'5.3	有效区域裁剪分析': [
'裁剪仅在速度场求解阶段使用，不改变标定图或相关算法。所选范围横向宽度按尺度折算为 18.01 mm，符合指导书“约 18 mm”的范围要求。当前区域是基于图像纹理分布估计所得，非教师提供的精确边界，因此边缘矢量有效性应结合相关峰质量图判断。'],
'6 湍流统计与结果分析': [
'对通过峰比、空间中值及时间离群检验的速度矢量进行统计。最终平均场中约 97% 网格点至少有有效样本；单点有效样本比例的空间平均为 17.42%，说明部分局部相关峰不稳定，均值和湍流统计主要用于观察区域总体趋势。'],
'6.1	平均速度场与脉动速度': [
f'50 组有效样本的空间平均 U 为 {res["平均U_m_s"]:.3f} m/s，空间平均 V 为 {res["平均V_m_s"]:.3f} m/s（V 向上为正）。平均速度模的中位数为 {res["参考速度_m_s"]:.3f} m/s。矢量图表现为明显向上主流，方向与浮升火焰流动的预期一致。',
'瞬时脉动定义为瞬时速度减去时间平均速度。局部有效样本较少处的脉动统计不确定性较大，建议结合质量检查图和有效样本比例图解释局部分布。'],
'6.2	脉动强度（RMS）与湍流强度': [
f'区域平均水平和竖直脉动 RMS 分别为 {res["平均Urms_m_s"]:.3f} m/s、{res["平均Vrms_m_s"]:.3f} m/s。面内湍动能按 k=0.5(u_rms²+v_rms²) 计算，区域平均为 {res["平均湍动能_m2_s2"]:.3f} m²/s²。湍流强度以参考速度场中位数作为 Uref，定义 I=sqrt(u_rms²+v_rms²)/Uref，区域平均为 {res["平均湍流强度"]:.3f}。参考速度和时间间隔定义均列于结果摘要文件。'],
'8 总结及体会': [
'本设计完成了从棋盘格相机标定、双帧互相关、矢量后处理到湍流统计的完整流程，输出了标定参数、速度及统计场图像和可运行 Python 程序。尺度换算约为 0.011972 mm/px，重投影 RMS 为 0.7291 px。50 组双帧的主流方向为向上，区域平均速度约为 U=-0.154 m/s、V=2.347 m/s。',
'结果的主要限制来自相关峰质量：只有约 19.23% 的询问窗达到 1.3 峰比门限，时间空间联合筛选后网格点平均有效样本比例为 17.42%。这说明图像虽已预处理，但可稳定追踪的局部纹理有限，RMS、湍动能及湍流强度具有较大不确定性。报告保留了该质量信息，避免把低置信区域误读为精确测量。',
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
insert_figure_after('5.3\t有效区域裁剪分析','平均速度矢量图.png','图 2 平均速度矢量图，背景为 exp_000 有效区域')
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
