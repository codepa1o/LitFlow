import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def extract_docx(paragraphs_path: Path):
    with zipfile.ZipFile(paragraphs_path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    root = ET.fromstring(xml)

    def gettext(p):
        return "".join(t.text or "" for t in p.findall(".//w:t", NS))

    out = []
    for p in root.findall(".//w:p", NS):
        style_el = p.find("./w:pPr/w:pStyle", NS)
        name = (
            style_el.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val")
            if style_el is not None
            else None
        )
        text = gettext(p).strip()
        out.append((name, text))
    return out


def main():
    base = Path(r"c:\Users\ASUS\Desktop\毕业设计\最终论文")
    for label in ("论文模版.docx", "慕程远论文.docx"):
        src = base / label
        paras = extract_docx(src)
        dst = Path(__file__).resolve().parent.parent / f"_extract_{label.replace('.docx','')}.txt"
        with open(dst, "w", encoding="utf-8") as f:
            for name, t in paras:
                if not t:
                    continue
                f.write(f"{name or 'Body'}\t{t}\n")
        print(f"OK {dst} ({sum(1 for _, t in paras if t)} lines)")


if __name__ == "__main__":
    main()
