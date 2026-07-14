// 示例查询 1：某类缺陷可能由哪些工艺因素导致？
MATCH (factor:ProcessFactor)-[r:MAY_CAUSE]->(defect:WeldingDefect {name: "气孔"})
WHERE factor.project_id = "welding-defect-demo"
RETURN defect.name AS 缺陷, factor.name AS 可能成因, factor.effect AS 影响, r.confidence AS 置信度;

// 示例查询 2：某个样本包含哪些多模态数据？
MATCH (sample:Sample {name: "样本 S001-气孔"})-[r:HAS_IMAGE|HAS_SIGNAL]->(data)
WHERE sample.project_id = "welding-defect-demo"
RETURN sample.name AS 样本, type(r) AS 关系, labels(data)[0] AS 数据类型, data.name AS 数据名称, data.path AS 文件路径, data.feature AS 特征;

// 示例查询 3：某类缺陷有哪些特征？
MATCH (defect:WeldingDefect {name: "气孔"})-[:HAS_FEATURE]->(feature:Feature)
WHERE defect.project_id = "welding-defect-demo"
RETURN defect.name AS 缺陷, feature.name AS 特征, feature.modality AS 模态;

// 示例查询 4：哪些检测方法可以检测裂纹？
MATCH (method:DetectionMethod)-[:CAN_DETECT]->(defect:WeldingDefect {name: "裂纹"})
WHERE method.project_id = "welding-defect-demo"
RETURN defect.name AS 缺陷, method.name AS 检测方法, method.description AS 方法说明;

// 示例查询 5：多模态融合方法使用了哪些数据？
MATCH (method:DetectionMethod {name: "多模态融合检测"})-[r:USES_MODALITY]->(data)
WHERE method.project_id = "welding-defect-demo"
RETURN method.name AS 方法, r.note AS 模态, labels(data)[0] AS 数据类型, data.name AS 数据名称;

// 示例查询 6：返回完整 demo 图谱。
MATCH p=(n {project_id: "welding-defect-demo"})-[r]->(m {project_id: "welding-defect-demo"})
RETURN p
LIMIT 80;
