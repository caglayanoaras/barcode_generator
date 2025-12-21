__version__ = "1.1.0"

import sys
import io
import os
import re
from typing import List

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QFileDialog, QMessageBox,
    QFrame, QSizePolicy, QCheckBox, QDoubleSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QMenu, QHeaderView, QProgressBar, QSpinBox,
    QFormLayout, QSplitter
)

from PySide6.QtCore import Qt, QPoint, QThread, Signal
from PySide6.QtGui import QPixmap, QImage, QIcon, QAction, QCursor, QKeySequence

# Libraries
import barcode
from barcode.writer import ImageWriter
from pydantic import BaseModel

# -----------------------------------------------------------------------------
# 1. Pydantic Model
# -----------------------------------------------------------------------------
class BatchItem(BaseModel):
    content: str
    filename: str = ""

# -----------------------------------------------------------------------------
# 2. Excel-like Table Widget
# -----------------------------------------------------------------------------
class ExcelTableWidget(QTableWidget):
    def __init__(self, rows=10, columns=2):
        super().__init__(rows, columns)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy) or (event.modifiers() & Qt.ControlModifier and event.key() == Qt.Key_C):
            self.copy_selection()
        elif event.matches(QKeySequence.Paste) or (event.modifiers() & Qt.ControlModifier and event.key() == Qt.Key_V):
            self.paste_selection()
        elif event.key() == Qt.Key_Delete:
            self.delete_selection()
        else:
            super().keyPressEvent(event)

    def copy_selection(self):
        selection = self.selectedRanges()
        if not selection: return
        r = selection[0]
        rows = range(r.topRow(), r.bottomRow() + 1)
        columns = range(r.leftColumn(), r.rightColumn() + 1)
        s = ""
        for i in rows:
            for j in columns:
                try:
                    item = self.item(i, j)
                    text = item.text() if item else ""
                except AttributeError:
                    text = ""
                s += text + "\t"
            s = s[:-1] + "\n"
        QApplication.clipboard().setText(s)

    def paste_selection(self):
        clipboard = QApplication.clipboard()
        text = clipboard.text()
        if not text: return
        rows_text = text.split('\n')
        if rows_text and rows_text[-1] == '': rows_text.pop()
        current_row = self.currentRow()
        current_col = self.currentColumn()
        if current_row < 0: current_row = 0
        if current_col < 0: current_col = 0
        required_rows = current_row + len(rows_text)
        if required_rows > self.rowCount(): self.setRowCount(required_rows)
        for i, row_text in enumerate(rows_text):
            columns_text = row_text.split('\t')
            safe_cols = min(len(columns_text), self.columnCount() - current_col)
            for j in range(safe_cols):
                self.setItem(current_row + i, current_col + j, QTableWidgetItem(columns_text[j]))

    def delete_selection(self):
        for item in self.selectedItems(): item.setText("")

    def show_context_menu(self, pos: QPoint):
        menu = QMenu()
        add_row = QAction("Add Row", self)
        add_row.triggered.connect(lambda: self.insertRow(self.rowCount()))
        remove_row = QAction("Remove Current Row", self)
        remove_row.triggered.connect(lambda: self.removeRow(self.currentRow()))
        clear_table = QAction("Clear All", self)
        clear_table.triggered.connect(lambda: self.clear_contents())
        menu.addAction(add_row)
        menu.addAction(remove_row)
        menu.addSeparator()
        menu.addAction(clear_table)
        menu.exec(QCursor.pos())

    def clear_contents(self):
        for i in range(self.rowCount()):
            for j in range(self.columnCount()):
                self.setItem(i, j, QTableWidgetItem(""))

# -----------------------------------------------------------------------------
# 3. Worker Thread
# -----------------------------------------------------------------------------
class BatchWorker(QThread):
    progress = Signal(int)
    finished_all = Signal(int, int, list)

    def __init__(self, items, output_dir, code_type, options):
        super().__init__()
        self.items = items
        self.output_dir = output_dir
        self.code_type = code_type
        self.options = options

    def sanitize_filename(self, filename):
        sanitized = re.sub(r'[<>:"/\\|?*]', '', filename).strip()
        reserved_names = {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}
        if sanitized.upper() in reserved_names: sanitized = f"_{sanitized}"
        return sanitized if sanitized else "barcode"

    def run(self):
        success = 0
        errors = []
        barcode_class = barcode.get_barcode_class(self.code_type)
        writer = ImageWriter()
        total = len(self.items)

        for idx, item in enumerate(self.items):
            try:
                content = item['content']
                user_filename = item['filename']
                if not user_filename: final_name = self.sanitize_filename(content)
                else: final_name = self.sanitize_filename(user_filename)

                save_path = os.path.join(self.output_dir, final_name)
                counter = 1
                while os.path.exists(f"{save_path}.png"):
                    save_path = os.path.join(self.output_dir, f"{final_name} ({counter})")
                    counter += 1

                current_options = self.options.copy()
                if self.options.get('write_text'): current_options['text'] = content

                try:
                    my_barcode = barcode_class(content, writer=writer, add_checksum=False)
                except TypeError:
                    my_barcode = barcode_class(content, writer=writer)

                my_barcode.save(save_path, options=current_options)
                success += 1
            except Exception as e:
                errors.append(f"Item '{item.get('content', 'Unknown')}': {str(e)}")
            self.progress.emit(int(((idx + 1) / total) * 100))

        self.finished_all.emit(success, len(errors), errors)

# -----------------------------------------------------------------------------
# 4. Main Application
# -----------------------------------------------------------------------------
class BarcodeGeneratorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Barcode Generator {__version__}")
        self.resize(1000, 700)
        self.load_resources()

        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)

        self.main_layout = QVBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(10, 10, 10, 10)
        self.main_layout.setSpacing(0)

        self.setup_sidebar()
        self.setup_preview_area()

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.sidebar_container)
        self.splitter.addWidget(self.preview_frame)
        self.splitter.setSizes([350, 650])
        self.splitter.setStretchFactor(1, 1)

        self.main_layout.addWidget(self.splitter)

        self.populate_barcode_types()
        self.apply_styles()

    def load_resources(self):
        self.logo_path = os.path.join("resources", "zebra.png")
        icon_path = os.path.join("resources", "x.ico")
        if os.path.exists(icon_path): self.setWindowIcon(QIcon(icon_path))

    def setup_sidebar(self):
        self.sidebar_container = QWidget()
        self.sidebar_container.setObjectName("SidebarContainer") # Needed for White Background
        self.sidebar_layout = QVBoxLayout(self.sidebar_container)
        self.sidebar_layout.setContentsMargins(0, 0, 5, 0)

        if os.path.exists(self.logo_path):
            lbl_logo = QLabel()
            pixmap = QPixmap(self.logo_path)
            # Increased size as requested previously
            lbl_logo.setPixmap(pixmap.scaled(350, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            lbl_logo.setAlignment(Qt.AlignCenter)
            self.sidebar_layout.addWidget(lbl_logo)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")

        self.tab_single = QWidget()
        self.setup_single_tab()
        self.tabs.addTab(self.tab_single, "Single Mode")

        self.tab_batch = QWidget()
        self.setup_batch_tab()
        self.tabs.addTab(self.tab_batch, "Batch Mode")

        self.sidebar_layout.addWidget(self.tabs)

    def setup_single_tab(self):
        layout = QVBoxLayout(self.tab_single)
        layout.setSpacing(15)
        layout.setAlignment(Qt.AlignTop)

        self.combo_type = QComboBox()
        self.combo_type.currentTextChanged.connect(self.generate_preview)

        self.input_data = QLineEdit()
        self.input_data.setPlaceholderText("Enter data (e.g. 12345)...")
        self.input_data.returnPressed.connect(self.generate_preview)

        self.chk_show_text = QCheckBox("Show Text")
        self.chk_show_text.setChecked(True)
        self.chk_show_text.toggled.connect(self.toggle_text_options)

        self.options_container = QWidget()
        opt_layout = QFormLayout(self.options_container)
        opt_layout.setContentsMargins(0, 0, 0, 0)

        self.spin_dist = QDoubleSpinBox()
        self.spin_dist.setRange(0.0, 20.0)
        self.spin_dist.setValue(5.0)
        self.spin_dist.setSuffix(" mm")
        self.spin_dist.valueChanged.connect(self.generate_preview)

        self.spin_font_size = QSpinBox()
        self.spin_font_size.setRange(5, 50)
        self.spin_font_size.setValue(10)
        self.spin_font_size.valueChanged.connect(self.generate_preview)

        opt_layout.addRow("Text Dist:", self.spin_dist)
        opt_layout.addRow("Font Size:", self.spin_font_size)

        self.btn_generate = QPushButton("Generate Preview")
        self.btn_generate.clicked.connect(self.generate_preview)

        self.btn_save = QPushButton("Save Image")
        self.btn_save.clicked.connect(self.save_barcode)
        self.btn_save.setEnabled(False)

        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color: #e74c3c; font-size: 11px;")

        layout.addWidget(QLabel("Barcode Format:"))
        layout.addWidget(self.combo_type)
        layout.addWidget(QLabel("Data / Content:"))
        layout.addWidget(self.input_data)
        layout.addWidget(self.chk_show_text)
        layout.addWidget(self.options_container)
        layout.addSpacing(10)
        layout.addWidget(self.btn_generate)
        layout.addWidget(self.btn_save)
        layout.addWidget(self.lbl_status)

    def setup_batch_tab(self):
        layout = QVBoxLayout(self.tab_batch)
        layout.setSpacing(10)
        lbl_instr = QLabel("Paste data below (Columns: Content, Filename)")
        lbl_instr.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(lbl_instr)

        self.table = ExcelTableWidget(rows=20, columns=2)
        self.table.setHorizontalHeaderLabels(["Content", "Filename (Opt)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setColumnWidth(0, 220)
        self.table.setColumnWidth(1, 120)
        layout.addWidget(self.table)

        self.btn_batch_run = QPushButton("Generate Batch...")
        self.btn_batch_run.clicked.connect(self.run_batch_process)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.btn_batch_run)
        layout.addWidget(self.progress_bar)

    def setup_preview_area(self):
        self.preview_frame = QFrame()
        self.preview_frame.setObjectName("PreviewFrame")
        self.preview_frame.setFrameShape(QFrame.StyledPanel)
        self.preview_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        layout = QVBoxLayout(self.preview_frame)
        layout.setAlignment(Qt.AlignCenter)
        layout.setContentsMargins(5, 5, 5, 5)

        self.lbl_preview_title = QLabel("Preview")
        self.lbl_preview_title.setStyleSheet("font-weight: bold; font-size: 16px; color: #555;")
        layout.addWidget(self.lbl_preview_title, alignment=Qt.AlignTop | Qt.AlignHCenter)

        self.lbl_image = QLabel("Enter data to preview")
        self.lbl_image.setAlignment(Qt.AlignCenter)
        self.lbl_image.setStyleSheet("border: 2px dashed #ccc; color: #888; border-radius: 8px;")
        self.lbl_image.setMinimumSize(400, 300)
        layout.addWidget(self.lbl_image)

    def populate_barcode_types(self):
        codes = barcode.PROVIDED_BARCODES
        self.combo_type.addItems(sorted(codes))
        index = self.combo_type.findText("code128")
        if index >= 0: self.combo_type.setCurrentIndex(index)

    def toggle_text_options(self):
        self.options_container.setVisible(self.chk_show_text.isChecked())
        self.generate_preview()

    def get_writer_options(self, content):
        options = {
            "write_text": self.chk_show_text.isChecked(),
            "text_distance": self.spin_dist.value(),
            "font_size": self.spin_font_size.value(),
            "module_height": 10.0,
            "module_width": 0.3,
            "quiet_zone": 1.5,
            "background": "white",
            "foreground": "black"
        }
        if options["write_text"]: options['text'] = content
        return options

    def generate_preview(self):
        content = self.input_data.text().strip()
        code_type = self.combo_type.currentText()
        if not content:
            self.lbl_status.setText("Please enter data.")
            self.btn_save.setEnabled(False)
            return

        try:
            barcode_class = barcode.get_barcode_class(code_type)
            writer = ImageWriter()
            try:
                my_barcode = barcode_class(content, writer=writer, add_checksum=False)
            except TypeError:
                my_barcode = barcode_class(content, writer=writer)

            buffer = io.BytesIO()
            options = self.get_writer_options(content)
            my_barcode.write(buffer, options=options)
            buffer.seek(0)
            image_data = buffer.read()
            qt_image = QImage.fromData(image_data)
            pixmap = QPixmap.fromImage(qt_image)

            # --- CHANGE: REMOVED SCALING LOGIC ---
            # Use pixmap directly. It will be the native size.
            self.lbl_image.setPixmap(pixmap)
            
            self.lbl_image.setStyleSheet("border: 1px solid #ddd; background: white;")
            self.lbl_status.setText("")
            self.btn_save.setEnabled(True)
            self.current_buffer = buffer
        except Exception as e:
            self.lbl_status.setText(f"Error: {str(e)}")
            self.lbl_image.clear()
            self.lbl_image.setText("Invalid Data")
            self.lbl_image.setStyleSheet("border: 2px dashed #e74c3c; color: #e74c3c;")
            self.btn_save.setEnabled(False)

    def save_barcode(self):
        if not hasattr(self, 'current_buffer'): return
        safe_name = re.sub(r'[<>:"/\\|?*]', '', self.input_data.text()).strip()
        if not safe_name: safe_name = "barcode"
        file_path, _ = QFileDialog.getSaveFileName(self, "Save Barcode", f"{safe_name}.png", "Images (*.png)")
        if file_path:
            with open(file_path, "wb") as f:
                self.current_buffer.seek(0)
                f.write(self.current_buffer.read())
            self.lbl_status.setText(f"Saved: {os.path.basename(file_path)}")

    def run_batch_process(self):
        items = []
        rows = self.table.rowCount()
        for r in range(rows):
            c_item = self.table.item(r, 0)
            f_item = self.table.item(r, 1)
            content = c_item.text().strip() if c_item else ""
            filename = f_item.text().strip() if f_item else ""
            if content: items.append({'content': content, 'filename': filename})

        if not items:
            QMessageBox.warning(self, "Empty", "Table is empty. Please paste or type data.")
            return

        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if not folder: return

        self.btn_batch_run.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        base_options = self.get_writer_options("")
        self.worker = BatchWorker(items, folder, self.combo_type.currentText(), base_options)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.finished_all.connect(self.on_batch_finished)
        self.worker.start()

    def on_batch_finished(self, success, failed, errors):
        self.btn_batch_run.setEnabled(True)
        self.progress_bar.setVisible(False)
        msg = f"Batch Complete.\n\nSuccessfully generated: {success}\nFailed: {failed}"
        if errors:
            detail = "\n".join(errors[:5])
            if len(errors) > 5: detail += f"\n...and {len(errors)-5} more."
            msg += f"\n\nErrors:\n{detail}"
            QMessageBox.warning(self, "Batch Results", msg)
        else:
            QMessageBox.information(self, "Batch Results", msg)

    # --- CHANGE: REMOVED resizeEvent METHOD ENTIRELY ---
    # This prevents re-calculation/re-scaling when window moves.

    def apply_styles(self):
        self.setStyleSheet("""
            QMainWindow { background-color: #f4f7f6; }
            /* White Sidebar Fix */
            #SidebarContainer { background-color: #ffffff; border-right: 1px solid #e0e0e0; }
            #PreviewFrame { background-color: #ffffff; border: 1px solid #e0e0e0; border-radius: 8px; }
            QSplitter::handle { background-color: #e0e0e0; }
            QTabWidget::pane { border: 1px solid #e0e0e0; background: white; border-radius: 5px; }
            QTabBar::tab { background: #e0e0e0; padding: 8px 12px; margin-right: 2px; border-top-left-radius: 4px; border-top-right-radius: 4px; }
            QTabBar::tab:selected { background: white; font-weight: bold; }
            QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox { padding: 6px; border: 1px solid #ccc; border-radius: 4px; background: #fafafa; }
            QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus { border: 1px solid #3498db; background: #fff; }
            QPushButton { background-color: #3498db; color: white; padding: 10px; border-radius: 5px; font-weight: 600; border: none; }
            QPushButton:hover { background-color: #2980b9; }
            QPushButton:disabled { background-color: #bdc3c7; }
            QTableWidget { gridline-color: #e0e0e0; background-color: white; border: 1px solid #e0e0e0; }
            QHeaderView::section { background-color: #f0f0f0; padding: 4px; border: 1px solid #e0e0e0; font-weight: bold; }
        """)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    font = app.font()
    font.setPointSize(10)
    app.setFont(font)
    window = BarcodeGeneratorApp()
    window.show()
    sys.exit(app.exec())