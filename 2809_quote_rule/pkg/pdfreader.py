# -*- coding: utf-8 -*-
"""PDF 文本提取器：两条独立路径。

路径一（主力）：pypdf —— 第三方实现，处理真实世界的 PDF。
路径二（对照）：本模块自写的极简解析器，只认本包产出的 PDF（reportlab + 内嵌 TrueType 子集），
               但它**不依赖 pypdf 的任何代码**：自己按 /Length 切片解对象、自己解 Flate、
               自己解析 ToUnicode 的 bfchar/bfrange、自己按内容流里的 Tj 取字符串。
两条路径对同一份 PDF 提取出的文本必须一致（verify 里交叉断言）。

为什么不是「只信 pypdf」：AC2 的原文是「PDF 文本提取后能找到……」。若只用一个库，
库挂了/版本行为变了就没有第二条证据；两个独立实现给出同一结论才算实打实。

局限（写在明处）：
  - 自写路径只处理本包生成的 PDF 结构（FlateDecode、单页、Tj/TJ、ToUnicode）；
  - 不处理加密、扫描件、XObject 表单、注释、多栏重排。
"""
import re
import zlib

OBJ_HEAD = re.compile(rb"(\d+)\s+0\s+obj")
LENGTH = re.compile(rb"/Length\s+(\d+)")


def _objects(data):
    """按 /Length 精确切片，返回 {objnum: (dict_bytes, stream_bytes or None)}。

    不能用「obj 到 endobj」的非贪婪正则：reportlab 的压缩流里可能恰好出现
    b'endobj' 字节序列，会把对象截断（实测踩到）。
    """
    out = {}
    for m in OBJ_HEAD.finditer(data):
        num = int(m.group(1))
        start = m.end()
        s = data.find(b"stream", start)
        end_obj = data.find(b"endobj", start)
        if s == -1 or (end_obj != -1 and end_obj < s):
            out[num] = (data[start:end_obj if end_obj != -1 else start + 200], None)
            continue
        head = data[start:s]
        lm = LENGTH.search(head)
        if lm:
            ln = int(lm.group(1))
            i = s + len(b"stream")
            while i < len(data) and data[i:i + 1] in (b"\r", b"\n"):
                i += 1
            raw = data[i:i + ln]
        else:
            e = data.find(b"endstream", s)
            raw = data[s + len(b"stream"):e].strip(b"\r\n")
        out[num] = (head, raw)
    return out


def _inflate(head, raw):
    """支持 /Filter [ /ASCII85Decode /FlateDecode ] 这种链式过滤器（reportlab 默认这么写）。"""
    if raw is None:
        return None
    data = raw
    if b"ASCII85Decode" in head:
        data = _a85(data)
        if data is None:
            return None
    if b"FlateDecode" in head:
        try:
            return zlib.decompress(data)
        except zlib.error:
            return None
    return data


def _a85(raw):
    """ASCII85 解码（PDF 变体：以 ~> 结尾，可能带空白）。"""
    import base64
    s = re.sub(rb"\s", b"", raw)
    if s.endswith(b"~>"):
        s = s[:-2]
    try:
        return base64.a85decode(s)
    except Exception:
        return None


def _parse_tounicode(cmap_bytes):
    """解析 bfchar / bfrange，返回 {code_int: 字符}。"""
    txt = cmap_bytes.decode("latin-1", errors="replace")
    table = {}

    for blk in re.findall(r"beginbfchar(.*?)endbfchar", txt, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            table[int(src, 16)] = _hex_to_text(dst)

    for blk in re.findall(r"beginbfrange(.*?)endbfrange", txt, re.S):
        for lo, hi, rest in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])", blk):
            a, b = int(lo, 16), int(hi, 16)
            if rest.startswith("["):
                items = re.findall(r"<([0-9A-Fa-f]+)>", rest)
                for k, item in enumerate(items):
                    table[a + k] = _hex_to_text(item)
            else:
                base = _hex_to_text(rest[1:-1])
                for k in range(b - a + 1):
                    table[a + k] = base
                    if base:
                        table[a + k] = base[:-1] + chr(ord(base[-1]) + k)
    return table


def _hex_to_text(h):
    try:
        raw = bytes.fromhex(h)
        return raw.decode("utf-16-be", errors="replace")
    except Exception:
        return ""


def extract_text(data):
    """自写路径：按页面对象的 /Contents 引用精确定位内容流后提取。

    不能「扫全部对象里含 Tj 字节的流」：内嵌 TrueType 字体程序里可能恰好出现
    b'Tj'（实测 reportlab 的字体流就有），会把二进制当文本解析。
    """
    objs = _objects(data)
    # 1) ToUnicode：找含 bfchar/bfrange 的那份
    cmap = {}
    for num, (head, raw) in objs.items():
        dec = _inflate(head, raw)
        if dec and (b"beginbfchar" in dec or b"beginbfrange" in dec):
            cmap = _parse_tounicode(dec)
            break
    # 2) 页面对象 -> /Contents N 0 R
    targets = []
    for num, (head, raw) in objs.items():
        if b"/Type /Page" in head and b"/Contents" in head:
            m = re.search(rb"/Contents\s+(\d+)\s+0\s+R", head)
            if m:
                targets.append(int(m.group(1)))
    if not targets:            # 退路：没有 /Type /Page 标记时按顺序找第一个非字体流
        targets = [n for n, (h, r) in objs.items()
                   if r and b"/ToUnicode" not in h and b"/FontFile" not in h
                   and b"/Length1" not in h]
    chunks = []
    for t in targets:
        head, raw = objs.get(t, (b"", None))
        dec = _inflate(head, raw)
        if dec:
            chunks.extend(_text_ops(dec, cmap))
    return "\n".join(chunks)


def _decode_literal(raw, cmap):
    """把 PDF 字符串字面量解成文本：有 CMap 就按字节查表，否则按 latin-1。"""
    out = []
    if cmap:
        for b in raw:
            out.append(cmap.get(b, ""))
        return "".join(out)
    return raw.decode("latin-1", errors="replace")


def _unescape(raw):
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i:i + 1]
        if c == b"\\":
            nxt = raw[i + 1:i + 2]
            if nxt in (b"(", b")", b"\\"):
                out += nxt; i += 2; continue
            if nxt == b"n":
                out += b"\n"; i += 2; continue
            if nxt == b"r":
                out += b"\r"; i += 2; continue
            if nxt == b"t":
                out += b"\t"; i += 2; continue
            m = re.match(rb"[0-7]{1,3}", raw[i + 1:i + 4])
            if m:
                out += bytes([int(m.group(0), 8) & 0xFF]); i += 1 + len(m.group(0)); continue
            i += 2; continue
        out += c; i += 1
    return bytes(out)


STR = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>")


def _text_ops(dec, cmap):
    """按出现顺序取 Tj / TJ 的字符串（每个 Tj 一行）。"""
    lines = []
    for m in re.finditer(rb"(\[(?:[^\[\]]|\\.)*\]\s*TJ)|((?:<[0-9A-Fa-f\s]*>|\((?:\\.|[^\\()])*\))\s*Tj)", dec):
        seg = m.group(0)
        parts = STR.findall(seg)
        buf = []
        for part in parts:
            if part.startswith(b"<"):
                hx = re.sub(rb"\s", b"", part[1:-1])
                if len(hx) % 2:
                    hx += b"0"
                raw = bytes.fromhex(hx.decode("latin-1"))
            else:
                raw = _unescape(part[1:-1])
            buf.append(_decode_literal(raw, cmap))
        txt = "".join(buf)
        if txt:
            lines.append(txt)
    return lines


def extract_with_pypdf(data):
    """路径一：pypdf。未安装时抛 RuntimeError（不静默返回空串）。"""
    import io
    try:
        import pypdf
    except ImportError as e:
        raise RuntimeError("本机未安装 pypdf：%s" % e)
    reader = pypdf.PdfReader(io.BytesIO(data))
    return "\n".join((pg.extract_text() or "") for pg in reader.pages)


def has_pypdf():
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


def normalize(text):
    """比对用的归一化：去空行、行内多空格压成一个、去首尾空白。"""
    out = []
    for ln in (text or "").splitlines():
        ln = re.sub(r"[ \t\u3000]+", " ", ln).strip()
        if ln:
            out.append(ln)
    return out
