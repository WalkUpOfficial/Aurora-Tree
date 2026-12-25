"""主窗口：把左树、右列表、菜单、对话框串起来。"""
from __future__ import annotations

import os
import sys

from version import __version__
from document import (
    FILE_FILTER,
    FILE_SUFFIX,
    FORMAT_VERSION,
    TYPE_INT,
    AuroraFormatError,
    Node,
    default_value,
    load,
    new_document,
    save,
)
from finder import FinderTree
from geometry import DEFAULT_WINDOW_SIZE, MIN_WINDOW_SIZE, initial_geometry
from kinds import (
    CONTENT_VALUE_NAME,
    FILE_KINDS,
    SYSTEM_FILE_KINDS,
    editor_kind_of_name,
    int_text,
    is_datafile,
    kind_of_name,
)
from menu import popup_menu, popup_menu_tree
from qt import QT_BINDING, ROLE_PATH, QtCore, QtGui, QtWidgets, apply_style
import transfer
from value_dialog import ValueDialog
from value_table import FileListTable

class MainWindow(QtWidgets.QMainWindow):
    """左侧路径树 + 右侧值表。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = new_document()
        self.current_path = "/"
        self.dirty = False

        self._build_actions()
        self._build_ui()
        self._apply_initial_geometry()
        self._refresh_all()

    # ---------------- 初始窗口：居中 + regedit 观感的默认尺寸 ----------------

    def _apply_initial_geometry(self) -> None:
        self.setMinimumSize(*MIN_WINDOW_SIZE)
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(*DEFAULT_WINDOW_SIZE)
            return
        area = screen.availableGeometry()
        x, y, width, height = initial_geometry(
            (area.x(), area.y(), area.width(), area.height())
        )
        self.resize(width, height)
        self.move(x, y)

    # ---------------- 构建 ----------------

    def _action(self, text, shortcut, slot, tip=""):
        action = QtGui.QAction(text, self)
        if shortcut is not None:
            action.setShortcut(shortcut)
        action.setStatusTip(tip or text)
        action.triggered.connect(slot)
        return action

    def _build_actions(self):
        self.act_new = self._action("新建", QtGui.QKeySequence.StandardKey.New, self.new_document)
        self.act_open = self._action("打开", QtGui.QKeySequence.StandardKey.Open, self.open_dialog)
        self.act_save = self._action("导出", QtGui.QKeySequence.StandardKey.Save, self.save)
        self.act_save_as = self._action(
            "导出为…", QtGui.QKeySequence.StandardKey.SaveAs, self.save_as
        )
        self.act_apply = self._action("补齐默认值", None, self.apply_defaults)
        self.act_validate = self._action("校验", QtGui.QKeySequence("F7"), self.validate_document)
        self.act_import = self._action("导入文件夹结构…", None, self.import_folder)
        self.act_export_files = self._action("导出为文件结构…", None, self.export_to_files)
        self.act_quit = self._action("退出", QtGui.QKeySequence.StandardKey.Quit, self.close)

        file_menu = self.menuBar().addMenu("文件")
        for action in (self.act_new, self.act_open, self.act_save, self.act_save_as):
            file_menu.addAction(action)
        file_menu.addSeparator()
        file_menu.addAction(self.act_import)
        file_menu.addAction(self.act_export_files)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        tool_menu = self.menuBar().addMenu("工具")
        tool_menu.addAction(self.act_apply)
        tool_menu.addAction(self.act_validate)

        help_menu = self.menuBar().addMenu("帮助")
        help_menu.addAction(self._action("关于", None, self.show_about))

        toolbar = self.addToolBar("主工具栏")
        toolbar.setMovable(False)
        for action in (self.act_new, self.act_open, self.act_save, self.act_apply, self.act_validate):
            toolbar.addAction(action)

    def _build_ui(self):
        self.tree = FinderTree()
        self.tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.pathSelected.connect(self._on_path_selected)
        self.tree.pathActivated.connect(self._on_path_activated)
        self.tree.renameRequested.connect(self.commit_rename)
        self._rename_shortcut = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_F2), self)
        self._rename_shortcut.setContext(QtCore.Qt.ShortcutContext.WindowShortcut)
        self._rename_shortcut.activated.connect(self._rename_current)

        right = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(6, 6, 6, 6)

        self.path_label = QtWidgets.QLabel("/")
        self.path_label.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
        )
        right_layout.addWidget(self.path_label)

        self.table = FileListTable(0, 3)
        self.table.setHorizontalHeaderLabels(["名称", "类型", "值"])
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.itemDoubleClicked.connect(self._on_value_double_clicked)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 200)
        self.table.setColumnWidth(1, 120)
        right_layout.addWidget(self.table, 1)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        splitter.addWidget(self.tree)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 700])
        self.setCentralWidget(splitter)
        self.statusBar().showMessage("就绪")

    # ---------------- 刷新 ----------------

    def _document_name(self) -> str:
        if self.doc.source:
            return os.path.basename(self.doc.source)
        return f"未命名{FILE_SUFFIX}"

    def _update_title(self):
        mark = " *" if self.dirty else ""
        self.setWindowTitle(f"{self._document_name()}{mark} — Aurora-Tree")

    def _refresh_all(self):
        self.tree.set_document(self.doc, self.current_path)
        self.current_path = self.tree.current_path()
        self._refresh_table()
        self._update_title()

    def _node_base(self, node: Node) -> int:
        """数据文件的整数进制跟着后缀走；文件夹和根一律十进制。"""
        if not is_datafile(node):
            return 10
        return kind_of_name(node.name)[1]

    def _refresh_table(self):
        node = self._node()
        shown = node.path.lstrip("/")
        self.path_label.setText(
            f"{self._document_name()}  ·  {shown}" if shown else self._document_name()
        )
        self.path_label.setToolTip(node.path)
        base = self._node_base(node)
        self.table.setRowCount(0)
        self.table.hover_row = -1
        for name, value in node.values.items():
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QtWidgets.QTableWidgetItem(name))
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(value.type))
            if value.type == TYPE_INT and base != 10:
                text = int_text(int(value.data), base)
            else:
                text = value.display()
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(text.replace("\n", " ⏎ ")))
        self.statusBar().showMessage(
            f"{len(node.values)} 个值  ·  全文档 {self.doc.value_count()} 个值"
        )

    def _node(self) -> Node:
        return self.doc.node(self.current_path) or self.doc.root

    def _mark_dirty(self):
        self.dirty = True
        self._update_title()

    # ---------------- 树交互 ----------------

    def _on_path_selected(self, path: str):
        self.current_path = path
        self._refresh_table()

    def _on_path_activated(self, path: str):
        self.current_path = path
        self.tree.setCurrentItem(self.tree.find(path))
        self._refresh_table()
        self._open_file()

    # ---------------- 新建 / 重命名（全部就地输入，不弹窗） ----------------

    def _current_folder(self) -> str:
        """新建时往哪个文件夹里放：选中的是文件夹就它自己，是文件就它的父级。"""
        node = self._node()
        if not is_datafile(node):
            return node.path
        return node.parent.path if node.parent is not None else "/"

    def _name_problem(self, name: str) -> str:
        if not name:
            return "名字不能为空。"
        if " = " in name or "/" in name or "\n" in name:
            return "名字里不能包含 “ = ”、斜杠或换行。"
        return ""

    def _unique_name(self, parent: Node, name: str) -> str:
        if name not in parent.children:
            return name
        stem, suffix = os.path.splitext(name)
        if not stem:
            stem, suffix = name, ""
        index = 2
        while True:
            candidate = f"{stem} ({index}){suffix}"
            if candidate not in parent.children:
                return candidate
            index += 1

    def _create_node(self, folder_path: str, name: str, value_type: str | None = None):
        parent = self.doc.ensure_node(folder_path)
        name = self._unique_name(parent, name)
        child = parent.add_child(name)
        if value_type is not None:
            # 文件里先放一个空内容，双击就能直接写文本 / 写数字
            child.values[CONTENT_VALUE_NAME] = default_value(value_type)
        self.current_path = child.path
        self._mark_dirty()
        self._refresh_all()
        self._begin_rename(child.path)

    def _begin_rename(self, path: str):
        self.tree.begin_rename(path)

    def _rename_current(self):
        if self.tree.state() == QtWidgets.QAbstractItemView.State.EditingState:
            return  # 正在输入名字，别自己打断自己
        item = self.tree.currentItem()
        if item is None:
            return
        if item.data(0, ROLE_PATH) == "/":
            self.statusBar().showMessage("根节点不用改名")
            return
        self.tree.begin_rename(item.data(0, ROLE_PATH))

    def commit_rename(self, path: str, text: str):
        # 等编辑器关掉再重建树，别在编辑过程中把 item 拆了
        QtCore.QTimer.singleShot(0, lambda: self._apply_rename(path, text))

    def _apply_rename(self, path: str, text: str):
        node = self.doc.node(path)
        if node is None or node.is_root:
            self._refresh_all()
            return
        name = (text or "").strip()
        if not name or name == node.name:
            self._refresh_all()
            return
        problem = self._name_problem(name)
        if problem:
            self._refresh_all()
            self.statusBar().showMessage(problem)
            return
        try:
            new_path = self.doc.rename_node(path, name)
        except ValueError as error:
            self._refresh_all()
            QtWidgets.QMessageBox.warning(self, "无法重命名", str(error))
            return
        if self.current_path == path or self.current_path.startswith(path + "/"):
            self.current_path = new_path + self.current_path[len(path):]
        self._mark_dirty()
        self._refresh_all()

    def _new_file_entries(self):
        """「新建」子菜单：先是我们的数据文件，再跟系统右键里那几种办公文件。"""
        entries = [{"key": "new.folder", "label": "文件夹"}, {"sep": True}]
        for index, (label, _default) in enumerate(FILE_KINDS):
            entries.append({"key": f"file:{index}", "label": label})
        entries.append({"sep": True})
        for index, (label, _default) in enumerate(SYSTEM_FILE_KINDS):
            entries.append({"key": f"sys:{index}", "label": label})
        return entries

    def _new_menu(self, folder_path: str, global_pos, anchor, extra=(), path: str = "/"):
        entries = [{"key": "new", "label": "新建", "children": self._new_file_entries()}]
        entries.extend(extra)
        chosen = popup_menu_tree(anchor, entries, global_pos)
        if chosen:
            self._run_menu_action(chosen, folder_path, path)

    def _run_menu_action(self, key: str, folder_path: str, path: str = "/"):
        if key == "new.folder":
            self._create_node(folder_path, "新建文件夹")
        elif key.startswith("file:"):
            _label, default = FILE_KINDS[int(key.split(":", 1)[1])]
            self._create_node(folder_path, default, kind_of_name(default)[0])
        elif key.startswith("sys:"):
            # 系统那几种办公文件只建空结构，导出时就是个空文件
            _label, default = SYSTEM_FILE_KINDS[int(key.split(":", 1)[1])]
            self._create_node(folder_path, default)
        elif key == "rename":
            self._begin_rename(path)
        elif key == "delete":
            self._delete_node(path)
        elif key == "copy":
            QtWidgets.QApplication.clipboard().setText(path)
            self.statusBar().showMessage(f"已复制 {path}")
        elif key == "import":
            self.import_folder()
        elif key == "export.files":
            self.export_to_files()
        elif key == "export.atree":
            self.save_as()

    def _tree_menu(self, pos):
        global_pos = self.tree.viewport().mapToGlobal(pos)
        item = self.tree.itemAt(pos)
        if item is None:
            # 空白处右键：就直接在当前的文件夹里新建
            self._new_menu(self._current_folder(), global_pos, self.tree)
            return
        self.tree.setCurrentItem(item)
        path = item.data(0, ROLE_PATH)
        node = self.doc.node(path)
        is_root = path == "/"
        kind = "数据文件" if is_datafile(node) else "文件夹"
        folder = (
            path
            if not is_datafile(node)
            else (node.parent.path if node.parent is not None else "/")
        )
        extra = [
            {"sep": True},
            {"key": "rename", "label": "重命名（F2）", "enabled": not is_root},
            {"key": "delete", "label": f"删除{kind}", "enabled": not is_root},
            {"sep": True},
            {"key": "copy", "label": "复制路径"},
            {"sep": True},
            {"key": "import", "label": "导入文件夹结构…"},
            {"key": "export.files", "label": "导出为文件结构…"},
            {"key": "export.atree", "label": "导出为 .atree 文件…"},
        ]
        self._new_menu(folder, global_pos, self.tree, extra=extra, path=path)

    # ---------------- 打开数据文件 ----------------

    def _open_file(self, node: Node | None = None):
        """双击数据文件就打开它的内容：文本写文本，数字写数字。"""
        if node is None:
            node = self._node()
        if not is_datafile(node):
            return
        self.current_path = node.path
        self._refresh_table()
        if node.values:
            self._edit_value(next(iter(node.values)))
            return
        self._mark_dirty()
        node.values[CONTENT_VALUE_NAME] = default_value(kind_of_name(node.name)[0])
        self._refresh_table()
        self._edit_value(CONTENT_VALUE_NAME)

    def _delete_node(self, path: str):
        node = self.doc.node(path)
        if node is None or node.is_root:
            return
        kind = "数据文件" if is_datafile(node) else "文件夹"
        answer = QtWidgets.QMessageBox.question(
            self, f"删除{kind}", f"删除{kind} {path}？里面的内容会一起删掉，此操作不可撤销。"
        )
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        parent_path = node.parent.path
        self.doc.remove_node(path)
        if self.current_path == path or self.current_path.startswith(path + "/"):
            self.current_path = parent_path
        self._mark_dirty()
        self._refresh_all()

    # ---------------- 值交互 ----------------

    def _selected_value_name(self):
        item = self.table.currentItem()
        if item is None:
            return None
        return self.table.item(item.row(), 0).text()

    def _on_value_double_clicked(self, item):
        self._edit_value(self.table.item(item.row(), 0).text())

    def _table_menu(self, pos):
        global_pos = self.table.viewport().mapToGlobal(pos)
        if self.table.itemAt(pos) is None:
            # 列表空白处右键：同样可以新建
            self._new_menu(self._current_folder(), global_pos, self.table)
            return
        name = self._selected_value_name()
        has_selection = name is not None
        entries = [
            ("item", "新建值…", True),
            ("item", "编辑…", has_selection),
            ("item", "删除值", has_selection),
        ]
        chosen = popup_menu(self.table, entries, global_pos)
        if chosen == 0:
            self._add_value()
        elif chosen == 1 and has_selection:
            self._edit_value(name)
        elif chosen == 2 and has_selection:
            self._delete_value(name)

    def _locked_kind(self, node: Node) -> str | None:
        """数据文件的值类型由文件本身决定，编辑时不再让用户挑类型。"""
        if not is_datafile(node):
            return None
        return editor_kind_of_name(node.name)

    def _add_value(self):
        node = self._node()
        dialog = ValueDialog(
            self,
            name="新值",
            value=None,
            base=self._node_base(node),
            locked_kind=self._locked_kind(node),
        )
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        name = dialog.value_name()
        if not name:
            QtWidgets.QMessageBox.warning(self, "名字不合法", "值的名字不能为空。")
            return
        if " = " in name or "/" in name:
            QtWidgets.QMessageBox.warning(self, "名字不合法", "名字里不能包含 “ = ” 或斜杠。")
            return
        if name in node.values:
            QtWidgets.QMessageBox.warning(self, "重名", f"“{name}”已经存在。")
            return
        node.values[name] = dialog.value
        self._mark_dirty()
        self._refresh_table()

    def _edit_value(self, name: str):
        node = self._node()
        value = node.values.get(name)
        if value is None:
            return
        dialog = ValueDialog(
            self,
            name=name,
            value=value,
            base=self._node_base(node),
            locked_kind=self._locked_kind(node),
        )
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        node.values[name] = dialog.value
        self._mark_dirty()
        self._refresh_table()

    def _delete_value(self, name: str):
        node = self._node()
        if name not in node.values:
            return
        answer = QtWidgets.QMessageBox.question(self, "删除值", f"删除值“{name}”？")
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        del node.values[name]
        self._mark_dirty()
        self._refresh_table()

    # ---------------- 文件 ----------------

    def new_document(self):
        if not self._confirm_discard():
            return
        self.doc = new_document()
        self.current_path = "/"
        self.dirty = False
        self.tree.set_auto_expand(True)
        self._refresh_all()
        self.statusBar().showMessage("已新建文档")

    def open_dialog(self):
        if not self._confirm_discard():
            return
        path, _selected = QtWidgets.QFileDialog.getOpenFileName(self, "打开文档", "", FILE_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> bool:
        try:
            doc = load(path)
        except (OSError, AuroraFormatError) as error:
            QtWidgets.QMessageBox.critical(self, "打开失败", str(error))
            return False
        self.doc = doc
        self.current_path = "/"
        self.dirty = False
        self.tree.set_auto_expand(sum(1 for _ in doc.root.walk()) <= 1500)
        self._refresh_all()
        errors = sum(1 for issue in self.doc.validate() if issue.is_error)
        message = f"已打开 {os.path.basename(path)}"
        if errors:
            message += f"，校验发现 {errors} 处错误"
        self.statusBar().showMessage(message)
        return True

    def save(self) -> bool:
        if not self.doc.source:
            return self.save_as()
        return self._write(self.doc.source)

    def save_as(self) -> bool:
        default = self.doc.source or f"settings{FILE_SUFFIX}"
        path, _selected = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出为 .atree 文件", default, FILE_FILTER
        )
        if not path:
            return False
        if not path.lower().endswith(FILE_SUFFIX):
            path += FILE_SUFFIX
        return self._write(path)

    def _write(self, path: str) -> bool:
        try:
            save(self.doc, path)
        except OSError as error:
            QtWidgets.QMessageBox.critical(self, "导出失败", str(error))
            return False
        self.dirty = False
        self._update_title()
        self.statusBar().showMessage(f"已导出到 {path}")
        return True

    # ---------------- 导入 / 导出真实文件结构 ----------------

    def import_folder(self):
        transfer.import_folder(self)

    def export_to_files(self):
        transfer.export_to_files(self)

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("尚未导出")
        box.setText(f"{self._document_name()} 有还没导出的修改，要先导出吗？")
        box.setStandardButtons(
            QtWidgets.QMessageBox.StandardButton.Save
            | QtWidgets.QMessageBox.StandardButton.Discard
            | QtWidgets.QMessageBox.StandardButton.Cancel
        )
        box.button(QtWidgets.QMessageBox.StandardButton.Save).setText("导出")
        box.button(QtWidgets.QMessageBox.StandardButton.Discard).setText("不导出")
        box.button(QtWidgets.QMessageBox.StandardButton.Cancel).setText("取消")
        choice = box.exec()
        if choice == QtWidgets.QMessageBox.StandardButton.Save:
            return self.save()
        return choice == QtWidgets.QMessageBox.StandardButton.Discard

    def closeEvent(self, event):
        if self._confirm_discard():
            event.accept()
        else:
            event.ignore()

    # ---------------- 工具 ----------------

    def apply_defaults(self):
        added = self.doc.apply_schema()
        if added:
            self._mark_dirty()
            self._refresh_all()
        lines = "\n".join(added) if added else "没有需要补齐的值。"
        QtWidgets.QMessageBox.information(self, "补齐默认值", f"补齐 {len(added)} 项：\n\n{lines}")

    def validate_document(self):
        issues = self.doc.validate()
        errors = [issue for issue in issues if issue.is_error]
        warnings = [issue for issue in issues if not issue.is_error]
        if not issues:
            QtWidgets.QMessageBox.information(self, "校验通过", "文档与 schema 完全一致。")
            return
        box = QtWidgets.QMessageBox(self)
        box.setIcon(
            QtWidgets.QMessageBox.Icon.Warning
            if errors
            else QtWidgets.QMessageBox.Icon.Information
        )
        box.setWindowTitle("校验结果")
        box.setText(f"错误 {len(errors)} 项，警告 {len(warnings)} 项。")
        box.setDetailedText("\n".join(str(issue) for issue in issues))
        box.exec()

    def show_about(self):
        QtWidgets.QMessageBox.about(
            self,
            "关于 Aurora-Tree",
            "<b>Aurora-Tree</b><br>树状结构的 GUI 数据存储编辑器<br><br>"
            f"版本 {__version__}　格式 {FORMAT_VERSION}　扩展名 {FILE_SUFFIX}<br>"
            f"Qt 绑定 {QT_BINDING}<br>MIT License · WalkUp",
        )


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QtWidgets.QApplication(argv)
    app.setApplicationName("Aurora-Tree")
    app.setApplicationVersion(__version__)
    apply_style(app)

    window = MainWindow()
    window.show()
    for arg in argv[1:]:
        if arg.startswith("-"):
            continue
        if os.path.isfile(arg):
            window.open_path(arg)
            break
    return app.exec()
