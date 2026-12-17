# -*- coding: utf-8 -*-
"""Extract paragraphs from template docx (unzipped) and print block around 准备."""
import os
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.abspath(__file__))
XML = os.path.join(BASE, "_template_extract", "word", "document.xml")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
P = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"


def main():
    tree = ET.parse(XML)
    root = tree.getroot()
    paras = []
    for p in root.iter(P):
        texts = []
        for t in p.iter(W):
            if t.text:
                texts.append(t.text)
            if t.tail:
                texts.append(t.tail)
        line = "".join(texts).strip()
        if line:
            paras.append(line)

    out = os.path.join(BASE, "docs", "_template_all_paras.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for i, line in enumerate(paras, 1):
            f.write(f"{i}\t{line}\n")

    keys = ("准备", "前期", "调研", "文献综述", "已进行", "工作基础", "软件", "环境", "六、")
    for i, line in enumerate(paras):
        if any(k in line for k in keys):
            start = max(0, i - 1)
            end = min(len(paras), i + 12)
            print("--- context lines", start + 1, "-", end, "---")
            for j in range(start, end):
                print(f"{j+1}\t{paras[j]}")
            print()


if __name__ == "__main__":
    main()
