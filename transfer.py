"""导入 / 导出真实文件结构。

- 导入：把一个真实目录（可以是整个盘）读成树，文本类文件读成 string 值，
  int 类后缀解析成数字，二进制 / 办公文档只留结构不硬读内容。
- 导出：把树写成真实文件夹和文件，数据文件按「内容」值写盘。
"""
from __future__ import annotations

import datetime as _dt
import os
import tempfile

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
# 只有这些后缀的内容在我们这边是"文本"，能安全读回；zip / pptx 之类读回只会是乱码
SYNCABLE_SUFFIXES = set(SUFFIX_KINDS) | TEXT_SUFFIXES


def is_text_like(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in SYNCABLE_SUFFIXES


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
    message += "\n\n文本文件会把内容读进来；压缩包、办公文档、图片只保留结构。"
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


def value_from_text(text: str, name: str) -> Value:
    """把一段文本按文件后缀折成对应类型的值（.bin → 布尔，.hex → 16 进制整数）。"""
    suffix = os.path.splitext(name)[1].lower()
    value_type, _base = kind_of_name(name)
    text = text.replace("\r\n", "\n").rstrip("\n")
    if value_type == TYPE_BOOL and suffix in SUFFIX_KINDS:
        # .bin 是 0 / 1 的布尔值，true/false、1/0 都认成同一件事
        return Value(TYPE_BOOL, text.strip().lower() in ("1", "true", "yes", "on"))
    if value_type == TYPE_INT and suffix in SUFFIX_KINDS:
        try:
            return Value(TYPE_INT, parse_int_text(text.strip()))
        except (TypeError, ValueError):
            return Value(TYPE_STR, text)
    return Value(TYPE_STR, text)


def read_file_value(path: str, name: str) -> Value | None:
    suffix = os.path.splitext(name)[1].lower()
    if suffix not in SUFFIX_KINDS and suffix not in TEXT_SUFFIXES:
        return None  # 二进制、图片、办公文档这些只留结构，不硬读内容
    try:
        if os.path.getsize(path) > IMPORT_READ_LIMIT:
            return None
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            text = handle.read()
    except OSError:
        return None
    return value_from_text(text, name)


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
    skipped: list[str] = []
    _export_into(window.doc.root, base, errors, skipped)
    summary = f"已导出 {folders} 个文件夹、{files} 个文件：\n{base}"
    if skipped:
        summary += (
            f"\n\n跳过 {len(skipped)} 个只有结构的非文本文件（"
            + "、".join(skipped[:3])
            + ("…）" if len(skipped) > 3 else "）")
        )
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


def _export_into(
    node: Node, folder: str, errors: list[str], skipped: list[str] | None = None
) -> None:
    skipped = [] if skipped is None else skipped
    for child in node.children.values():
        target = os.path.join(folder, child.name)
        try:
            if child.children:
                os.makedirs(target, exist_ok=True)
                _export_into(child, target, errors, skipped)
                continue
            if not is_text_like(child.name) and CONTENT_VALUE_NAME not in child.values:
                # 导入时只留了结构的 zip / pptx：绝不能写个 0 字节文件把真文件顶掉
                skipped.append(child.name)
                continue
            os.makedirs(folder, exist_ok=True)
            with open(target, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(file_text(child))
        except OSError as error:
            errors.append(f"{target}：{error}")


def open_with_system(window, node: Node) -> None:
    """txt / zip / pptx 这类交给系统默认程序。

    不是"烤个副本就不管"：内容释放到文档旁边的 `<文档名>_temp_data` 释放区，
    路径跟着树走、关掉程序也还在；再用 QFileSystemWatcher 盯住它，
    外部程序一存盘就把内容读回节点，所以"在软件里保存"是真的有用的。
    """
    import sys

    text = file_text(node)
    if not text and not is_text_like(node.name):
        # 导入 zip / pptx 只留了结构，没有内容可给系统程序；硬开就是一个坏文件
        QtWidgets.QMessageBox.information(
            window,
            "没有内容可以打开",
            f"{node.name} 只是结构节点，没有内容。\n\n"
            "要真正打开它，用「导入文件夹结构」把文件读进来，\n"
            "或者在「值编辑器」里给它写内容。",
        )
        return
    path = anchor_workspace(window, node)
    if not path:
        return
    window.watch_temp_file(path, node.path)
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 — 就是要交给系统默认程序
        else:
            from qt import QtCore, QtGui

            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))
    except OSError as error:
        QtWidgets.QMessageBox.warning(window, "打开失败", f"没有程序能打开 {node.name}：{error}")
        return
    window.statusBar().showMessage(
        f"已用系统默认程序打开 {node.name}（在 {os.path.basename(workspace_root(window.doc))} 里改完保存会自动同步）"
    )


WORKSPACE_SUFFIX = "_temp_data"


def workspace_root(doc) -> str:
    """释放区：文档旁边的 `<文档名>_temp_data` 文件夹。

    放在文档同目录，好处是稳——关掉程序、重启、换天打开都还是那批真实文件，
    在记事本 / Office 里保存也不会因为临时目录被清而丢掉；
    文档还没导出成 .atree 时退回系统临时目录，不往乱七八糟的地方写。
    """
    source = getattr(doc, "source", None)
    if source:
        folder = os.path.dirname(os.path.abspath(source)) or os.getcwd()
        stem = os.path.splitext(os.path.basename(source))[0] or "Aurora-Tree"
        return os.path.join(folder, stem + WORKSPACE_SUFFIX)
    return os.path.join(tempfile.gettempdir(), "Aurora-Tree", "未命名" + WORKSPACE_SUFFIX)


def released_path(doc, node: Node | str) -> str:
    """节点在释放区里的路径：按它在树里的位置铺开，同名文件不会互相覆盖。"""
    source = node if isinstance(node, str) else node.path
    parts = [part for part in source.split("/") if part]
    parts = [safe_node_name(part) for part in parts] or ["document.txt"]
    return os.path.join(workspace_root(doc), *parts)


def resync_workspace(window) -> int:
    """强制刷新：把释放区里比文档新的文件读回节点。返回同步了几个。

    文档自己有未导出的改动时以文档为准，不去读回，免得把用户刚改的东西顶掉。
    """
    if getattr(window, "dirty", False):
        return 0
    if not getattr(window.doc, "source", None):
        return 0  # 还没导出成正式文档，释放区只是临时落脚，别把旧内容拉进新文档
    changed = 0
    for node in window.doc.root.walk():
        if node.is_root or node.children or not is_text_like(node.name):
            continue
        path = released_path(window.doc, node)
        if not os.path.exists(path):
            continue
        if sync_from_temp(window, path, node):
            changed += 1
    return changed


def drop_released(doc, node_path: str) -> None:
    """节点删掉 / 改名后，把释放区里那份旧文件一起收走，免得留幽灵文件。"""
    path = released_path(doc, node_path)
    try:
        if os.path.isdir(path):
            import shutil

            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def move_released(doc, old_path: str, new_path: str) -> None:
    """改名 / 移动时把已经改过的那份文件带走，别让外部修改白丢。"""
    old = released_path(doc, old_path)
    new = released_path(doc, new_path)
    if old == new or not os.path.exists(old):
        return
    try:
        os.makedirs(os.path.dirname(new), exist_ok=True)
        import shutil

        shutil.move(old, new)
    except OSError:
        pass


def _doc_saved_time(doc) -> float:
    """文档上次导出的时间，用来判断释放区里的文件是不是比文档还新。"""
    stamp = (getattr(doc, "meta", None) or {}).get("saved")
    if not stamp:
        return 0.0
    try:
        return _dt.datetime.fromisoformat(str(stamp)).timestamp()
    except ValueError:
        return 0.0


def _write_temp(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def sync_from_temp(window, path: str, node: Node) -> bool:
    """外部程序存盘后把释放区里的文件读回节点。返回是否真的有变化。"""
    if not is_text_like(node.name):
        return False  # zip / pptx 这种读回来是乱码，不入库
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            text = handle.read()
    except OSError:
        return False
    if text.replace("\r\n", "\n").rstrip("\n") == file_text(node).replace("\r\n", "\n").rstrip("\n"):
        return False
    node.values[CONTENT_VALUE_NAME] = value_from_text(text, node.name)
    window._mark_dirty()
    if node.parent is not None and node.parent.path == window.current_path:
        window._refresh_table()
        window._select_row(node.path)
    window.statusBar().showMessage(f"已把 {node.name} 的改动同步进文档")
    return True


def anchor_workspace(window, node: Node) -> str:
    """确保释放区存在，并把节点内容落到里面的真实文件上。

    - 释放区里的文件比文档还新（上次改完没同步就关了程序）→ 先读回文档
    - 其它情况按文档内容校准文件，保证文档是唯一真相
    """
    path = released_path(window.doc, node)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and is_text_like(node.name):
            newer = os.path.getmtime(path) > _doc_saved_time(window.doc) + 1
            if newer and sync_from_temp(window, path, node):
                return path
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                    current = handle.read()
            except OSError:
                current = None
            text = file_text(node)
            if current is not None and current.replace("\r\n", "\n").rstrip(
                "\n"
            ) == text.replace("\r\n", "\n").rstrip("\n"):
                return path
        _write_temp(path, file_text(node))
    except OSError as error:
        QtWidgets.QMessageBox.warning(window, "打开失败", f"写释放区出错：{error}")
        return ""
    return path


def file_text(node: Node) -> str:
    value = node.values.get(CONTENT_VALUE_NAME)
    if value is None and len(node.values) == 1:
        value = next(iter(node.values.values()))
    if value is None:
        return ""
    if value.type == TYPE_STR:
        return str(value.data)
    return value.display()
