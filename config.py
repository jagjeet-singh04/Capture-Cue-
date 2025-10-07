
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Config:
    """Configuration settings for the Interview Helper application"""
    
    # Gemini API Configuration
    GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
    GEMINI_MODEL = 'gemini-2.0-flash-exp'  # Using latest Gemini model
    
    # Shortcut Configuration (override with .env if desired)
    # Use Ctrl+Alt+C by default to avoid browser DevTools (Ctrl+Shift+C) conflicts
    CAPTURE_SHORTCUT = os.getenv('CAPTURE_SHORTCUT', '<ctrl>+<alt>+c')
    TOGGLE_OVERLAY_SHORTCUT = os.getenv('TOGGLE_OVERLAY_SHORTCUT', '<ctrl>+<shift>+b')
    
    # UI Configuration
    OVERLAY_OPACITY = 0.85  # Semi-transparent overlay (0.0 to 1.0)
    OVERLAY_WIDTH = 600
    OVERLAY_HEIGHT = 400
    HISTORY_LIMIT = 10  # Last 10 questions
    
    # Prompts for AI
    DEFAULT_PROMPT = """You are an intelligent interview assistant. Analyze this screen capture which may contain:
- Coding questions or problems
- Aptitude questions
- Multiple choice questions
- Technical concepts

Provide a clear, concise answer with:
1. Brief explanation of the problem
2. Step-by-step solution
3. Final answer or code solution
4. Any important tips or concepts to remember

Keep the response focused and practical."""
    
    # File paths
    HISTORY_FILE = 'interview_history.json'
    
    # Privacy: hide overlay window from screen sharing/capture (Windows 10 2004+)
    # Set via env HIDE_FROM_SCREEN_SHARE=true/false
    @staticmethod
    def _get_bool(name: str, default: bool) -> bool:
        v = os.getenv(name)
        if v is None:
            return default
        return v.strip().lower() in ("1", "true", "yes", "on")

    EXCLUDE_FROM_SCREEN_SHARE = _get_bool.__func__('HIDE_FROM_SCREEN_SHARE', True)
    
    @classmethod
    def validate(cls):
        """Validate configuration"""
        if not cls.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY not found. Please set it in .env file")
        return True
