// Chuyển Markdown đơn giản (heading, đoạn, list lồng 2 mức, bảng, ảnh, code block, **đậm**, *nghiêng*, `code`)
// sang Word theo kiểu báo cáo môn học HCMUT. Dùng: node md2docx.js input.md output.docx
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, AlignmentType, WidthType, BorderStyle,
  ShadingType, LevelFormat, Footer, Header, PageNumber, HeadingLevel, VerticalAlign, ImageRun, PageBreak,
  TableOfContents,
} = require("docx");

const FONT = "Times New Roman";
const SIZE = 26;
const PAGE_W = 11906, MARGIN_L = 1701, MARGIN_R = 1134;
const W = PAGE_W - MARGIN_L - MARGIN_R;

const src = fs.readFileSync(process.argv[2], "utf8").replace(/\r/g, "");
const baseDir = path.dirname(process.argv[2]);

function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), font: FONT, size: SIZE, ...base }));
    const tok = m[0];
    if (tok.startsWith("**")) out.push(new TextRun({ text: tok.slice(2, -2), font: FONT, size: SIZE, ...base, bold: true }));
    else if (tok.startsWith("`")) out.push(new TextRun({ text: tok.slice(1, -1), font: "Consolas", size: base.size ? base.size - 2 : SIZE - 4, ...(base.bold ? { bold: true } : {}) }));
    else out.push(new TextRun({ text: tok.slice(1, -1), font: FONT, size: SIZE, ...base, italics: true }));
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), font: FONT, size: SIZE, ...base }));
  return out;
}

const border = { style: BorderStyle.SINGLE, size: 4, color: "808080" };
const borders = { top: border, bottom: border, left: border, right: border };

function table(lines) {
  const rows = lines.filter((l, i) => i !== 1).map((l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
  const n = rows[0].length;
  // độ rộng cột theo độ dài nội dung, cột đầu ưu tiên hơn
  const len = Array.from({ length: n }, (_, j) => Math.max(...rows.map((r) => (r[j] || "").length), 3));
  const tot = len.reduce((a, b) => a + Math.min(b, 40), 0);
  let widths = len.map((x) => Math.floor((Math.min(x, 40) / tot) * W));
  widths[0] += W - widths.reduce((a, b) => a + b, 0);
  const small = n >= 6 ? 20 : 22;
  return new Table({
    width: { size: W, type: WidthType.DXA },
    columnWidths: widths,
    rows: rows.map((r, i) => new TableRow({
      tableHeader: i === 0,
      cantSplit: true,
      children: widths.map((wd, j) => new TableCell({
        width: { size: wd, type: WidthType.DXA },
        borders,
        verticalAlign: VerticalAlign.CENTER,
        shading: i === 0 ? { fill: "E7E6E6", type: ShadingType.CLEAR, color: "auto" } : undefined,
        margins: { top: 40, bottom: 40, left: 70, right: 70 },
        children: [new Paragraph({
          alignment: j === 0 ? AlignmentType.LEFT : AlignmentType.CENTER,
          spacing: { after: 0 },
          children: runs(r[j] || "", { size: small, ...(i === 0 ? { bold: true } : {}) }),
        })],
      })),
    })),
  });
}

function imageSize(buf) {
  // PNG: width/height ở byte 16..23
  return { w: buf.readUInt32BE(16), h: buf.readUInt32BE(20) };
}

const children = [];
const lines = src.split("\n");
let i = 0;
let para = [];
let numInst = 0, inOrdered = false;
const flush = () => {
  if (para.length) {
    children.push(new Paragraph({ children: runs(para.join(" ")), alignment: AlignmentType.JUSTIFIED,
      spacing: { after: 120, line: 312 }, indent: { firstLine: 0 } }));
    para = [];
  }
};

while (i < lines.length) {
  const l = lines[i];
  if (/^<!--\s*pagebreak\s*-->/.test(l)) { flush(); children.push(new Paragraph({ children: [new PageBreak()] })); i++; continue; }
  if (/^<!--\s*toc\s*-->/.test(l)) {
    flush();
    children.push(new Paragraph({ children: [new TextRun({ text: "Mục lục", font: FONT, size: 30, bold: true })], spacing: { after: 160 } }));
    children.push(new TableOfContents("Mục lục", { hyperlink: true, headingStyleRange: "1-2" }));
    children.push(new Paragraph({ children: [new PageBreak()] }));
    i++; continue;
  }
  if (/^<!--.*-->\s*$/.test(l)) { i++; continue; }
  let m;
  if ((m = l.match(/^(#{1,3}) (.*)$/))) {
    flush();
    const lvl = m[1].length; inOrdered = false;
    children.push(new Paragraph({ heading: [HeadingLevel.HEADING_1, HeadingLevel.HEADING_2, HeadingLevel.HEADING_3][lvl - 1],
      children: runs(m[2], { bold: true, size: [30, 27, 26][lvl - 1] }) }));
    i++; continue;
  }
  if (l.startsWith("```")) {
    flush();
    i++;
    const code = [];
    while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
    i++;
    code.forEach((c, k) => children.push(new Paragraph({
      children: [new TextRun({ text: c || " ", font: "Cambria Math", size: 24, italics: false })],
      alignment: AlignmentType.CENTER, spacing: { before: k === 0 ? 60 : 0, after: k === code.length - 1 ? 120 : 0 } })));
    continue;
  }
  if (l.startsWith("|")) {
    flush();
    const tl = [];
    while (i < lines.length && lines[i].startsWith("|")) tl.push(lines[i++]);
    children.push(table(tl));
    // chú thích bảng: dòng *Bảng ...* ngay sau
    if (i < lines.length && lines[i].trim() === "") i++;
    if (i < lines.length && /^\*Bảng/.test(lines[i])) {
      children.push(new Paragraph({ children: runs(lines[i].replace(/^\*|\*$/g, ""), { italics: true, size: 24 }),
        alignment: AlignmentType.CENTER, spacing: { before: 60, after: 200 } }));
      i++;
    } else children.push(new Paragraph({ children: [], spacing: { after: 120 } }));
    continue;
  }
  if ((m = l.match(/^!\[(.*)\]\((.*)\)$/))) {
    flush();
    const buf = fs.readFileSync(path.resolve(baseDir, m[2]));
    const { w, h } = imageSize(buf);
    const maxW = 600;
    const ww = Math.min(maxW, w), hh = Math.round((h * ww) / w);
    children.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 },
      children: [new ImageRun({ data: buf, type: "png", transformation: { width: ww, height: hh } })] }));
    children.push(new Paragraph({ children: runs(m[1], { italics: true, size: 24 }), alignment: AlignmentType.CENTER, spacing: { after: 200 } }));
    i++; continue;
  }
  if ((m = l.match(/^(\s*)([-*]|\d+\.) (.*)$/))) {
    flush();
    const level = Math.min(Math.floor(m[1].length / 2), 1);
    const ordered = /\d+\./.test(m[2]);
    if (ordered && level === 0 && !inOrdered) numInst++;
    if (level === 0) inOrdered = ordered;
    children.push(new Paragraph({ children: runs(m[3]), numbering: ordered ? { reference: "num", level, instance: numInst } : { reference: "dash", level },
      alignment: AlignmentType.JUSTIFIED, spacing: { after: 60, line: 300 } }));
    i++; continue;
  }
  if (l.trim() === "") { flush(); i++; continue; }
  inOrdered = false;
  para.push(l.trim());
  i++;
}
flush();

// ---------- trang bìa ----------
const meta = JSON.parse(fs.readFileSync(process.argv[4] || path.join(baseDir, "cover.json"), "utf8"));
const c = (t, o = {}) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: o.after ?? 0 },
  children: [new TextRun({ text: t, font: FONT, size: o.size ?? 26, bold: !!o.bold, italics: !!o.italics })] });
const cover = [
  c("ĐẠI HỌC QUỐC GIA THÀNH PHỐ HỒ CHÍ MINH", { size: 26 }),
  c("TRƯỜNG ĐẠI HỌC BÁCH KHOA", { size: 26, bold: true }),
  c("KHOA KHOA HỌC VÀ KỸ THUẬT MÁY TÍNH", { size: 26, bold: true, after: 1400 }),
  c(meta.kind, { size: 36, bold: true, after: 300 }),
  c("Đồ án:", { size: 28, after: 120 }),
  c(meta.title1, { size: 34, bold: true }),
  c(meta.title2, { size: 34, bold: true, after: 300 }),
  c(meta.course, { size: 26, italics: true, after: 900 }),
];
const memW = [700, 3600, 1500, W - 5800];
const memRow = (cells, head) => new TableRow({ children: cells.map((t, j) => new TableCell({
  width: { size: memW[j], type: WidthType.DXA }, borders,
  shading: head ? { fill: "E7E6E6", type: ShadingType.CLEAR, color: "auto" } : undefined,
  margins: { top: 40, bottom: 40, left: 80, right: 80 },
  children: [new Paragraph({ alignment: j === 1 ? AlignmentType.LEFT : AlignmentType.CENTER,
    children: [new TextRun({ text: t, font: FONT, size: 24, bold: !!head })] })] })) });
cover.push(new Paragraph({ children: [new TextRun({ text: "GVHD: " + meta.teacher, font: FONT, size: 26, bold: true })], spacing: { after: 160 }, alignment: AlignmentType.CENTER }));
cover.push(new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: memW,
  rows: [memRow(["STT", "Họ và tên", "MSSV", "Phụ trách"], true), ...meta.members.map((m2, k) => memRow([String(k + 1), m2[0], m2[1], m2[2]]))] }));
cover.push(c(meta.place, { size: 26, italics: true, after: 0 }));
cover[cover.length - 1] = new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 1400 },
  children: [new TextRun({ text: meta.place, font: FONT, size: 26, italics: true })] });
cover.push(new Paragraph({ children: [new PageBreak()] }));

const doc = new Document({
  features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: SIZE } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 30, bold: true, color: "000000" }, paragraph: { spacing: { before: 360, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 27, bold: true, color: "000000" }, paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 26, bold: true, italics: true, color: "000000" }, paragraph: { spacing: { before: 200, after: 100 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering: { config: [
    { reference: "dash", levels: [
      { level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 567, hanging: 283 } } } },
      { level: 1, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1134, hanging: 283 } } } }] },
    { reference: "num", levels: [
      { level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 567, hanging: 340 } } } },
      { level: 1, format: LevelFormat.LOWER_LETTER, text: "%2)", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 1134, hanging: 340 } } } }] },
  ] },
  sections: [
    { properties: { page: { size: { width: PAGE_W, height: 16838 }, margin: { top: 1134, bottom: 1134, left: MARGIN_L, right: MARGIN_R } } },
      children: cover },
    { properties: { page: { size: { width: PAGE_W, height: 16838 }, margin: { top: 1134, bottom: 1134, left: MARGIN_L, right: MARGIN_R },
        pageNumbers: { start: 1 } } },
      headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT,
        border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: "808080", space: 2 } },
        children: [new TextRun({ text: meta.header, font: FONT, size: 20, italics: true })] })] }) },
      footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
        children: [new TextRun({ children: ["Trang ", PageNumber.CURRENT], font: FONT, size: 22 })] })] }) },
      children },
  ],
});
Packer.toBuffer(doc).then((b) => { fs.writeFileSync(process.argv[3], b); console.log("written", process.argv[3]); });
