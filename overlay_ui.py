from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
                            QTextEdit, QListWidget, QListWidgetItem, QSplitter,
                            QFrame, QApplication, QSystemTrayIcon, QMenu, QAction, QComboBox, QSizePolicy)
from PyQt5.QtCore import Qt, pyqtSignal, QPoint, QTimer, QEvent
from PyQt5.QtGui import QFont, QPixmap, QTextCursor, QIcon
from config import Config
from audio_handler import AudioHandler
import sys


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
        
        # Drag / focus control
        self.is_visible = False
        self.drag_position = QPoint()
        self._is_dragging = False
        self._drag_started = False
        self._mouse_press_pos = QPoint()
        self._status_base = "Ready"
        self._expanded = False
        self._prev_geom = None
        self._resp_font_size = 10

        # CRITICAL: Apply Windows extended style BEFORE showing
        try:
            self._apply_no_activate_style()
        except Exception:
            pass

        # Keep existing init_ui call
        self.init_ui()

        # CRITICAL: Ensure overlay does not steal focus when shown
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        
        # Prevent all child widgets from ever activating the window
        self._make_children_non_focusable()

        # Install event filter for focus/activation events
        self.installEventFilter(self)

        # Try to hide from screen capture/sharing on Windows
        try:
            self._apply_exclude_from_capture(Config.EXCLUDE_FROM_SCREEN_SHARE)
        except Exception:
            pass

    
    # CRITICAL FIX: Override nativeEvent to block WM_MOUSEACTIVATE
    def nativeEvent(self, eventType, message):
        """Block window activation on mouse clicks (Windows-specific fix)"""
        if sys.platform == 'win32':
            try:
                # WM_MOUSEACTIVATE and return code
                WM_MOUSEACTIVATE = 0x0021
                MA_NOACTIVATE = 3

                msg_id = None

                # Method 1: Direct integer (some PyQt5 versions)
                if isinstance(message, int):
                    msg_id = message
                else:
                    # Method 2: Try to extract from ctypes pointer
                    try:
                        import ctypes
                        from ctypes import wintypes

                        class MSG(ctypes.Structure):
                            _fields_ = [
                                ("hWnd", wintypes.HWND),
                                ("message", wintypes.UINT),
                                ("wParam", wintypes.WPARAM),
                                ("lParam", wintypes.LPARAM),
                                ("time", wintypes.DWORD),
                                ("pt", wintypes.POINT),
                            ]

                        msg_ptr = int(message)
                        msg = ctypes.cast(msg_ptr, ctypes.POINTER(MSG)).contents
                        msg_id = msg.message
                    except Exception:
                        pass

                if msg_id == WM_MOUSEACTIVATE:
                    return True, MA_NOACTIVATE
            except Exception:
                pass

        return super().nativeEvent(eventType, message)

    def _apply_no_activate_style(self):
        """Apply WS_EX_NOACTIVATE extended window style (Windows)"""
        if sys.platform == 'win32':
            try:
                import ctypes
                from ctypes import wintypes

                # Get window handle
                hwnd = int(self.winId())

                # Windows constants
                GWL_EXSTYLE = -20
                WS_EX_NOACTIVATE = 0x08000000
                WS_EX_TRANSPARENT = 0x00000020

                # Get current extended style
                user32 = ctypes.windll.user32
                GetWindowLongW = user32.GetWindowLongW
                GetWindowLongW.restype = wintypes.DWORD
                GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]

                SetWindowLongW = user32.SetWindowLongW
                SetWindowLongW.restype = wintypes.DWORD
                SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.DWORD]

                # Add WS_EX_NOACTIVATE and WS_EX_TRANSPARENT to existing styles
                ex_style = GetWindowLongW(hwnd, GWL_EXSTYLE)
                SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT)

            except Exception:
                pass

    def _apply_click_through(self):
        """Make the entire overlay and all children transparent to mouse input."""
        try:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        except Exception:
            pass
        try:
            for child in self.findChildren(QWidget):
                try:
                    child.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                except Exception:
                    pass
        except Exception:
            pass

    
    def init_ui(self):
        """Initialize the user interface"""
        # Window flags for always on top and transparency - ENHANCED
        flags = (
            Qt.WindowStaysOnTopHint |
            Qt.FramelessWindowHint |
            Qt.Tool |
            Qt.WindowDoesNotAcceptFocus
        )
        # Enable full click-through if supported
        try:
            if hasattr(Qt, 'WindowTransparentForInput'):
                flags |= Qt.WindowTransparentForInput
        except Exception:
            pass
        self.setWindowFlags(flags)

        # CRITICAL: Set these BEFORE any other initialization
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        
        # Set window opacity
        self.setWindowOpacity(Config.OVERLAY_OPACITY)
        
        # Set window size
        self.setGeometry(100, 100, Config.OVERLAY_WIDTH, Config.OVERLAY_HEIGHT)
        
        # Main layout
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(10, 10, 10, 10)
        
    # Removed title bar (minimize/close) to maximize response area
        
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
        total_w = max(1, Config.OVERLAY_WIDTH)
        left_w = int(total_w * (left_pct / 100.0))
        right_w = max(120, int(total_w * (right_pct / 100.0)))
        splitter.setSizes([left_w, right_w])
        splitter.setStretchFactor(0, 10)
        splitter.setStretchFactor(1, 1)
        
        main_layout.addWidget(splitter, 1)
        
        # Control buttons
        button_layout = self.create_button_layout()
        main_layout.addLayout(button_layout)
        
        try:
            # With no title bar, index 0 = splitter (grow), index 1 = shortcuts/status
            main_layout.setStretch(0, 1)
            main_layout.setStretch(1, 0)
        except Exception:
            pass
        
        self.setLayout(main_layout)
        
        # Apply stylesheet
        self.apply_styles()

        # CRITICAL: Install event filters on buttons before any further focus policies
        try:
            self._install_button_event_filters()
        except Exception:
            pass

        # Ensure all created children will not activate the window
        try:
            self._make_children_non_activating()
        except Exception:
            pass

        # Globally block activation across all child widgets
        try:
            self._block_all_activation()
        except Exception:
            pass

        # Install button-specific event filters to prevent activation
        try:
            self._install_button_event_filters()
        except Exception:
            pass
        # Make entire overlay transparent to mouse events
        try:
            self._apply_click_through()
        except Exception:
            pass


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
        # Removed header label to maximize response area

        # Text display
        self.response_text = QTextEdit()
        self.response_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.response_text.setReadOnly(True)
        self.response_text.setFont(QFont("Consolas", 10))
        try:
            self._resp_font_size = self.response_text.font().pointSize() or 10
        except Exception:
            self._resp_font_size = 10
        self.response_text.setCursor(Qt.ArrowCursor)
        self.response_text.viewport().setCursor(Qt.ArrowCursor)
        
        # Ensure QTextEdit does not request focus or activate the window
        self.response_text.setFocusPolicy(Qt.NoFocus)
        self.response_text.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.response_text.viewport().setAttribute(Qt.WA_ShowWithoutActivating, True)
        
        layout.addWidget(self.response_text)
        try:
            layout.setStretch(0, 1)
        except Exception:
            pass
        
        widget.setLayout(layout)
        return widget


    def _make_children_non_focusable(self):
        """Prevent all child widgets from stealing focus or activating the overlay"""
        def disable_focus_recursive(widget):
            for child in widget.findChildren(QWidget):
                try:
                    child.setFocusPolicy(Qt.NoFocus)
                    child.setAttribute(Qt.WA_ShowWithoutActivating, True)
                except Exception:
                    pass
                disable_focus_recursive(child)
        disable_focus_recursive(self)


    def _make_children_non_activating(self):
        """Recursively prevent all child widgets from activating the window"""
        for child in self.findChildren(QWidget):
            try:
                child.setFocusPolicy(Qt.NoFocus)
                child.setAttribute(Qt.WA_ShowWithoutActivating, True)
                # Allow clicks but not activation
                child.setAttribute(Qt.WA_TransparentForMouseEvents, False)

                # For buttons specifically
                if isinstance(child, QPushButton):
                    child.setFocusPolicy(Qt.NoFocus)
            except Exception:
                pass


    def _block_all_activation(self):
        """Recursively block activation for all widgets"""
        for widget in self.findChildren(QWidget):
            try:
                widget.setFocusPolicy(Qt.NoFocus)
                widget.setAttribute(Qt.WA_ShowWithoutActivating, True)
                # CRITICAL: Prevent event propagation that might trigger activation
                widget.installEventFilter(self)
            except Exception:
                pass


    def _install_button_event_filters(self):
        """Install event filters on all buttons to prevent activation"""
        for button in self.findChildren(QPushButton):
            try:
                button.installEventFilter(self)
                button.setFocusPolicy(Qt.NoFocus)
            except Exception:
                pass


    def create_history_panel(self):
        """Create history panel"""
        widget = QWidget()
        layout = QVBoxLayout()
        
        # Label
        label = QLabel("")
        label.setFont(QFont("Arial", 9, QFont.Bold))
        layout.addWidget(label)
        
        # History list (view-only, non-clickable)
        self.history_list = QListWidget()
        try:
            self.history_list.setFocusPolicy(Qt.NoFocus)
            # Prevent mouse interactions entirely
            self.history_list.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            # Disable selection by the user (visuals still show items)
            self.history_list.setEnabled(False)
        except Exception:
            pass
        layout.addWidget(self.history_list)
        
        widget.setLayout(layout)
        return widget


    def create_button_layout(self):
        """Create static shortcut info layout (no buttons or selectors)"""
        layout = QVBoxLayout()
        shortcuts_html = (
            "<b>Shortcuts:</b><br>"
            "<span style='font-family:Consolas;'>"
            "<b>Shift+Z+X</b>: Toggle overlay       &nbsp;&nbsp;   <b>Shift+Z+C</b>: Capture/Search      &nbsp;&nbsp;     <b>Shift+Z+L</b>: Listen On/Off     &nbsp;&nbsp;      <b>Shift+Z+A</b>: Copy Response <br>"
            "<b>Shift+Z+A</b>: Copy Response  &nbsp;&nbsp;"
            "<b>Shift+Z+R</b>: Select Speaker  &nbsp;&nbsp;"
            "<b>Shift+Z+M</b>: Select Mic  &nbsp;&nbsp;"
            "<b>Shift+Z+G</b>: Clear Response<br>"
            "<b>Shift+Z+T</b>: Close Application<br>"
            "<br>"
            "<b>Move Overlay:</b><br>"
            "<b>Shift+Z+↑</b>: Up &nbsp;&nbsp; <b>Shift+Z+↓</b>: Down &nbsp;&nbsp; <b>Shift+Z+←</b>: Left &nbsp;&nbsp; <b>Shift+Z+→</b>: Right<br>"
            "<br>"
            "<b>History:</b><br>"
            "<b>Shift+Z+0</b>: History 0-10(numbers)<br>"
            "<br>"
            "<b>View / Reading:</b><br>"
            "<b>Shift+Z+F</b>: Expand/Restore Response Area<br>"
            "<b>Shift+Z+W</b>: Scroll Up (line) &nbsp;&nbsp; <b>Shift+Z+S</b>: Scroll Down (line)"
            "</span>"
        )
        shortcut_label = QLabel(shortcuts_html)
        shortcut_label.setTextFormat(Qt.RichText)
        shortcut_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        layout.addWidget(shortcut_label)

        # Status label (preserve set_status functionality)
        self.status_label = QLabel("Ready")
        self.status_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        layout.addWidget(self.status_label)
        return layout


    def toggle_listen(self, checked):
        """Toggle audio recording on/off (no UI button state)"""
        try:
            if checked:
                self.set_status("Recording...")
                self.start_listening()
            else:
                self.stop_listening()
                self.set_status("Ready")
        except Exception as e:
            self.set_status(f"Audio error: {e}")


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
        """Handle history item click, ignore if dragging"""
        if self._is_dragging:
            return
        index = self.history_list.row(item)
        self.history_item_selected.emit(index)


    def set_status(self, status):
        """Set status label text"""
        self._status_base = status
        self.status_label.setText(status)

    # --- Viewing aids: scroll and sizing (class methods so hotkeys can call them) ---
    def scroll_response_lines(self, delta: int):
        try:
            sb = self.response_text.verticalScrollBar()
            sb.setValue(sb.value() + delta)
        except Exception:
            pass

    def scroll_response_page(self, pages: int):
        try:
            sb = self.response_text.verticalScrollBar()
            step = sb.pageStep() or 100
            sb.setValue(sb.value() + pages * step)
        except Exception:
            pass

    def scroll_response_top(self):
        try:
            sb = self.response_text.verticalScrollBar()
            sb.setValue(sb.minimum())
        except Exception:
            pass

    def scroll_response_bottom(self):
        try:
            sb = self.response_text.verticalScrollBar()
            sb.setValue(sb.maximum())
        except Exception:
            pass

    def adjust_response_font(self, delta: int):
        try:
            self._resp_font_size = max(8, min(28, (self._resp_font_size or 10) + delta))
            f = self.response_text.font()
            f.setPointSize(self._resp_font_size)
            self.response_text.setFont(f)
        except Exception:
            pass

    def toggle_expand(self):
        try:
            screen = QApplication.primaryScreen().availableGeometry()
            if not self._expanded:
                # Save and expand
                self._prev_geom = self.geometry()
                w = int(screen.width() * 0.9)
                h = int(screen.height() * 0.9)
                x = screen.left() + (screen.width() - w) // 2
                y = screen.top() + (screen.height() - h) // 2
                self.setGeometry(x, y, w, h)
                self._expanded = True
            else:
                # Restore
                if self._prev_geom:
                    self.setGeometry(self._prev_geom)
                self._expanded = False
        except Exception:
            pass


    def toggle_visibility(self):
        """Toggle window visibility"""
        if self.isVisible():
            self.hide()
            self.is_visible = False
        else:
            self.show()
            self.is_visible = True
            try:
                self._apply_exclude_from_capture(Config.EXCLUDE_FROM_SCREEN_SHARE)
            except Exception:
                pass
            try:
                self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint | Qt.Tool)
                self.show()
            except Exception:
                pass


    def _apply_exclude_from_capture(self, enabled: bool):
        """Use Win32 SetWindowDisplayAffinity to hide from screen capture/sharing (Windows 10 2004+)."""
        import platform
        if platform.system() != 'Windows':
            return
        try:
            import ctypes
            from ctypes import wintypes
            hwnd = self.winId().__int__()
            user32 = ctypes.windll.user32
            SetWindowDisplayAffinity = user32.SetWindowDisplayAffinity
            SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            SetWindowDisplayAffinity.restype = wintypes.BOOL
            WDA_NONE = 0x00000000
            WDA_EXCLUDEFROMCAPTURE = 0x00000011
            mode = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
            SetWindowDisplayAffinity(hwnd, mode)
        except Exception:
            pass


    def set_exclude_from_capture(self, enabled: bool):
        """Public method to toggle exclude from capture at runtime."""
        self._apply_exclude_from_capture(enabled)


    def eventFilter(self, obj, event):
        """Filter events to prevent window change detection"""
        event_type = event.type()

        # Block all activation-related events globally
        if event_type in (
            QEvent.WindowActivate,
            QEvent.WindowDeactivate,
            QEvent.ActivationChange,
            QEvent.FocusIn,
            QEvent.FocusOut,
        ):
            return True

        # For mouse button press events on buttons, allow click without activation
        if event_type == QEvent.MouseButtonPress:
            try:
                if isinstance(obj, QPushButton):
                    # Let the button handle the click programmatically, but prevent activation
                    obj.click()
                    return True
            except Exception:
                # Fall through to default behavior if anything unexpected happens
                pass

        return super().eventFilter(obj, event)


    def mousePressEvent(self, event):
        """Disable dragging via mouse; consume event to prevent activation."""
        event.accept()
        self._drag_started = False
        self._is_dragging = False


    def mouseMoveEvent(self, event):
        """Disable moving via mouse; consume event."""
        event.accept()


    def mouseReleaseEvent(self, event):
        """Disable dragging via mouse; consume event."""
        self._is_dragging = False
        self._drag_started = False
        event.accept()


    def _complete_drag_operation(self):
        """Reset dragging flags after a short settle time."""
        self._is_dragging = False
        self._drag_started = False
        QApplication.processEvents()


    def showEvent(self, event):
        """Ensure non-activation on show"""
        super().showEvent(event)
        try:
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setFocusPolicy(Qt.NoFocus)
        except Exception:
            pass


    def focusInEvent(self, event):
        """Reject all focus events"""
        try:
            event.ignore()
        except Exception:
            pass


    def changeEvent(self, event):
        """Handle window state changes without activation"""
        try:
            if event.type() == QEvent.ActivationChange:
                if self.isActiveWindow():
                    # Immediately deactivate
                    self.clearFocus()
        except Exception:
            pass
        super().changeEvent(event)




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

        toggle_label = f"Show/Hide Overlay ({self._format_shortcut(Config.TOGGLE_OVERLAY_SHORTCUT)})"
        toggle_action = menu.addAction(toggle_label)
        toggle_action.triggered.connect(self.toggle_overlay.emit)

        capture_label = f"Capture Screen ({self._format_shortcut(Config.CAPTURE_SHORTCUT)})"
        capture_action = menu.addAction(capture_label)
        capture_action.triggered.connect(self.capture_screen.emit)

        menu.addSeparator()

        listen_label = f"Listen on/off ({self._format_shortcut(getattr(Config, 'LISTEN_SHORTCUT', '<shift>+z+l'))})"
        listen_action = menu.addAction(listen_label)
        listen_action.triggered.connect(self.listen_toggle.emit)

        self.exclude_action = QAction("Hide overlay in screen share (privacy)", self)
        self.exclude_action.setCheckable(True)
        self.exclude_action.setChecked(Config.EXCLUDE_FROM_SCREEN_SHARE)
        self.exclude_action.toggled.connect(self.exclude_toggled.emit)
        menu.addAction(self.exclude_action)

        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self.quit_app.emit)

        self.setContextMenu(menu)


    def on_tray_icon_activated(self, reason):
        """Handle tray icon activation"""
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_overlay.emit()
