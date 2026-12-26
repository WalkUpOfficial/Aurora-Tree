import os
import sys

sys.argv = ["shot"]
from qt import QtCore, QtWidgets, apply_style

from document import TYPE_BOOL, TYPE_STR, Value
from window import MainWindow
from BinFiler import BinDialog

TEMP = os.environ["TEMP"]
app = QtWidgets.QApplication([])
apply_style(app)
w = MainWindow()
w.resize(1200, 640)
w.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen, True)
w.show()

doc = w.doc
current = doc.ensure_node("/Software/Microsoft/Windows/CurrentVersion")
for name in ("Explorer", "Run", "Uninstall", "Settings"):
    current.add_child(name)
for name, kind, value in (
    ("说明.txt", TYPE_STR, "随手写的内容"),
    ("开关.bin", TYPE_BOOL, True),
):
    node = current.add_child(name)
    node.values["内容"] = Value(kind, value)

w.current_path = "/Software/Microsoft/Windows/CurrentVersion"
w._refresh_all()
print("树行高:", w.tree.visualItemRect(w.tree.topLevelItem(0)).height(), flush=True)
print("表格行高:", w.table.rowHeight(0), flush=True)
w.grab().copy(240, 40, 960, 200).save(f"{TEMP}\\list_rows.png")

dialog = BinDialog(name="内容", value=False, default=False)
dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DontShowOnScreen, True)
dialog.show()
dialog.grab().save(f"{TEMP}\\bin_dialog.png")
print("下拉项:", [dialog.combo.itemText(i) for i in range(dialog.combo.count())], flush=True)
