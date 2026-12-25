from PyQt6 import QtWidgets
import sys

app = QtWidgets.QApplication(sys.argv)

root = QtWidgets.QWidget()
root.setWindowTitle('Bin file editer')
root.setBaseSize(500, 300)


root.show()

sys.exit(app.exec())