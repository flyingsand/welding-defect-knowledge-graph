from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "docs" / "two_key_welding_references_report.md"
PDF_PATH = ROOT / "output" / "pdf" / "two_key_welding_references_report.pdf"


class Flowchart(Flowable):
    def __init__(self, title, nodes, edges, colorset):
        super().__init__()
        self.title = title
        self.nodes = nodes
        self.edges = edges
        self.colorset = colorset
        self.width = 170 * mm
        self.height = 95 * mm

    def wrap(self, avail_width, avail_height):
        self.width = min(avail_width, 170 * mm)
        return self.width, self.height

    def _node_box(self, canvas, node):
        x, y, w, h, label = node
        fill, stroke = self.colorset
        canvas.setFillColor(fill)
        canvas.setStrokeColor(stroke)
        canvas.setLineWidth(1.1)
        canvas.roundRect(x, y, w, h, 5, fill=1, stroke=1)
        canvas.setFillColor(colors.HexColor("#202124"))
        canvas.setFont("CJKFont", 9)
        lines = label.split("\n")
        total = len(lines) * 11
        start = y + h / 2 + total / 2 - 8
        for idx, line in enumerate(lines):
            canvas.drawCentredString(x + w / 2, start - idx * 11, line)

    def _arrow(self, canvas, start, end):
        sx, sy = start
        ex, ey = end
        canvas.setStrokeColor(colors.HexColor("#5f6368"))
        canvas.setFillColor(colors.HexColor("#5f6368"))
        canvas.setLineWidth(1.0)
        canvas.line(sx, sy, ex, ey)
        dx = ex - sx
        dy = ey - sy
        if abs(dx) >= abs(dy):
            sign = 1 if dx >= 0 else -1
            points = [(ex, ey), (ex - sign * 6, ey + 3.2), (ex - sign * 6, ey - 3.2)]
        else:
            sign = 1 if dy >= 0 else -1
            points = [(ex, ey), (ex - 3.2, ey - sign * 6), (ex + 3.2, ey - sign * 6)]
        path = canvas.beginPath()
        path.moveTo(*points[0])
        path.lineTo(*points[1])
        path.lineTo(*points[2])
        path.close()
        canvas.drawPath(path, fill=1, stroke=0)

    def draw(self):
        canvas = self.canv
        canvas.saveState()
        canvas.setFont("CJKFont", 11)
        canvas.setFillColor(colors.HexColor("#1f2937"))
        canvas.drawString(0, self.height - 10, self.title)
        canvas.setStrokeColor(colors.HexColor("#dadce0"))
        canvas.roundRect(0, 0, self.width, self.height - 16, 8, fill=0, stroke=1)
        for start, end in self.edges:
            self._arrow(canvas, start, end)
        for node in self.nodes:
            self._node_box(canvas, node)
        canvas.restoreState()


def para(text, style):
    return Paragraph(text.replace("\n", "<br/>"), style)


def write_markdown():
    DOC_PATH.write_text(
        """# 两个重要焊接缺陷检测资料介绍

## 选择说明

本文从 `docs/welding_kg_report.md` 的“文献、书籍与标准资料整理”中选择两个代表性资料：ISO 6520-1 和 Stemmer 等 2024 年论文。前者解决“缺陷如何统一命名与分类”，后者回答“如何利用音频与视频做实时智能检测”。两者分别对应知识图谱建设中的知识标准层和智能检测层。

## 资料一：ISO 6520-1

ISO 6520-1 是焊接及相关工艺中金属材料几何缺欠分类的重要标准。它将焊接缺欠组织为相对稳定的分类体系，例如裂纹、孔穴、固体夹杂、未熔合或未焊透、形状与尺寸缺陷等。对于知识图谱项目而言，它最重要的价值不是给出某个模型算法，而是提供一套统一的缺陷词表和分类骨架。

在本项目中，ISO 6520-1 可用于规范 `WeldingDefect` 节点命名，并帮助建立缺陷层级关系。后续若接入 ISO 5817、AWS 标准或企业验收规则，还可以继续扩展 `QualityLevel`、`AcceptanceCriteria` 等节点，让图谱不仅知道“是什么缺陷”，还可以解释“属于哪类缺陷”和“严重程度如何判断”。

## 资料二：Unsupervised Welding Defect Detection Using Audio and Video

Stemmer 等在 2024 年发布的论文研究了机器人弧焊过程中的音频与视频无监督缺陷检测。论文只使用正常样本训练异常检测模型，再在测试阶段识别缺陷样本，这很符合工业现场缺陷样本少、标注成本高、缺陷类型变化多的现实条件。

论文分别构建音频模型、视频模型和后期融合模型。音频侧将焊接声音转换为频谱特征，再用自编码器学习正常声音模式；视频侧使用预训练 SlowFast 模型提取视频特征，再用自编码器建模正常过程；最后将两个模态的异常分数归一化并加权融合。结果显示，多模态融合 AUC 约为 0.9178，高于单独音频或单独视频。

对本项目来说，这篇论文直接支撑“图片 + 声音波形 + 电压电流波形”的多模态路线。图谱可以记录传感器、模态特征、异常分数、缺陷类别和模型证据之间的关系，为后续诊断解释和模型结果回写提供结构化基础。

## 综合启发

ISO 6520-1 适合作为缺陷知识的标准入口，Stemmer 等论文适合作为智能检测方法的技术入口。前者让图谱的缺陷分类更规范，后者让图谱能承接在线监测和多模态模型结果。二者结合后，本项目可以形成“标准分类 - 多模态样本 - 模型检测 - 解释链路”的建设路线。
""",
        encoding="utf-8",
    )


def build_pdf():
    registerFont(TTFont("CJKFont", "/System/Library/Fonts/STHeiti Light.ttc"))
    styles = getSampleStyleSheet()
    title = ParagraphStyle(
        "ChineseTitle",
        parent=styles["Title"],
        fontName="CJKFont",
        fontSize=21,
        leading=28,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#111827"),
        spaceAfter=12,
    )
    h1 = ParagraphStyle(
        "ChineseH1",
        parent=styles["Heading1"],
        fontName="CJKFont",
        fontSize=15,
        leading=21,
        textColor=colors.HexColor("#0f4c81"),
        spaceBefore=10,
        spaceAfter=6,
    )
    body = ParagraphStyle(
        "ChineseBody",
        parent=styles["BodyText"],
        fontName="CJKFont",
        fontSize=10.5,
        leading=16.5,
        alignment=TA_LEFT,
        firstLineIndent=18,
        textColor=colors.HexColor("#202124"),
        spaceAfter=6,
    )
    small = ParagraphStyle(
        "ChineseSmall",
        parent=body,
        fontSize=9.3,
        leading=13.5,
        firstLineIndent=0,
        textColor=colors.HexColor("#3c4043"),
    )
    source = ParagraphStyle(
        "Source",
        parent=small,
        textColor=colors.HexColor("#5f6368"),
        spaceBefore=3,
    )

    doc = SimpleDocTemplate(
        str(PDF_PATH),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=15 * mm,
        title="两个重要焊接缺陷检测资料介绍",
        author="Codex",
    )

    iso_nodes = [
        (12, 204, 78, 30, "ISO 6520-1\n几何缺欠分类"),
        (118, 204, 78, 30, "统一缺陷词表\n规范命名"),
        (224, 204, 78, 30, "缺陷层级\n裂纹/孔穴/夹杂"),
        (65, 122, 82, 32, "映射到图谱\nWeldingDefect"),
        (180, 122, 82, 32, "连接质量规则\nISO 5817/AWS"),
        (122, 40, 92, 34, "形成解释基础\n类别-特征-验收"),
    ]
    iso_edges = [
        ((90, 219), (118, 219)),
        ((196, 219), (224, 219)),
        ((263, 204), (221, 154)),
        ((157, 204), (123, 154)),
        ((106, 122), (150, 74)),
        ((221, 122), (186, 74)),
    ]

    stemmer_nodes = [
        (10, 204, 78, 30, "正常焊接样本\n训练数据"),
        (110, 204, 78, 30, "音频频谱\n自编码器"),
        (210, 204, 78, 30, "视频特征\nSlowFast+自编码器"),
        (58, 122, 82, 32, "异常分数\nAudio score"),
        (178, 122, 82, 32, "异常分数\nVideo score"),
        (118, 40, 92, 34, "后期融合\n缺陷风险判断"),
    ]
    stemmer_edges = [
        ((88, 219), (110, 219)),
        ((188, 219), (210, 219)),
        ((149, 204), (99, 154)),
        ((249, 204), (219, 154)),
        ((99, 122), (150, 74)),
        ((219, 122), (188, 74)),
    ]

    story = [
        para("两个重要焊接缺陷检测资料介绍", title),
        para("基于 docs/welding_kg_report.md 的文献与资料部分", small),
        Spacer(1, 4 * mm),
        para("选择说明", h1),
        para(
            "本文选择 ISO 6520-1 和 Stemmer 等 2024 年论文作为两个重点资料。前者解决缺陷如何统一命名与分类，后者回答如何利用音频与视频进行实时智能检测。二者分别对应知识图谱建设中的知识标准层和智能检测层。",
            body,
        ),
        para("资料一：ISO 6520-1", h1),
        para(
            "ISO 6520-1 是焊接及相关工艺中金属材料几何缺欠分类的重要标准。它将焊接缺欠组织为相对稳定的分类体系，例如裂纹、孔穴、固体夹杂、未熔合或未焊透、形状与尺寸缺陷等。它的核心价值在于提供统一的缺陷词表和分类骨架。",
            body,
        ),
        para(
            "在本项目中，ISO 6520-1 可用于规范 WeldingDefect 节点命名，并帮助建立缺陷层级关系。后续若接入 ISO 5817、AWS 标准或企业验收规则，还可以扩展 QualityLevel、AcceptanceCriteria 等节点，让图谱不仅知道是什么缺陷，也能解释属于哪类缺陷和严重程度如何判断。",
            body,
        ),
        Flowchart(
            "图 1：ISO 6520-1 对知识图谱的作用路径",
            iso_nodes,
            iso_edges,
            (colors.HexColor("#e8f0fe"), colors.HexColor("#5b8def")),
        ),
        para("资料来源：docs/welding_kg_report.md 第 7.1 节。", source),
        PageBreak(),
        para("资料二：Stemmer 等 2024 多模态无监督检测论文", h1),
        para(
            "Stemmer 等发布的 Unsupervised Welding Defect Detection Using Audio and Video 研究了机器人弧焊过程中的音频与视频无监督缺陷检测。论文只使用正常样本训练异常检测模型，再在测试阶段识别缺陷样本，这符合工业现场缺陷样本少、标注成本高、缺陷类型变化多的现实条件。",
            body,
        ),
        para(
            "论文分别构建音频模型、视频模型和后期融合模型。音频侧将焊接声音转换为频谱特征，再用自编码器学习正常声音模式；视频侧使用预训练 SlowFast 模型提取视频特征，再用自编码器建模正常过程；最后将两个模态的异常分数归一化并加权融合。",
            body,
        ),
        para(
            "实验结果显示，多模态融合 AUC 约为 0.9178，高于单独音频或单独视频。对本项目来说，这篇论文直接支撑图片、声音波形、电压电流波形的多模态路线。图谱可以记录传感器、模态特征、异常分数、缺陷类别和模型证据之间的关系，为后续诊断解释和模型结果回写提供结构化基础。",
            body,
        ),
        Flowchart(
            "图 2：音频与视频无监督检测流程",
            stemmer_nodes,
            stemmer_edges,
            (colors.HexColor("#e6f4ea"), colors.HexColor("#34a853")),
        ),
        para("资料来源：test_data/unsupervised_welding_defect_detection_summary.md。", source),
        Spacer(1, 4 * mm),
        para("综合启发", h1),
        para(
            "ISO 6520-1 适合作为缺陷知识的标准入口，Stemmer 等论文适合作为智能检测方法的技术入口。前者让图谱的缺陷分类更规范，后者让图谱能承接在线监测和多模态模型结果。二者结合后，本项目可以形成标准分类、多模态样本、模型检测和解释链路的建设路线。",
            body,
        ),
    ]

    def add_page_number(canvas, document):
        canvas.saveState()
        canvas.setFont("CJKFont", 8)
        canvas.setFillColor(colors.HexColor("#6b7280"))
        canvas.drawCentredString(A4[0] / 2, 9 * mm, f"{document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)


if __name__ == "__main__":
    write_markdown()
    build_pdf()
    print(DOC_PATH)
    print(PDF_PATH)
