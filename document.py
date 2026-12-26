"""Aurora-Tree 文档格式：数据模型 + .atree 的解析与输出。

这一层是纯 Python，不依赖 Qt，可以单独当库用：

    from document import load, save, Document
"""
from __future__ import annotations

import datetime as _dt
import os
from dataclasses import dataclass, field
from typing import Iterator

FORMAT_TAG = "#Aurora-Tree"
FORMAT_VERSION = 1
INDENT = "  "

TYPE_STR = "str"
TYPE_INT = "int"
TYPE_FLOAT = "float"
TYPE_BOOL = "bool"
TYPE_RECT = "rect"
TYPE_LIST_STR = "list<str>"
TYPE_LIST_INT = "list<int>"
TYPE_LIST_FLOAT = "list<float>"
TYPE_RAW = "raw"

VALUE_TYPES = (
    TYPE_STR,
    TYPE_INT,
    TYPE_FLOAT,
    TYPE_BOOL,
    TYPE_RECT,
    TYPE_LIST_STR,
    TYPE_LIST_INT,
    TYPE_LIST_FLOAT,
)

DEFAULT_VALUES = {
    TYPE_STR: "",
    TYPE_INT: 0,
    TYPE_FLOAT: 0.0,
    TYPE_BOOL: False,
    TYPE_RECT: (0, 0, 0, 0),
    TYPE_LIST_STR: [],
    TYPE_LIST_INT: [],
    TYPE_LIST_FLOAT: [],
}

BOOL_TRUE = {"true", "1", "yes", "on"}
BOOL_FALSE = {"false", "0", "no", "off"}

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
UNESCAPES = {"\n": "n", "\t": "t", "\r": "r", '"': '"', "\\": "\\"}

FILE_SUFFIX = ".atree"
FILE_FILTER = "Aurora-Tree 文档 (*.atree);;所有文件 (*)"


class AuroraFormatError(Exception):
    """文档格式错误，带行号。"""

    def __init__(self, message: str, line: int | None = None):
        self.line = line
        super().__init__(f"第 {line} 行：{message}" if line else message)


def split_path(path: str) -> list[str]:
    return [part for part in path.strip().split("/") if part]


def join_path(parts: list[str]) -> str:
    return "/" + "/".join(parts) if parts else "/"


def normalize_path(path: str) -> str:
    return join_path(split_path(path))


def copy_data(data):
    if isinstance(data, list):
        return list(data)
    if isinstance(data, tuple):
        return tuple(data)
    return data


@dataclass(frozen=True)
class Value:
    """带类型的值；data 是 Python 原生对象。"""

    type: str
    data: object

    def clone(self) -> "Value":
        return Value(self.type, copy_data(self.data))

    def display(self) -> str:
        if self.type in (TYPE_RAW, TYPE_STR):
            return str(self.data)
        if self.type == TYPE_BOOL:
            return "true" if self.data else "false"
        if self.type == TYPE_RECT:
            return ", ".join(number_text(item) for item in self.data)
        if self.type == TYPE_INT:
            return str(int(self.data))
        if self.type == TYPE_FLOAT:
            return number_text(self.data)
        if self.type.startswith("list<"):
            return "[" + ", ".join(str(item) for item in self.data) + "]"
        return str(self.data)


def default_value(value_type: str) -> Value:
    return Value(value_type, copy_data(DEFAULT_VALUES.get(value_type, "")))


@dataclass
class Node:
    name: str = ""
    parent: "Node | None" = None
    children: dict[str, "Node"] = field(default_factory=dict)
    values: dict[str, Value] = field(default_factory=dict)

    @property
    def is_root(self) -> bool:
        return self.parent is None

    @property
    def path(self) -> str:
        parts: list[str] = []
        node: Node | None = self
        while node is not None and node.parent is not None:
            parts.append(node.name)
            node = node.parent
        return join_path(list(reversed(parts)))

    def walk(self) -> Iterator["Node"]:
        yield self
        for child in self.children.values():
            yield from child.walk()

    def add_child(self, name: str) -> "Node":
        child = Node(name, self)
        self.children[name] = child
        return child

    def value_path(self, name: str) -> str:
        return normalize_path(f"{self.path}/{name}")


@dataclass
class SchemaEntry:
    type: str
    default: Value | None = None


@dataclass
class Issue:
    level: str
    path: str
    message: str

    @property
    def is_error(self) -> bool:
        return self.level == "error"

    def __str__(self) -> str:
        tag = "错误" if self.is_error else "警告"
        return f"[{tag}] {self.path}：{self.message}"


@dataclass
class Document:
    root: Node = field(default_factory=Node)
    meta: dict[str, str] = field(default_factory=dict)
    schema: dict[str, SchemaEntry] = field(default_factory=dict)
    source: str | None = None

    # ---- 节点 ----

    def node(self, path: str) -> Node | None:
        node = self.root
        for part in split_path(path):
            node = node.children.get(part)
            if node is None:
                return None
        return node

    def ensure_node(self, path: str) -> Node:
        node = self.root
        for part in split_path(path):
            child = node.children.get(part)
            if child is None:
                child = node.add_child(part)
            node = child
        return node

    def remove_node(self, path: str) -> bool:
        node = self.node(path)
        if node is None or node.parent is None:
            return False
        node.parent.children.pop(node.name, None)
        return True

    def rename_node(self, path: str, new_name: str) -> str:
        node = self.node(path)
        if node is None or node.parent is None:
            raise ValueError("根节点不能重命名")
        parent = node.parent
        other = parent.children.get(new_name)
        if other is not None and other is not node:
            raise ValueError(f"同级已存在同名节点：{new_name}")
        renamed = [
            (new_name if key == node.name else key, child)
            for key, child in parent.children.items()
        ]
        parent.children.clear()
        parent.children.update(renamed)
        node.name = new_name
        return node.path

    # ---- 值 ----

    def set_value(self, node_path: str, name: str, value: Value) -> Node:
        node = self.ensure_node(node_path)
        node.values[name] = value
        return node

    def remove_value(self, node_path: str, name: str) -> bool:
        node = self.node(node_path)
        if node is None or name not in node.values:
            return False
        del node.values[name]
        return True

    def iter_values(self) -> Iterator[tuple[str, Value]]:
        for node in self.root.walk():
            for name, value in node.values.items():
                yield node.value_path(name), value

    def value_count(self) -> int:
        return sum(len(node.values) for node in self.root.walk())

    # ---- schema ----

    def apply_schema(self) -> list[str]:
        """按 schema 补齐缺失的值（顺带创建缺失的中间节点），返回补齐的路径。"""
        added: list[str] = []
        for path, entry in self.schema.items():
            parts = split_path(path)
            if not parts or entry.default is None:
                continue
            node = self.ensure_node(join_path(parts[:-1]))
            name = parts[-1]
            if name not in node.values:
                node.values[name] = entry.default.clone()
                added.append(path)
        return added

    def validate(self) -> list[Issue]:
        issues: list[Issue] = []
        for path, entry in self.schema.items():
            parts = split_path(path)
            if not parts:
                continue
            node = self.node(join_path(parts[:-1]))
            if node is None:
                issues.append(Issue("error", path, "缺少所属节点"))
                continue
            value = node.values.get(parts[-1])
            if value is None:
                if entry.default is None:
                    issues.append(
                        Issue("error", path, f"缺少值（schema 声明为 {entry.type}，且没有默认值）")
                    )
                else:
                    issues.append(Issue("warn", path, "缺少值，可用默认值补齐"))
                continue
            if value.type != entry.type:
                issues.append(
                    Issue(
                        "error",
                        path,
                        f"类型不符：文档里是 {value.type}，schema 声明为 {entry.type}",
                    )
                )
        for path, _value in self.iter_values():
            if path not in self.schema:
                issues.append(Issue("warn", path, "schema 未声明该值"))
        return issues


def tokenize(text: str, line: int) -> list[tuple[str, str]]:
    """切成 (kind, text)；kind 为 "q"（带引号）或 "w"（裸词）。"""
    tokens: list[tuple[str, str]] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
            continue
        if char == '"':
            index += 1
            buffer: list[str] = []
            closed = False
            while index < length:
                char = text[index]
                if char == "\\" and index + 1 < length:
                    escaped = text[index + 1]
                    buffer.append(ESCAPES.get(escaped, escaped))
                    index += 2
                    continue
                if char == '"':
                    closed = True
                    index += 1
                    break
                buffer.append(char)
                index += 1
            if not closed:
                raise AuroraFormatError("字符串缺少结尾引号", line)
            tokens.append(("q", "".join(buffer)))
            continue
        start = index
        while index < length and not text[index].isspace():
            index += 1
        tokens.append(("w", text[start:index]))
    return tokens


def parse_number(token: str, line: int):
    clean = token.strip().rstrip(",")
    try:
        if "." in clean or "e" in clean.lower():
            return float(clean)
        return int(clean)
    except ValueError:
        raise AuroraFormatError(f"“{token}”不是合法数字", line) from None


def number_text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    number = float(value)
    if number.is_integer() and abs(number) < 1e16:
        return str(int(number))
    return repr(number)


def quote(text: str) -> str:
    out = []
    for char in text:
        out.append("\\" + UNESCAPES[char] if char in UNESCAPES else char)
    return '"' + "".join(out) + '"'


def parse_args(value_type: str, text: str, line: int):
    tokens = tokenize(text, line)
    if value_type == TYPE_STR:
        if not tokens:
            return ""
        if len(tokens) > 1:
            raise AuroraFormatError("str 只能有一个值，多行内容请用引号包住", line)
        return tokens[0][1]
    if value_type == TYPE_INT:
        if len(tokens) != 1:
            raise AuroraFormatError("int 需要且只需要一个整数", line)
        return int(parse_number(tokens[0][1], line))
    if value_type == TYPE_FLOAT:
        if len(tokens) != 1:
            raise AuroraFormatError("float 需要且只需要一个数字", line)
        return float(parse_number(tokens[0][1], line))
    if value_type == TYPE_BOOL:
        if len(tokens) != 1:
            raise AuroraFormatError("bool 需要且只需要 true / false", line)
        word = tokens[0][1].lower()
        if word in BOOL_TRUE:
            return True
        if word in BOOL_FALSE:
            return False
        raise AuroraFormatError(f"“{tokens[0][1]}”不是合法布尔值（true / false）", line)
    if value_type == TYPE_RECT:
        if len(tokens) != 4:
            raise AuroraFormatError("rect 需要 4 个数字：x y w h", line)
        return tuple(parse_number(token[1], line) for token in tokens)
    if value_type == TYPE_LIST_STR:
        return [token[1] for token in tokens]
    if value_type == TYPE_LIST_INT:
        return [int(parse_number(token[1], line)) for token in tokens]
    if value_type == TYPE_LIST_FLOAT:
        return [float(parse_number(token[1], line)) for token in tokens]
    raise AuroraFormatError(f"未知类型：{value_type}", line)


def parse_value_text(text: str, line: int) -> Value:
    text = text.strip()
    if not text:
        raise AuroraFormatError("值不能为空，至少要有类型", line)
    head, _, tail = text.partition(" ")
    value_type = head.strip()
    tail = tail.strip()
    if value_type not in VALUE_TYPES:
        # 未知类型原样保留，保证新旧版本互不破坏
        return Value(TYPE_RAW, text)
    return Value(value_type, parse_args(value_type, tail, line))


def parse_tree_line(doc: Document, stripped: str, level: int, stack: list, line: int) -> None:
    if " = " in stripped:
        name, _, rest = stripped.partition(" = ")
        name = name.strip()
        if not name:
            raise AuroraFormatError("值的名字不能为空", line)
        if level == 0 or not stack or stack[-1][0] != level - 1:
            raise AuroraFormatError("值行要缩进在它所属的节点下面两格", line)
        node = stack[-1][1]
        if name in node.values:
            raise AuroraFormatError(f"同一个节点下重复的值名：{name}", line)
        node.values[name] = parse_value_text(rest, line)
        return

    name = stripped
    if "/" in name:
        raise AuroraFormatError("节点行只写名字，不要写斜杠（路径写法只在 @schema 里用）", line)
    while stack and stack[-1][0] >= level:
        stack.pop()
    if stack:
        parent_level, parent = stack[-1]
        if level != parent_level + 1:
            raise AuroraFormatError("缩进层级跳跃，子节点只能比父节点多缩进两格", line)
    else:
        if level != 1:
            raise AuroraFormatError("顶级节点需要缩进 2 个空格", line)
        parent = doc.root
    if name in parent.children:
        raise AuroraFormatError(f"同级节点重名：{name}", line)
    node = Node(name, parent)
    parent.children[name] = node
    stack.append((level, node))


def parse_schema_line(doc: Document, stripped: str, line: int) -> None:
    path, separator, rest = stripped.partition(" = ")
    if not separator or not path.strip():
        raise AuroraFormatError('schema 行要写成 "路径 = 类型 [default 值]"', line)
    path = normalize_path(path)
    head, _, tail = rest.strip().partition(" ")
    value_type = head.strip()
    if value_type not in VALUE_TYPES:
        raise AuroraFormatError(f"schema 里出现未知类型：{value_type}", line)
    tail = tail.strip()
    default = None
    if tail:
        if not tail.startswith("default"):
            raise AuroraFormatError("类型后面只能跟 default 值", line)
        default = Value(value_type, parse_args(value_type, tail[len("default"):].strip(), line))
    doc.schema[path] = SchemaEntry(value_type, default)


def loads(text: str) -> Document:
    doc = Document()
    lines = text.splitlines()

    start = 0
    while start < len(lines):
        head = lines[start].strip()
        if head and not head.startswith(";"):
            break
        start += 1
    if start >= len(lines):
        raise AuroraFormatError("文档为空，缺少格式标识行")
    head = lines[start].strip()
    if not head.startswith(FORMAT_TAG):
        raise AuroraFormatError(f"首行必须是 {FORMAT_TAG} {FORMAT_VERSION}", start + 1)
    version_text = head[len(FORMAT_TAG):].strip()
    if not version_text:
        raise AuroraFormatError("标识行缺少版本号", start + 1)
    try:
        version = int(version_text)
    except ValueError:
        raise AuroraFormatError("版本号必须是整数", start + 1) from None
    if version > FORMAT_VERSION:
        raise AuroraFormatError(
            f"文档版本 {version} 高于本程序支持的 {FORMAT_VERSION}", start + 1
        )

    section = None
    stack: list[tuple[int, Node]] = []

    for index in range(start + 1, len(lines)):
        raw = lines[index]
        line = index + 1
        stripped = raw.strip()
        if not stripped or stripped.startswith(";"):
            continue
        if stripped.startswith("@"):
            section = stripped[1:].split()[0].lower()
            if section not in ("meta", "tree", "schema"):
                raise AuroraFormatError(f"未知的段：@{section}", line)
            stack = []
            continue
        leading = raw[: len(raw) - len(raw.lstrip())]
        if "\t" in leading:
            raise AuroraFormatError("缩进只能用空格，不能用 Tab", line)
        indent = len(leading)
        if indent % 2:
            raise AuroraFormatError("缩进必须是 2 个空格的倍数", line)
        level = indent // 2
        if section is None:
            raise AuroraFormatError("内容必须写在 @meta / @tree / @schema 段内", line)
        if section == "meta":
            key, separator, value = stripped.partition(" = ")
            if not separator or not key.strip():
                raise AuroraFormatError('meta 段落要写成 "键 = 值"', line)
            doc.meta[key.strip()] = value.strip()
        elif section == "schema":
            parse_schema_line(doc, stripped, line)
        else:
            parse_tree_line(doc, stripped, level, stack, line)
    return doc


def format_value(value: Value) -> str:
    if value.type == TYPE_RAW:
        return str(value.data)
    if value.type == TYPE_STR:
        return f"{TYPE_STR} {quote(str(value.data))}"
    if value.type == TYPE_BOOL:
        return f"{TYPE_BOOL} {'true' if value.data else 'false'}"
    if value.type == TYPE_INT:
        return f"{TYPE_INT} {int(value.data)}"
    if value.type == TYPE_FLOAT:
        return f"{TYPE_FLOAT} {number_text(value.data)}"
    if value.type == TYPE_RECT:
        return f"{TYPE_RECT} " + " ".join(number_text(item) for item in value.data)
    if value.type == TYPE_LIST_STR:
        return f"{TYPE_LIST_STR} " + " ".join(quote(str(item)) for item in value.data)
    if value.type == TYPE_LIST_INT:
        return f"{TYPE_LIST_INT} " + " ".join(number_text(item) for item in value.data)
    if value.type == TYPE_LIST_FLOAT:
        return f"{TYPE_LIST_FLOAT} " + " ".join(number_text(item) for item in value.data)
    return f"{value.type} {value.data}"


def dump_node(node: Node, level: int, out: list[str]) -> None:
    pad = INDENT * level
    for child in node.children.values():
        out.append(pad + child.name)
        for name, value in child.values.items():
            out.append(pad + INDENT + f"{name} = {format_value(value)}")
        dump_node(child, level + 1, out)


def clone_node(node: Node, parent: Node | None = None) -> Node:
    """深拷贝一棵子树，父节点默认断开——复制粘贴、快照都靠它。"""
    copy = Node(node.name, parent)
    for name, value in node.values.items():
        copy.values[name] = value.clone()
    for name, child in node.children.items():
        copy.children[name] = clone_node(child, copy)
    return copy


def node_text(node: Node) -> str:
    """一个节点的确定性文本（不含父级）：哈希、文本查看都用它。"""
    out = [node.name]
    for name, value in node.values.items():
        out.append(INDENT + f"{name} = {format_value(value)}")
    dump_node(node, 1, out)
    return "\n".join(out) + "\n"


def node_bytes(node: Node) -> bytes:
    return node_text(node).encode("utf-8")


def dump_schema_entry(path: str, entry: SchemaEntry) -> str:
    line = f"{path} = {entry.type}"
    if entry.default is not None:
        line += " default " + format_value(entry.default).split(" ", 1)[1]
    return line.rstrip()


def dumps(doc: Document) -> str:
    out = [f"{FORMAT_TAG} {FORMAT_VERSION}"]
    if doc.meta:
        out.append("")
        out.append("@meta")
        for key, value in doc.meta.items():
            out.append(f"{INDENT}{key} = {value}")
    out.append("")
    out.append("@tree")
    dump_node(doc.root, 1, out)
    if doc.schema:
        out.append("")
        out.append("@schema")
        for path, entry in doc.schema.items():
            out.append(INDENT + dump_schema_entry(path, entry))
    return "\n".join(out) + "\n"


def load(path: str) -> Document:
    with open(path, "r", encoding="utf-8") as handle:
        doc = loads(handle.read())
    doc.source = path
    return doc


def save(doc: Document, path: str) -> None:
    doc.meta["saved"] = _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(dumps(doc))
    doc.source = path


def new_document() -> Document:
    doc = Document()
    doc.meta["app"] = "Aurora-Tree"
    doc.meta["format"] = str(FORMAT_VERSION)

    window = doc.ensure_node("/Window")
    window.values["geometry"] = Value(TYPE_RECT, (0, 0, 1280, 800))
    window.values["visible"] = Value(TYPE_BOOL, True)
    window.values["title"] = Value(TYPE_STR, "Aurora-Tree")

    toolbar = doc.ensure_node("/Window/Toolbar")
    toolbar.values["items"] = Value(TYPE_LIST_STR, ["file", "edit", "view"])

    doc.schema["/Window/geometry"] = SchemaEntry(TYPE_RECT, Value(TYPE_RECT, (0, 0, 800, 600)))
    doc.schema["/Window/visible"] = SchemaEntry(TYPE_BOOL, Value(TYPE_BOOL, True))
    doc.schema["/Window/title"] = SchemaEntry(TYPE_STR, Value(TYPE_STR, ""))
    doc.schema["/Window/Toolbar/items"] = SchemaEntry(TYPE_LIST_STR, Value(TYPE_LIST_STR, []))
    return doc
