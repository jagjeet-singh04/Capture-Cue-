import sys
import warnings
# Suppress PyQt5 SIP deprecation warning
warnings.filterwarnings("ignore", category=DeprecationWarning, module=".*sip.*")

from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtCore import QThread, pyqtSignal, Qt, QObject
from PyQt5.QtGui import QIcon
from pynput import keyboard
from datetime import datetime
import traceback
import os
import time
from config import Config
from screen_capture import ScreenCapture
from ai_handler import AIHandler
from audio_handler import AudioHandler
from overlay_ui import OverlayWindow, SystemTrayIcon
from history_manager import HistoryManager


class CaptureThread(QThread):
    """Thread for handling screen capture and AI processing"""

    capture_complete = pyqtSignal(str, str, str)  # AI response, image_path, timestamp
    error_occurred = pyqtSignal(str)

    def __init__(self, screen_capture, ai_handler, parent=None):
        super().__init__(parent)
        self.screen_capture = screen_capture
        self.ai_handler = ai_handler

    def run(self):
        try:
            # Capture screen
            image = self.screen_capture.capture_screen()
            if image is None:
                self.error_occurred.emit("Failed to capture screen")
                return

            # Convert to bytes
            image_bytes = self.screen_capture.image_to_bytes(image)
            if image_bytes is None:
                self.error_occurred.emit("Failed to process image")
                return

            # Prepare file path
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            image_path = f"captures/capture_{timestamp}.png"

            # Send to AI (this is the main work)
            response = self.ai_handler.analyze_image(image_bytes)

            # Emit success with all data
            self.capture_complete.emit(response, image_path, timestamp)

        except Exception as e:
            error_msg = f"Error in capture thread: {str(e)}\n{traceback.format_exc()}"
            print(error_msg)
            self.error_occurred.emit(error_msg)


class AudioProcessingThread(QThread):
    """Thread for processing recorded audio without blocking UI"""

    processing_complete = pyqtSignal(str, str)  # transcript, analysis
    partial_update = pyqtSignal(str)  # streaming chunks

    def __init__(self, audio_handler, parent=None):
        super().__init__(parent)
        self.audio_handler = audio_handler

    def run(self):
        try:
            # Stop recording and transcribe
            transcript = self.audio_handler.stop_recording()
            # Analyze transcript via AI with streaming for lower perceived latency
            chunks = []
            def on_chunk(delta: str):
                chunks.append(delta)
                try:
                    self.partial_update.emit(delta)
                except Exception:
                    pass
            # Prefer streaming path; fall back to non-streaming on error
            analysis = ""
            try:
                if Config.AI_STREAMING_ENABLED:
                    analysis = self.audio_handler.ai_handler.stream_analyze_audio_text(transcript, on_chunk)
                    if not analysis:
                        # If stream produced nothing, fall back
                        analysis = self.audio_handler.analyze_audio_transcript(transcript)
                else:
                    analysis = self.audio_handler.analyze_audio_transcript(transcript)
            except Exception:
                analysis = self.audio_handler.analyze_audio_transcript(transcript)
            # Emit results
            self.processing_complete.emit(transcript or "", analysis or "")
        except Exception as e:
            self.processing_complete.emit("", f"Error in audio thread: {str(e)}")


class InterviewHelperApp:
    """Main application class"""
    
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        
        # Validate configuration
        try:
            Config.validate()
        except ValueError as e:
            QMessageBox.critical(None, "Configuration Error", str(e))
            sys.exit(1)
        
        # Initialize components
        self.screen_capture = ScreenCapture()
        self.ai_handler = AIHandler()
        self.history_manager = HistoryManager()
        
        # Initialize UI
        self.overlay = OverlayWindow()
        self.overlay.close_requested.connect(self.quit_application)
        self.overlay.history_item_selected.connect(self.on_history_selected)
        
        # Bridge for cross-thread safe hotkeys
        self.bridge = SignalBridge()
        self.bridge.capture_requested.connect(self.capture_and_analyze)
        self.bridge.toggle_requested.connect(self.toggle_overlay)
        self.bridge.listen_toggle_requested.connect(self.toggle_listening)
        self.bridge.copy_requested.connect(self.on_copy_requested)
        self.bridge.select_speaker_requested.connect(self.on_select_speaker)
        self.bridge.select_mic_requested.connect(self.on_select_mic)
        self.bridge.clear_requested.connect(self.on_clear_requested)
        self.bridge.close_app_requested.connect(self.quit_application)
        self.bridge.history_select_requested.connect(self.on_history_hotkey)
        
        # System tray icon
        self.tray_icon = SystemTrayIcon(QIcon("icon.ico"))
        self.tray_icon.toggle_overlay.connect(self.toggle_overlay)
        self.tray_icon.capture_screen.connect(self.capture_and_analyze)
        self.tray_icon.listen_toggle.connect(self.toggle_listening)
        self.tray_icon.quit_app.connect(self.quit_application)
        self.tray_icon.exclude_toggled.connect(self.on_exclude_from_share_toggled)
        self.tray_icon.show()
        
        # Initialize audio handler and connect overlay hooks
        self.audio_handler = AudioHandler(self.ai_handler)
        self.overlay.start_listening = self.start_audio_capture
        self.overlay.stop_listening = self.stop_audio_capture
        self.audio_thread = None
        # Debug: quick audio capture test (set DEBUG_AUDIO_CAPTURE=1 to enable)
        try:
            if os.getenv('DEBUG_AUDIO_CAPTURE') == '1':
                print("Running quick audio capture test...")
                result = self.audio_handler.test_audio_capture()
                print(f"Quick audio test result: {result}")
        except Exception as e:
            print(f"Quick audio test failed: {e}")
        
        # Track listening state and audio source since UI buttons/selectors were removed
        self._listening_active = False
        self._current_source = Config.DEFAULT_AUDIO_SOURCE

        # Keyboard listener
        self.setup_keyboard_listener()
        
        # Capture thread
        self.capture_thread = None
        self._overlay_prev_visible = False
        # Explicit flag to pause tab counting during capture/processing
        self._pause_tab_counting = False

        # Load history
        self.update_history_display()

        print("Interview Helper started successfully!")
        print(f"Press {Config.CAPTURE_SHORTCUT} to capture and analyze")
        print(f"Press {Config.TOGGLE_OVERLAY_SHORTCUT} to toggle overlay")

    # --- Audio integration ---
    def start_audio_capture(self):
        """Start audio recording using the selected source (speaker/mic)."""
        print("Starting audio recording...")
        # Determine source from internal state (UI selector removed)
        src = getattr(self, '_current_source', Config.DEFAULT_AUDIO_SOURCE)

        # UI hint: include selected device name if available
        try:
            dev_name = getattr(self.audio_handler, '_dev_name', None)
        except Exception:
            dev_name = None
        if dev_name:
            self.overlay.set_status(f"Recording from {src} ({dev_name})...")
        else:
            self.overlay.set_status(f"Recording from {src}...")
        self.overlay.set_response("Listening to interview conversation...")

        success = self.audio_handler.start_recording(source=src)
        if not success:
            self.overlay.set_status("Audio recording failed")
            # Reset listen toggle state if start failed
            self._listening_active = False

    def stop_audio_capture(self):
        """Stop audio recording and process"""
        print("Stopping audio recording...")
        self.overlay.set_status("Processing audio...")

        # Process in background thread to avoid UI freeze
        self.audio_thread = AudioProcessingThread(self.audio_handler)
        self.audio_thread.partial_update.connect(lambda delta: self.overlay.append_response(delta))
        self.audio_thread.processing_complete.connect(self.on_audio_processed)
        self.audio_thread.start()

    def on_audio_processed(self, transcript, analysis):
        """Handle completed audio processing"""
        try:
            # Save to history (store transcript preview as the "image_path" to reuse schema)
            timestamp = datetime.now().isoformat()
            self.history_manager.add_entry(f"Audio: {transcript[:50]}...", analysis, timestamp)

            # Update UI
            self.overlay.set_response(analysis)
            self.overlay.set_status("Audio analysis complete")
            self.update_history_display()

        except Exception as e:
            error_msg = f"Error processing audio: {str(e)}"
            print(error_msg)
            self.overlay.set_response(error_msg)
            self.overlay.set_status("Error")
    
    def setup_keyboard_listener(self):
        """Setup global keyboard listener supporting combos with two letters.
        Combos:
          - Shift+Z+X : toggle overlay
          - Shift+Z+C : capture/search
                    - Shift+Z+L : listen on/off
                    - Shift+Z+A : copy response
                    - Shift+Z+S : select speaker
                    - Shift+Z+M : select mic
                    - Shift+Z+G : clear response
                    - Shift+Z+T : close application
        """
        # Track currently pressed logical keys (strings): e.g., 'shift', 'z', 'x'
        self._pressed_keys = set()
        # Debounce so a combo fires once until one of its keys is released
        self._fired_combos = set()  # values: 'toggle', 'capture', 'listen', 'copy', 'speaker', 'mic', 'clear', 'close'

        # Define combos as frozensets of tokens
        self._combo_toggle = frozenset(['shift', 'z', 'x'])
        self._combo_capture = frozenset(['shift', 'z', 'c'])
        self._combo_listen = frozenset(['shift', 'z', 'l'])
        # Copy uses 'a' again; speaker stays 'r' to avoid conflicts
        self._combo_copy = frozenset(['shift', 'z', 'a'])
        self._combo_speaker = frozenset(['shift', 'z', 'r'])
        self._combo_mic = frozenset(['shift', 'z', 'm'])
        self._combo_clear = frozenset(['shift', 'z', 'g'])
        self._combo_close = frozenset(['shift', 'z', 't'])
        # Movement combos (use arrow keys to avoid clashes)
        self._combo_move_up = frozenset(['shift', 'z', 'up'])
        self._combo_move_down = frozenset(['shift', 'z', 'down'])
        self._combo_move_left = frozenset(['shift', 'z', 'left'])
        self._combo_move_right = frozenset(['shift', 'z', 'right'])
        # View/size combos (keep only expand)
        self._combo_expand = frozenset(['shift', 'z', 'f'])
        # Line scroll combos
        self._combo_scroll_up = frozenset(['shift', 'z', 'w'])
        self._combo_scroll_down = frozenset(['shift', 'z', 's'])
        # Digit combos for history 0..9
        self._combo_digits = {str(d): d for d in range(10)}

        def key_to_token(key):
            try:
                # Debug: raw key attributes
                try:
                    print(f"[hotkey] raw key: char={getattr(key, 'char', None)!r}, vk={getattr(key, 'vk', None)}")
                except Exception:
                    pass

                # Map shifted symbols to digits (e.g., ')' -> '0', '!' -> '1')
                symbol_to_digit = {
                    ')': '0', '!': '1', '@': '2', '#': '3', '$': '4',
                    '%': '5', '^': '6', '&': '7', '*': '8', '(': '9',
                }
                # Character keys
                if hasattr(key, 'char') and key.char is not None:
                    ch = key.char
                    # Normalize alpha to lowercase
                    if len(ch) == 1 and ch.isalpha():
                        ch = ch.lower()
                    # Translate shifted symbols to digits
                    if ch in symbol_to_digit:
                        return symbol_to_digit[ch]
                    if len(ch) == 1:
                        return ch
                    return None
                # Virtual-Key code handling (top-row/numpad digits and A..Z)
                if hasattr(key, 'vk') and key.vk is not None:
                    try:
                        vk = int(key.vk)
                        # Top-row '0'..'9'
                        if 48 <= vk <= 57:
                            return str(vk - 48)
                        # Numpad '0'..'9'
                        if 96 <= vk <= 105:
                            return str(vk - 96)
                        # Letters A(65)..Z(90)
                        if 65 <= vk <= 90:
                            return chr(vk).lower()
                    except Exception:
                        pass
                # Arrow keys
                if key in (keyboard.Key.up, keyboard.Key.down, keyboard.Key.left, keyboard.Key.right):
                    if key == keyboard.Key.up:
                        return 'up'
                    if key == keyboard.Key.down:
                        return 'down'
                    if key == keyboard.Key.left:
                        return 'left'
                    if key == keyboard.Key.right:
                        return 'right'
                # Paging and navigation keys
                if key in (keyboard.Key.page_up, keyboard.Key.page_down, keyboard.Key.home, keyboard.Key.end):
                    if key == keyboard.Key.page_up:
                        return 'pageup'
                    if key == keyboard.Key.page_down:
                        return 'pagedown'
                    if key == keyboard.Key.home:
                        return 'home'
                    if key == keyboard.Key.end:
                        return 'end'
                # Special keys (shift variants)
                if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
                    return 'shift'
                return None
            except Exception:
                return None

        def on_press(key):
            tok = key_to_token(key)
            if tok is None:
                return
            # Add and evaluate combos
            if tok not in self._pressed_keys:
                self._pressed_keys.add(tok)
            # Debug: show current pressed set
            try:
                print(f"[hotkey] on_press: {tok}; pressed={sorted(list(self._pressed_keys))}")
            except Exception:
                pass
            self._evaluate_combos()

        def on_release(key):
            tok = key_to_token(key)
            if tok is None:
                return
            if tok in self._pressed_keys:
                self._pressed_keys.remove(tok)
            # If any fired combo includes this released key, allow it to fire again next time
            # We simply clear all fired flags when any involved key is released to simplify
            self._fired_combos.clear()
            try:
                print(f"[hotkey] on_release: {tok}; pressed={sorted(list(self._pressed_keys))}")
            except Exception:
                pass

        self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.listener.start()

    def _evaluate_combos(self):
        """Check current pressed keys and fire actions if combos are matched."""
        pressed = self._pressed_keys
        # Order: toggle first or capture first doesn't matter; both include 'shift'+'z'
        if self._combo_toggle.issubset(pressed) and 'toggle' not in self._fired_combos:
            self._fired_combos.add('toggle')
            try:
                self.bridge.toggle_requested.emit()
            except Exception:
                pass
        if self._combo_capture.issubset(pressed) and 'capture' not in self._fired_combos:
            self._fired_combos.add('capture')
            try:
                self.bridge.capture_requested.emit()
            except Exception:
                pass
        if self._combo_listen.issubset(pressed) and 'listen' not in self._fired_combos:
            self._fired_combos.add('listen')
            try:
                self.bridge.listen_toggle_requested.emit()
            except Exception:
                pass
        if self._combo_copy.issubset(pressed) and 'copy' not in self._fired_combos:
            self._fired_combos.add('copy')
            try:
                self.bridge.copy_requested.emit()
            except Exception:
                pass
        if self._combo_speaker.issubset(pressed) and 'speaker' not in self._fired_combos:
            self._fired_combos.add('speaker')
            try:
                self.bridge.select_speaker_requested.emit()
            except Exception:
                pass
        if self._combo_mic.issubset(pressed) and 'mic' not in self._fired_combos:
            self._fired_combos.add('mic')
            try:
                self.bridge.select_mic_requested.emit()
            except Exception:
                pass
        # Movement handling
        if self._combo_move_up.issubset(pressed) and 'move_up' not in self._fired_combos:
            self._fired_combos.add('move_up')
            try:
                print("[hotkey] move up")
                self._nudge_overlay(0, -40)
            except Exception:
                pass
        if self._combo_move_down.issubset(pressed) and 'move_down' not in self._fired_combos:
            self._fired_combos.add('move_down')
            try:
                print("[hotkey] move down")
                self._nudge_overlay(0, 40)
            except Exception:
                pass
        if self._combo_move_left.issubset(pressed) and 'move_left' not in self._fired_combos:
            self._fired_combos.add('move_left')
            try:
                print("[hotkey] move left")
                self._nudge_overlay(-40, 0)
            except Exception:
                pass
        if self._combo_move_right.issubset(pressed) and 'move_right' not in self._fired_combos:
            self._fired_combos.add('move_right')
            try:
                print("[hotkey] move right")
                self._nudge_overlay(40, 0)
            except Exception:
                pass
        if self._combo_clear.issubset(pressed) and 'clear' not in self._fired_combos:
            self._fired_combos.add('clear')
            try:
                self.bridge.clear_requested.emit()
            except Exception:
                pass
        if self._combo_close.issubset(pressed) and 'close' not in self._fired_combos:
            self._fired_combos.add('close')
            try:
                print("[hotkey] matched: close app")
                self.bridge.close_app_requested.emit()
            except Exception:
                pass
        # View/size actions
        if self._combo_expand.issubset(pressed) and 'expand' not in self._fired_combos:
            self._fired_combos.add('expand')
            try:
                print("[hotkey] toggle expand")
                self.overlay.toggle_expand()
            except Exception:
                pass
        # Removed zoom/page/top/bottom shortcuts per request
        # Line scroll
        if self._combo_scroll_up.issubset(pressed) and 'scroll_up' not in self._fired_combos:
            self._fired_combos.add('scroll_up')
            try:
                print("[hotkey] scroll up (line)")
                self.overlay.scroll_response_lines(-40)
            except Exception:
                pass
        if self._combo_scroll_down.issubset(pressed) and 'scroll_down' not in self._fired_combos:
            self._fired_combos.add('scroll_down')
            try:
                print("[hotkey] scroll down (line)")
                self.overlay.scroll_response_lines(+40)
            except Exception:
                pass
        # History selection via digits 0..9
        for digit, idx in self._combo_digits.items():
            if frozenset(['shift', 'z', digit]).issubset(pressed):
                flag = f'hist-{idx}'
                if flag not in self._fired_combos:
                    self._fired_combos.add(flag)
                    try:
                        print(f"[hotkey] matched: history {idx+1}")
                        self.bridge.history_select_requested.emit(idx)
                    except Exception:
                        pass
    
    def capture_and_analyze(self):
        """Capture screen and send to AI for analysis"""
        print("Capturing screen...")
        
        # Ensure captures directory exists
        os.makedirs('captures', exist_ok=True)
        
        # We are now on the Qt main thread via SignalBridge
        self._show_overlay_and_start_capture()
    
    def _show_overlay_and_start_capture(self):
        """Show overlay and start capture - runs on main thread"""
        was_visible = self.overlay.isVisible()
        self._overlay_prev_visible = was_visible
        if was_visible:
            self.overlay.hide()

        self.overlay.set_status("Capturing...")
        self.overlay.set_response("Processing... Please wait...")

        if self.capture_thread and self.capture_thread.isRunning():
            print("Capture already in progress. Please wait...")
            return

        self.capture_thread = CaptureThread(
            self.screen_capture,
            self.ai_handler
        )
        self.capture_thread.capture_complete.connect(self.on_capture_complete)
        self.capture_thread.error_occurred.connect(self.on_capture_error)
        self.capture_thread.finished.connect(self.cleanup_capture_thread)
        self.capture_thread.start()

    def cleanup_capture_thread(self):
        """Cleanup capture thread resources"""
        if self.capture_thread:
            self.capture_thread.deleteLater()
            self.capture_thread = None

    def on_capture_complete(self, response, image_path, timestamp):
        """Handle successful capture and analysis"""
        print("Analysis complete!")
        self._complete_capture_process(response, image_path, timestamp)
        # Restore overlay if it was hidden for capture
        self._restore_overlay_visibility_if_needed()

    def _complete_capture_process(self, response, image_path, timestamp):
        """Complete capture process on main thread - handles file I/O and UI updates"""
        try:
            # Save the capture file on main thread
            self.screen_capture.save_capture(image_path)
            
            # Save to history on main thread
            self.history_manager.add_entry(image_path, response)
            
            # Update UI
            self.overlay.set_response(response)
            self.overlay.set_status("Ready")
            self.update_history_display()
            
        except Exception as e:
            print(f"Error completing capture process: {e}")
            self.overlay.set_response(f"Error saving results: {str(e)}")
            self.overlay.set_status("Error")

    def on_capture_error(self, error):
        """Handle capture or analysis error"""
        print(f"Error: {error}")
        self._update_ui_after_error(error)
        self._restore_overlay_visibility_if_needed()

    def _update_ui_after_error(self, error):
        """Update UI after error - runs on main thread"""
        self.overlay.set_response(f"Error occurred:\n{error}")
        self.overlay.set_status("Error")

    def toggle_overlay(self):
        """Toggle overlay visibility"""
        self.overlay.toggle_visibility()

    def update_history_display(self):
        """Update history in overlay"""
        history = self.history_manager.get_history()
        self.overlay.update_history(history)

    def toggle_listening(self):
        """Programmatically toggle listening without UI button."""
        try:
            self._listening_active = not self._listening_active
            print(f"[hotkey] toggle listening -> {self._listening_active}")
            self.overlay.toggle_listen(self._listening_active)
        except Exception as e:
            print(f"Failed to toggle listening: {e}")

    # --- Hotkey handlers ---
    def on_copy_requested(self):
        """Copy the current response text to clipboard."""
        try:
            self.overlay.copy_response()
        except Exception as e:
            print(f"Copy failed: {e}")

    def on_select_speaker(self):
        """Select 'Speaker' (via hotkey)."""
        try:
            self._current_source = 'speaker'
            self.overlay.set_status("Source: Speaker (hotkey)")
            if hasattr(self.audio_handler, 'set_default_source'):
                try:
                    self.audio_handler.set_default_source('speaker')
                except Exception:
                    pass
        except Exception as e:
            print(f"Failed to select speaker: {e}")

    def on_select_mic(self):
        """Select 'Mic' (via hotkey)."""
        try:
            self._current_source = 'mic'
            self.overlay.set_status("Source: Mic (hotkey)")
            if hasattr(self.audio_handler, 'set_default_source'):
                try:
                    self.audio_handler.set_default_source('mic')
                except Exception:
                    pass
        except Exception as e:
            print(f"Failed to select mic: {e}")

    def on_history_hotkey(self, index: int):
        """Load history item by hotkey (0..9)."""
        try:
            history = self.history_manager.get_history() or []
            if 0 <= index < len(history):
                entry = history[index]
                self.overlay.set_response(entry.get('response', ''))
                ts = entry.get('timestamp', '')
                self.overlay.set_status(f"Loaded history {index+1}: {ts[:16]}")
                print(f"[hotkey] loaded history {index+1}")
            else:
                self.overlay.set_status(f"No history at {index+1}")
                print(f"[hotkey] no history at {index+1}")
        except Exception as e:
            print(f"History hotkey failed: {e}")

    def _nudge_overlay(self, dx: int, dy: int):
        """Move overlay by a small delta without allowing it off-screen."""
        try:
            cur = self.overlay.pos()
            new_x = cur.x() + dx
            new_y = cur.y() + dy
            screen = QApplication.primaryScreen().availableGeometry()
            new_x = max(screen.left(), min(new_x, screen.right() - self.overlay.width()))
            new_y = max(screen.top(), min(new_y, screen.bottom() - self.overlay.height()))
            self.overlay.move(new_x, new_y)
        except Exception as e:
            print(f"Nudge failed: {e}")

    def on_clear_requested(self):
        """Clear the response text area."""
        try:
            self.overlay.clear_response()
        except Exception as e:
            print(f"Clear failed: {e}")

    def on_history_selected(self, index):
        """Handle history item selection"""
        entry = self.history_manager.get_entry(index)
        if entry:
            self.overlay.set_response(entry['response'])
            self.overlay.set_status(f"Loaded from history: {entry['timestamp'][:16]}")

    def on_exclude_from_share_toggled(self, enabled: bool):
        """Apply Windows display affinity to hide overlay from screen sharing/capture."""
        try:
            self.overlay.set_exclude_from_capture(enabled)
        except Exception as e:
            print(f"Exclude-from-capture toggle not supported: {e}")

    def _restore_overlay_visibility_if_needed(self):
        if self._overlay_prev_visible:
            self.overlay.show()
        self._overlay_prev_visible = False

    def quit_application(self):
        """Quit the application"""
        print("Quitting Interview Helper...")
        # Clean up audio resources
        try:
            if hasattr(self, 'audio_handler') and self.audio_handler:
                self.audio_handler.cleanup()
        except Exception:
            pass
        try:
            if hasattr(self, 'listener') and self.listener:
                self.listener.stop()
        except Exception:
            pass
        self.tray_icon.hide()
        self.app.quit()

    def run(self):
        """Run the application"""
        return self.app.exec_()


class SignalBridge(QObject):
    """Bridges non-Qt threads (like pynput) to the Qt main thread using signals."""
    capture_requested = pyqtSignal()
    toggle_requested = pyqtSignal()
    listen_toggle_requested = pyqtSignal()
    copy_requested = pyqtSignal()
    select_speaker_requested = pyqtSignal()
    select_mic_requested = pyqtSignal()
    clear_requested = pyqtSignal()
    close_app_requested = pyqtSignal()
    history_select_requested = pyqtSignal(int)


def main():
    """Main entry point"""
    try:
        app = InterviewHelperApp()
        sys.exit(app.run())
    except Exception as e:
        print(f"Fatal error: {e}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()