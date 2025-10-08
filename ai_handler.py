import os
# Suppress noisy gRPC/abseil logs in non-GCP environments (set before import)
os.environ.setdefault("GRPC_VERBOSITY", "NONE")       # NONE|ERROR|INFO
os.environ.setdefault("GRPC_LOG_SEVERITY", "ERROR")
os.environ.setdefault("GRPC_PYTHON_LOG_LEVEL", "FATAL")
os.environ.setdefault("ABSL_MIN_LOG_LEVEL", "3")      # 0=INFO,1=WARNING,2=ERROR,3=FATAL
os.environ.setdefault("GLOG_minloglevel", "3")        # 0=INFO,1=WARNING,2=ERROR,3=FATAL

import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold
from config import Config
from typing import Callable, List, Optional

class AIHandler:
    """Handles interactions with Google's Gemini AI"""
    
    def __init__(self):
        """Initialize Gemini AI client with primary/secondary key support"""
        try:
            self._primary_key = Config.GEMINI_API_KEY or ""
            self._secondary_key = Config.GEMINI_API_KEY_2 or ""
            # Keys to try in order
            self._keys: List[str] = [k for k in [self._primary_key, self._secondary_key] if k]
            if not self._keys:
                raise RuntimeError("No Gemini API key configured. Set GEMINI_API_KEY (and optionally GEMINI_API_KEY_2).")
            self._active_key_index = 0
            self._configure_client(self._keys[self._active_key_index])
            self.chat_history = []
        except Exception as e:
            print(f"Error initializing AI handler: {e}")
            raise

    def _configure_client(self, api_key: str):
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(
            model_name=Config.GEMINI_MODEL,
            generation_config={
                "max_output_tokens": Config.GEN_MAX_TOKENS,
                "temperature": Config.GEN_TEMPERATURE,
                "top_p": Config.GEN_TOP_P,
            },
        )

    def _should_failover(self, err: Exception) -> bool:
        """Return True if the error suggests we should try the backup API key."""
        msg = str(err).lower()
        # Heuristics for quota/permission errors
        return any(tok in msg for tok in [
            "quota", "rate limit", "429", "permission", "api key", "unauthorized", "invalid api key"
        ])

    def _generate_with_failover(self, parts, **kwargs):
        """Call model.generate_content with automatic one-time failover."""
        try:
            return self.model.generate_content(parts, **kwargs)
        except Exception as e:
            if len(self._keys) > 1 and self._should_failover(e):
                # Switch to secondary key and retry once
                try:
                    self._active_key_index = 1 if self._active_key_index == 0 else 0
                    self._configure_client(self._keys[self._active_key_index])
                    return self.model.generate_content(parts, **kwargs)
                except Exception as e2:
                    raise e2
            raise e

    def analyze_image(self, image_bytes, custom_prompt=None):
        """
        Send image to Gemini AI for analysis
        Args:
            image_bytes: Image data in bytes
            custom_prompt: Optional custom prompt (uses default if None)
        Returns: AI response text
        """
        if image_bytes is None:
            return "Error: No image data provided"
        
        try:
            # Prepare the prompt
            prompt = custom_prompt if custom_prompt else Config.DEFAULT_PROMPT
            
            # Create image part
            image_part = {
                'mime_type': 'image/png',
                'data': image_bytes
            }
            
            # Generate content with safety settings
            safety_settings = {
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
            }
            
            # Send request to Gemini
            response = self._generate_with_failover(
                [prompt, image_part],
                safety_settings=safety_settings
            )
            
            # Extract and return the response
            if response and response.text:
                return response.text
            else:
                return "No response generated. The image might be unclear or the question might be blocked by safety filters."
        
        except Exception as e:
            error_msg = f"Error analyzing image: {str(e)}"
            print(error_msg)
            return error_msg

    def get_detailed_explanation(self, previous_response, question):
        """
        Get more detailed explanation for a previous answer
        Args:
            previous_response: The previous AI response
            question: User's follow-up question
        Returns: Detailed explanation
        """
        try:
            prompt = f"""Previous answer: {previous_response}

Follow-up question: {question}

Please provide a more detailed explanation addressing the follow-up question."""
            
            response = self._generate_with_failover(prompt)
            return response.text if response and response.text else "Unable to generate detailed explanation."
        
        except Exception as e:
            return f"Error getting detailed explanation: {str(e)}"

    def analyze_audio_text(self, audio_text):
        """
        Analyze transcribed audio text for interview questions
        Args:
            audio_text: Transcribed text from audio
        Returns: AI response text
        """
        if not audio_text or not audio_text.strip():
            return "No audio text provided for analysis."

        try:
            # Prepare a directive prompt and clearly provide the transcript
            directive = (
                "Follow the instructions and produce the formatted response directly. "
                "Do not ask the user to provide a transcript. The transcript is already provided. "
                "Do not include meta-commentary."
            )
            # If brief mode, cap transcript length to reduce latency
            text_to_use = audio_text
            if Config.AI_BRIEF_MODE and len(text_to_use) > 4000:
                text_to_use = text_to_use[-4000:]
            transcript_block = f"Transcript:\n\"\"\"\n{text_to_use}\n\"\"\""

            # Generate content with safety settings
            safety_settings = {
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
            }

            # Send request to Gemini
            # Encourage concise outputs when brief mode is enabled
            brief = ("Keep the answer concise: 6-10 bullet points max. "
                     "Prefer short, direct phrasing. Avoid lengthy preambles.") if Config.AI_BRIEF_MODE else ""

            response = self._generate_with_failover(
                [Config.AUDIO_PROMPT, brief, directive, transcript_block],
                safety_settings=safety_settings,
            )

            # Extract and return the response
            if response and response.text:
                return response.text
            else:
                return "No response generated for the audio question."

        except Exception as e:
            error_msg = f"Error analyzing audio text: {str(e)}"
            print(error_msg)
            return error_msg

    def stream_analyze_audio_text(self, audio_text: str, on_chunk: Callable[[str], None]) -> str:
        """
        Stream an analysis for the transcribed audio text, invoking on_chunk for
        incremental updates to reduce perceived latency. Returns the full text.
        """
        if not audio_text or not audio_text.strip():
            return "No audio text provided for analysis."

        try:
            directive = (
                "Follow the instructions and produce the formatted response directly. "
                "Do not ask the user to provide a transcript. The transcript is already provided. "
                "Do not include meta-commentary."
            )
            # Brief mode trimming
            text_to_use = audio_text
            if Config.AI_BRIEF_MODE and len(text_to_use) > 4000:
                text_to_use = text_to_use[-4000:]
            transcript_block = f"Transcript:\n\"\"\"\n{text_to_use}\n\"\"\""

            safety_settings = {
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
            }

            brief = (
                "Keep the answer concise: 6-10 bullet points max. "
                "Prefer short, direct phrasing. Avoid lengthy preambles."
            ) if Config.AI_BRIEF_MODE else ""

            # Request streaming generation
            aggregated = []
            # Note: For streaming, we cannot swap the client mid-stream reliably.
            # We try the active key; if it errors immediately, we fall back and retry once.
            try:
                response = self.model.generate_content(
                    [Config.AUDIO_PROMPT, brief, directive, transcript_block],
                    safety_settings=safety_settings,
                    stream=True,
                )
            except Exception as e:
                if len(self._keys) > 1 and self._should_failover(e):
                    self._active_key_index = 1 if self._active_key_index == 0 else 0
                    self._configure_client(self._keys[self._active_key_index])
                    response = self.model.generate_content(
                        [Config.AUDIO_PROMPT, brief, directive, transcript_block],
                        safety_settings=safety_settings,
                        stream=True,
                    )
                else:
                    raise
            for chunk in response:
                try:
                    delta = getattr(chunk, 'text', None)
                    if not delta:
                        # Fallback: inspect first candidate part if needed
                        cands = getattr(chunk, 'candidates', None)
                        if cands and len(cands) > 0:
                            parts = getattr(cands[0].content, 'parts', None)
                            if parts and len(parts) > 0:
                                delta = getattr(parts[0], 'text', '')
                    if delta:
                        aggregated.append(delta)
                        if on_chunk:
                            on_chunk(delta)
                except Exception:
                    # Ignore malformed chunks
                    continue
            # Ensure the stream is resolved
            try:
                response.resolve()
            except Exception:
                pass
            full_text = ''.join(aggregated).strip()
            return full_text or ""
        except Exception as e:
            err = f"Error streaming audio analysis: {e}"
            print(err)
            return err

    # Public wrapper for generating content with failover
    def generate(self, parts, **kwargs):
        return self._generate_with_failover(parts, **kwargs)
