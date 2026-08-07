import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const outputDir = "outputs/interactive_checker_node_names";
const outputPath = `${outputDir}/多信号检查器交互Demo_节点名称分类表.xlsx`;

const rows = [
  ["Anomaly", "异常", "低电压异常", "anomaly_voltage_low"],
  ["Anomaly", "异常", "高电压异常", "anomaly_voltage_high"],
  ["Checker", "检查器", "图像气孔检查器", "checker_image"],
  ["Checker", "检查器", "声音能量检查器", "checker_sound"],
  ["Checker", "检查器", "焊偏检测检查器", "node_7cc60ea5-f6fc-4de9-9737-9521c447c3c5"],
  ["Checker", "检查器", "电压范围检查器", "checker_voltage"],
  ["Checker", "检查器", "电流跌落检查器", "checker_current"],
  ["DataType", "数据类型", "图像置信度数据", "data_image"],
  ["DataType", "数据类型", "声音能量数据", "data_sound"],
  ["DataType", "数据类型", "灰度图像数据", "node_5baeb731-c2d2-42cc-94f7-4d6924048f17"],
  ["DataType", "数据类型", "电压数据", "data_voltage"],
  ["DataType", "数据类型", "电流数据", "data_current"],
  ["Feature", "特征", "图像气孔置信度超限", "node_944de967-7662-4844-8012-25fe32ce55b8"],
  ["Feature", "特征", "图像焊偏特征", "node_50bfb16c-7f55-4ff1-b891-3bec0ee77087"],
  ["Feature", "特征", "热输入过大", "feature_heat_input"],
  ["Feature", "特征", "焊接声学能量异常突增", "node_86df92c0-fa1d-4639-a703-927e83d18a31"],
  ["Feature", "特征", "焊接电压过低", "node_91501046-1a27-46ff-9add-0b77a1c9f622"],
  ["Feature", "特征", "焊接电压过高", "node_88b9f395-76f3-4e15-8ce7-0b160f232051"],
  ["Feature", "特征", "焊接电流瞬时跌落", "node_54cca4dd-4017-406a-bd4e-83b9f6ab3472"],
  ["Feature", "特征", "电弧不稳定", "feature_arc_unstable"],
  ["ProcessFactor", "工艺因素", "保护气体", "node_184af9f6-9a02-4e25-894e-b4d355b4b5c8"],
  ["ProcessFactor", "工艺因素", "保护气体流量不合适", "node_260ddadc-a108-4cb2-acf7-2935b2a3fa2f"],
  ["ProcessFactor", "工艺因素", "保护气体纯度不够", "node_2be02efe-e4fc-4f37-9282-4faf49e82185"],
  ["ProcessFactor", "工艺因素", "坡口角度过小", "node_2da6bb77-6e99-4795-9bf4-be7370e33f87"],
  ["ProcessFactor", "工艺因素", "接头设计", "node_790bb916-ee28-4216-91dd-6c0e60a9a710"],
  ["ProcessFactor", "工艺因素", "热输入量不足", "node_9f8105ec-baf9-496e-b664-0b6e6f8b5cd5"],
  ["ProcessFactor", "工艺因素", "热输入量过大", "node_e001d332-aed0-466e-b956-fc0816078a22"],
  ["ProcessFactor", "工艺因素", "焊丝伸出长度", "node_4949e257-ae84-4275-80a4-a334f4cb9730"],
  ["ProcessFactor", "工艺因素", "焊丝伸出长度过大", "node_3e5b2666-8f35-4517-8977-6c756a2e994a"],
  ["ProcessFactor", "工艺因素", "焊前清理", "node_b0081671-e45e-4282-af02-f69f5ba2e5bc"],
  ["ProcessFactor", "工艺因素", "焊前清理不彻底", "node_fb9f2a77-dc54-474d-91a8-3b9d9532af3a"],
  ["ProcessFactor", "工艺因素", "焊接电压", "node_ad214633-bdc5-4154-9ac4-5601878e960d"],
  ["ProcessFactor", "工艺因素", "焊接电压过高", "node_f974d1d5-6c17-4077-89f5-e9728cd7be38"],
  ["ProcessFactor", "工艺因素", "焊接电流", "node_5564cde7-dafc-448a-9903-4df9a46cdfc9"],
  ["ProcessFactor", "工艺因素", "焊接电流过大", "node_9dd6f8a7-3c39-45a7-b4c0-f68b3e350237"],
  ["ProcessFactor", "工艺因素", "焊接速度", "node_1b9b6716-6835-49a3-8451-47adb2912a0c"],
  ["ProcessFactor", "工艺因素", "焊接速度过快", "node_9220bc2d-9928-4e47-9401-4c9f6d83101d"],
  ["ProcessFactor", "工艺因素", "焊接速度过慢", "node_24f1ffd8-402f-4df3-ab56-1b28cf93380e"],
  ["ProcessFactor", "工艺因素", "焊枪角度", "node_8881aed4-d825-48fe-a9c9-3e1e18b78a1f"],
  ["ProcessFactor", "工艺因素", "焊枪角度不当", "node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9"],
  ["ProcessFactor", "工艺因素", "环境温度", "node_ce24bc74-9910-40ab-8829-02b1682d062b"],
  ["ProcessFactor", "工艺因素", "环境温度过低", "node_309ed28d-5d77-421a-b531-c2fc121cf4f7"],
  ["ProcessFactor", "工艺因素", "组对间隙过大", "node_f4d35263-0fa1-49e6-8d4d-48c74bbfd43d"],
  ["ProcessFactor", "工艺因素", "设备状态", "node_f9fa3019-aafe-404c-8dbc-ce3f9ccc21c5"],
  ["ProcessFactor", "工艺因素", "钝边尺寸过小", "node_1923a764-409d-4bf5-bb9a-a91f2699c9a0"],
  ["ProcessFactor", "工艺因素", "风速超标", "node_2954bbe0-0785-43a8-83ed-f2fed918b8b0"],
  ["WeldingDefect", "焊接缺陷", "卡丝", "node_9bff5590-2415-4984-9c89-ebf50b958300"],
  ["WeldingDefect", "焊接缺陷", "咬边", "node_e3c2af09-9a2e-47b9-a6f3-fe9582bf70a5"],
  ["WeldingDefect", "焊接缺陷", "夹渣", "node_6ecf6c25-05c0-4abb-9fe0-e18581d5ee7a"],
  ["WeldingDefect", "焊接缺陷", "成形不好", "node_18bedebe-145b-4f1c-b63d-faa73d73c6a2"],
  ["WeldingDefect", "焊接缺陷", "未焊透", "node_e1e10979-cddd-4a84-b739-17b22b1a0676"],
  ["WeldingDefect", "焊接缺陷", "未熔合", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["WeldingDefect", "焊接缺陷", "气孔", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["WeldingDefect", "焊接缺陷", "烧穿", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["WeldingDefect", "焊接缺陷", "热裂纹", "node_0e644586-9f19-4e86-af8e-a3a844b8e87a"],
  ["WeldingDefect", "焊接缺陷", "焊偏", "node_ce738a23-5a66-4e2a-98c9-e8edb913ac6d"],
  ["WeldingDefect", "焊接缺陷", "焊瘤", "node_4a719457-4fd5-4570-bb74-33f4fc247b31"],
];

const categories = [
  ["异常", "Anomaly"],
  ["检查器", "Checker"],
  ["数据类型", "DataType"],
  ["特征", "Feature"],
  ["工艺因素", "ProcessFactor"],
  ["焊接缺陷", "WeldingDefect"],
];

// 关系取自运行中的 Neo4j 项目 interactive-checker-demo。
// 已按用户要求排除“气孔风险”和“烧穿风险”节点及相关关系。
const relations = [
  ["anomaly_voltage_low", "SIGNALS_TO", "信号传递至", "feature_arc_unstable"],
  ["anomaly_voltage_high", "SIGNALS_TO", "信号传递至", "feature_heat_input"],
  ["checker_image", "SIGNALS_TO", "信号传递至", "node_944de967-7662-4844-8012-25fe32ce55b8"],
  ["checker_sound", "SIGNALS_TO", "信号传递至", "node_86df92c0-fa1d-4639-a703-927e83d18a31"],
  ["checker_sound", "SIGNALS_TO", "信号传递至", "feature_arc_unstable"],
  ["node_7cc60ea5-f6fc-4de9-9737-9521c447c3c5", "SIGNALS_TO", "信号传递至", "node_50bfb16c-7f55-4ff1-b891-3bec0ee77087"],
  ["checker_voltage", "SIGNALS_TO", "信号传递至", "anomaly_voltage_low"],
  ["checker_voltage", "SIGNALS_TO", "信号传递至", "node_91501046-1a27-46ff-9add-0b77a1c9f622"],
  ["checker_voltage", "SIGNALS_TO", "信号传递至", "node_88b9f395-76f3-4e15-8ce7-0b160f232051"],
  ["checker_voltage", "SIGNALS_TO", "信号传递至", "anomaly_voltage_high"],
  ["checker_current", "SIGNALS_TO", "信号传递至", "node_54cca4dd-4017-406a-bd4e-83b9f6ab3472"],
  ["checker_current", "SIGNALS_TO", "信号传递至", "feature_arc_unstable"],
  ["data_image", "FEEDS_CHECKER", "输入至检查器", "checker_image"],
  ["data_sound", "FEEDS_CHECKER", "输入至检查器", "checker_sound"],
  ["node_5baeb731-c2d2-42cc-94f7-4d6924048f17", "FEEDS_CHECKER", "输入至检查器", "node_7cc60ea5-f6fc-4de9-9737-9521c447c3c5"],
  ["data_voltage", "FEEDS_CHECKER", "输入至检查器", "checker_voltage"],
  ["data_current", "FEEDS_CHECKER", "输入至检查器", "checker_current"],
  ["node_944de967-7662-4844-8012-25fe32ce55b8", "SIGNALS_TO", "信号传递至", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_50bfb16c-7f55-4ff1-b891-3bec0ee77087", "SIGNALS_TO", "信号传递至", "node_ce738a23-5a66-4e2a-98c9-e8edb913ac6d"],
  ["node_88b9f395-76f3-4e15-8ce7-0b160f232051", "SIGNALS_TO", "信号传递至", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_260ddadc-a108-4cb2-acf7-2935b2a3fa2f", "MAY_CAUSE", "可能导致", "node_18bedebe-145b-4f1c-b63d-faa73d73c6a2"],
  ["node_260ddadc-a108-4cb2-acf7-2935b2a3fa2f", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_2be02efe-e4fc-4f37-9282-4faf49e82185", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_2da6bb77-6e99-4795-9bf4-be7370e33f87", "MAY_CAUSE", "可能导致", "node_e1e10979-cddd-4a84-b739-17b22b1a0676"],
  ["node_790bb916-ee28-4216-91dd-6c0e60a9a710", "MAY_CAUSE", "可能导致", "node_ce738a23-5a66-4e2a-98c9-e8edb913ac6d"],
  ["node_9f8105ec-baf9-496e-b664-0b6e6f8b5cd5", "MAY_CAUSE", "可能导致", "node_e1e10979-cddd-4a84-b739-17b22b1a0676"],
  ["node_9f8105ec-baf9-496e-b664-0b6e6f8b5cd5", "MAY_CAUSE", "可能导致", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["node_e001d332-aed0-466e-b956-fc0816078a22", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_e001d332-aed0-466e-b956-fc0816078a22", "MAY_CAUSE", "可能导致", "node_0e644586-9f19-4e86-af8e-a3a844b8e87a"],
  ["node_3e5b2666-8f35-4517-8977-6c756a2e994a", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_3e5b2666-8f35-4517-8977-6c756a2e994a", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_b0081671-e45e-4282-af02-f69f5ba2e5bc", "MAY_CAUSE", "可能导致", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["node_fb9f2a77-dc54-474d-91a8-3b9d9532af3a", "MAY_CAUSE", "可能导致", "node_6ecf6c25-05c0-4abb-9fe0-e18581d5ee7a"],
  ["node_fb9f2a77-dc54-474d-91a8-3b9d9532af3a", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_fb9f2a77-dc54-474d-91a8-3b9d9532af3a", "MAY_CAUSE", "可能导致", "node_0e644586-9f19-4e86-af8e-a3a844b8e87a"],
  ["node_f974d1d5-6c17-4077-89f5-e9728cd7be38", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_f974d1d5-6c17-4077-89f5-e9728cd7be38", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_9dd6f8a7-3c39-45a7-b4c0-f68b3e350237", "MAY_CAUSE", "可能导致", "node_e3c2af09-9a2e-47b9-a6f3-fe9582bf70a5"],
  ["node_9dd6f8a7-3c39-45a7-b4c0-f68b3e350237", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_9220bc2d-9928-4e47-9401-4c9f6d83101d", "MAY_CAUSE", "可能导致", "node_e3c2af09-9a2e-47b9-a6f3-fe9582bf70a5"],
  ["node_9220bc2d-9928-4e47-9401-4c9f6d83101d", "MAY_CAUSE", "可能导致", "node_6ecf6c25-05c0-4abb-9fe0-e18581d5ee7a"],
  ["node_9220bc2d-9928-4e47-9401-4c9f6d83101d", "MAY_CAUSE", "可能导致", "node_e1e10979-cddd-4a84-b739-17b22b1a0676"],
  ["node_9220bc2d-9928-4e47-9401-4c9f6d83101d", "MAY_CAUSE", "可能导致", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["node_9220bc2d-9928-4e47-9401-4c9f6d83101d", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
  ["node_24f1ffd8-402f-4df3-ab56-1b28cf93380e", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_24f1ffd8-402f-4df3-ab56-1b28cf93380e", "MAY_CAUSE", "可能导致", "node_4a719457-4fd5-4570-bb74-33f4fc247b31"],
  ["node_8881aed4-d825-48fe-a9c9-3e1e18b78a1f", "MAY_CAUSE", "可能导致", "node_ce738a23-5a66-4e2a-98c9-e8edb913ac6d"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_e3c2af09-9a2e-47b9-a6f3-fe9582bf70a5"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_6ecf6c25-05c0-4abb-9fe0-e18581d5ee7a"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_18bedebe-145b-4f1c-b63d-faa73d73c6a2"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_e1e10979-cddd-4a84-b739-17b22b1a0676"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_d6d1b1cf-4aa5-448a-b271-40e0bc170fa9", "MAY_CAUSE", "可能导致", "node_4a719457-4fd5-4570-bb74-33f4fc247b31"],
  ["node_ce24bc74-9910-40ab-8829-02b1682d062b", "MAY_CAUSE", "可能导致", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["node_309ed28d-5d77-421a-b531-c2fc121cf4f7", "MAY_CAUSE", "可能导致", "node_18bedebe-145b-4f1c-b63d-faa73d73c6a2"],
  ["node_309ed28d-5d77-421a-b531-c2fc121cf4f7", "MAY_CAUSE", "可能导致", "node_20d8824c-ef46-4d10-a4c9-3f6af92ceec4"],
  ["node_f4d35263-0fa1-49e6-8d4d-48c74bbfd43d", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_f4d35263-0fa1-49e6-8d4d-48c74bbfd43d", "MAY_CAUSE", "可能导致", "node_4a719457-4fd5-4570-bb74-33f4fc247b31"],
  ["node_f9fa3019-aafe-404c-8dbc-ce3f9ccc21c5", "MAY_CAUSE", "可能导致", "node_9bff5590-2415-4984-9c89-ebf50b958300"],
  ["node_1923a764-409d-4bf5-bb9a-a91f2699c9a0", "MAY_CAUSE", "可能导致", "node_bb6403af-5033-4c93-b1c8-933623c9b48f"],
  ["node_2954bbe0-0785-43a8-83ed-f2fed918b8b0", "MAY_CAUSE", "可能导致", "node_3fd4e511-1efc-4e0e-b932-5792bddd2cb6"],
];

const nodeById = new Map(rows.map((row) => [row[3], row]));

const workbook = Workbook.create();
const summary = workbook.worksheets.add("分类汇总");
const detail = workbook.worksheets.add("节点明细");
const relationSheet = workbook.worksheets.add("关系明细");

summary.showGridLines = false;
detail.showGridLines = false;
relationSheet.showGridLines = false;

summary.getRange("A1:D1").merge();
summary.getRange("A1").values = [["多信号检查器交互 Demo｜节点名称分类表"]];
summary.getRange("A2:D2").merge();
summary.getRange("A2").values = [["数据来源：运行中的 Neo4j 项目 interactive-checker-demo"]];
summary.getRange("A4:D4").values = [["节点类型", "原始标签", "节点数量", "节点名称"]];

const summaryRows = categories.map(([cn, en]) => [
  cn,
  en,
  rows.filter((row) => row[0] === en).length,
  rows.filter((row) => row[0] === en).map((row) => row[2]).join("、"),
]);
summary.getRange(`A5:D${4 + summaryRows.length}`).values = summaryRows;
summary.tables.add(`A4:D${4 + summaryRows.length}`, true, "NodeCategorySummary");
summary.getRange("A1:D1").format = {
  fill: "#17365D",
  font: { bold: true, color: "#FFFFFF", size: 16 },
  horizontalAlignment: "center",
  verticalAlignment: "center",
};
summary.getRange("A2:D2").format = {
  fill: "#DCE6F1",
  font: { color: "#44546A", italic: true, size: 10 },
  horizontalAlignment: "center",
};
summary.getRange("A4:D4").format = {
  fill: "#4472C4",
  font: { bold: true, color: "#FFFFFF" },
  horizontalAlignment: "center",
};
summary.getRange(`A5:C${4 + summaryRows.length}`).format.verticalAlignment = "center";
summary.getRange(`C5:C${4 + summaryRows.length}`).format.horizontalAlignment = "center";
summary.getRange(`D5:D${4 + summaryRows.length}`).format = {
  wrapText: true,
  verticalAlignment: "top",
};
summary.getRange("A1:D1").format.rowHeight = 30;
summary.getRange("A2:D2").format.rowHeight = 22;
summary.getRange("A4:D4").format.rowHeight = 24;
summary.getRange("A5:D7").format.rowHeight = 48;
summary.getRange("A8:D8").format.rowHeight = 62;
summary.getRange("A9:D9").format.rowHeight = 108;
summary.getRange("A10:D10").format.rowHeight = 58;
summary.getRange("A:A").format.columnWidth = 14;
summary.getRange("B:B").format.columnWidth = 18;
summary.getRange("C:C").format.columnWidth = 11;
summary.getRange("D:D").format.columnWidth = 68;
summary.freezePanes.freezeRows(4);

detail.getRange("A1:E1").merge();
detail.getRange("A1").values = [["节点明细"]];
detail.getRange("A2:E2").values = [["序号", "节点类型", "原始标签", "节点名称", "节点 ID"]];
detail.getRange(`A3:E${2 + rows.length}`).values = rows.map((row, index) => [index + 1, row[1], row[0], row[2], row[3]]);
detail.tables.add(`A2:E${2 + rows.length}`, true, "NodeDetailTable");
detail.getRange("A1:E1").format = {
  fill: "#17365D",
  font: { bold: true, color: "#FFFFFF", size: 16 },
  horizontalAlignment: "center",
  verticalAlignment: "center",
};
detail.getRange("A2:E2").format = {
  fill: "#4472C4",
  font: { bold: true, color: "#FFFFFF" },
  horizontalAlignment: "center",
};
detail.getRange(`A3:A${2 + rows.length}`).format.horizontalAlignment = "center";
detail.getRange(`A3:E${2 + rows.length}`).format.verticalAlignment = "center";
detail.getRange("A1:E1").format.rowHeight = 30;
detail.getRange("A2:E2").format.rowHeight = 24;
detail.getRange("A:A").format.columnWidth = 8;
detail.getRange("B:B").format.columnWidth = 14;
detail.getRange("C:C").format.columnWidth = 18;
detail.getRange("D:D").format.columnWidth = 26;
detail.getRange("E:E").format.columnWidth = 45;
detail.freezePanes.freezeRows(2);

relationSheet.getRange("A1:H1").merge();
relationSheet.getRange("A1").values = [["常见出向关系明细"]];
relationSheet.getRange("A2:H2").values = [["序号", "源节点类型", "源节点", "关系中文名", "原始关系类型", "目标节点类型", "目标节点", "目标节点 ID"]];
const relationRows = relations.map((relation, index) => {
  const [sourceId, relationType, relationCn, targetId] = relation;
  const source = nodeById.get(sourceId);
  const target = nodeById.get(targetId);
  return [index + 1, source?.[1] || "", source?.[2] || sourceId, relationCn, relationType, target?.[1] || "", target?.[2] || targetId, targetId];
});
relationSheet.getRange(`A3:H${2 + relationRows.length}`).values = relationRows;
relationSheet.tables.add(`A2:H${2 + relationRows.length}`, true, "RelationshipDetailTable");
relationSheet.getRange("A1:H1").format = {
  fill: "#17365D",
  font: { bold: true, color: "#FFFFFF", size: 16 },
  horizontalAlignment: "center",
  verticalAlignment: "center",
};
relationSheet.getRange("A2:H2").format = {
  fill: "#4472C4",
  font: { bold: true, color: "#FFFFFF" },
  horizontalAlignment: "center",
};
relationSheet.getRange(`A3:A${2 + relationRows.length}`).format.horizontalAlignment = "center";
relationSheet.getRange(`A3:H${2 + relationRows.length}`).format.verticalAlignment = "center";
relationSheet.getRange("A1:H1").format.rowHeight = 30;
relationSheet.getRange("A2:H2").format.rowHeight = 24;
relationSheet.getRange("A:A").format.columnWidth = 8;
relationSheet.getRange("B:B").format.columnWidth = 14;
relationSheet.getRange("C:C").format.columnWidth = 24;
relationSheet.getRange("D:D").format.columnWidth = 18;
relationSheet.getRange("E:E").format.columnWidth = 20;
relationSheet.getRange("F:F").format.columnWidth = 14;
relationSheet.getRange("G:G").format.columnWidth = 24;
relationSheet.getRange("H:H").format.columnWidth = 45;
relationSheet.freezePanes.freezeRows(2);

await fs.mkdir(outputDir, { recursive: true });
const summaryPreview = await workbook.render({
  sheetName: "分类汇总",
  range: "A1:D10",
  scale: 1.5,
  format: "png",
});
await fs.writeFile(`${outputDir}/分类汇总.png`, new Uint8Array(await summaryPreview.arrayBuffer()));
const detailPreview = await workbook.render({
  sheetName: "节点明细",
  range: `A1:E${2 + rows.length}`,
  scale: 1,
  format: "png",
});
await fs.writeFile(`${outputDir}/节点明细.png`, new Uint8Array(await detailPreview.arrayBuffer()));
const relationPreview = await workbook.render({
  sheetName: "关系明细",
  range: `A1:H${2 + relationRows.length}`,
  scale: 1.2,
  format: "png",
});
await fs.writeFile(`${outputDir}/关系明细.png`, new Uint8Array(await relationPreview.arrayBuffer()));

const inspect = await workbook.inspect({
  kind: "table",
  range: "分类汇总!A1:D10",
  include: "values,formulas",
  tableMaxRows: 12,
  tableMaxCols: 6,
});
const relationInspect = await workbook.inspect({
  kind: "table",
  range: `关系明细!A1:H${2 + relationRows.length}`,
  include: "values,formulas",
  tableMaxRows: 15,
  tableMaxCols: 10,
});
await fs.writeFile(`${outputDir}/检查结果.ndjson`, `${inspect.ndjson}\n${relationInspect.ndjson}`, "utf8");

const errors = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 100 },
  summary: "final formula error scan",
});
if (errors.ndjson.includes("#REF!") || errors.ndjson.includes("#DIV/0!") || errors.ndjson.includes("#VALUE!")) {
  throw new Error(`发现公式错误：${errors.ndjson}`);
}

const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(outputPath);
console.log(JSON.stringify({ outputPath, nodeCount: rows.length, categoryCount: categories.length, relationCount: relations.length }));
