"""
Welding defect demo schema and seed data.

The first project milestone needs a stable offline graph that can be shown
without relying on an LLM API key or a real welding dataset.
"""

DEMO_PROJECT_ID = "welding-defect-demo"
DEMO_PROJECT_NAME = "焊接缺陷检测知识图谱 Demo"

WELDING_SCHEMA_DEF = """实体类型：
- WeldingDefect：焊接缺陷类别，如气孔、裂纹、未焊透、夹渣、咬边、烧穿。
- Sample：一次焊接样本，关联缺陷类别和多模态数据。
- DataType：统一表示图片、电压、电流、声音等数据模态，通过 properties.modality 区分。
- Checker：读取 DataType 并执行图像处理、时序特征提取、阈值规则或分类判断的具体检测逻辑。
- DetectionMethod：仅表示不参与运行时的抽象方法类别；具体可执行检测逻辑必须使用 Checker。
- ProcessFactor：工艺因素，如电流、电压、焊接速度、保护气体、材料状态。
- Feature：缺陷表现或信号特征。

关系类型：
- BELONGS_TO：样本属于某类缺陷。
- HAS_IMAGE：样本包含图片数据。
- HAS_SIGNAL：样本包含电压、电流或声音波形。
- FEEDS_CHECKER：DataType 向 Checker 提供输入。
- SIGNALS_TO：特征或异常信号向下游缺陷风险传播，优先于 HAS_FEATURE。
- HAS_FEATURE：仅表示不参与运行时传播的静态特征归属。
- MAY_CAUSE：工艺因素可能导致某类缺陷。
- CAN_DETECT：仅表示抽象 DetectionMethod 可以检测某类缺陷的静态知识，不得连接具体 Feature。
- USES_MODALITY：抽象 DetectionMethod 使用某类数据模态。

抽取要求：
优先围绕焊接缺陷、成因因素、图像表现、波形异常、Checker 和多模态样本来抽取实体和关系。
凡是读取数据并产生 Feature 的具体检测或特征提取方法，必须生成 DataType -[FEEDS_CHECKER]-> Checker -[SIGNALS_TO]-> Feature。
关系类型请尽量使用上述英文大写关系名。"""

WELDING_DEMO_GRAPH = {
    "nodes": [
        {
            "id": "defect_porosity",
            "label": "WeldingDefect",
            "name": "气孔",
            "properties": {
                "description": "焊缝金属凝固过程中气体未及时逸出形成的孔洞类缺陷",
                "severity": "中",
            },
        },
        {
            "id": "defect_crack",
            "label": "WeldingDefect",
            "name": "裂纹",
            "properties": {
                "description": "焊缝或热影响区出现的线状开裂缺陷",
                "severity": "高",
            },
        },
        {
            "id": "defect_lack_penetration",
            "label": "WeldingDefect",
            "name": "未焊透",
            "properties": {
                "description": "接头根部未完全熔合或熔深不足",
                "severity": "高",
            },
        },
        {
            "id": "defect_slag",
            "label": "WeldingDefect",
            "name": "夹渣",
            "properties": {
                "description": "熔渣残留在焊缝金属内部形成的夹杂缺陷",
                "severity": "中",
            },
        },
        {
            "id": "defect_undercut",
            "label": "WeldingDefect",
            "name": "咬边",
            "properties": {
                "description": "母材边缘被熔化后未被焊缝金属充分填充形成的沟槽",
                "severity": "中",
            },
        },
        {
            "id": "defect_burn_through",
            "label": "WeldingDefect",
            "name": "烧穿",
            "properties": {
                "description": "焊接热输入过大导致工件局部熔穿",
                "severity": "高",
            },
        },
        {
            "id": "sample_001",
            "label": "Sample",
            "name": "样本 S001-气孔",
            "properties": {
                "window_ms": 200,
                "material": "低碳钢",
                "joint_type": "搭接接头",
            },
        },
        {
            "id": "sample_002",
            "label": "Sample",
            "name": "样本 S002-裂纹",
            "properties": {
                "window_ms": 200,
                "material": "不锈钢",
                "joint_type": "对接接头",
            },
        },
        {
            "id": "sample_003",
            "label": "Sample",
            "name": "样本 S003-未焊透",
            "properties": {
                "window_ms": 200,
                "material": "低合金钢",
                "joint_type": "角接接头",
            },
        },
        {
            "id": "image_s001",
            "label": "DataType",
            "name": "S001 焊点图片",
            "properties": {
                "modality": "image",
                "path": "data/sample/images/S001_porosity.jpg",
                "view": "焊点表面",
                "feature": "局部圆形暗斑和孔洞边界",
            },
        },
        {
            "id": "image_s002",
            "label": "DataType",
            "name": "S002 焊点图片",
            "properties": {
                "modality": "image",
                "path": "data/sample/images/S002_crack.jpg",
                "view": "焊缝表面",
                "feature": "细长线状不连续区域",
            },
        },
        {
            "id": "voltage_s001",
            "label": "DataType",
            "name": "S001 电压波形",
            "properties": {
                "modality": "voltage",
                "path": "data/sample/signals/S001_voltage.csv",
                "window_ms": 200,
                "feature": "短时抬升后回落，伴随局部波动",
            },
        },
        {
            "id": "current_s001",
            "label": "DataType",
            "name": "S001 电流波形",
            "properties": {
                "modality": "current",
                "path": "data/sample/signals/S001_current.csv",
                "window_ms": 200,
                "feature": "电流瞬时跌落和恢复",
            },
        },
        {
            "id": "sound_s001",
            "label": "DataType",
            "name": "S001 声音波形",
            "properties": {
                "modality": "sound",
                "path": "data/sample/signals/S001_sound.csv",
                "window_ms": 200,
                "feature": "高频能量突增",
            },
        },
        {
            "id": "method_image",
            "label": "DetectionMethod",
            "name": "焊点图像检测",
            "properties": {
                "description": "基于表面图片识别孔洞、裂纹、边缘沟槽等视觉特征",
                "stage": "可作为第一版视觉检测模块",
            },
        },
        {
            "id": "method_signal",
            "label": "DetectionMethod",
            "name": "电压电流时序分析",
            "properties": {
                "description": "分析 200ms 电压、电流窗口内的峰值、跌落和波动",
                "stage": "用于补充图像不可见的过程异常",
            },
        },
        {
            "id": "method_sound",
            "label": "DetectionMethod",
            "name": "声音波形分析",
            "properties": {
                "description": "利用声学突变和频谱能量变化识别焊接过程异常",
                "stage": "用于过程监测",
            },
        },
        {
            "id": "method_multimodal",
            "label": "DetectionMethod",
            "name": "多模态融合检测",
            "properties": {
                "description": "融合图片、电压、电流、声音波形进行缺陷分类",
                "stage": "后续模型训练方向",
            },
        },
        {
            "id": "factor_high_current",
            "label": "ProcessFactor",
            "name": "焊接电流过大",
            "properties": {"type": "电参数", "effect": "热输入增加"},
        },
        {
            "id": "factor_low_current",
            "label": "ProcessFactor",
            "name": "焊接电流过小",
            "properties": {"type": "电参数", "effect": "熔深不足"},
        },
        {
            "id": "factor_fast_speed",
            "label": "ProcessFactor",
            "name": "焊接速度过快",
            "properties": {"type": "工艺参数", "effect": "热输入不足"},
        },
        {
            "id": "factor_poor_gas",
            "label": "ProcessFactor",
            "name": "保护气体不足",
            "properties": {"type": "保护条件", "effect": "熔池保护变差"},
        },
        {
            "id": "factor_dirty_surface",
            "label": "ProcessFactor",
            "name": "母材表面污染",
            "properties": {"type": "材料状态", "effect": "水分、油污或氧化物进入熔池"},
        },
        {
            "id": "feature_round_hole",
            "label": "Feature",
            "name": "圆形孔洞或暗斑",
            "properties": {"modality": "图像"},
        },
        {
            "id": "feature_line_crack",
            "label": "Feature",
            "name": "线状开裂纹理",
            "properties": {"modality": "图像"},
        },
        {
            "id": "feature_voltage_fluctuation",
            "label": "Feature",
            "name": "电压短时异常波动",
            "properties": {"modality": "电压"},
        },
        {
            "id": "feature_current_drop",
            "label": "Feature",
            "name": "电流瞬时跌落",
            "properties": {"modality": "电流"},
        },
        {
            "id": "feature_sound_spike",
            "label": "Feature",
            "name": "声音高频能量突增",
            "properties": {"modality": "声音"},
        },
    ],
    "edges": [
        {"source": "sample_001", "target": "defect_porosity", "type": "BELONGS_TO", "properties": {}},
        {"source": "sample_002", "target": "defect_crack", "type": "BELONGS_TO", "properties": {}},
        {"source": "sample_003", "target": "defect_lack_penetration", "type": "BELONGS_TO", "properties": {}},
        {"source": "sample_001", "target": "image_s001", "type": "HAS_IMAGE", "properties": {}},
        {"source": "sample_002", "target": "image_s002", "type": "HAS_IMAGE", "properties": {}},
        {"source": "sample_001", "target": "voltage_s001", "type": "HAS_SIGNAL", "properties": {"signal_type": "voltage"}},
        {"source": "sample_001", "target": "current_s001", "type": "HAS_SIGNAL", "properties": {"signal_type": "current"}},
        {"source": "sample_001", "target": "sound_s001", "type": "HAS_SIGNAL", "properties": {"signal_type": "sound"}},
        {"source": "feature_round_hole", "target": "defect_porosity", "type": "SIGNALS_TO", "properties": {}},
        {"source": "feature_line_crack", "target": "defect_crack", "type": "SIGNALS_TO", "properties": {}},
        {"source": "voltage_s001", "target": "feature_voltage_fluctuation", "type": "SIGNALS_TO", "properties": {}},
        {"source": "current_s001", "target": "feature_current_drop", "type": "SIGNALS_TO", "properties": {}},
        {"source": "sound_s001", "target": "feature_sound_spike", "type": "SIGNALS_TO", "properties": {}},
        {"source": "factor_poor_gas", "target": "defect_porosity", "type": "MAY_CAUSE", "properties": {"confidence": "medium"}},
        {"source": "factor_dirty_surface", "target": "defect_porosity", "type": "MAY_CAUSE", "properties": {"confidence": "medium"}},
        {"source": "factor_high_current", "target": "defect_burn_through", "type": "MAY_CAUSE", "properties": {"confidence": "high"}},
        {"source": "factor_low_current", "target": "defect_lack_penetration", "type": "MAY_CAUSE", "properties": {"confidence": "high"}},
        {"source": "factor_fast_speed", "target": "defect_lack_penetration", "type": "MAY_CAUSE", "properties": {"confidence": "medium"}},
        {"source": "factor_fast_speed", "target": "defect_undercut", "type": "MAY_CAUSE", "properties": {"confidence": "medium"}},
        {"source": "method_image", "target": "defect_porosity", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_image", "target": "defect_crack", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_image", "target": "defect_undercut", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_signal", "target": "feature_voltage_fluctuation", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_signal", "target": "feature_current_drop", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_sound", "target": "feature_sound_spike", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_multimodal", "target": "defect_porosity", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_multimodal", "target": "defect_crack", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_multimodal", "target": "defect_lack_penetration", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_multimodal", "target": "image_s001", "type": "USES_MODALITY", "properties": {"note": "图片模态"}},
        {"source": "method_multimodal", "target": "voltage_s001", "type": "USES_MODALITY", "properties": {"note": "电压模态"}},
        {"source": "method_multimodal", "target": "current_s001", "type": "USES_MODALITY", "properties": {"note": "电流模态"}},
        {"source": "method_multimodal", "target": "sound_s001", "type": "USES_MODALITY", "properties": {"note": "声音模态"}},
    ],
}


WELDING_MERGE_DEMO_GRAPH = {
    "nodes": [
        {
            "id": "defect_porosity",
            "label": "WeldingDefect",
            "name": "气孔",
            "properties": {"description": "中文缺陷节点", "severity": "中"},
        },
        {
            "id": "porosity",
            "label": "WeldingDefect",
            "name": "porosity",
            "properties": {"description": "英文同义缺陷节点"},
        },
        {
            "id": "defect_porosity_alias",
            "label": "WeldingDefect",
            "name": "孔隙",
            "properties": {"description": "气孔的另一种中文叫法"},
        },
        {
            "id": "defect_burn_through",
            "label": "WeldingDefect",
            "name": "烧穿",
            "properties": {"severity": "高"},
        },
        {
            "id": "burnthrough",
            "label": "WeldingDefect",
            "name": "burnthrough",
            "properties": {"description": "英文同义缺陷节点"},
        },
        {
            "id": "sample_porosity",
            "label": "Sample",
            "name": "Porosity Sample",
            "properties": {"note": "样本节点不应合并到缺陷节点"},
        },
        {
            "id": "sample_s001",
            "label": "Sample",
            "name": "样本 S001-气孔",
            "properties": {"window_ms": 200},
        },
        {
            "id": "method_multimodal",
            "label": "DetectionMethod",
            "name": "多模态融合检测",
            "properties": {"description": "中文方法节点"},
        },
        {
            "id": "method_multi_modal_fusion",
            "label": "DetectionMethod",
            "name": "multi-modal fusion",
            "properties": {"description": "英文同义方法节点"},
        },
        {
            "id": "feature_auc",
            "label": "Feature",
            "name": "AUC",
            "properties": {"metric": "classification"},
        },
        {
            "id": "auc_metric",
            "label": "Feature",
            "name": "AUC指标",
            "properties": {"description": "同义指标节点"},
        },
        {
            "id": "feature_round_hole",
            "label": "Feature",
            "name": "圆形孔洞",
            "properties": {"modality": "图像"},
        },
        {
            "id": "image_porosity",
            "label": "DataType",
            "name": "气孔图像",
            "properties": {"modality": "image", "path": "data/demo/porosity.jpg"},
        },
        {
            "id": "sound_signal",
            "label": "DataType",
            "name": "声音信号",
            "properties": {"modality": "sound", "window_ms": 200},
        },
    ],
    "edges": [
        {"source": "sample_s001", "target": "defect_porosity", "type": "BELONGS_TO", "properties": {}},
        {"source": "sample_s001", "target": "porosity", "type": "BELONGS_TO", "properties": {}},
        {"source": "sample_s001", "target": "defect_porosity_alias", "type": "BELONGS_TO", "properties": {}},
        {"source": "sample_porosity", "target": "porosity", "type": "BELONGS_TO", "properties": {"note": "样本指向缺陷"}},
        {"source": "sample_s001", "target": "image_porosity", "type": "HAS_IMAGE", "properties": {}},
        {"source": "sample_s001", "target": "sound_signal", "type": "HAS_SIGNAL", "properties": {}},
        {"source": "porosity", "target": "feature_round_hole", "type": "HAS_FEATURE", "properties": {}},
        {"source": "defect_porosity", "target": "feature_round_hole", "type": "HAS_FEATURE", "properties": {}},
        {"source": "method_multimodal", "target": "defect_porosity", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_multi_modal_fusion", "target": "porosity", "type": "CAN_DETECT", "properties": {}},
        {"source": "method_multimodal", "target": "image_porosity", "type": "USES_MODALITY", "properties": {}},
        {"source": "method_multi_modal_fusion", "target": "sound_signal", "type": "USES_MODALITY", "properties": {}},
        {"source": "method_multimodal", "target": "feature_auc", "type": "HAS_FEATURE", "properties": {}},
        {"source": "method_multi_modal_fusion", "target": "auc_metric", "type": "HAS_FEATURE", "properties": {}},
        {"source": "burnthrough", "target": "feature_auc", "type": "HAS_FEATURE", "properties": {}},
        {"source": "defect_burn_through", "target": "auc_metric", "type": "HAS_FEATURE", "properties": {}},
    ],
}
