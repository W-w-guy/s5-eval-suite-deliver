# -*- coding: utf-8 -*-
"""报价单 PDF 生成（reportlab + 内嵌中文 TrueType 子集）。

为什么换掉手写写入器
--------------------
第一版是手写 PDF 1.4（内容流不压缩 + Helvetica）。它能跑、字节可复现，但
**Helvetica 没有中文字形**，报价单上的档位/空间/付款只能写成 BASIC / OPEN_DESK /
MONTHLY。客户拿到的是给客户看的单据，看不懂就是没做到，所以换掉。

现在的做法
----------
- reportlab 画版面，中文用内嵌的 Noto Sans SC 子集（OFL 许可，可再分发）；
- `Canvas(..., invariant=1)` 把 CreationDate 与文件 ID 固定成常量，所以产出**字节可复现**，
  仍可进 SHA256SUMS（两侧 sha256 一致、重跑 gen 幂等）；
- 字体是子集：只保留本单用到的字形（ASCII + 报价单用到的汉字），文件约 100KB，
  打进仓库不会显著增体积。

字体来源与许可
--------------
Noto Sans SC（Google / Adobe），SIL Open Font License 1.1。
本包内 data/fonts/NotoSansSC-Subset.ttf 是用 fonttools 从
google/fonts 的 NotoSansSC[wght].ttf（wght=400 实例）子集化而来，仅保留本单用到的字形。
完整许可文本见 data/fonts/OFL.txt 与 README 的「第三方资源」一节。
"""
import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

FONT_REL = "data/fonts/NotoSansSC-Subset.ttf"
FONT_NAME = "NotoSansSC"

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
FONT_PATH = os.path.join(ROOT, FONT_REL)

_registered = False


def register():
    """注册内嵌字体（幂等）。字体缺失时抛错而不是退回无中文的字体。"""
    global _registered
    if _registered:
        return FONT_NAME
    if not os.path.isfile(FONT_PATH):
        raise RuntimeError("缺中文字体文件 %s（见 README「第三方资源」）" % FONT_REL)
    pdfmetrics.registerFont(TTFont(FONT_NAME, FONT_PATH))
    _registered = True
    return FONT_NAME


def build_pdf(lines, title="报价单"):
    """lines: [str]；第一个元素按标题排版，余下按正文行排版。返回 PDF 字节串。"""
    import io
    name = register()
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=A4, invariant=1, pageCompression=1)
    c.setTitle(title)
    c.setAuthor("LocalEngineeringAssistant")
    c.setSubject("quotation")
    y = 800
    for i, ln in enumerate(lines):
        if ln == "":
            y -= 8
            continue
        size = 16 if i == 0 else 10.5
        c.setFont(name, size)
        c.drawString(56, y, ln)
        y -= 20 if i == 0 else 16
    c.save()
    return buf.getvalue()


def write(path, lines, title="报价单"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = build_pdf(lines, title)
    with open(path, "wb") as f:
        f.write(data)
    return path
