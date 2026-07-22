import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const outputDir = "/Users/feng/Documents/焊接缺陷检测知识图谱/outputs/standard_literature_statistics";
await fs.mkdir(outputDir, { recursive: true });

const standards = [
  [1,"GB/T 6417.12005《金属熔化焊接头缺欠分类及说明》","GB/T 6417.1—2005","金属熔化焊接头缺欠分类及说明","国家标准","2005","错误已修改","https://openstd.samr.gov.cn/bzgk/gb/newGbInfo?hcno=CF3CA7C5CC53F16FB6758DB45C75041C","原文缺少标准号与年份之间的连接号。"],
  [2,"GB/T 194182003《钢的弧焊接头缺陷质量分级指南》","GB/T 19418—2003","钢的弧焊接头 缺陷质量分级指南","国家标准","2003","错误已修改","https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=12D30DA26FA5F9418BED933A7B7430E6","原文缺少标准号与年份之间的连接号。"],
  [3,"GB/T58172021《钢、镍、钛及其合金熔化焊接头缺欠质量分级》","ISO 5817:2023","Welding — Fusion-welded joints in steel, nickel, titanium and their alloys — Quality levels for imperfections","国际标准","2023","未找到","https://www.iso.org/standard/80209.html","GB/T 5817—2021未找到对应焊接标准；表中仅保留可能相关的ISO 5817资料。"],
  [4,"GB/T 81102020《气体保护电弧焊用碳钢、低合金钢焊丝》","GB/T 8110—2020","熔化极气体保护电弧焊用非合金钢及细晶粒钢实心焊丝","国家标准","2020","错误已修改","https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5A60D57C01D23F5B33C97002C213F2DD","原文采用了旧式或简化名称。"]
];

const literature = [
  [1,"叶尚杰；单联富；王康","浅谈CO₂气体保护焊气孔产生原因及对策","焊接技术","2020","期刊论文","暂未确认","","","精确题名及作者组合未找到可信正式记录；不稳定检索链接已移除。"],
  [2,"张恒；游国强；段平安","CO₂气体保护焊气孔缺陷研究进展","热加工工艺","2017","期刊论文","暂未确认","","","精确题名及作者组合未找到可信正式记录；不稳定检索链接已移除。"],
  [3,"汪小锋；刘宏","焊接方法对Q235钢焊接接头缺陷、组织和力学性能的影响","材料热处理学报","2021","期刊论文","已确认并修正题名","10.13289/j.issn.1009-6264.2021-0055","https://qikan.cmes.org/clrclxb/CN/Y2021/V42/I7/150","原文题名写成“Q235碳钢CO₂气体保护焊接头缺陷、组织与力学性能”。"],
  [4,"黄洁","二氧化碳气体保护焊接缺陷的成因分析与预防措施","工程技术发展","2025","期刊论文","已确认","10.12238/etd.v6i10.17157","https://front-sci.com/journal/article?doi=10.12238%2Fetd.v6i10.17157","有文章页及期刊PDF。"],
  [5,"符娅波；边美华","弧焊机器人CO₂ GMAW焊接缺陷控制","热加工工艺","2006","期刊论文","暂未确认","","","精确题名及作者组合未找到可信正式记录；不稳定检索链接已移除。"],
  [6,"代能武","大管45°固定CO₂气保焊焊缝成形与内部质量保证的工艺研究","电焊机","2018","期刊论文","已确认","","https://www.71dhj.com/zh/issue/2018/2/","2018，48(2)：92–94。"],
  [7,"闫沛军；张天会","焊接方法对ADB610钢焊接缺陷的影响研究","","","期刊论文","暂未确认","","","原文缺少期刊、年份等信息；不稳定检索链接已移除。"],
  [8,"仝钢；刘长军","碳钢气保焊中条状夹渣产生原因及焊缝质量分级判定","","","期刊论文","暂未确认","","","原文缺少期刊、年份等信息；不稳定检索链接已移除。"],
  [9,"肖凯；王克鸿；余进","中厚板碳钢CO₂ GMAW氢致冷裂纹敏感性研究","","","期刊论文","暂未确认","","","原文缺少期刊、年份等信息；不稳定检索链接已移除。"],
  [10,"武旭平；范喜原","CO₂气体保护焊未熔合缺陷产生机制及抑制措施","","","期刊论文","暂未确认","","","原文缺少期刊、年份等信息；不稳定检索链接已移除。"],
  [11,"杨建国；周文强；张光甫","碳钢CO₂气体保护焊气孔形成机理及工艺参数影响规律","","","期刊论文","暂未确认","","","原文缺少期刊、年份等信息；不稳定检索链接已移除。"],
  [12,"原文：史耀武；公开书目常见：李亚江、王娟等","焊接缺陷分析与对策（第3版）","化学工业出版社","2018","图书","书名版本已确认；作者待版权页确认","","","原文作者“史耀武”疑似错误；商品页存在证书错误，链接已移除。"],
  [13,"原文：吴树雄；可能匹配：姜泽东","熔化极气体保护焊","原文化学工业出版社；可能匹配为机械工业出版社","2018","图书","疑似误写，找到同名教材","ISBN 978-7-111-59181-8","https://www.cmpedu.com/books/book/2066463.htm","未找到吴树雄、化学工业出版社的对应书目。"],
  [14,"Akbar M；Islam M","Assessment of GMAW weld defects of carbon steel as per ISO 5817:2023","International Journal of Advanced Manufacturing Technology","2024","期刊论文","暂未确认，疑似书目信息有误","","","未找到与卷131、2457–2471页相匹配的正式记录；受限检索链接已移除。"],
  [15,"Sindo Kou","Welding Metallurgy, 3rd Edition","John Wiley & Sons","2020","图书","已找到可能正确书目","ISBN 978-1-119-52481-6","https://uat.store.wiley.com/en-us/welding-metallurgy-3rd-edition-p-9781119524915","原文题名“Welding Processes and Physics”未找到对应图书。"],
  [16,"Matusiak P.","Hydrogen-induced cold cracking of carbon-steel joints produced by CO₂-GMAW","Metallurgical and Materials Transactions A","2021","期刊论文","暂未确认，疑似书目信息有误","","","未找到与52A(11)：4712–4725相匹配的正式记录；受限检索链接已移除。"]
];

for (const row of literature) {
  const status = row[6];
  if (status.includes("暂未确认") || status.includes("疑似") || status.includes("待版权页确认")) row[6] = "未找到";
  else if (status.includes("修正") || status.includes("可能正确书目")) row[6] = "错误已修改";
}

const wb = Workbook.create();
const summary = wb.worksheets.add("统计概览");
const stdSheet = wb.worksheets.add("标准");
const litSheet = wb.worksheets.add("文献");

const colors = { navy:"#183B56", teal:"#0F766E", pale:"#E8F3F1", bluePale:"#EAF1F8", amber:"#FFF3CD", redPale:"#FDECEC", gray:"#667085", line:"#D0D5DD", white:"#FFFFFF" };
const titleStyle = { fill: colors.navy, font: { bold:true, color:colors.white, size:18 }, verticalAlignment:"center" };
const headerStyle = { fill: colors.teal, font: { bold:true, color:colors.white }, verticalAlignment:"center", wrapText:true, borders:{preset:"inside",style:"thin",color:"#C7D7D4"} };
const bodyStyle = { font:{ color:"#243746", size:10 }, verticalAlignment:"top", wrapText:true, borders:{ insideHorizontal:{style:"thin",color:"#E4E7EC"} } };

// Overview
summary.showGridLines = false;
summary.getRange("A1:H2").merge();
summary.getRange("A1").values = [["标准及文献链接核验统计"]];
summary.getRange("A1:H2").format = titleStyle;
summary.getRange("A4:B8").values = [
  ["统计项目","数量"],
  ["标准总数",4],
  ["文献总数",16],
  ["已确认",2],
  ["错误已修改或未找到",18]
];
summary.getRange("D4:E9").values = [
  ["核验状态","数量"],
  ["标准：错误已修改",3],
  ["标准：未找到",1],
  ["文献：已确认",2],
  ["文献：错误已修改",2],
  ["文献：未找到",12]
];
summary.getRange("A4:B4").format = headerStyle;
summary.getRange("D4:E4").format = headerStyle;
summary.getRange("A5:B8").format = bodyStyle;
summary.getRange("D5:E9").format = bodyStyle;
summary.getRange("A11:H13").merge();
summary.getRange("A11").values = [["说明：核验状态统一为“已确认”“错误已修改”“未找到”。“未找到”表示按现有题名、作者或卷期信息未形成可靠匹配；正式用于论文前，建议再通过学校图书馆、CNKI或原始版权页复核。"]];
summary.getRange("A11:H13").format = { fill:colors.amber, font:{color:"#664D03"}, wrapText:true, verticalAlignment:"center", borders:{preset:"outside",style:"thin",color:"#E5C365"} };
summary.getRange("A15:B16").values = [["数据来源","原始文件"],["Word文档","标准及文献.docx"]];
summary.getRange("A15:B15").format = headerStyle;
summary.getRange("A16:B16").format = bodyStyle;
summary.getRange("A1:H20").format.font.name = "Microsoft YaHei";
summary.getRange("A:A").format.columnWidth = 28;
summary.getRange("B:B").format.columnWidth = 14;
summary.getRange("C:C").format.columnWidth = 4;
summary.getRange("D:D").format.columnWidth = 34;
summary.getRange("E:E").format.columnWidth = 14;
summary.getRange("F:H").format.columnWidth = 12;
summary.freezePanes.freezeRows(2);

// Standards
stdSheet.showGridLines = false;
const stdHeaders = ["序号","原始条目","规范编号","规范名称","类别","年份","核验状态","来源链接","备注"];
stdSheet.getRange("A1:I1").values = [stdHeaders];
stdSheet.getRange("A2:I5").values = standards;
stdSheet.getRange("A1:I1").format = headerStyle;
stdSheet.getRange("A2:I5").format = bodyStyle;
stdSheet.getRange("A1:I5").format.font.name = "Microsoft YaHei";
stdSheet.getRange("A2:A5").format.horizontalAlignment = "center";
stdSheet.getRange("E2:G5").format.horizontalAlignment = "center";
stdSheet.getRange("A:A").format.columnWidth = 7;
stdSheet.getRange("B:B").format.columnWidth = 38;
stdSheet.getRange("C:C").format.columnWidth = 19;
stdSheet.getRange("D:D").format.columnWidth = 42;
stdSheet.getRange("E:E").format.columnWidth = 14;
stdSheet.getRange("F:F").format.columnWidth = 10;
stdSheet.getRange("G:G").format.columnWidth = 24;
stdSheet.getRange("H:H").format.columnWidth = 48;
stdSheet.getRange("I:I").format.columnWidth = 42;
stdSheet.getRange("A2:I5").format.rowHeight = 64;
stdSheet.tables.add("A1:I5", true, "StandardsTable").style = "TableStyleMedium2";
stdSheet.freezePanes.freezeRows(1);

// Literature
litSheet.showGridLines = false;
const litHeaders = ["序号","作者","规范/核验后题名","期刊/出版社","年份","类型","核验状态","DOI/ISBN","有效来源链接","备注"];
litSheet.getRange("A1:J1").values = [litHeaders];
litSheet.getRange("A2:J17").values = literature;
litSheet.getRange("A1:J1").format = headerStyle;
litSheet.getRange("A2:J17").format = bodyStyle;
litSheet.getRange("A1:J17").format.font.name = "Microsoft YaHei";
litSheet.getRange("A2:A17").format.horizontalAlignment = "center";
litSheet.getRange("E2:G17").format.horizontalAlignment = "center";
litSheet.getRange("A:A").format.columnWidth = 7;
litSheet.getRange("B:B").format.columnWidth = 29;
litSheet.getRange("C:C").format.columnWidth = 46;
litSheet.getRange("D:D").format.columnWidth = 35;
litSheet.getRange("E:E").format.columnWidth = 10;
litSheet.getRange("F:F").format.columnWidth = 12;
litSheet.getRange("G:G").format.columnWidth = 28;
litSheet.getRange("H:H").format.columnWidth = 25;
litSheet.getRange("I:I").format.columnWidth = 50;
litSheet.getRange("J:J").format.columnWidth = 44;
litSheet.getRange("A2:J17").format.rowHeight = 68;
litSheet.tables.add("A1:J17", true, "LiteratureTable").style = "TableStyleMedium2";
litSheet.freezePanes.freezeRows(1);

// Visual status cues; status remains explicit text for machine readability.
stdSheet.getRange("G2:G5").conditionalFormats.add("containsText", {text:"错误已修改", format:{fill:colors.pale,font:{color:"#0B5D4B",bold:true}}});
stdSheet.getRange("G2:G5").conditionalFormats.add("containsText", {text:"未找到", format:{fill:colors.redPale,font:{color:"#9B1C1C",bold:true}}});
litSheet.getRange("G2:G17").conditionalFormats.add("containsText", {text:"已确认", format:{fill:colors.pale,font:{color:"#0B5D4B",bold:true}}});
litSheet.getRange("G2:G17").conditionalFormats.add("containsText", {text:"错误已修改", format:{fill:colors.bluePale,font:{color:"#175CD3",bold:true}}});
litSheet.getRange("G2:G17").conditionalFormats.add("containsText", {text:"未找到", format:{fill:colors.redPale,font:{color:"#9B1C1C",bold:true}}});

// Compact QA inspections and visual renders.
console.log((await wb.inspect({kind:"table", range:"统计概览!A1:H16", include:"values,formulas", tableMaxRows:20, tableMaxCols:10})).ndjson);
console.log((await wb.inspect({kind:"match", searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A", options:{useRegex:true,maxResults:100}, summary:"final formula error scan"})).ndjson);
for (const [name, range, file] of [["统计概览","A1:H16","overview.png"],["标准","A1:I5","standards.png"],["文献","A1:J17","literature.png"]]) {
  const preview = await wb.render({sheetName:name, range, scale:1, format:"png"});
  await fs.writeFile(`${outputDir}/${file}`, new Uint8Array(await preview.arrayBuffer()));
}

const out = await SpreadsheetFile.exportXlsx(wb);
await out.save(`${outputDir}/标准及文献链接统计.xlsx`);
