// build_docx.js
// Renders redacted text (produced by main.py) into a .docx using docx-js.
// Kept separate from the Python redaction logic on purpose -- see README
// ("Why two languages?").
//
// Usage: node build_docx.js <input.json> <output.docx>
// input.json: { title: str, banner: str|null, paragraphs: string[] }

const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, ShadingType,
} = require("docx");

const [, , inputPath, outputPath] = process.argv;
if (!inputPath || !outputPath) {
  console.error("Usage: node build_docx.js <input.json> <output.docx>");
  process.exit(1);
}

const data = JSON.parse(fs.readFileSync(inputPath, "utf-8"));

const children = [];

children.push(
  new Paragraph({
    text: data.title || "Redacted Document",
    heading: HeadingLevel.HEADING_1,
  })
);

if (data.banner) {
  children.push(
    new Paragraph({
      shading: { type: ShadingType.CLEAR, fill: "FFF3CD" },
      children: [
        new TextRun({ text: data.banner, bold: true, color: "664D03" }),
      ],
      spacing: { after: 200 },
    })
  );
}

for (const para of data.paragraphs) {
  if (para.trim() === "") {
    children.push(new Paragraph({ text: "" }));
    continue;
  }
  // Lightweight heading heuristic: short, all-caps-ish lines starting with
  // a number (e.g. "1. REGISTERED OFFICE...") render as headings so the
  // structure of the source document is still readable after redaction.
  const looksLikeHeading = /^\d+\.\s+[A-Z0-9 &,'-]{4,}$/.test(para.trim());
  if (looksLikeHeading) {
    children.push(new Paragraph({ text: para, heading: HeadingLevel.HEADING_2 }));
  } else {
    children.push(new Paragraph({ children: [new TextRun(para)] }));
  }
}

const doc = new Document({
  sections: [
    {
      properties: {
        page: { size: { width: 11906, height: 16838 } }, // A4 explicit
      },
      children,
    },
  ],
});

Packer.toBuffer(doc).then((buffer) => {
  fs.writeFileSync(outputPath, buffer);
  console.log(`Wrote ${outputPath}`);
});
