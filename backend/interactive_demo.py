"""Offline graph and trusted checkers for the interactive signal demo."""

from checker_runtime import checker


INTERACTIVE_DEMO_PROJECT_ID = "interactive-checker-demo"
INTERACTIVE_DEMO_PROJECT_NAME = "多信号检查器交互 Demo"


@checker("voltage_range", outputs=["voltage.low", "voltage.high"], description="检测电压过高或过低", signal_metadata={
    "voltage.low": {"description_zh": "焊接电压低于下限", "business_meaning": "低电压、电弧偏短或电弧不稳定风险",
                    "typical_trigger": "电压值 < low_threshold（Demo 默认 18V）", "severity_meaning": "0~1，越接近 1 表示低于下限的幅度越大"},
    "voltage.high": {"description_zh": "焊接电压高于上限", "business_meaning": "高电压、热输入偏大或烧穿风险",
                     "typical_trigger": "电压值 > high_threshold（Demo 默认 28V）", "severity_meaning": "0~1，越接近 1 表示高于上限的幅度越大"},
})
def voltage_range(value, context):
    value = float(value)
    low = float(context.get("low_threshold", 18))
    high = float(context.get("high_threshold", 28))
    signals = []
    if value < low:
        signals.append({"key": "voltage.low", "value": value,
                        "severity": min(1, (low - value) / max(low * .25, 1)),
                        "message": f"电压 {value:g}V 低于 {low:g}V"})
    if value > high:
        signals.append({"key": "voltage.high", "value": value,
                        "severity": min(1, (value - high) / max(high * .25, 1)),
                        "message": f"电压 {value:g}V 高于 {high:g}V"})
    return signals


@checker("current_drop", outputs=["current.drop"], description="检测电流瞬时跌落", signal_metadata={
    "current.drop": {"description_zh": "焊接电流瞬时跌落超限", "business_meaning": "供电波动、电弧不稳定或热输入中断风险",
                     "typical_trigger": "电流跌落量 >= drop_threshold（Demo 默认 35A）", "severity_meaning": "0~1，越接近 1 表示跌落越严重"},
})
def current_drop(value, context):
    value = float(value)
    threshold = float(context.get("drop_threshold", 35))
    return [] if value < threshold else [{"key": "current.drop", "value": value,
        "severity": min(1, value / max(threshold * 2, 1)), "message": f"电流跌落 {value:g}A"}]


@checker("sound_energy", outputs=["sound.energy_spike"], description="检测声音能量突增", signal_metadata={
    "sound.energy_spike": {"description_zh": "焊接声学能量异常突增", "business_meaning": "电弧声异常、飞溅或燃烧稳定性下降",
                           "typical_trigger": "归一化声音能量 >= energy_threshold（Demo 默认 0.72）", "severity_meaning": "0~1，数值越高表示声学异常越强"},
})
def sound_energy(value, context):
    value = float(value)
    threshold = float(context.get("energy_threshold", .72))
    return [] if value < threshold else [{"key": "sound.energy_spike", "value": value,
        "severity": min(1, value), "message": f"声音能量异常 {value:g}"}]


@checker("image_confidence", outputs=["image.porosity"], description="检测图像气孔置信度", signal_metadata={
    "image.porosity": {"description_zh": "图像气孔识别置信度超限", "business_meaning": "视觉模型观测到气孔或孔洞外观特征",
                       "typical_trigger": "气孔置信度 >= confidence_threshold（Demo 默认 0.76）", "severity_meaning": "0~1，越接近 1 表示气孔判定置信度越高"},
})
def image_confidence(value, context):
    value = float(value)
    threshold = float(context.get("confidence_threshold", .76))
    return [] if value < threshold else [{"key": "image.porosity", "value": value,
        "severity": min(1, value), "message": f"图像气孔置信度 {value:.0%}"}]


INTERACTIVE_DEMO_GRAPH = {
    "nodes": [
        {"id": "data_voltage", "label": "DataType", "name": "电压数据", "properties":
            {"modality": "voltage", "input_field": "voltage.value", "value_type": "number", "unit": "V"}},
        {"id": "data_current", "label": "DataType", "name": "电流数据", "properties":
            {"modality": "current", "input_field": "current.drop", "value_type": "number", "unit": "A"}},
        {"id": "data_sound", "label": "DataType", "name": "声音能量数据", "properties":
            {"modality": "sound", "input_field": "sound.energy", "value_type": "number", "unit": "normalized"}},
        {"id": "data_image", "label": "DataType", "name": "图像置信度数据", "properties":
            {"modality": "image", "input_field": "image.porosity_confidence", "value_type": "number", "unit": "probability"}},
        {"id": "checker_voltage", "label": "Checker", "name": "电压范围检查器", "properties":
            {"checker_key": "voltage_range", "input_field": "voltage.value", "low_threshold": 18, "high_threshold": 28}},
        {"id": "checker_current", "label": "Checker", "name": "电流跌落检查器", "properties":
            {"checker_key": "current_drop", "input_field": "current.drop", "drop_threshold": 35}},
        {"id": "checker_sound", "label": "Checker", "name": "声音能量检查器", "properties":
            {"checker_key": "sound_energy", "input_field": "sound.energy", "energy_threshold": .72}},
        {"id": "checker_image", "label": "Checker", "name": "图像气孔检查器", "properties":
            {"checker_key": "image_confidence", "input_field": "image.porosity_confidence", "confidence_threshold": .76}},
        {"id": "anomaly_voltage_low", "label": "Anomaly", "name": "低电压异常", "properties": {"accepted_signals": ["voltage.low"]}},
        {"id": "anomaly_voltage_high", "label": "Anomaly", "name": "高电压异常", "properties": {"accepted_signals": ["voltage.high"]}},
        {"id": "feature_arc_unstable", "label": "Feature", "name": "电弧不稳定", "properties":
            {"accepted_signals": ["voltage.low", "current.drop", "sound.energy_spike"]}},
        {"id": "feature_heat_input", "label": "Feature", "name": "热输入过大", "properties": {"accepted_signals": ["voltage.high"]}},
        {"id": "defect_porosity_live", "label": "WeldingDefect", "name": "气孔风险", "properties":
            {"alarm_threshold": 2, "accepted_signals": ["voltage.low", "current.drop", "sound.energy_spike", "image.porosity"]}},
        {"id": "defect_burnthrough_live", "label": "WeldingDefect", "name": "烧穿风险", "properties":
            {"alarm_threshold": 2, "accepted_signals": ["voltage.high", "current.drop"]}},
    ],
    "edges": [
        {"source": "data_voltage", "target": "checker_voltage", "type": "FEEDS_CHECKER", "properties": {}},
        {"source": "data_current", "target": "checker_current", "type": "FEEDS_CHECKER", "properties": {}},
        {"source": "data_sound", "target": "checker_sound", "type": "FEEDS_CHECKER", "properties": {}},
        {"source": "data_image", "target": "checker_image", "type": "FEEDS_CHECKER", "properties": {}},
        {"source": "checker_voltage", "target": "anomaly_voltage_low", "type": "SIGNALS_TO", "properties": {}},
        {"source": "checker_voltage", "target": "anomaly_voltage_high", "type": "SIGNALS_TO", "properties": {}},
        {"source": "anomaly_voltage_low", "target": "feature_arc_unstable", "type": "SIGNALS_TO", "properties": {}},
        {"source": "anomaly_voltage_high", "target": "feature_heat_input", "type": "SIGNALS_TO", "properties": {}},
        {"source": "checker_current", "target": "feature_arc_unstable", "type": "SIGNALS_TO", "properties": {}},
        {"source": "checker_sound", "target": "feature_arc_unstable", "type": "SIGNALS_TO", "properties": {}},
        {"source": "feature_arc_unstable", "target": "defect_porosity_live", "type": "SIGNALS_TO", "properties": {}},
        {"source": "checker_image", "target": "defect_porosity_live", "type": "SIGNALS_TO", "properties": {}},
        {"source": "feature_heat_input", "target": "defect_burnthrough_live", "type": "SIGNALS_TO", "properties": {}},
        {"source": "checker_current", "target": "defect_burnthrough_live", "type": "SIGNALS_TO", "properties": {}},
    ],
}

INTERACTIVE_SAMPLES = [
    {"name": "正常工况", "input": {"voltage": {"value": 23}, "current": {"drop": 8}, "sound": {"energy": .35}, "image": {"porosity_confidence": .18}}},
    {"name": "低电压与电流异常", "input": {"voltage": {"value": 16.2}, "current": {"drop": 48}, "sound": {"energy": .45}, "image": {"porosity_confidence": .3}}},
    {"name": "多模态气孔风险", "input": {"voltage": {"value": 16.8}, "current": {"drop": 44}, "sound": {"energy": .91}, "image": {"porosity_confidence": .88}}},
    {"name": "高电压烧穿风险", "input": {"voltage": {"value": 31.5}, "current": {"drop": 51}, "sound": {"energy": .4}, "image": {"porosity_confidence": .2}}},
]
