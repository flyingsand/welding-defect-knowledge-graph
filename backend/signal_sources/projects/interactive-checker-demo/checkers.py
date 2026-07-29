"""Project Checker adapters managed by the knowledge graph application."""

# >>> KG_ADAPTER:interactive-checker-demo:image_misalignment
from checker_runtime import checker

@checker('image_misalignment', outputs=['image.misalignment'], description='基于左右灰度差值检测焊偏。输入为灰度图像像素值数组，计算左半侧和右半侧灰度累加值的差值，若绝对值超过阈值（如20000）则输出严重度=差值/最大差值（0~1）。', signal_metadata={'image.misalignment': {'description_zh': '焊偏检测检查器输出信号：image.misalignment', 'business_meaning': '基于左右灰度差值检测焊偏。输入为灰度图像像素值数组，计算左半侧和右半侧灰度累加值的差值，若绝对值超过阈值（如20000）则输出严重度=差值/最大差值（0~1）。', 'typical_trigger': '待开发者按 implementation_spec 实现', 'severity_meaning': '实现后应返回 0~1，数值越大表示异常越严重'}})
def kg_adapter_image_misalignment(value, context):
    value = value
    raise NotImplementedError('待实现 Checker：基于左右灰度差值检测焊偏。输入为灰度图像像素值数组，计算左半侧和右半侧灰度累加值的差值，若绝对值超过阈值（如20000）则输出严重度=差值/最大差值（0~1）。')
# <<< KG_ADAPTER:interactive-checker-demo:image_misalignment
