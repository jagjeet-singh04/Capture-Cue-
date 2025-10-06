import io
from PIL import ImageGrab, Image
from datetime import datetime

class ScreenCapture:
    """Handles screen capture functionality"""
    
    def __init__(self):
        self.last_capture = None
        self.last_capture_time = None
    
    def capture_screen(self):
        """
        Capture the current screen
        Returns: PIL Image object
        """
        try:
            # Capture entire screen
            screenshot = ImageGrab.grab()
            self.last_capture = screenshot
            self.last_capture_time = datetime.now()
            return screenshot
        except Exception as e:
            print(f"Error capturing screen: {e}")
            return None
    
    def capture_active_window(self):
        """
        Capture only the active window
        Returns: PIL Image object
        """
        try:
            # For now, just capture the full screen to avoid Qt threading issues
            # In a production version, you could use Windows API calls instead
            screenshot = ImageGrab.grab()
            
            self.last_capture = screenshot
            self.last_capture_time = datetime.now()
            return screenshot
        except Exception as e:
            print(f"Error capturing active window: {e}")
            return self.capture_screen()
    
    def image_to_bytes(self, image):
        """
        Convert PIL Image to bytes for API transmission
        Args:
            image: PIL Image object
        Returns: bytes
        """
        if image is None:
            return None
        
        try:
            img_byte_arr = io.BytesIO()
            image.save(img_byte_arr, format='PNG')
            img_byte_arr.seek(0)
            return img_byte_arr.getvalue()
        except Exception as e:
            print(f"Error converting image to bytes: {e}")
            return None
    
    def save_capture(self, filename=None):
        """Save the last capture to a file"""
        if self.last_capture is None:
            return False
        
        try:
            if filename is None:
                timestamp = self.last_capture_time.strftime("%Y%m%d_%H%M%S")
                filename = f"capture_{timestamp}.png"
            
            self.last_capture.save(filename)
            return True
        except Exception as e:
            print(f"Error saving capture: {e}")
            return False
