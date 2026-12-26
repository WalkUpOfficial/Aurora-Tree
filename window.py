"""主窗口：把左树、右列表、菜单、对话框串起来。"""
from __future__ import annotations

import hashlib
import os
import sys

from version import __version__
from BinFiler import BinDialog
import document
from document import (
    FILE_FILTER,
    FILE_SUFFIX,
    FORMAT_VERSION,
    TYPE_BOOL,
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
    opens_with_system,
    type_label_of_name,
)
from menu import popup_menu_tree
import progress
import props
from qt import QT_BINDING, ROLE_PATH, QtCore, QtGui, QtWidgets, apply_style
import transfer
from value_dialog import ValueDialog
from value_table import FileListTable


class _PathEdit(QtWidgets.QLineEdit):
    """顶上的路径条：像资源管理器地址栏那样，直接敲路径就能跳过去。"""

    escaped = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("root\\Window\\Toolbar")

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.escaped.emit()
            return
        super().keyPressEvent(event)


class MainWindow(QtWidgets.QMainWindow):
    """左侧路径树 + 右侧值表。"""

    def __init__(self, parent=None, on_step=None):
        super().__init__(parent)
        # 构建过程中的进度回调：(百分比, 文案) → 喂给加载窗
        self._on_step = on_step
        self.doc = new_document()
        self.current_path = "/"
        self.dirty = False
        # 新建 / 改名时树会临时选到新条目上，这段时间别把它当成“导航进去”
        self._nav_guard = False
        self._stay_in_pane: str | None = None
        # 内部剪贴板：复制存整棵子树，剪切只记路径
        self._clipboard: dict | None = None
        # 最后一次操作的视图："table" / "tree"，F2 用它决定改哪边
        self._last_pane = "table"
        # 交给系统程序打开的文件：镜像路径 → 节点路径，配合 watcher 做写回
        self._temp_nodes: dict[str, str] = {}
        self._temp_watcher = QtCore.QFileSystemWatcher(self)
        self._temp_watcher.fileChanged.connect(self._on_temp_changed)
        self._temp_watcher.directoryChanged.connect(self._on_temp_dir_changed)

        self._step(6, "正在准备界面…")
        self._build_actions()
        self._step(25)
        self._build_ui()
        self._step(55)
        self._apply_initial_geometry()
        self._step(68)
        self._refresh_all()
        self._step(92)

    def _step(self, percent: int, text: str | None = None) -> None:
        """把构建进度报给加载窗；没人接就什么都不做。"""
        if self._on_step is not None:
            self._on_step(percent, text)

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

    # ---------------- F5 强制刷新 ----------------

    def _teardown_ui(self) -> None:
        """把窗口内部的东西全部拆掉：菜单、工具栏、中央组件、动作、快捷键。

        先摘掉快捷键再删，否则新旧两套 F2 / F5 会撞成"重复快捷键"。
        """
        for shortcut in self.findChildren(QtGui.QShortcut):
            shortcut.setEnabled(False)
            shortcut.setParent(None)
            shortcut.deleteLater()
        for action in self.findChildren(QtGui.QAction):
            action.setShortcuts([])
            action.setParent(None)
            action.deleteLater()
        bar = self.menuBar()
        bar.clear()
        for menu in bar.findChildren(QtWidgets.QMenu):
            menu.setParent(None)
            menu.deleteLater()
        for toolbar in self.findChildren(QtWidgets.QToolBar):
            self.removeToolBar(toolbar)
            toolbar.setParent(None)
            toolbar.deleteLater()
        central = self.takeCentralWidget()
        if central is not None:
            central.setParent(None)
            central.deleteLater()
        model = getattr(self, "_path_completions", None)
        if model is not None:
            model.setStringList([])
            model.deleteLater()
            self._path_completions = None

    def reload(self) -> None:
        """F5：文档从磁盘重读、释放区重新对齐，界面整套重建。"""
        if getattr(self, "_reloading", False):
            return  # 重建途中又按一次 F5，别自套自
        if not self._confirm_discard():
            return
        self._reloading = True
        busy = progress.show_progress("正在重新加载…", self)
        try:
            self._reload_now(busy)
        finally:
            self._reloading = False
            progress.close_progress(busy)

    def _reload_now(self, busy=None) -> None:
        def step(percent: int, text: str | None = None) -> None:
            progress.set_percent(busy, percent, text)

        source = self.doc.source
        keep_path = self.current_path
        step(5, "正在清理旧界面…")
        self._reset_temp_watch()
        self._teardown_ui()
        step(22, "正在读取文档…")
        if source and os.path.exists(source):
            try:
                self.doc = load(source)
            except (OSError, AuroraFormatError) as error:
                QtWidgets.QMessageBox.critical(self, "重新加载失败", str(error))
                self.doc = new_document()
                source = None
        else:
            self.doc = new_document()
        self.current_path = keep_path if self.doc.node(keep_path) else "/"
        self.dirty = False
        step(46, "正在重建菜单与工具栏…")
        self._build_actions()
        step(60, "正在重建界面…")
        self._build_ui()
        step(80, "正在刷新列表…")
        self._refresh_all()
        step(92, "正在对齐释放区…")
        pulled = transfer.resync_workspace(self)
        if pulled:
            self._refresh_table()
            self.statusBar().showMessage(f"已强制刷新：界面重建，从释放区同步回 {pulled} 个文件")
        else:
            self.statusBar().showMessage("已强制刷新：界面、文档与释放区全部重新加载")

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
        # F5 强制刷新：整个窗口拆了重建，文档从磁盘重读，释放区也重新对齐
        self.act_refresh = self._action(
            "刷新（重新加载窗口）",
            QtGui.QKeySequence("F5"),
            lambda: self.reload(),
            "清空窗口内部组件并重新加载文档与释放区",
        )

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
        tool_menu.addAction(self.act_refresh)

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
        self.tree.installEventFilter(self)

        right = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(6, 6, 6, 6)

        self.path_edit = _PathEdit()
        self.path_edit.setToolTip("可以直接输入路径跳过去，例如 root\\Window\\Toolbar")
        self.path_edit.returnPressed.connect(self._commit_path_input)
        self.path_edit.escaped.connect(self._cancel_path_input)
        # 敲字就给提示：把文档里现有的路径列出来，选一个直接跳过去
        self._path_completions = QtCore.QStringListModel(["root"], self)
        completer = QtWidgets.QCompleter(self._path_completions, self)
        completer.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(QtCore.Qt.MatchFlag.MatchStartsWith)
        completer.activated.connect(self._commit_path_input)
        self.path_edit.setCompleter(completer)
        right_layout.addWidget(self.path_edit)

        self.table = FileListTable(0, 3)
        self.table.setHorizontalHeaderLabels(["名称", "类型", "值"])
        # 表头文字靠左，跟注册表编辑器 / 资源管理器一致（默认是居中）
        for column in range(3):
            cell = self.table.horizontalHeaderItem(column)
            if cell is not None:
                cell.setTextAlignment(
                    int(
                        QtCore.Qt.AlignmentFlag.AlignLeft
                        | QtCore.Qt.AlignmentFlag.AlignVCenter
                    )
                )
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.itemDoubleClicked.connect(self._on_value_double_clicked)
        self.table.renameRequested.connect(self.commit_rename)
        # F2 要知道最后一次动的是哪边：给两个视图装焦点监听
        self.table.installEventFilter(self)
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
        self._refresh_completions()
        self._refresh_table()
        self._update_title()

    def _refresh_completions(self):
        paths = [self._path_text(node.path) for node in self.doc.root.walk()]
        self._path_completions.setStringList(paths)

    def _node_base(self, node: Node) -> int:
        """数据文件的整数进制跟着后缀走；文件夹和根一律十进制。"""
        if not is_datafile(node):
            return 10
        return kind_of_name(node.name)[1]

    def _type_text(self, node: Node) -> str:
        """右边列表的「类型」列：文件夹就写文件夹，文件写它属于哪种数据文件。"""
        if not is_datafile(node):
            return "文件夹"
        return type_label_of_name(node.name)

    def _value_text(self, node: Node) -> str:
        if not is_datafile(node):
            return ""
        value = node.values.get(CONTENT_VALUE_NAME)
        if value is None:
            return ""
        if value.type == TYPE_INT:
            base = kind_of_name(node.name)[1]
            if base != 10:
                return int_text(int(value.data), base)
        return value.display().replace("\n", " ⏎ ")

    def _path_text(self, path: str | None = None) -> str:
        """路径条上显示的写法：反斜杠，跟树顶的 root 对齐。"""
        raw = (self._node().path if path is None else path).strip("/")
        return "root\\" + raw.replace("/", "\\") if raw else "root"

    def _refresh_table(self):
        node = self._node()
        text = self._path_text()
        # 正在地址栏里敲字时别被刷新覆盖
        if not self.path_edit.hasFocus():
            self.path_edit.setText(text)
        self.path_edit.setToolTip(f"{text}　（可直接输入路径，回车跳转）")
        # 灌数据的这段不要当成"用户改名"
        self.table.setRowCount(0)
        self.table.hover_row = -1
        # 跟资源管理器一样：右边列的是这个文件夹里的子文件夹和文件，不是文件内容
        children = sorted(
            node.children.values(), key=lambda item: (is_datafile(item), item.name.lower())
        )
        for child in children:
            row = self.table.rowCount()
            self.table.insertRow(row)
            name_item = QtWidgets.QTableWidgetItem(child.name)
            name_item.setData(ROLE_PATH, child.path)
            # 图标跟左边的树一样，全部向系统要
            name_item.setIcon(
                self.tree.icon_for(child.name, not is_datafile(child))
            )
            # 允许就地改名：F2 在列表里直接改，跟资源管理器一样
            name_item.setFlags(
                name_item.flags() | QtCore.Qt.ItemFlag.ItemIsEditable
            )
            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(self._type_text(child)))
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(self._value_text(child)))
        folders = sum(1 for child in children if not is_datafile(child))
        self.statusBar().showMessage(
            f"{folders} 个文件夹、{len(children) - folders} 个文件  ·  "
            f"全文档 {sum(1 for _ in self.doc.root.walk()) - 1} 个条目"
        )

    def _node(self) -> Node:
        return self.doc.node(self.current_path) or self.doc.root

    def _mark_dirty(self):
        self.dirty = True
        self._update_title()

    # ---------------- 树交互 ----------------

    def _on_path_selected(self, path: str):
        if self._nav_guard:
            return  # 刚新建 / 改名，树里选中新条目只是为了就地改名，不是要进去
        node = self.doc.node(path)
        if node is not None and is_datafile(node):
            # 文件不是文件夹：左树点到文件时，右栏留在它所在的文件夹并选中它
            self.current_path = self._parent_path(node)
            self._refresh_table()
            self._select_row(path)
            return
        self.current_path = path
        self._refresh_table()

    # ---------------- 地址栏：敲路径直接跳 ----------------

    @staticmethod
    def _parse_path(text: str) -> str:
        """root/Window/Toolbar、/Window/Toolbar、Window\\Toolbar 都认。"""
        raw = (text or "").replace("\\", "/").strip()
        parts = [part for part in raw.split("/") if part not in ("", ".")]
        if parts and parts[0].lower() == "root":
            parts = parts[1:]
        return "/" + "/".join(parts)

    def _resolve_node(self, path: str):
        node = self.doc.node(path)
        if node is not None:
            return node
        # 大小写敲错了也尽量找得到
        current = self.doc.root
        for segment in [part for part in path.split("/") if part]:
            child = current.children.get(segment)
            if child is None:
                lowered = segment.lower()
                for candidate in current.children.values():
                    if candidate.name.lower() == lowered:
                        child = candidate
                        break
            if child is None:
                return None
            current = child
        return current

    def _commit_path_input(self):
        text = self.path_edit.text().strip()
        path = self._parse_path(text)
        node = self._resolve_node(path)
        if node is None:
            self.statusBar().showMessage(f"没有这个路径：{text or '（空）'}")
            return
        if is_datafile(node):
            # 路径指到文件：进它所在的文件夹，再把这个文件选中
            folder = node.parent.path if node.parent is not None else "/"
            self._goto_path(folder)
            self._select_row(node.path)
            return
        self._goto_path(node.path)

    def _cancel_path_input(self):
        self.path_edit.setText(self._path_text())
        self.path_edit.clearFocus()

    def _goto_path(self, path: str):
        self.current_path = path
        self._refresh_all()
        item = self.tree.find(path)
        if item is not None:
            self.tree.scrollToItem(item)

    def _on_path_activated(self, path: str):
        """双击树里的条目：文件夹展开进去；文件就是「打开」——弹它的值编辑器。"""
        node = self.doc.node(path)
        if node is None:
            return
        if is_datafile(node):
            self.tree.setCurrentItem(self.tree.find(path))
            self._open_node_file(node)
            return
        self.current_path = path
        self.tree.setCurrentItem(self.tree.find(path))
        self._refresh_table()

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
        self.current_path = folder_path
        self._mark_dirty()
        self._refresh_all()
        # 就地改名：名字直接出现在右边列表这一行里，界面仍旧停在这个文件夹
        self._stay_in_pane = folder_path
        self._select_row(child.path)
        if not self._table_begin_rename(child.path):
            # 列表里没有这一行（例如列表不在这个文件夹）才退回树里改
            self._nav_guard = True
            try:
                self._begin_rename(child.path)
            finally:
                self._nav_guard = False

    def _table_begin_rename(self, path: str) -> bool:
        self.table.setFocus()
        return self.table.begin_rename(path)

    def _begin_rename(self, path: str):
        self.tree.begin_rename(path)

    def _rename_current(self):
        # 焦点在右边列表里，就在列表里就地改名；焦点在树上才改树里的那一行
        if self.table.state() == QtWidgets.QAbstractItemView.State.EditingState:
            return
        if self.tree.state() == QtWidgets.QAbstractItemView.State.EditingState:
            return
        if self._pane_has_focus("table"):
            path = self._selected_row_path()
            if path:
                self._begin_table_rename(path)
                return
        item = self.tree.currentItem()
        if item is None:
            return
        if item.data(0, ROLE_PATH) == "/":
            self.statusBar().showMessage("根节点不用改名")
            return
        self._begin_rename(item.data(0, ROLE_PATH))

    def _pane_has_focus(self, pane: str) -> bool:
        """哪个视图该响应 F2：谁有焦点听谁的，都没焦点就听最后一次操作的。"""
        if pane == "table":
            if self.table.hasFocus():
                return True
            return not self.tree.hasFocus() and self._last_pane == "table"
        return self.tree.hasFocus() or (
            not self.table.hasFocus() and self._last_pane == "tree"
        )

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.FocusIn:
            if watched is self.table:
                self._last_pane = "table"
            elif watched is self.tree:
                self._last_pane = "tree"
        return super().eventFilter(watched, event)

    def changeEvent(self, event):
        # 从记事本 / Office 切回来时补一遍：那边"写新文件再替换"，watcher 偶尔漏一次
        if (
            event.type() == QtCore.QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and self._temp_nodes
        ):
            QtCore.QTimer.singleShot(250, self._sync_all_temp)
        super().changeEvent(event)

    def _selected_row_path(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            rows = [index.row() for index in self.table.selectedIndexes()]
            row = rows[0] if rows else -1
        if row < 0:
            return None
        cell = self.table.item(row, 0)
        if cell is None:
            return None
        return cell.data(ROLE_PATH)

    def _begin_table_rename(self, path: str):
        """在右边列表里就地改名：编辑框就落在这一行上，不是跑到左树去。"""
        self.table.setFocus()
        self.table.begin_rename(path)

    def commit_rename(self, path: str, text: str):
        # 等编辑器关掉再重建树，别在编辑过程中把 item 拆了
        QtCore.QTimer.singleShot(0, lambda: self._apply_rename(path, text))

    def _apply_rename(self, path: str, text: str):
        # 新建后紧接着就地改名的情况：改完仍旧留在原来那个文件夹里
        pane = self._stay_in_pane
        self._stay_in_pane = None
        node = self.doc.node(path)
        if node is None or node.is_root:
            self._finish_rename(None, pane)
            return
        name = (text or "").strip()
        if not name or name == node.name:
            self._finish_rename(path, pane)
            return
        problem = self._name_problem(name)
        if problem:
            self._finish_rename(path, pane)
            self.statusBar().showMessage(problem)
            return
        try:
            new_path = self.doc.rename_node(path, name)
        except ValueError as error:
            self._finish_rename(path, pane)
            QtWidgets.QMessageBox.warning(self, "无法重命名", str(error))
            return
        if self.current_path == path or self.current_path.startswith(path + "/"):
            self.current_path = new_path + self.current_path[len(path):]
        transfer.move_released(self.doc, path, new_path)
        for watched, node_path in list(self._temp_nodes.items()):
            if node_path == path or node_path.startswith(path + "/"):
                self._temp_nodes[watched] = new_path + node_path[len(path):]
        self._mark_dirty()
        self._finish_rename(new_path, pane)

    def _finish_rename(self, select_path: str | None, pane: str | None):
        self._refresh_all()
        if pane is None:
            return
        # 树选回原来那个文件夹（会顺带把右栏刷成它），再把新条目在列表里选中
        target = self.tree.find(pane)
        if target is not None:
            self.tree.setCurrentItem(target)
        self._select_row(select_path)

    def _select_row(self, path: str | None):
        if not path:
            return
        for row in range(self.table.rowCount()):
            cell = self.table.item(row, 0)
            if cell is not None and cell.data(ROLE_PATH) == path:
                self.table.selectRow(row)
                self.table.scrollToItem(cell)
                return

    def _new_file_entries(self):
        """「新建」子菜单：先是我们的数据文件，再跟系统右键里那几种办公文件。"""
        entries = [{"key": "new.folder", "label": "文件夹"}, {"sep": True}]
        for index, (label, _default) in enumerate(FILE_KINDS):
            entries.append({"key": f"file:{index}", "label": label})
        entries.append({"sep": True})
        for index, (label, _default) in enumerate(SYSTEM_FILE_KINDS):
            entries.append({"key": f"sys:{index}", "label": label})
        return entries

    def _new_menu(self, folder_path: str, global_pos, anchor):
        """空白处右键：只有「新建」这一项，选了就在这个文件夹里建。"""
        entries = [{"key": "new", "label": "新建", "children": self._new_file_entries()}]
        chosen = popup_menu_tree(anchor, entries, global_pos)
        if chosen:
            self._run_menu_action(chosen, folder_path)

    def _run_menu_action(self, key: str, folder_path: str):
        if key == "new.folder":
            self._create_node(folder_path, "新建文件夹")
        elif key.startswith("file:"):
            _label, default = FILE_KINDS[int(key.split(":", 1)[1])]
            self._create_node(folder_path, default, kind_of_name(default)[0])
        elif key.startswith("sys:"):
            # 系统那几种办公文件只建空结构，导出时就是个空文件
            _label, default = SYSTEM_FILE_KINDS[int(key.split(":", 1)[1])]
            self._create_node(folder_path, default)

    def _node_menu(self, path: str, global_pos, anchor):
        node = self.doc.node(path)
        if node is None:
            self._new_menu(self._current_folder(), global_pos, anchor)
            return
        chosen = popup_menu_tree(anchor, self._node_entries(node, path), global_pos)
        if chosen:
            self._run_node_action(chosen, path)

    def _node_entries(self, node: Node, path: str):
        """右键菜单：照资源管理器的顺序来，不要自作主张加别的。"""
        is_root = path == "/"
        is_file = is_datafile(node)
        return [
            {"key": "open", "label": "打开"},
            {"key": "delete", "label": "删除", "enabled": not is_root},
            {"key": "rename", "label": "重命名（F2）", "enabled": not is_root},
            {
                "key": "openwith",
                "label": "打开方式",
                "enabled": is_file,
                "children": [
                    {"key": "openwith.value", "label": "值编辑器…"},
                    {"key": "openwith.system", "label": "系统默认程序…"},
                    {"key": "openwith.text", "label": "文本查看…"},
                ],
            },
            {"key": "copy", "label": "复制", "enabled": not is_root},
            {"key": "paste", "label": "粘贴", "enabled": self._can_paste()},
            {"sep": True},
            {"key": "cut", "label": "剪切", "enabled": not is_root},
            {
                "key": "export",
                "label": "导出为",
                "children": [
                    {"key": "export.files", "label": "文件结构…"},
                    {"key": "export.atree", "label": ".atree 文件…"},
                ],
            },
            {"key": "verify", "label": "校验文件"},
            {"key": "sha256", "label": "拾取 SHA256（哈希）"},
            {"sep": True},
            {"key": "props", "label": "属性"},
        ]

    def _run_node_action(self, key: str, path: str):
        node = self.doc.node(path)
        if node is None:
            return
        folder_path = path if not is_datafile(node) else self._parent_path(node)
        if key == "open":
            self._open_node(path)
        elif key == "delete":
            self._delete_node(path)
        elif key == "rename":
            self._begin_rename(path)
        elif key == "openwith.value":
            self._open_file(node)
        elif key == "openwith.system":
            transfer.open_with_system(self, node)
        elif key == "openwith.text":
            props.show_text_view(
                self, f"{node.name} — 文本查看", document.node_text(node)
            )
        elif key == "copy":
            self._clipboard = {"mode": "copy", "node": document.clone_node(node)}
            self.statusBar().showMessage(f"已复制 {node.name}")
        elif key == "cut":
            self._clipboard = {"mode": "cut", "path": path}
            self.statusBar().showMessage(f"已剪切 {node.name}")
        elif key == "paste":
            self._paste_into(folder_path)
        elif key == "export.files":
            self.export_to_files()
        elif key == "export.atree":
            self.save_as()
        elif key == "verify":
            self._verify_node(path)
        elif key == "sha256":
            self._pick_sha256(node)
        elif key == "props":
            props.show_properties(self, self.doc, node)

    @staticmethod
    def _parent_path(node: Node) -> str:
        return node.parent.path if node.parent is not None else "/"

    def _open_node(self, path: str):
        """打开：文件夹就进去；文件按类型——我们的数据文件进值编辑器，其余交系统程序。"""
        node = self.doc.node(path)
        if node is None:
            return
        if is_datafile(node):
            self._open_node_file(node)
            return
        self.current_path = path
        self._refresh_all()
        item = self.tree.find(path)
        if item is not None:
            item.setExpanded(True)

    def _open_node_file(self, node: Node):
        """双击文件的分流：.str/.int/.hex/.oct/.bin 用值编辑器，txt/zip/pptx 用系统程序。"""
        if opens_with_system(node.name):
            transfer.open_with_system(self, node)
            return
        self._open_file(node)

    # ---------------- 系统程序打开后的写回 ----------------

    def watch_temp_file(self, path: str, node_path: str) -> None:
        """盯着镜像文件：外部程序一存盘就同步回文档，不是打开完就不管。"""
        self._temp_nodes[path] = node_path
        folder = os.path.dirname(path)
        if folder not in self._temp_watcher.directories():
            self._temp_watcher.addPath(folder)
        if path not in self._temp_watcher.files():
            self._temp_watcher.addPath(path)

    def _on_temp_changed(self, path: str) -> None:
        # 编辑器多是"写新文件再替换"，路径会短暂消失，等一下再读并重新挂上
        QtCore.QTimer.singleShot(300, lambda: self._sync_temp(path))

    def _on_temp_dir_changed(self, folder: str) -> None:
        for path in [p for p in self._temp_nodes if os.path.dirname(p) == folder]:
            QtCore.QTimer.singleShot(300, lambda p=path: self._sync_temp(p))

    def _sync_temp(self, path: str) -> None:
        node_path = self._temp_nodes.get(path)
        if node_path is None:
            return
        node = self.doc.node(node_path)
        if node is None:
            self._temp_nodes.pop(path, None)
            return
        if path not in self._temp_watcher.files() and os.path.exists(path):
            self._temp_watcher.addPath(path)
        transfer.sync_from_temp(self, path, node)

    def _sync_all_temp(self) -> None:
        """切回本窗口时补一遍：编辑器替换文件时 watcher 有可能漏一次。"""
        for path in list(self._temp_nodes):
            self._sync_temp(path)

    def _reset_temp_watch(self) -> None:
        watched = list(self._temp_nodes)
        if watched:
            self._temp_watcher.removePaths(watched)
        folders = self._temp_watcher.directories()
        if folders:
            self._temp_watcher.removePaths(folders)
        self._temp_nodes.clear()

    def _rebase_temp_watch(self) -> None:
        """文档换了存放位置（导出到别处）后，释放区跟着搬，监视也要重挂。"""
        for old, node_path in list(self._temp_nodes.items()):
            node = self.doc.node(node_path)
            if node is None:
                self._temp_nodes.pop(old, None)
                self._temp_watcher.removePath(old)
                continue
            new = transfer.released_path(self.doc, node)
            if new == old:
                continue
            self._temp_nodes.pop(old, None)
            self._temp_watcher.removePath(old)
            nosed = transfer.anchor_workspace(self, node)
            if nosed:
                self.watch_temp_file(nosed, node.path)

    # ---------------- 复制 / 粘贴 / 剪切 ----------------

    def _can_paste(self) -> bool:
        return self._clipboard is not None

    def _paste_into(self, folder_path: str):
        clip = self._clipboard
        target = self.doc.ensure_node(folder_path)
        if clip is None or target is None:
            return
        if clip["mode"] == "copy":
            source = clip["node"]
            name = self._unique_name(target, source.name)
            clone = document.clone_node(source, target)
            clone.name = name
            target.children[name] = clone
            self._mark_dirty()
            self._refresh_all()
            self._select_row(clone.path)
            self.statusBar().showMessage(f"已粘贴到 {folder_path}")
            return
        # 剪切：把原节点整个挪过来
        source_node = self.doc.node(clip["path"])
        if source_node is None or source_node.is_root:
            self._clipboard = None
            self.statusBar().showMessage("剪切的内容已经不在了")
            return
        if target.path == source_node.path or target.path.startswith(source_node.path + "/"):
            self.statusBar().showMessage("不能把文件夹粘到它自己里面")
            return
        old_parent = source_node.parent
        old_parent.children.pop(source_node.name, None)
        name = self._unique_name(target, source_node.name)
        source_node.name = name
        source_node.parent = target
        target.children[name] = source_node
        moved = source_node.path
        self._clipboard = None
        if self.current_path == clip["path"] or self.current_path.startswith(clip["path"] + "/"):
            self.current_path = folder_path
        self._mark_dirty()
        self._refresh_all()
        self._select_row(moved)
        self.statusBar().showMessage(f"已移动到 {folder_path}")

    # ---------------- 校验 / 哈希 ----------------

    def _verify_node(self, path: str):
        """校验交给用户自己的 checking.py：约定入口 verify(doc, path) -> 文字。"""
        try:
            import checking
        except ImportError:
            self.statusBar().showMessage("还没接入校验脚本：把 checking.py 放到本目录即可")
            return
        verify = getattr(checking, "verify", None) or getattr(checking, "check", None)
        if verify is None:
            self.statusBar().showMessage("checking.py 里没有 verify(doc, path) 入口")
            return
        try:
            result = verify(self.doc, path)
        except Exception as error:  # 用户脚本报错也别带崩界面
            QtWidgets.QMessageBox.warning(self, "校验出错", str(error))
            return
        if isinstance(result, (list, tuple)):
            text = "\n".join(str(item) for item in result)
        else:
            text = str(result or "校验完成，没有发现问题。")
        QtWidgets.QMessageBox.information(self, "校验文件", text)

    def _pick_sha256(self, node: Node):
        digest = hashlib.sha256(document.node_bytes(node)).hexdigest()
        QtWidgets.QApplication.clipboard().setText(digest)
        QtWidgets.QMessageBox.information(
            self,
            "拾取 SHA256（哈希）",
            f"{node.name or 'root'}\n\n{digest}\n\n哈希已复制到剪贴板。",
        )

    def _tree_menu(self, pos):
        global_pos = self.tree.viewport().mapToGlobal(pos)
        item = self.tree.itemAt(pos)
        if item is None:
            # 空白处右键：就直接在当前的文件夹里新建
            self._new_menu(self._current_folder(), global_pos, self.tree)
            return
        # 右键不高亮跳转、也不展开，就只是弹菜单
        self.tree.select_silently(item)
        self._node_menu(item.data(0, ROLE_PATH), global_pos, self.tree)

    def _table_menu(self, pos):
        global_pos = self.table.viewport().mapToGlobal(pos)
        row = self.table.rowAt(pos.y())
        if row < 0:
            # 列表空白处右键：同样在当前文件夹里新建
            self._new_menu(self._current_folder(), global_pos, self.table)
            return
        item = self.table.item(row, 0)
        if item is None:
            return
        self.table.selectRow(row)
        path = item.data(ROLE_PATH)
        target = self.tree.find(path)
        if target is not None:
            # 同样只高亮，不导航、不展开
            self.tree.select_silently(target)
        self._node_menu(path, global_pos, self.table)

    # ---------------- 打开数据文件 ----------------

    def _open_file(self, node: Node | None = None):
        """打开数据文件 = 编辑它的值。右栏仍旧停在它所在的文件夹，不会钻进文件里。"""
        if node is None:
            node = self._node()
        if not is_datafile(node):
            return
        folder = self._parent_path(node)
        if self.current_path != folder:
            self.current_path = folder
            self._refresh_table()
        self._select_row(node.path)
        if node.values:
            self._edit_value(next(iter(node.values)), node)
            return
        self._mark_dirty()
        node.values[CONTENT_VALUE_NAME] = default_value(kind_of_name(node.name)[0])
        self._refresh_table()
        self._select_row(node.path)
        self._edit_value(CONTENT_VALUE_NAME, node)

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
        transfer.drop_released(self.doc, path)
        for watched, node_path in list(self._temp_nodes.items()):
            if node_path == path or node_path.startswith(path + "/"):
                self._temp_nodes.pop(watched, None)
                self._temp_watcher.removePath(watched)
        if self.current_path == path or self.current_path.startswith(path + "/"):
            self.current_path = parent_path
        self._mark_dirty()
        self._refresh_all()

    # ---------------- 列表交互 ----------------

    def _row_path(self, item) -> str | None:
        if item is None:
            return None
        cell = self.table.item(item.row(), 0)
        if cell is None:
            return None
        return cell.data(ROLE_PATH)

    def _on_value_double_clicked(self, item):
        """双击文件夹就进去；双击文件就是打开它（编辑值），不再钻进文件里。"""
        path = self._row_path(item)
        if not path:
            return
        node = self.doc.node(path)
        if node is None:
            return
        if is_datafile(node):
            self._open_node_file(node)
            return
        target = self.tree.find(path)
        if target is not None:
            self.tree.setCurrentItem(target)
            target.setExpanded(True)
        self.current_path = path
        self._refresh_all()

    def _locked_kind(self, node: Node) -> str | None:
        """数据文件的值类型由文件本身决定，编辑时不再让用户挑类型。"""
        if not is_datafile(node):
            return None
        return editor_kind_of_name(node.name)

    def _bin_dialog(self, name: str, value: bool):
        """`.bin` 只有 True / False，走专门的小窗口，不套通用值编辑器。"""
        return BinDialog(
            self,
            name=name,
            value=bool(value),
            default=bool(default_value(TYPE_BOOL).data),
        )

    def _add_value(self):
        node = self._node()
        if self._locked_kind(node) == "bool":
            dialog = self._bin_dialog("内容", False)
        else:
            dialog = ValueDialog(
                self,
                name="新值",
                value=None,
                base=self._node_base(node),
                locked_kind=self._locked_kind(node),
            )
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        if isinstance(dialog, BinDialog):
            node.values[CONTENT_VALUE_NAME] = dialog.value
            self._mark_dirty()
            self._refresh_table()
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

    def _edit_value(self, name: str, node: Node | None = None):
        node = node if node is not None else self._node()
        value = node.values.get(name)
        if value is None:
            return
        if self._locked_kind(node) == "bool":
            dialog = self._bin_dialog(name, bool(value.data))
        else:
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
        self._reset_temp_watch()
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
        self._reset_temp_watch()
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
        old_source = self.doc.source
        try:
            save(self.doc, path)
        except OSError as error:
            QtWidgets.QMessageBox.critical(self, "导出失败", str(error))
            return False
        self.dirty = False
        self._update_title()
        self.statusBar().showMessage(f"已导出到 {path}")
        if old_source != path:
            # 释放区跟着文档走：原来没导出的临时区、或者导出到了别的目录，都要重挂
            self._rebase_temp_watch()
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

    # 刚启动这一步有延迟，先把小加载窗亮出来
    loading = progress.show_progress("正在加载 Aurora-Tree…")
    try:
        window = MainWindow(
            on_step=lambda percent, text: progress.set_percent(loading, percent, text)
        )
        progress.set_percent(loading, 96, "正在显示窗口…")
        window.show()
        for arg in argv[1:]:
            if arg.startswith("-"):
                continue
            if os.path.isfile(arg):
                window.open_path(arg)
                break
    finally:
        progress.close_progress(loading)
    return app.exec()
