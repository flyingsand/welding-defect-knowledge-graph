// 焊接缺陷检测知识图谱 Demo 初始化脚本
// 可在 Neo4j Browser 中执行。重复执行会先清理 demo project 再重建。

MATCH (n {project_id: "welding-defect-demo"}) DETACH DELETE n;

CREATE
  (porosity:WeldingDefect {
    project_id: "welding-defect-demo",
    node_id: "defect_porosity",
    name: "气孔",
    description: "焊缝金属凝固过程中气体未及时逸出形成的孔洞类缺陷",
    severity: "中"
  }),
  (crack:WeldingDefect {
    project_id: "welding-defect-demo",
    node_id: "defect_crack",
    name: "裂纹",
    description: "焊缝或热影响区出现的线状开裂缺陷",
    severity: "高"
  }),
  (lack:WeldingDefect {
    project_id: "welding-defect-demo",
    node_id: "defect_lack_penetration",
    name: "未焊透",
    description: "接头根部未完全熔合或熔深不足",
    severity: "高"
  }),
  (slag:WeldingDefect {
    project_id: "welding-defect-demo",
    node_id: "defect_slag",
    name: "夹渣",
    description: "熔渣残留在焊缝金属内部形成的夹杂缺陷",
    severity: "中"
  }),
  (undercut:WeldingDefect {
    project_id: "welding-defect-demo",
    node_id: "defect_undercut",
    name: "咬边",
    description: "母材边缘被熔化后未被焊缝金属充分填充形成的沟槽",
    severity: "中"
  }),
  (burn:WeldingDefect {
    project_id: "welding-defect-demo",
    node_id: "defect_burn_through",
    name: "烧穿",
    description: "焊接热输入过大导致工件局部熔穿",
    severity: "高"
  }),
  (s001:Sample {
    project_id: "welding-defect-demo",
    node_id: "sample_001",
    name: "样本 S001-气孔",
    window_ms: 200,
    material: "低碳钢",
    joint_type: "搭接接头"
  }),
  (s002:Sample {
    project_id: "welding-defect-demo",
    node_id: "sample_002",
    name: "样本 S002-裂纹",
    window_ms: 200,
    material: "不锈钢",
    joint_type: "对接接头"
  }),
  (s003:Sample {
    project_id: "welding-defect-demo",
    node_id: "sample_003",
    name: "样本 S003-未焊透",
    window_ms: 200,
    material: "低合金钢",
    joint_type: "角接接头"
  }),
  (img001:DataType {
    project_id: "welding-defect-demo",
    node_id: "image_s001",
    name: "S001 焊点图片",
    modality: "image",
    path: "data/sample/images/S001_porosity.jpg",
    view: "焊点表面",
    feature: "局部圆形暗斑和孔洞边界"
  }),
  (img002:DataType {
    project_id: "welding-defect-demo",
    node_id: "image_s002",
    name: "S002 焊点图片",
    modality: "image",
    path: "data/sample/images/S002_crack.jpg",
    view: "焊缝表面",
    feature: "细长线状不连续区域"
  }),
  (voltage001:DataType {
    project_id: "welding-defect-demo",
    node_id: "voltage_s001",
    name: "S001 电压波形",
    modality: "voltage",
    path: "data/sample/signals/S001_voltage.csv",
    window_ms: 200,
    feature: "短时抬升后回落，伴随局部波动"
  }),
  (current001:DataType {
    project_id: "welding-defect-demo",
    node_id: "current_s001",
    name: "S001 电流波形",
    modality: "current",
    path: "data/sample/signals/S001_current.csv",
    window_ms: 200,
    feature: "电流瞬时跌落和恢复"
  }),
  (sound001:DataType {
    project_id: "welding-defect-demo",
    node_id: "sound_s001",
    name: "S001 声音波形",
    modality: "sound",
    path: "data/sample/signals/S001_sound.csv",
    window_ms: 200,
    feature: "高频能量突增"
  }),
  (methodImage:DetectionMethod {
    project_id: "welding-defect-demo",
    node_id: "method_image",
    name: "焊点图像检测",
    description: "基于表面图片识别孔洞、裂纹、边缘沟槽等视觉特征"
  }),
  (methodSignal:DetectionMethod {
    project_id: "welding-defect-demo",
    node_id: "method_signal",
    name: "电压电流时序分析",
    description: "分析 200ms 电压、电流窗口内的峰值、跌落和波动"
  }),
  (methodSound:DetectionMethod {
    project_id: "welding-defect-demo",
    node_id: "method_sound",
    name: "声音波形分析",
    description: "利用声学突变和频谱能量变化识别焊接过程异常"
  }),
  (methodFusion:DetectionMethod {
    project_id: "welding-defect-demo",
    node_id: "method_multimodal",
    name: "多模态融合检测",
    description: "融合图片、电压、电流、声音波形进行缺陷分类"
  }),
  (highCurrent:ProcessFactor {
    project_id: "welding-defect-demo",
    node_id: "factor_high_current",
    name: "焊接电流过大",
    type: "电参数",
    effect: "热输入增加"
  }),
  (lowCurrent:ProcessFactor {
    project_id: "welding-defect-demo",
    node_id: "factor_low_current",
    name: "焊接电流过小",
    type: "电参数",
    effect: "熔深不足"
  }),
  (fastSpeed:ProcessFactor {
    project_id: "welding-defect-demo",
    node_id: "factor_fast_speed",
    name: "焊接速度过快",
    type: "工艺参数",
    effect: "热输入不足"
  }),
  (poorGas:ProcessFactor {
    project_id: "welding-defect-demo",
    node_id: "factor_poor_gas",
    name: "保护气体不足",
    type: "保护条件",
    effect: "熔池保护变差"
  }),
  (dirtySurface:ProcessFactor {
    project_id: "welding-defect-demo",
    node_id: "factor_dirty_surface",
    name: "母材表面污染",
    type: "材料状态",
    effect: "水分、油污或氧化物进入熔池"
  }),
  (roundHole:Feature {
    project_id: "welding-defect-demo",
    node_id: "feature_round_hole",
    name: "圆形孔洞或暗斑",
    modality: "图像"
  }),
  (lineCrack:Feature {
    project_id: "welding-defect-demo",
    node_id: "feature_line_crack",
    name: "线状开裂纹理",
    modality: "图像"
  }),
  (voltageFluctuation:Feature {
    project_id: "welding-defect-demo",
    node_id: "feature_voltage_fluctuation",
    name: "电压短时异常波动",
    modality: "电压"
  }),
  (currentDrop:Feature {
    project_id: "welding-defect-demo",
    node_id: "feature_current_drop",
    name: "电流瞬时跌落",
    modality: "电流"
  }),
  (soundSpike:Feature {
    project_id: "welding-defect-demo",
    node_id: "feature_sound_spike",
    name: "声音高频能量突增",
    modality: "声音"
  }),
  (s001)-[:BELONGS_TO {project_id: "welding-defect-demo"}]->(porosity),
  (s002)-[:BELONGS_TO {project_id: "welding-defect-demo"}]->(crack),
  (s003)-[:BELONGS_TO {project_id: "welding-defect-demo"}]->(lack),
  (s001)-[:HAS_IMAGE {project_id: "welding-defect-demo"}]->(img001),
  (s002)-[:HAS_IMAGE {project_id: "welding-defect-demo"}]->(img002),
  (s001)-[:HAS_SIGNAL {project_id: "welding-defect-demo", signal_type: "voltage"}]->(voltage001),
  (s001)-[:HAS_SIGNAL {project_id: "welding-defect-demo", signal_type: "current"}]->(current001),
  (s001)-[:HAS_SIGNAL {project_id: "welding-defect-demo", signal_type: "sound"}]->(sound001),
  (roundHole)-[:SIGNALS_TO {project_id: "welding-defect-demo"}]->(porosity),
  (lineCrack)-[:SIGNALS_TO {project_id: "welding-defect-demo"}]->(crack),
  (voltage001)-[:SIGNALS_TO {project_id: "welding-defect-demo"}]->(voltageFluctuation),
  (current001)-[:SIGNALS_TO {project_id: "welding-defect-demo"}]->(currentDrop),
  (sound001)-[:SIGNALS_TO {project_id: "welding-defect-demo"}]->(soundSpike),
  (poorGas)-[:MAY_CAUSE {project_id: "welding-defect-demo", confidence: "medium"}]->(porosity),
  (dirtySurface)-[:MAY_CAUSE {project_id: "welding-defect-demo", confidence: "medium"}]->(porosity),
  (highCurrent)-[:MAY_CAUSE {project_id: "welding-defect-demo", confidence: "high"}]->(burn),
  (lowCurrent)-[:MAY_CAUSE {project_id: "welding-defect-demo", confidence: "high"}]->(lack),
  (fastSpeed)-[:MAY_CAUSE {project_id: "welding-defect-demo", confidence: "medium"}]->(lack),
  (fastSpeed)-[:MAY_CAUSE {project_id: "welding-defect-demo", confidence: "medium"}]->(undercut),
  (methodImage)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(porosity),
  (methodImage)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(crack),
  (methodImage)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(undercut),
  (methodSignal)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(voltageFluctuation),
  (methodSignal)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(currentDrop),
  (methodSound)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(soundSpike),
  (methodFusion)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(porosity),
  (methodFusion)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(crack),
  (methodFusion)-[:CAN_DETECT {project_id: "welding-defect-demo"}]->(lack),
  (methodFusion)-[:USES_MODALITY {project_id: "welding-defect-demo", note: "图片模态"}]->(img001),
  (methodFusion)-[:USES_MODALITY {project_id: "welding-defect-demo", note: "电压模态"}]->(voltage001),
  (methodFusion)-[:USES_MODALITY {project_id: "welding-defect-demo", note: "电流模态"}]->(current001),
  (methodFusion)-[:USES_MODALITY {project_id: "welding-defect-demo", note: "声音模态"}]->(sound001);
