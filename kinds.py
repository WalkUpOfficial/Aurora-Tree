"""文件类型：后缀 → 值类型 / 进制，以及整数进制的显示与解析。"""
from __future__ import annotations

import os

from document import TYPE_BOOL, TYPE_INT, TYPE_STR

# 后缀 → (这个数据文件装的值类型, 整数进制)
# .bin 不是"二进制整数"，而是 0 / 1 的布尔值，所以类型是 bool
SUFFIX_KINDS = {
    ".txt": (TYPE_STR, 10),
    ".text": (TYPE_STR, 10),
    ".str": (TYPE_STR, 10),
    ".int": (TYPE_INT, 10),
    ".num": (TYPE_INT, 10),
    ".dec": (TYPE_INT, 10),
    ".hex": (TYPE_INT, 16),
    ".oct": (TYPE_INT, 8),
    ".bin": (TYPE_BOOL, 2),
}

# 「新建」子菜单里的数据文件种类：(菜单文字, 默认文件名)
# 二进制 / 八进制 / 十进制 / 十六进制各自是独立的一种文件类型，靠后缀区分
FILE_KINDS = (
    ("文本数据文件 (.str)", "新建文本.str"),
    ("十进制数据文件 (.dec)", "新建数值.dec"),
    ("十六进制数据文件 (.hex)", "新建数值.hex"),
    ("八进制数据文件 (.oct)", "新建数值.oct"),
    ("二进制数据文件 (.bin)", "新建数值.bin"),
)

# 跟随系统右键「新建」的常用办公文件类型，只建空结构，导出时就是空文件
SYSTEM_FILE_KINDS = (
    ("文本文档 (.txt)", "新建文本文档.txt"),
    ("RTF 文档 (.rtf)", "新建 RTF 文档.rtf"),
    ("Word 文档 (.docx)", "新建 Word 文档.docx"),
    ("Excel 工作表 (.xlsx)", "新建 Excel 工作表.xlsx"),
    ("PowerPoint 演示文稿 (.pptx)", "新建 PowerPoint 演示文稿.pptx"),
    ("压缩文件夹 (.zip)", "新建压缩文件夹.zip"),
    ("位图图像 (.bmp)", "新建位图图像.bmp"),
)

CONTENT_VALUE_NAME = "内容"

# 我们自己的数据文件类型：双击就用内置的值编辑器
OWN_DATA_SUFFIXES = {".str", ".int", ".num", ".dec", ".hex", ".oct", ".bin"}


def opens_with_system(name: str) -> bool:
    """txt / zip / pptx 这类交给系统默认程序；str / int / bin 这类用值编辑器。"""
    return os.path.splitext(name)[1].lower() not in OWN_DATA_SUFFIXES

# 这些后缀代表「数据文件 / 普通文件」，其余节点一律当文件夹看。
# 不能靠「有没有子节点」判断：空文件夹一个子节点都没有，但它是文件夹。
DATA_SUFFIXES = set(SUFFIX_KINDS) | {
    os.path.splitext(default)[1].lower() for _label, default in SYSTEM_FILE_KINDS
}


def kind_of_name(name: str) -> tuple[str, int]:
    """按后缀判断这个数据文件装文本还是数字、数字用几进制。"""
    return SUFFIX_KINDS.get(os.path.splitext(name)[1].lower(), (TYPE_STR, 10))


def editor_kind_of_name(name: str) -> str | None:
    """编值对话框该用哪种输入：文本 / 整数 / 布尔；认不出后缀（文件夹）就不锁定。

    .bin   → 只有 0 / 1，所以给 True / False
    .dec .hex .oct .int .num → 整数，按自己的进制写
    .str .txt .text 及办公文档 → 文本
    """
    suffix = os.path.splitext(name)[1].lower()
    if suffix not in DATA_SUFFIXES:
        return None
    value_type, _base = kind_of_name(name)
    if value_type == TYPE_BOOL:
        return "bool"
    if value_type == TYPE_INT:
        return "int"
    return "text"


def is_datafile_name(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in DATA_SUFFIXES


def is_datafile(node) -> bool:
    """节点是文件还是文件夹：带「内容」值的、后缀是文件后缀的，都算文件。"""
    if node is None or node.is_root:
        return False
    if CONTENT_VALUE_NAME in node.values:
        return True
    return is_datafile_name(node.name)


# 右边列表「类型」列写的名字，跟资源管理器那样一眼看出是什么文件
DATA_TYPE_LABELS = {
    ".str": "文本数据文件",
    ".text": "文本数据文件",
    ".txt": "文本文档",
    ".int": "十进制数据文件",
    ".num": "十进制数据文件",
    ".dec": "十进制数据文件",
    ".hex": "十六进制数据文件",
    ".oct": "八进制数据文件",
    ".bin": "二进制数据文件",
}


def type_label_of_name(name: str) -> str:
    """按后缀给出一句类型说明；办公那几种直接用菜单里的写法。"""
    suffix = os.path.splitext(name)[1].lower()
    if suffix in DATA_TYPE_LABELS:
        return DATA_TYPE_LABELS[suffix]
    for label, default in SYSTEM_FILE_KINDS:
        if os.path.splitext(default)[1].lower() == suffix:
            return label
    return f"{suffix} 文件" if suffix else "文件"


def int_text(number: int, base: int) -> str:
    """整数按指定进制显示：十进制 255、十六进制 0xff、八进制 0o377、二进制 0b11111111。"""
    if base == 16:
        return hex(int(number))
    if base == 8:
        return oct(int(number))
    if base == 2:
        return bin(int(number))
    return str(int(number))


def parse_int_text(text: str) -> int:
    """输入框里允许写 255 / 0xff / 0o377 / 0b1111，按字面量解析。"""
    clean = text.strip().replace("_", "")
    sign = 1
    if clean.startswith("-"):
        sign, clean = -1, clean[1:]
    elif clean.startswith("+"):
        clean = clean[1:]
    return sign * int(clean, 0)
