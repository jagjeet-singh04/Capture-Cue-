from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
                            QTextEdit, QListWidget, QListWidgetItem, QSplitter,
                            QFrame, QApplication, QSystemTrayIcon, QMenu, QAction, QComboBox, QSizePolicy)
from PyQt5.QtCore import Qt, pyqtSignal, QPoint
from PyQt5.QtGui import QFont, QPixmap, QTextCursor, QIcon
from config import Config
from audio_handler import AudioHandler

class OverlayWindow(QWidget):
    """Transparent overlay window for displaying AI responses"""
    
    # Signals
    close_requested = pyqtSignal()
    history_item_selected = pyqtSignal(int)
    audio_update = pyqtSignal(str, str)  # (update_type, message)

    def __init__(self):
        super().__init__()
        self.audio_handler = AudioHandler()
        self.audio_update.connect(self.on_audio_update)
        self.init_ui()
        self.is_visible = False
        self.drag_position = QPoint()
        # Try to hide from screen capture/sharing on Windows
        try:
            self._apply_exclude_from_capture(Config.EXCLUDE_FROM_SCREEN_SHARE)
        except Exception:
            pass
    
    def init_ui(self):
        """Initialize the user interface"""
        # Window flags for always on top and transparency
        self.setWindowFlags(
            Qt.WindowStaysOnTopHint | 
            Qt.FramelessWindowHint |
            Qt.Tool
        )
        
        # Set window opacity
        self.setWindowOpacity(Config.OVERLAY_OPACITY)
        
        # Set window size
        self.setGeometry(100, 100, Config.OVERLAY_WIDTH, Config.OVERLAY_HEIGHT)
        
        # Main layout
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # Title bar
        title_bar = self.create_title_bar()
        main_layout.addWidget(title_bar)
        
        # Splitter for main content and history
        splitter = QSplitter(Qt.Horizontal)
        
        # Response display area
        response_widget = self.create_response_area()
        splitter.addWidget(response_widget)
        
        # History panel
        history_widget = self.create_history_panel()
        splitter.addWidget(history_widget)
        
        # Set splitter proportions based on config percentage
        try:
            left_pct = max(50, min(95, int(Config.RESPONSE_PANEL_PERCENT)))
        except Exception:
            left_pct = 80
        right_pct = 100 - left_pct
        # Initial sizes: scale by current overlay width
        total_w = max(1, Config.OVERLAY_WIDTH)
        left_w = int(total_w * (left_pct / 100.0))
        right_w = max(120, int(total_w * (right_pct / 100.0)))
        splitter.setSizes([left_w, right_w])
        splitter.setStretchFactor(0, 10)
        splitter.setStretchFactor(1, 1)
        
        # Give the splitter the stretch so it grows vertically more than the title and buttons
        main_layout.addWidget(splitter, 1)
        
        # Control buttons
        button_layout = self.create_button_layout()
        main_layout.addLayout(button_layout)
        # Explicit vertical stretch factors: title (0), splitter (1), buttons (0)
        try:
            main_layout.setStretch(0, 0)
            main_layout.setStretch(1, 1)
            main_layout.setStretch(2, 0)
        except Exception:
            pass
        
        self.setLayout(main_layout)
        
        # Apply stylesheet
        self.apply_styles()

    def create_title_bar(self):
        """Create custom title bar"""
        title_widget = QWidget()
        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 5)
        
        # Title label
        self.title_label = QLabel("")
        self.title_label.setFont(QFont("Arial", 12, QFont.Bold))
        title_layout.addWidget(self.title_label)
        
        title_layout.addStretch()
        
        # Minimize button
        self.minimize_btn = QPushButton("−")
        self.minimize_btn.setFixedSize(30, 30)
        self.minimize_btn.clicked.connect(self.toggle_visibility)
        title_layout.addWidget(self.minimize_btn)
        
        # Close button
        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(30, 30)
        self.close_btn.clicked.connect(self.close_requested.emit)
        title_layout.addWidget(self.close_btn)
        
        title_widget.setLayout(title_layout)
        return title_widget

    def create_response_area(self):
        """Create the response display area"""
        widget = QWidget()
        layout = QVBoxLayout()
        
        # Label
        label = QLabel("")
        label.setFont(QFont("Arial", 10, QFont.Bold))
        layout.addWidget(label)
        
        # Text display
        self.response_text = QTextEdit()
        # Make sure the response area expands to fill available space
        self.response_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.response_text.setReadOnly(True)
        self.response_text.setFont(QFont("Consolas", 10))
        # Force arrow cursor (avoid I-beam) when hovering over the response area
        self.response_text.setCursor(Qt.ArrowCursor)
        self.response_text.viewport().setCursor(Qt.ArrowCursor)
        layout.addWidget(self.response_text)
        # Make the text area take remaining vertical space within its panel
        try:
            layout.setStretch(0, 0)  # label
            layout.setStretch(1, 1)  # text edit
        except Exception:
            pass
        
        widget.setLayout(layout)
        return widget

    def create_history_panel(self):
        """Create history panel"""
        widget = QWidget()
        layout = QVBoxLayout()
        
        # Label
        label = QLabel("")
        label.setFont(QFont("Arial", 9, QFont.Bold))
        layout.addWidget(label)
        
        # History list
        self.history_list = QListWidget()
        self.history_list.itemClicked.connect(self.on_history_item_clicked)
        layout.addWidget(self.history_list)
        
        widget.setLayout(layout)
        return widget

    def create_button_layout(self):
        """Create button control layout"""
        button_layout = QHBoxLayout()
        
        # Copy button
        self.copy_btn = QPushButton("📋 Copy Response")
        self.copy_btn.clicked.connect(self.copy_response)
        button_layout.addWidget(self.copy_btn)
        
        # Source selector (Mic / Speaker)
        self.source_combo = QComboBox()
        self.source_combo.addItem("Speaker", userData="speaker")
        self.source_combo.addItem("Mic", userData="mic")
        # Set default from config
        default_source = 'speaker' if Config.DEFAULT_AUDIO_SOURCE not in ('speaker','mic') else Config.DEFAULT_AUDIO_SOURCE
        self.source_combo.setCurrentIndex(0 if default_source == 'speaker' else 1)
        if not Config.ALLOW_AUDIO_SOURCE_SWITCH:
            self.source_combo.setEnabled(False)
        button_layout.addWidget(QLabel("Source:"))
        button_layout.addWidget(self.source_combo)
        
        # NEW: Listen button
        self.listen_btn = QPushButton("🎤 Listen")
        self.listen_btn.setCheckable(True)
        self.listen_btn.clicked.connect(self.toggle_listen)
        button_layout.addWidget(self.listen_btn)
        
        # Clear button
        self.clear_btn = QPushButton("🗑️ Clear")
        self.clear_btn.clicked.connect(self.clear_response)
        button_layout.addWidget(self.clear_btn)
        
        # Status label
        self.status_label = QLabel("Ready")
        self.status_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        button_layout.addWidget(self.status_label)
        
        return button_layout

    def toggle_listen(self, checked):
        """Toggle audio recording on/off"""
        if checked:
            self.listen_btn.setText("🔴 Recording...")
            self.listen_btn.setStyleSheet("QPushButton { background-color: #ff4444; }")
            try:
                self.start_listening()
            except Exception as e:
                # Reset UI if start failed
                self.listen_btn.setChecked(False)
                self.listen_btn.setText("🎤 Listen")
                self.listen_btn.setStyleSheet("")
                self.set_status(f"Audio start failed: {e}")
        else:
            self.listen_btn.setText("🎤 Listen")
            self.listen_btn.setStyleSheet("")
            try:
                self.stop_listening()
            except Exception as e:
                self.set_status(f"Audio stop error: {e}")

    def start_listening(self):
        """Start audio recording - to be connected by main app"""
        pass

    def stop_listening(self):
        """Stop audio recording - to be connected by main app"""
        pass

    def on_audio_update(self, update_type, message):
        """Handle audio processing updates"""
        if update_type == "status":
            self.set_status(message)
        elif update_type == "transcript":
            self.append_response(f"\n🎤 Heard: {message}\n")
        elif update_type == "response":
            self.append_response(f"🤖 Response: {message}\n")
        elif update_type == "error":
            self.append_response(f"❌ Error: {message}\n")
            # Keep listening unless user stops manually
            self.set_status("Audio issue encountered, still listening…")

    def apply_styles(self):
        """Apply custom styles to the window"""
        self.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                color: #ffffff;
                border-radius: 10px;
            }
            QPushButton {
                background-color: #3d3d3d;
                color: #ffffff;
                border: 1px solid #555555;
                border-radius: 5px;
                padding: 5px 10px;
                font-size: 10pt;
            }
            QPushButton:hover {
                background-color: #4d4d4d;
                border: 1px solid #777777;
            }
            QPushButton:pressed {
                background-color: #2d2d2d;
            }
            QPushButton:checked {
                background-color: #ff4444;
            }
            QTextEdit {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: 1px solid #3d3d3d;
                border-radius: 5px;
                padding: 5px;
                font-family: 'Consolas', 'Courier New', monospace;
            }
            QListWidget {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: 1px solid #3d3d3d;
                border-radius: 5px;
            }
            QListWidget::item:selected {
                background-color: #007acc;
            }
            QLabel {
                color: #ffffff;
            }
        """)

    def set_response(self, text):
        """Set the response text"""
        self.response_text.setPlainText(text)
        self.response_text.moveCursor(QTextCursor.Start)

    def append_response(self, text):
        """Append text to response"""
        self.response_text.append(text)

    def clear_response(self):
        """Clear the response text"""
        self.response_text.clear()
        self.status_label.setText("Cleared")

    def copy_response(self):
        """Copy response to clipboard"""
        text = self.response_text.toPlainText()
        if text:
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            self.status_label.setText("Copied to clipboard!")

    def update_history(self, history_entries):
        """Update history list"""
        self.history_list.clear()
        for i, entry in enumerate(history_entries):
            timestamp = entry.get('timestamp', 'Unknown')
            preview = entry.get('preview', 'No preview')
            self.history_list.addItem(f"{timestamp[:16]}: {preview[:30]}...")

    def on_history_item_clicked(self, item):
        """Handle history item click"""
        index = self.history_list.row(item)
        self.history_item_selected.emit(index)

    def set_status(self, status):
        """Set status label text"""
        self.status_label.setText(status)

    def toggle_visibility(self):
        """Toggle window visibility"""
        if self.isVisible():
            self.hide()
            self.is_visible = False
        else:
            self.show()
            self.is_visible = True
            # Re-apply exclusion after show to ensure it sticks on some systems
            try:
                self._apply_exclude_from_capture(Config.EXCLUDE_FROM_SCREEN_SHARE)
            except Exception:
                pass

    # --- Windows 'exclude from capture' support ---
    def _apply_exclude_from_capture(self, enabled: bool):
        """Use Win32 SetWindowDisplayAffinity to hide from screen capture/sharing (Windows 10 2004+)."""
        # Only attempt on Windows
        import platform
        if platform.system() != 'Windows':
            return
        try:
            import ctypes
            from ctypes import wintypes
            hwnd = self.winId().__int__()  # QWidget native handle
            user32 = ctypes.windll.user32
            SetWindowDisplayAffinity = user32.SetWindowDisplayAffinity
            SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            SetWindowDisplayAffinity.restype = wintypes.BOOL
            WDA_NONE = 0x00000000
            WDA_EXCLUDEFROMCAPTURE = 0x00000011  # Hide from capture & screen share
            mode = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
            SetWindowDisplayAffinity(hwnd, mode)
        except Exception:
            # Silently ignore if not supported (older Windows/Remote Desktop scenarios)
            pass

    def set_exclude_from_capture(self, enabled: bool):
        """Public method to toggle exclude from capture at runtime."""
        self._apply_exclude_from_capture(enabled)

    # Mouse events for dragging
    def mousePressEvent(self, event):
        """Handle mouse press for dragging"""
        if event.button() == Qt.LeftButton:
            self.drag_position = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        """Handle mouse move for dragging"""
        if event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self.drag_position)
            event.accept()


class SystemTrayIcon(QSystemTrayIcon):
    """System tray icon for the application"""
    
    # Signals
    toggle_overlay = pyqtSignal()
    capture_screen = pyqtSignal()
    quit_app = pyqtSignal()
    exclude_toggled = pyqtSignal(bool)
    listen_toggle = pyqtSignal()

    def __init__(self, icon, parent=None):
        super().__init__(icon, parent)
        self.init_menu()
        self.activated.connect(self.on_tray_icon_activated)

    def _format_shortcut(self, shortcut: str) -> str:
        """Convert '<ctrl>+<alt>+c' to 'Ctrl+Alt+C' for display."""
        mapping = {
            '<ctrl>': 'Ctrl',
            '<alt>': 'Alt',
            '<shift>': 'Shift',
            '<cmd>': 'Cmd',
            '<super>': 'Super',
        }
        parts = [p.strip() for p in shortcut.split('+')]
        pretty = [mapping.get(p.lower(), p.upper()) for p in parts]
        return '+'.join(pretty)

    def init_menu(self):
        """Initialize tray icon menu"""
        menu = QMenu()

        # Show/Hide action
        toggle_label = f"Show/Hide Overlay ({self._format_shortcut(Config.TOGGLE_OVERLAY_SHORTCUT)})"
        toggle_action = menu.addAction(toggle_label)
        toggle_action.triggered.connect(self.toggle_overlay.emit)

        # Capture action
        capture_label = f"Capture Screen ({self._format_shortcut(Config.CAPTURE_SHORTCUT)})"
        capture_action = menu.addAction(capture_label)
        capture_action.triggered.connect(self.capture_screen.emit)

        menu.addSeparator()

        # Listen toggle action (manual option)
        listen_label = f"Listen on/off ({self._format_shortcut(getattr(Config, 'LISTEN_SHORTCUT', '<shift>+z+l'))})"
        listen_action = menu.addAction(listen_label)
        listen_action.triggered.connect(self.listen_toggle.emit)

        # Privacy toggle (Windows only visual, no harm cross-platform)
        self.exclude_action = QAction("Hide overlay in screen share (privacy)", self)
        self.exclude_action.setCheckable(True)
        self.exclude_action.setChecked(Config.EXCLUDE_FROM_SCREEN_SHARE)
        self.exclude_action.toggled.connect(self.exclude_toggled.emit)
        menu.addAction(self.exclude_action)

        # Quit action
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self.quit_app.emit)

        self.setContextMenu(menu)

    def on_tray_icon_activated(self, reason):
        """Handle tray icon activation"""
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_overlay.emit()