"""导入 / 导出真实文件结构。

- 导入：把一个真实目录（可以是整个盘）读成树，文本类文件读成 string 值，
  int 类后缀解析成数字，二进制 / 办公文档只留结构不硬读内容。
- 导出：把树写成真实文件夹和文件，数据文件按「内容」值写盘。
"""
from __future__ import annotations

import os

from document import TYPE_BOOL, TYPE_INT, TYPE_STR, Node, Value
from kinds import CONTENT_VALUE_NAME, SUFFIX_KINDS, kind_of_name, parse_int_text
from qt import QtWidgets

IMPORT_NODE_LIMIT = 20000
IMPORT_READ_LIMIT = 1024 * 1024
TEXT_SUFFIXES = {
    ".txt", ".text", ".str", ".md", ".json", ".ini", ".cfg", ".conf", ".csv",
    ".xml", ".yml", ".yaml", ".log", ".py", ".js", ".css", ".html", ".htm",
    ".atree", ".ps1", ".bat", ".cmd", ".toml", ".c", ".cpp", ".h", ".hpp",
    ".java", ".rs", ".go", ".sln", ".vcxproj", ".gitignore",
}


def safe_node_name(name: str) -> str:
    """名字里出现 “ = ” 或斜杠会和 .atree 语法打架，导入时先换掉。"""
    return name.replace(" = ", " ＝ ").replace("/", "／").replace("\n", " ")


def count_tree(base: str, budget: int = IMPORT_NODE_LIMIT) -> tuple[int, int]:
    """先粗数一遍有多少文件夹 / 文件，好在确认框里报个大概。"""
    folders = files = 0
    stack = [base]
    while stack and folders + files < budget:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            folders += 1
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            files += 1
                    except OSError:
                        continue
                    if folders + files >= budget:
                        break
        except OSError:
            continue
    return folders, files


def import_folder(window) -> None:
    base = QtWidgets.QFileDialog.getExistingDirectory(
        window, "导入文件夹结构（目录、整个盘都行）"
    )
    if not base:
        return
    folders, files = count_tree(base)
    if folders + files == 0:
        QtWidgets.QMessageBox.information(window, "导入文件夹结构", "这个目录里什么都没有。")
        return
    message = f"把下面这个位置的结构读进当前文档？\n\n{base}\n\n大约 {folders} 个文件夹、{files} 个文件。"
    if folders + files >= IMPORT_NODE_LIMIT:
        message += f"\n条目太多，只导入前 {IMPORT_NODE_LIMIT} 条。"
    if (
        QtWidgets.QMessageBox.question(window, "导入文件夹结构", message)
        != QtWidgets.QMessageBox.StandardButton.Yes
    ):
        return

    root_name = safe_node_name(os.path.basename(os.path.normpath(base)) or "导入")
    top = window.doc.root.add_child(window._unique_name(window.doc.root, root_name))
    budget = [IMPORT_NODE_LIMIT]
    _import_into(window, top, base, budget)

    node_count = sum(1 for _ in window.doc.root.walk())
    # 条目一多就别整棵展开，不然光摆树就要卡半天
    window.tree.set_auto_expand(node_count <= 1500)
    window.current_path = top.path
    window._mark_dirty()
    window._refresh_all()
    window.statusBar().showMessage(f"已导入 {top.path}，共 {node_count - 1} 个条目")


def _import_into(window, parent: Node, folder: str, budget: list[int]) -> None:
    try:
        with os.scandir(folder) as iterator:
            found = []
            for entry in iterator:
                try:
                    found.append(
                        (
                            entry.name,
                            entry.path,
                            entry.is_dir(follow_symlinks=False),
                            entry.is_file(follow_symlinks=False),
                        )
                    )
                except OSError:
                    continue
    except OSError:
        return
    for name, path, is_dir, is_file in sorted(found, key=lambda item: item[0].lower()):
        if budget[0] <= 0:
            return
        if not (is_dir or is_file):
            continue
        child = parent.add_child(window._unique_name(parent, safe_node_name(name)))
        budget[0] -= 1
        if is_dir:
            _import_into(window, child, path, budget)
        else:
            value = read_file_value(path, name)
            if value is not None:
                child.values[CONTENT_VALUE_NAME] = value


def read_file_value(path: str, name: str) -> Value | None:
    suffix = os.path.splitext(name)[1].lower()
    value_type, _base = kind_of_name(name)
    if suffix not in SUFFIX_KINDS and suffix not in TEXT_SUFFIXES:
        return None  # 二进制、图片、办公文档这些只留结构，不硬读内容
    try:
        if os.path.getsize(path) > IMPORT_READ_LIMIT:
            return None
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            text = handle.read()
    except OSError:
        return None
    text = text.replace("\r\n", "\n").rstrip("\n")
    if value_type == TYPE_BOOL and suffix in SUFFIX_KINDS:
        # .bin 是 0 / 1 的布尔值，读盘时把 true/false、1/0 都认成同一件事
        return Value(TYPE_BOOL, text.strip().lower() in ("1", "true", "yes", "on"))
    if value_type == TYPE_INT and suffix in SUFFIX_KINDS:
        try:
            return Value(TYPE_INT, parse_int_text(text.strip()))
        except (TypeError, ValueError):
            return Value(TYPE_STR, text)
    return Value(TYPE_STR, text)


def export_to_files(window) -> None:
    base = QtWidgets.QFileDialog.getExistingDirectory(window, "导出为文件结构")
    if not base:
        return
    folders = sum(
        1 for node in window.doc.root.walk() if not node.is_root and node.children
    )
    files = sum(
        1 for node in window.doc.root.walk() if not node.is_root and not node.children
    )
    if folders + files == 0:
        QtWidgets.QMessageBox.information(window, "导出为文件结构", "树里还没有内容。")
        return
    message = (
        f"在下面这个位置建 {folders} 个文件夹、{files} 个文件？\n\n{base}\n\n"
        "同名文件会被覆盖。"
    )
    if (
        QtWidgets.QMessageBox.question(window, "导出为文件结构", message)
        != QtWidgets.QMessageBox.StandardButton.Yes
    ):
        return
    errors: list[str] = []
    _export_into(window.doc.root, base, errors)
    summary = f"已导出 {folders} 个文件夹、{files} 个文件：\n{base}"
    if errors:
        box = QtWidgets.QMessageBox(window)
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setWindowTitle("导出完成，但有出错项")
        box.setText(summary + f"\n\n出错 {len(errors)} 项。")
        box.setDetailedText("\n".join(errors[:200]))
        box.exec()
    else:
        QtWidgets.QMessageBox.information(window, "导出为文件结构", summary)
    window.statusBar().showMessage("导出完成")


def _export_into(node: Node, folder: str, errors: list[str]) -> None:
    for child in node.children.values():
        target = os.path.join(folder, child.name)
        try:
            if child.children:
                os.makedirs(target, exist_ok=True)
                _export_into(child, target, errors)
            else:
                os.makedirs(folder, exist_ok=True)
                with open(target, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(file_text(child))
        except OSError as error:
            errors.append(f"{target}：{error}")


def file_text(node: Node) -> str:
    value = node.values.get(CONTENT_VALUE_NAME)
    if value is None and len(node.values) == 1:
        value = next(iter(node.values.values()))
    if value is None:
        return ""
    if value.type == TYPE_STR:
        return str(value.data)
    return value.display()
