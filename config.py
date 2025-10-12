import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Config:
    """Configuration settings for the Interview Helper application"""
    # Utility: parse boolean envs early so it's available to fields below
    @staticmethod
    def _get_bool(name: str, default: bool) -> bool:
        v = os.getenv(name)
        if v is None:
            return default
        return v.strip().lower() in ("1", "true", "yes", "on")
    
    # Gemini API Configuration
    GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
    # Optional secondary key for automatic failover when the primary hits quota or errors
    GEMINI_API_KEY_2 = os.getenv('GEMINI_API_KEY_2', os.getenv('gemini_api_key_2', ''))
    # Allow overriding model from environment for speed/latency tuning
    GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.0-flash-exp')
    # Generation config
    GEN_MAX_TOKENS = int(os.getenv('GEN_MAX_TOKENS', '512'))  # lower = faster
    GEN_TEMPERATURE = float(os.getenv('GEN_TEMPERATURE', '0.4'))
    GEN_TOP_P = float(os.getenv('GEN_TOP_P', '0.9'))
    
    # Shortcut Configuration (override with .env if desired)
    # New defaults:
    # - Toggle/show overlay: Shift+Z+X
    # - Capture/search:     Shift+Z+C
    # - Toggle listen:      Shift+Z+L
    CAPTURE_SHORTCUT = os.getenv('CAPTURE_SHORTCUT', '<shift>+z+c')
    TOGGLE_OVERLAY_SHORTCUT = os.getenv('TOGGLE_OVERLAY_SHORTCUT', '<shift>+z+x')
    LISTEN_SHORTCUT = os.getenv('LISTEN_SHORTCUT', '<shift>+z+l')
    
    # UI Configuration
    OVERLAY_OPACITY = 0.80  # Semi-transparent overlay (0.0 to 1.0)
    # Slightly larger default window size; can be overridden via env
    OVERLAY_WIDTH = int(os.getenv('OVERLAY_WIDTH', '900'))
    OVERLAY_HEIGHT = int(os.getenv('OVERLAY_HEIGHT', '600'))
    # Percentage of overlay width given to the AI response panel (rest goes to history)
    RESPONSE_PANEL_PERCENT = int(os.getenv('RESPONSE_PANEL_PERCENT', '80'))  # 80% left, 20% right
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
    
    # NEW: Audio prompt for interview questions
    AUDIO_PROMPT = """You are an expert interview assistant. Analyze the transcribed audio from an interview conversation. 

The audio may contain:
- Interviewer questions
- Technical interview problems
- Behavioral questions
- System design discussions
- Coding problems explained verbally
- Follow-up questions and clarifications

Provide a comprehensive response that:
1. Summarizes the key points discussed
2. Provides optimal answers to technical questions
3. Suggests improvements for behavioral responses
4. Offers coding solutions with explanations
5. Gives strategic advice for the interview process

Focus on being helpful, professional, and actionable. Structure your response clearly for the interviewee."""

    # Prefer concise responses for speed; set AI_BRIEF_MODE=false for longer answers
    AI_BRIEF_MODE = _get_bool.__func__('AI_BRIEF_MODE', True)
    # Enable/disable streaming responses (disable to avoid gRPC logs on some systems)
    AI_STREAMING_ENABLED = _get_bool.__func__('AI_STREAMING_ENABLED', True)
    
    # File paths
    HISTORY_FILE = 'interview_history.json'
    
    # Privacy: hide overlay window from screen sharing/capture (Windows 10 2004+)
    # Set via env HIDE_FROM_SCREEN_SHARE=true/false

    EXCLUDE_FROM_SCREEN_SHARE = _get_bool.__func__('HIDE_FROM_SCREEN_SHARE', True)
    # Control whether the overlay hides itself during screen capture to avoid self-capture
    HIDE_OVERLAY_DURING_CAPTURE = _get_bool.__func__('HIDE_OVERLAY_DURING_CAPTURE', True)

    # Audio configuration
    DEFAULT_AUDIO_SOURCE = os.getenv('AUDIO_SOURCE', 'speaker').strip().lower()  # 'speaker' or 'mic'
    ALLOW_AUDIO_SOURCE_SWITCH = _get_bool.__func__('ALLOW_AUDIO_SOURCE_SWITCH', True)
    # Speech recognition configuration
    SPEECH_LANGUAGE = os.getenv('SPEECH_LANGUAGE', 'en-US')
    # Save captured WAV to debug_captures/ for troubleshooting when true
    DEBUG_SAVE_AUDIO = _get_bool.__func__('DEBUG_SAVE_AUDIO', False)
    # Minimum RMS heuristic for speech; used to report likely silence/noise
    MIN_SPEECH_RMS = float(os.getenv('MIN_SPEECH_RMS', '60'))
    
    @classmethod
    def validate(cls):
        """Validate configuration"""
        if not (cls.GEMINI_API_KEY or cls.GEMINI_API_KEY_2):
            raise ValueError("No Gemini API key found. Please set GEMINI_API_KEY or GEMINI_API_KEY_2 in .env")
        return True