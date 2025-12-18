__version__ = "1.0.0"
import sys
import io
import os
import re
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QFileDialog, QMessageBox,
    QFrame, QSizePolicy, QCheckBox, QDoubleSpinBox
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QImage, QIcon

# Barcode libraries
import barcode
from barcode.writer import ImageWriter

class BarcodeGeneratorApp(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(f"Barcode Generator {__version__}")
        self.resize(900, 650)

        # 1. Load Resources (Icon and Logo)
        self.load_resources()

        # Central widget setup
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        
        # Main Layout
        self.main_layout = QHBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(20, 20, 20, 20)
        self.main_layout.setSpacing(20)

        # Initialize UI components
        self.setup_sidebar()
        self.setup_preview_area()
        
        # Load initial state
        self.populate_barcode_types()
        
        # Apply styles
        self.apply_styles()

    def load_resources(self):
        """Loads icons and images from the resources directory."""
        # Ensure cross-platform path compatibility
        icon_path = os.path.join("resources", "x.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        
        # We will load x.png in the sidebar setup if it exists
        self.logo_path = os.path.join("resources", "zebra.png")
        

    def setup_sidebar(self):
        self.sidebar_frame = QFrame()
        self.sidebar_frame.setObjectName("Sidebar") # For CSS targeting
        self.sidebar_frame.setFrameShape(QFrame.StyledPanel)
        self.sidebar_frame.setFixedWidth(320)
        
        self.sidebar_layout = QVBoxLayout(self.sidebar_frame)
        self.sidebar_layout.setSpacing(15)
        self.sidebar_layout.setAlignment(Qt.AlignTop)

        # --- Logo Area ---
        if os.path.exists(self.logo_path):
            lbl_logo = QLabel()
            pixmap = QPixmap(self.logo_path)
            # Scale logo to fit nicely (max 280 width, 80 height)
            lbl_logo.setPixmap(pixmap.scaled(360, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            lbl_logo.setAlignment(Qt.AlignCenter)
            self.sidebar_layout.addWidget(lbl_logo)
            self.sidebar_layout.addSpacing(10)

        # --- Controls ---

        # 1. Barcode Type
        lbl_type = QLabel("Barcode Format:")
        self.combo_type = QComboBox()
        self.combo_type.setCursor(Qt.PointingHandCursor)
        self.combo_type.currentTextChanged.connect(self.generate_preview)

        # 2. Data Input
        lbl_data = QLabel("Data / Content:")
        self.input_data = QLineEdit()
        self.input_data.setPlaceholderText("Enter data (e.g. 12345)...")
        self.input_data.returnPressed.connect(self.generate_preview)

        # 3. Text Options
        self.chk_show_text = QCheckBox("Show Text Under Barcode")
        self.chk_show_text.setChecked(True)
        self.chk_show_text.toggled.connect(self.toggle_text_options)

        # Text Distance Control (Fix for overlap)
        self.lbl_dist = QLabel("Text Distance:")
        self.spin_dist = QDoubleSpinBox()
        self.spin_dist.setRange(0.0, 20.0)
        self.spin_dist.setSingleStep(0.5)
        self.spin_dist.setValue(5.0) # Default to 5.0mm separation
        self.spin_dist.setSuffix(" mm")
        self.spin_dist.valueChanged.connect(self.generate_preview)

        # 4. Action Buttons
        self.btn_generate = QPushButton("Generate Preview")
        self.btn_generate.setCursor(Qt.PointingHandCursor)
        self.btn_generate.clicked.connect(self.generate_preview)

        self.btn_save = QPushButton("Save Image")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_barcode)
        self.btn_save.setEnabled(False)

        # Add widgets to layout
        self.sidebar_layout.addWidget(lbl_type)
        self.sidebar_layout.addWidget(self.combo_type)
        self.sidebar_layout.addWidget(lbl_data)
        self.sidebar_layout.addWidget(self.input_data)
        
        # Horizontal layout for checkbox
        self.sidebar_layout.addSpacing(5)
        self.sidebar_layout.addWidget(self.chk_show_text)
        
        # Distance control container
        self.dist_container = QWidget()
        dist_layout = QHBoxLayout(self.dist_container)
        dist_layout.setContentsMargins(0, 0, 0, 0)
        dist_layout.addWidget(self.lbl_dist)
        dist_layout.addWidget(self.spin_dist)
        self.sidebar_layout.addWidget(self.dist_container)

        self.sidebar_layout.addSpacing(15)
        self.sidebar_layout.addWidget(self.btn_generate)
        self.sidebar_layout.addWidget(self.btn_save)
        
        # Status Label
        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color: #e74c3c; font-size: 12px; margin-top: 10px;")
        self.sidebar_layout.addWidget(self.lbl_status)

        self.main_layout.addWidget(self.sidebar_frame)

    def setup_preview_area(self):
        self.preview_frame = QFrame()
        self.preview_frame.setObjectName("PreviewFrame")
        self.preview_frame.setFrameShape(QFrame.StyledPanel)
        self.preview_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        
        self.preview_layout = QVBoxLayout(self.preview_frame)
        self.preview_layout.setAlignment(Qt.AlignCenter)

        self.lbl_preview_title = QLabel("Preview")
        self.lbl_preview_title.setStyleSheet("font-weight: bold; font-size: 16px; color: #555; border: none;")
        self.preview_layout.addWidget(self.lbl_preview_title, alignment=Qt.AlignTop | Qt.AlignHCenter)

        self.lbl_image = QLabel("Enter data and click Generate")
        self.lbl_image.setAlignment(Qt.AlignCenter)
        self.lbl_image.setStyleSheet("border: 2px dashed #ccc; color: #888; border-radius: 8px;")
        self.lbl_image.setMinimumSize(400, 300)
        
        self.preview_layout.addWidget(self.lbl_image)
        self.main_layout.addWidget(self.preview_frame)

    def populate_barcode_types(self):
        codes = barcode.PROVIDED_BARCODES
        self.combo_type.addItems(sorted(codes))
        # Default to code128 as it is most versatile
        index = self.combo_type.findText("code128")
        if index >= 0:
            self.combo_type.setCurrentIndex(index)

    def toggle_text_options(self):
        """Show/Hide distance spinner based on if text is enabled."""
        is_checked = self.chk_show_text.isChecked()
        self.dist_container.setVisible(is_checked)
        self.generate_preview()

    def generate_preview(self):
        content = self.input_data.text().strip()
        code_type = self.combo_type.currentText()
        text_distance = self.spin_dist.value()

        if not content:
            self.lbl_status.setText("Please enter data to generate.")
            self.btn_save.setEnabled(False)
            return

        try:
            barcode_class = barcode.get_barcode_class(code_type)
            writer = ImageWriter()
            
            # Create barcode instance
            try:
                my_barcode = barcode_class(content, writer=writer)
            except Exception as e:
                raise ValueError(f"Data format error: {e}")

            buffer = io.BytesIO()
            options = {
                "write_text": self.chk_show_text.isChecked(),
                "text_distance": text_distance,
                "module_height": 10.0,
                "module_width": 0.3,
                "quiet_zone": 3.0,
                "font_size": 10,
                "background": "white",
                "foreground": "black"
            }
            
            my_barcode.write(buffer, options=options)
            
            buffer.seek(0)
            image_data = buffer.read()
            
            qt_image = QImage.fromData(image_data)
            pixmap = QPixmap.fromImage(qt_image)

            self.lbl_image.setPixmap(pixmap)
            self.lbl_image.setStyleSheet("border: 1px solid #ddd; background: white;")
            self.lbl_status.setText("")
            self.btn_save.setEnabled(True)
            self.current_buffer = buffer # Store for saving

        except Exception as e:
            self.lbl_status.setText(f"Error: {str(e)}")
            self.lbl_image.clear()
            self.lbl_image.setText("Invalid Data")
            self.lbl_image.setStyleSheet("border: 2px dashed #e74c3c; color: #e74c3c;")
            self.btn_save.setEnabled(False)

    def sanitize_filename(self, filename):
        """
        Removes characters that are illegal in Windows filenames 
        and handles reserved device names.
        """
        # 1. Strip invalid characters: < > : " / \ | ? *
        sanitized = re.sub(r'[<>:"/\\|?*]', '', filename).strip()
        
        # 2. Check for Windows reserved names
        reserved_names = {
            "CON", "PRN", "AUX", "NUL", 
            "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
            "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
        }
        
        if sanitized.upper() in reserved_names:
            sanitized = f"_{sanitized}"
            
        return sanitized

    def save_barcode(self):
        if not hasattr(self, 'current_buffer'):
            return

        # Use input data as filename, but clean it first
        raw_name = self.input_data.text()
        safe_name = self.sanitize_filename(raw_name)
        
        if not safe_name:
            safe_name = "barcode"

        file_path, _ = QFileDialog.getSaveFileName(
            self, 
            "Save Barcode", 
            f"{safe_name}.png", 
            "Images (*.png *.jpg *.bmp)"
        )

        if file_path:
            try:
                with open(file_path, "wb") as f:
                    self.current_buffer.seek(0)
                    f.write(self.current_buffer.read())
                
                # Show status on label instead of popup for smoother flow
                self.lbl_status.setText(f"Saved: {os.path.basename(file_path)}")
                self.lbl_status.setStyleSheet("color: #27ae60; font-size: 12px; margin-top: 10px;")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not save file:\n{str(e)}")

    def apply_styles(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f4f7f6;
            }
            /* Sidebar Styling */
            #Sidebar {
                background-color: #ffffff;
                border: 1px solid #e0e0e0;
                border-radius: 8px;
            }
            QLabel {
                font-size: 14px;
                color: #333;
                font-family: 'Segoe UI', sans-serif;
            }
            
            /* Modern Input Styling */
            QLineEdit, QDoubleSpinBox {
                padding: 8px;
                border: 1px solid #ccc;
                border-radius: 5px;
                background-color: #fafafa;
                font-size: 14px;
            }
            QLineEdit:focus, QDoubleSpinBox:focus {
                border: 1px solid #3498db;
                background-color: #fff;
            }

            /* Modern Dropdown Styling */
            QComboBox {
                padding: 8px;
                border: 1px solid #ccc;
                border-radius: 5px;
                background-color: #fafafa;
                font-size: 14px;
                min-height: 20px;
            }
            QComboBox::drop-down {
                border: 0px;
                background: transparent;
                width: 25px;
            }
            QComboBox::down-arrow {
                image: none;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #555;
                margin-top: 2px;
                margin-right: 5px;
            }
            QComboBox:on {
                border: 1px solid #3498db;
            }
            QComboBox QAbstractItemView {
                border: 1px solid #ccc;
                selection-background-color: #3498db;
                outline: none;
            }

            /* Buttons */
            QPushButton {
                background-color: #3498db;
                color: white;
                padding: 12px;
                border-radius: 5px;
                font-weight: 600;
                font-size: 14px;
                border: none;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #1f618d;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
            }

            /* Preview Area */
            #PreviewFrame {
                background-color: #ffffff;
                border: 1px solid #e0e0e0;
                border-radius: 8px;
            }
        """)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    font = app.font()
    font.setPointSize(10)
    app.setFont(font)
    
    window = BarcodeGeneratorApp()
    window.show()
    sys.exit(app.exec())