# 焊接缺陷检测知识图谱项目启动报告

## 1. 项目背景

焊接质量直接影响结构件的可靠性和服役安全。传统焊接缺陷检测主要依赖人工经验、视觉检查、无损检测或单一传感器信号分析，存在知识分散、经验难复用、多源数据难统一表达等问题。

本项目拟构建焊接缺陷检测知识图谱，将缺陷类别、缺陷表现、工艺因素、检测方法以及多模态样本数据组织到统一图结构中，为后续缺陷诊断、数据管理、模型训练和可解释分析提供基础。

## 2. 当前数据条件

目前可用数据包括：

- 焊接故障或缺陷类别。
- 对应缺陷类别下的焊点图片。
- 焊接过程中 200ms 时间窗口内的电压波形。
- 焊接过程中 200ms 时间窗口内的电流波形。
- 焊接过程中 200ms 时间窗口内的声音波形。

第一阶段不直接训练模型，而是先用样例数据跑通知识图谱框架。

## 3. 常见焊接缺陷知识

常见缺陷可以先整理为以下类别：

- 气孔：熔池中的气体未及时逸出，凝固后形成孔洞，常与保护气体不足、母材污染、湿度较高有关。
- 裂纹：焊缝或热影响区出现线状开裂，通常危害较大，可能与冷却速度、残余应力、材料成分和热输入有关。
- 未焊透：接头根部未完全熔合，常与焊接电流过小、焊接速度过快、坡口设计不合理有关。
- 夹渣：熔渣残留在焊缝中，常与清渣不充分、焊接参数不合适有关。
- 咬边：焊趾附近母材被熔化后未被填充，常与电流过大、焊接速度过快或焊枪角度不合适有关。
- 烧穿：热输入过大导致工件局部熔穿，常与电流过大、材料过薄或停留时间过长有关。

## 4. 知识图谱设计

第一版图谱采用轻量 schema，重点覆盖“缺陷-样本-多模态数据-成因-检测方法”的主链路。

实体类型：

- `WeldingDefect`：焊接缺陷类别。
- `Sample`：一次焊接样本。
- `ImageData`：焊点图片或缺陷图片。
- `VoltageSignal`：200ms 电压波形。
- `CurrentSignal`：200ms 电流波形。
- `SoundSignal`：200ms 声音波形。
- `DetectionMethod`：缺陷检测方法。
- `ProcessFactor`：焊接工艺因素。
- `Feature`：图像或波形中的特征表现。

关系类型：

- `BELONGS_TO`：样本属于某类缺陷。
- `HAS_IMAGE`：样本包含图片数据。
- `HAS_SIGNAL`：样本包含电压、电流或声音波形。
- `HAS_FEATURE`：缺陷或数据具有某种特征。
- `MAY_CAUSE`：工艺因素可能导致某类缺陷。
- `CAN_DETECT`：检测方法可以识别某类缺陷或特征。
- `USES_MODALITY`：检测方法使用某类数据模态。

## 5. Demo 平台说明

当前 Demo 基于 Neo4j + Flask + Vue + ECharts：

- Neo4j 存储节点和关系。
- Flask 提供项目管理、图谱导入、文件上传和 AI 抽取接口。
- Vue 前端提供项目列表、图谱可视化、统计信息、节点详情和上传入口。
- 内置焊接缺陷样例图谱，不依赖 API Key，可以离线演示。

演示时可以回答：

- 某类缺陷可能由哪些工艺因素导致？
- 某个缺陷对应哪些图像或波形特征？
- 某个样本包含哪些模态数据？
- 哪些检测方法适合识别某类缺陷？

## 6. 后续工作计划

后续可以分阶段推进：

1. 完善焊接缺陷本体，补充更多缺陷类别、成因和检测知识。
2. 整理真实样本数据，将图片和 200ms 波形以路径和元数据形式接入图谱。
3. 对电压、电流和声音波形提取统计特征、频域特征和异常片段。
4. 训练图像模型、时序模型或多模态融合模型，并将模型预测结果写回图谱。
5. 增加图谱查询、缺陷诊断解释和报告生成能力。

第一阶段验收重点是：平台可启动、样例图谱可展示、知识结构清晰、报告能解释项目方向。

## 7. 文献、书籍与标准资料整理

本阶段的资料收集可以分为三条线：焊接缺陷基础知识、传统无损检测方法、智能检测与多模态学习方法。这些资料可以作为后续完善本体、设计实体关系和解释检测结果的依据。

### 7.1 标准与基础分类资料

1. ISO 6520-1：焊接及相关工艺中金属材料几何缺欠的分类。
   - 基本介绍：该标准用于规范熔化焊中常见几何缺欠的分类方式，是整理“缺陷类别”节点时的重要依据。
   - 对本项目的作用：可用于统一缺陷命名和层级，例如裂纹、气孔、固体夹杂、未熔合/未焊透、形状缺陷等。
   - 参考链接：[ISO 6520-1 相关介绍](https://en.wikipedia.org/wiki/Welding_defect)

2. ISO 5817：钢、镍、钛及其合金熔化焊接头缺欠质量等级。
   - 基本介绍：该标准关注焊接缺欠的验收等级，不只是说明“有什么缺陷”，还帮助判断缺陷是否超出质量要求。
   - 对本项目的作用：后续可以在知识图谱中增加 `AcceptanceCriteria` 或 `QualityLevel` 节点，用来表达缺陷严重程度和验收阈值。
   - 参考链接：[焊接缺陷与 ISO 5817 说明](https://en.wikipedia.org/wiki/Welding_defect)

3. AWS D1.1 / AWS B1.10 等 AWS 标准体系。
   - 基本介绍：美国焊接学会 AWS 发布了大量焊接工艺、检测和结构焊接规范，例如 AWS D1.1 面向钢结构焊接，AWS B1.10 面向焊缝无损检测指南。
   - 对本项目的作用：适合补充“检测方法”“验收标准”“焊接工艺文件”等知识节点。
   - 参考链接：[AWS 标准列表](https://en.wikipedia.org/wiki/List_of_welding_codes)

### 7.2 书籍与基础教材

1. American Welding Society, *Welding Handbook*。
   - 基本介绍：AWS 的焊接手册系列覆盖焊接科学、焊接工艺、材料与应用，是系统学习焊接基础知识的重要资料。
   - 对本项目的作用：适合用于补充焊接工艺参数、材料、接头形式、缺陷成因等基础知识。
   - 参考链接：[American Welding Society 简介](https://en.wikipedia.org/wiki/American_Welding_Society)

2. ASM International, *ASM Handbook, Volume 6: Welding, Brazing, and Soldering*。
   - 基本介绍：ASM Handbook 第 6 卷系统介绍焊接、钎焊、软钎焊工艺和材料相关知识，偏工程材料与工艺视角。
   - 对本项目的作用：适合支撑 `ProcessFactor`、`Material`、`JointType`、`WeldingProcess` 等实体扩展。
   - 参考链接：[ASM International](https://www.asminternational.org/)

3. John C. Lippold, *Welding Metallurgy and Weldability*。
   - 基本介绍：该书强调焊接冶金、材料焊接性、热影响区、裂纹机理等内容。
   - 对本项目的作用：适合解释裂纹、未熔合、热影响区问题等缺陷的材料机理。
   - 参考链接：[Welding Metallurgy and Weldability 出版信息](https://onlinelibrary.wiley.com/doi/book/10.1002/9781118960332)

4. Charles J. Hellier, *Handbook of Nondestructive Evaluation*。
   - 基本介绍：该书系统介绍无损检测方法，包括射线、超声、磁粉、渗透、涡流等。
   - 对本项目的作用：适合为 `DetectionMethod` 节点补充传统 NDT 方法和适用缺陷类型。
   - 参考链接：[Nondestructive testing 方法概览](https://en.wikipedia.org/wiki/Nondestructive_testing)

### 7.3 焊接检测与智能检测论文

1. Wang 等，*Intelligent welding system technologies: State-of-the-art review and perspectives*，Journal of Manufacturing Systems, 2020。
   - 基本介绍：该综述讨论智能焊接系统的研究现状和发展方向，包括传感、控制、监测和质量评价。
   - 对本项目的作用：说明焊接检测正在从单点检测走向智能化、系统化和在线监测。
   - 参考链接：[焊接检测综述条目](https://en.wikipedia.org/wiki/Welding_inspection)

2. Kah 等，*Real Time Non-Destructive Testing Methods of Welding*，Advanced Materials Research, 2014。
   - 基本介绍：该文关注焊接过程中的实时无损检测方法，强调在线监测对减少返工和及时发现缺陷的价值。
   - 对本项目的作用：支撑我们将 200ms 电压、电流、声音波形作为在线过程数据接入图谱。
   - 参考链接：[焊接实时检测相关介绍](https://en.wikipedia.org/wiki/Welding_inspection)

3. Yang 等，*Deep Learning Based Steel Pipe Weld Defect Detection*, 2021。
   - 基本介绍：该文将 YOLOv5 等目标检测方法用于钢管焊缝缺陷检测，并与 Faster R-CNN 等方法比较。
   - 对本项目的作用：适合支撑“图像检测”和“深度学习分类”两类检测方法节点。
   - 参考链接：[arXiv:2104.14907](https://arxiv.org/abs/2104.14907)

4. Liu 等，*LF-YOLO: A Lighter and Faster YOLO for Weld Defect Detection of X-ray Image*, 2021。
   - 基本介绍：该文针对 X 射线焊缝图像提出轻量快速的 YOLO 检测网络，关注工业场景中的速度和精度平衡。
   - 对本项目的作用：可作为后续“实时图像检测模型”方向的参考。
   - 参考链接：[arXiv:2110.15045](https://arxiv.org/abs/2110.15045)

5. Ferguson 等，*Detection and Segmentation of Manufacturing Defects with Convolutional Neural Networks and Transfer Learning*, 2018。
   - 基本介绍：该文用 CNN 和迁移学习进行制造缺陷检测与分割，并在 X 射线焊缝数据上进行了验证。
   - 对本项目的作用：说明缺陷检测不仅可以做分类，还可以进一步做定位和分割。
   - 参考链接：[arXiv:1808.02518](https://arxiv.org/abs/1808.02518)

6. Stemmer 等，*Unsupervised Welding Defect Detection Using Audio And Video*, 2024。
   - 基本介绍：该文用音频和视频进行无监督焊接缺陷检测，研究对象与本项目的“声音波形 + 图像”多模态数据非常接近。
   - 对本项目的作用：直接支撑后续多模态融合方向，尤其是声音信号在缺陷检测中的使用。
   - 参考链接：[arXiv:2409.02290](https://arxiv.org/abs/2409.02290)

7. Tesser 等，*Fractal analysis of weld defect patterns obtained by radiographic tests*, 2006。
   - 基本介绍：该文对射线检测得到的焊接缺陷图像进行分形特征分析，用于识别未熔合、未焊透、气孔等缺陷。
   - 对本项目的作用：可以作为传统特征工程方法的参考，与深度学习方法形成对比。
   - 参考链接：[arXiv:cond-mat/0612467](https://arxiv.org/abs/cond-mat/0612467)

8. Basha 与 Nambiar，*Advancing Welding Defect Detection in Maritime Operations via Adapt-WeldNet and Defect Detection Interpretability Analysis*, 2025。
   - 基本介绍：该文强调焊接缺陷检测中的可解释性，使用 Grad-CAM、LIME 等方法解释模型判断。
   - 对本项目的作用：后续知识图谱可以和可解释 AI 结合，用图谱解释“模型为什么判断为某种缺陷”。
   - 参考链接：[arXiv:2508.00381](https://arxiv.org/abs/2508.00381)

### 7.4 对知识图谱建设的启发

以上资料说明，本项目的知识图谱不应只保存“缺陷名称”，还应逐步扩展到以下知识：

- 缺陷分类体系：来自 ISO 6520-1、AWS 标准和焊接教材。
- 缺陷验收与严重程度：来自 ISO 5817、工程规范和质量等级标准。
- 缺陷成因：来自焊接冶金、工艺参数和材料状态知识。
- 检测方法：包括视觉检测、射线检测、超声检测、声音监测、电压电流时序分析和多模态融合。
- 模型证据：包括图像区域、波形异常片段、声音频谱特征和模型置信度。
- 可解释性：后续可以将模型输出、缺陷特征和标准知识连接起来，形成“样本-特征-缺陷-成因-检测依据”的解释链。
