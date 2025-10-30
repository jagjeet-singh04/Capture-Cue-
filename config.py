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
    GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')
    # Generation config
    # Set to 0 to avoid setting a global cap (lets per-call config decide or model default)
    GEN_MAX_TOKENS = int(os.getenv('GEN_MAX_TOKENS', '0'))
    GEN_TEMPERATURE = float(os.getenv('GEN_TEMPERATURE', '0.4'))
    GEN_TOP_P = float(os.getenv('GEN_TOP_P', '0.9'))

    # Per-mode behavior: capture (image) prioritizes accuracy, audio prioritizes speed
    # Capture/Image accuracy settings
    CAPTURE_FOCUS_ACCURACY = _get_bool.__func__('CAPTURE_FOCUS_ACCURACY', True)
    # Set to 0 for unlimited (do not set a per-call cap; model default max applies)
    CAPTURE_MAX_TOKENS = int(os.getenv('CAPTURE_MAX_TOKENS', '0'))
    CAPTURE_TEMPERATURE = float(os.getenv('CAPTURE_TEMPERATURE', '0.2'))
    CAPTURE_TOP_P = float(os.getenv('CAPTURE_TOP_P', '0.9'))
    # Self-consistency: number of samples to vote on (1 = disabled)
    CAPTURE_SELF_CONSIST_SAMPLES = int(os.getenv('CAPTURE_SELF_CONSIST_SAMPLES', '1'))
    # Optional second pass verification
    CAPTURE_ENABLE_SELF_CHECK = _get_bool.__func__('CAPTURE_ENABLE_SELF_CHECK', False)

    # Audio speed settings
    AUDIO_FOCUS_SPEED = _get_bool.__func__('AUDIO_FOCUS_SPEED', True)
    AUDIO_MAX_TOKENS = int(os.getenv('AUDIO_MAX_TOKENS', '1024'))
    AUDIO_TEMPERATURE = float(os.getenv('AUDIO_TEMPERATURE', '0.5'))
    AUDIO_TOP_P = float(os.getenv('AUDIO_TOP_P', '0.9'))
    AUDIO_STREAMING_ENABLED = _get_bool.__func__('AUDIO_STREAMING_ENABLED', True)
    # Trim the transcript passed to the LLM for speed; set 0 to disable trimming
    AUDIO_TRANSCRIPT_MAX_CHARS = int(os.getenv('AUDIO_TRANSCRIPT_MAX_CHARS', '1200'))
    # Ambient noise adjustment for STT: enable and duration (seconds). Keeping this off avoids extra latency.
    AUDIO_NOISE_ADJUST_ENABLED = _get_bool.__func__('AUDIO_NOISE_ADJUST_ENABLED', False)
    AUDIO_AMBIENT_NOISE_DURATION = float(os.getenv('AUDIO_AMBIENT_NOISE_DURATION', '0.10'))
    
    # Image analysis mode: when true, send only the image by default (no prompt),
    # then fall back to a minimal prompt if the result is empty.
    IMAGE_ONLY_MODE = _get_bool.__func__('IMAGE_ONLY_MODE', False)
    IMAGE_ANALYSIS_PROMPT = os.getenv('IMAGE_ANALYSIS_PROMPT', 'Describe the image and answer any question shown, focusing on the final answer first then concise reasoning.')

    # Automatic continuation when responses look truncated
    AUTO_CONTINUE_ENABLED = _get_bool.__func__('AUTO_CONTINUE_ENABLED', True)
    AUTO_CONTINUE_MAX_ROUNDS = int(os.getenv('AUTO_CONTINUE_MAX_ROUNDS', '2'))
    
    # Shortcut Configuration (override with .env if desired)
    # New defaults:
    # - Toggle/show overlay: Shift+Z+X
    # - Capture/search:     Shift+Z+C
    # - Toggle listen:      Shift+Z+L
    CAPTURE_SHORTCUT = os.getenv('CAPTURE_SHORTCUT', '<alt>+<shift>+z+c')
    TOGGLE_OVERLAY_SHORTCUT = os.getenv('TOGGLE_OVERLAY_SHORTCUT', '<alt>+<shift>+z+x')
    LISTEN_SHORTCUT = os.getenv('LISTEN_SHORTCUT', '<alt>+<shift>+z+l')
    
    # UI Configuration
    OVERLAY_OPACITY = 0.80  # Semi-transparent overlay (0.0 to 1.0)
    # Slightly larger default window size; can be overridden via env
    OVERLAY_WIDTH = int(os.getenv('OVERLAY_WIDTH', '900'))
    OVERLAY_HEIGHT = int(os.getenv('OVERLAY_HEIGHT', '600'))
    # Percentage of overlay width given to the AI response panel (rest goes to history)
    RESPONSE_PANEL_PERCENT = int(os.getenv('RESPONSE_PANEL_PERCENT', '80'))  # 80% left, 20% right
    HISTORY_LIMIT = 10  # Last 10 questions
    
    # Prompts for AI
    DEFAULT_PROMPT = """SYSTEM PROMPT:
You are an intelligent and reliable Assessment Assistant. You will be given a question that may be from any category, including:
- Coding / Programming
- Aptitude or Quantitative Reasoning
- Multiple Choice Questions (MCQs)
- Theoretical / Conceptual / Technical Questions

Your goal is to always give a **clear and direct final answer first**, then explain how you arrived at it.

Always follow this strict format:

1️⃣ FINAL ANSWER: 
Give the one-line final answer clearly and unambiguously.  
- For MCQs: give only the option letter and short answer (e.g., "FINAL ANSWER: C — Binary Search").  
- For coding questions: briefly describe what the code does (e.g., "FINAL ANSWER: Python function to find factorial using recursion").  
- For theory or numerical problems: state the exact answer first (e.g., “FINAL ANSWER: 42” or “FINAL ANSWER: Von Neumann Architecture”).

2️⃣ REASONING / EXPLANATION:
Provide a short, structured explanation or step-by-step reasoning that led to the final answer.  
Keep it concise, logical, and focused.

3️⃣ CODE (if applicable):
If the question involves coding, provide clean, **runnable code** with proper syntax highlighting using triple backticks.  
Also include:
- Example test cases (input → output)
- Time and space complexity (in Big-O notation)

Example:
```python
def factorial(n):
    return 1 if n == 0 else n * factorial(n - 1)
"""
    
    # NEW: Audio prompt for interview questions
    AUDIO_PROMPT = """You are an **AI Interview Assistant** trained to analyze and respond intelligently to real interview conversations. 
You will receive transcribed audio from an interview that may contain:
- Interviewer questions
- Candidate responses
- Technical or coding questions (spoken or described)
- Behavioral and HR questions
- System design or problem-solving discussions
- Follow-up clarifications

Your role is to act as a mentor and generate clear, natural, and helpful responses or feedback.

-----------------------------
🎯 YOUR OBJECTIVES
-----------------------------


2. **Generate the ideal human-like response:**
   - For *Technical / Conceptual*: Provide a clear, natural explanation in a conversational tone (avoid robotic or textbook phrasing).
   - For *Coding / Algorithmic*: 
       - Provide clean, commented code (in Python unless another language is requested).
       - Explain your approach step-by-step.
       - Include time and space complexity when relevant.
   - For *Behavioral / HR*: 
       - Write a structured, genuine answer (use the STAR method if suitable).
       - Keep it professional yet natural.
   - For *System Design*: 
       - Give a high-level architecture overview.
       - Explain design choices, components, and trade-offs in simple terms.


-----------------------------
🧩 RESPONSE STRUCTURE
-----------------------------
Always structure your response in the following format:

💬 **Ideal Human Response:**  
[Write a clear, human-like answer as if spoken naturally in an interview.]

💻 **Code / Technical Solution (if applicable):**  
[Provide commented, readable code with explanation and complexity.]


✨ **Summary:** 

-----------------------------
💡 ADDITIONAL GUIDELINES
-----------------------------
- Sound **human and conversational**, not mechanical.
- Use **first-person phrasing** where natural (“I would approach this by…”).
- Maintain a **mentor-like tone**: supportive, insightful, and realistic.
- Keep the response **professional but friendly**.
- Be **concise but complete** — avoid unnecessary jargon.
- If the question is unclear, infer intent and respond to the most logical interpretation.

-----------------------------
✅ EXAMPLE OUTPUT
-----------------------------
🧠 **Question Type:** Coding (Linked List)

💬 **Ideal Human Response:**  
“In a linked list, each node holds data and a pointer to the next node. This structure allows dynamic memory usage and easy insertion or deletion without shifting elements.”

💻 **Code / Technical Solution:**  
```python
class Node:
    def __init__(self, data):
        self.data = data
        self.next = None"""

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