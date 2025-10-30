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
        # Build base generation config; omit max_output_tokens when not set (>0)
        base_gen: dict = {
            "temperature": Config.GEN_TEMPERATURE,
            "top_p": Config.GEN_TOP_P,
        }
        if getattr(Config, 'GEN_MAX_TOKENS', 0) and Config.GEN_MAX_TOKENS > 0:
            base_gen["max_output_tokens"] = Config.GEN_MAX_TOKENS
        self.model = genai.GenerativeModel(
            model_name=Config.GEMINI_MODEL,
            generation_config=base_gen,
        )

    def _cap_gen_config(self):
        """Build generation config for capture/image requests (accuracy-focused).
        Omits max_output_tokens when CAPTURE_MAX_TOKENS <= 0 to allow model default max.
        """
        cfg = {
            "temperature": Config.CAPTURE_TEMPERATURE if getattr(Config, 'CAPTURE_FOCUS_ACCURACY', True) else Config.GEN_TEMPERATURE,
            "top_p": Config.CAPTURE_TOP_P if getattr(Config, 'CAPTURE_FOCUS_ACCURACY', True) else Config.GEN_TOP_P,
        }
        cap = getattr(Config, 'CAPTURE_MAX_TOKENS', 0)
        if getattr(Config, 'CAPTURE_FOCUS_ACCURACY', True) and cap and cap > 0:
            cfg["max_output_tokens"] = cap
        return cfg

    def _audio_gen_config(self):
        """Build generation config for audio requests (speed-focused)."""
        return {
            "max_output_tokens": Config.AUDIO_MAX_TOKENS if getattr(Config, 'AUDIO_FOCUS_SPEED', True) else Config.GEN_MAX_TOKENS,
            "temperature": Config.AUDIO_TEMPERATURE if getattr(Config, 'AUDIO_FOCUS_SPEED', True) else Config.GEN_TEMPERATURE,
            "top_p": Config.AUDIO_TOP_P if getattr(Config, 'AUDIO_FOCUS_SPEED', True) else Config.GEN_TOP_P,
        }

    def _extract_text(self, response) -> str:
        """Robustly extract text from Gemini response, trying multiple shapes."""
        if not response:
            return ""
        try:
            # Preferred simple path
            txt = getattr(response, 'text', None)
            if txt:
                return txt
        except Exception:
            pass
        try:
            # Fallback: look into first candidate parts
            cands = getattr(response, 'candidates', None)
            if cands and len(cands) > 0:
                content = getattr(cands[0], 'content', None)
                parts = getattr(content, 'parts', None)
                if parts:
                    texts = []
                    for p in parts:
                        val = getattr(p, 'text', None)
                        if val:
                            texts.append(val)
                    if texts:
                        return "\n".join(texts)
        except Exception:
            pass
        return ""

    def _extract_final_answer_line(self, text: str) -> str:
        """Extract the 'FINAL ANSWER:' line for self-consistency voting (lowercased)."""
        if not text:
            return ""
        try:
            for line in text.splitlines():
                ln = line.strip()
                if ln.lower().startswith("final answer:"):
                    return ln[len("final answer:"):].strip().lower()
        except Exception:
            pass
        return ""

    def _debug_response(self, response):
        try:
            cands = getattr(response, 'candidates', None)
            n = len(cands) if cands is not None else 0
            print(f"[gemini] debug: candidates={n}")
            if n > 0:
                parts = getattr(cands[0].content, 'parts', None)
                print(f"[gemini] debug: first candidate parts={len(parts) if parts else 0}")
        except Exception:
            pass

    def _looks_truncated(self, text: str, approx_limit: int | None) -> bool:
        """Heuristic to decide if a response likely truncated mid-thought.
        - If near the configured token limit (by rough char heuristic) and doesn't end with typical punctuation or code block close.
        """
        if not text:
            return False
        t = text.strip()
        # Rough char-to-token heuristic (~4 chars per token)
        # If no limit, don't use the near_limit heuristic; rely on ending markers
        if approx_limit and approx_limit > 0:
            near_limit = len(t) >= max(200, approx_limit * 3)
        else:
            near_limit = False
        ends_ok = t.endswith((".", "!", "?", "\n", "```", ")", "]", "}"))
        looks_mid_step = any(t.endswith(suf) for suf in [":", "-", "—", ",", ";", "Step", "Step ", "Step 2", "Step 3", "Partial"])
        return (near_limit and not ends_ok) or looks_mid_step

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
            # Prepare the prompt (support image-only mode when no custom prompt is provided)
            image_only = getattr(Config, 'IMAGE_ONLY_MODE', False)
            prompt = custom_prompt if custom_prompt else (None if image_only else Config.DEFAULT_PROMPT)
            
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
            
            # Build parts according to mode
            parts = [image_part] if prompt is None else [prompt, image_part]

            # Accuracy-first: optional self-consistency sampling and self-check
            samples = max(1, int(getattr(Config, 'CAPTURE_SELF_CONSIST_SAMPLES', 1) or 1))
            gen_cfg = self._cap_gen_config()
            texts: List[str] = []
            votes = {}
            for i in range(samples):
                try:
                    resp = self._generate_with_failover(
                        parts,
                        safety_settings=safety_settings,
                        generation_config=gen_cfg,
                    )
                    t = self._extract_text(resp)
                    if t:
                        texts.append(t)
                        ans = self._extract_final_answer_line(t)
                        if ans:
                            votes[ans] = votes.get(ans, 0) + 1
                    elif resp:
                        if i == 0:
                            self._debug_response(resp)
                except Exception as e:
                    if i == 0:
                        print(f"[gemini] capture sample error: {e}")
                    continue

            chosen_text = ""
            if votes:
                majority = max(votes.items(), key=lambda kv: kv[1])[0]
                for t in texts:
                    if majority in t.lower():
                        chosen_text = t
                        break
            if not chosen_text and texts:
                chosen_text = texts[0]

            # Optional second-pass verification
            if chosen_text and getattr(Config, 'CAPTURE_ENABLE_SELF_CHECK', False):
                try:
                    verify_prompt = (
                        "You are verifying a candidate answer for the question shown in the image.\n"
                        "Return ONLY one line starting with 'FINAL ANSWER:' with the corrected final answer.\n"
                        "If uncertain, return 'FINAL ANSWER: I don't know'.\n\n"
                        f"Candidate:\n{chosen_text[:2000]}\n"
                    )
                    resp2 = self._generate_with_failover(
                        [verify_prompt, image_part],
                        safety_settings=safety_settings,
                        generation_config=gen_cfg,
                    )
                    t2 = self._extract_text(resp2)
                    if t2:
                        chosen_text = t2
                except Exception as e:
                    print(f"[gemini] self-check error: {e}")

            if chosen_text:
                # Auto-continue if response seems truncated
                try:
                    if getattr(Config, 'AUTO_CONTINUE_ENABLED', True):
                        rounds = int(getattr(Config, 'AUTO_CONTINUE_MAX_ROUNDS', 2) or 0)
                        for _ in range(rounds):
                            if not self._looks_truncated(chosen_text, gen_cfg.get("max_output_tokens")):
                                break
                            cont_prompt = (
                                "Continue the previous answer exactly where you left off. "
                                "Do not repeat earlier content. Finish the full solution."
                            )
                            respc = self._generate_with_failover(
                                [cont_prompt, image_part, f"Previous partial answer:\n{chosen_text[-2000:]}"],
                                safety_settings=safety_settings,
                                generation_config=gen_cfg,
                            )
                            tc = self._extract_text(respc)
                            if not tc:
                                break
                            chosen_text = (chosen_text + "\n" + tc).strip()
                except Exception as e:
                    print(f"[gemini] auto-continue error: {e}")
                return chosen_text

            # If nothing extracted, try minimal fallback once when in image-only mode
            if prompt is None:
                try:
                    fallback_prompt = getattr(Config, 'IMAGE_ANALYSIS_PROMPT', None) or "Describe the image and answer any question shown."
                    resp_fb = self._generate_with_failover(
                        [fallback_prompt, image_part],
                        safety_settings=safety_settings,
                        generation_config=gen_cfg,
                    )
                    t_fb = self._extract_text(resp_fb)
                    if t_fb:
                        return t_fb
                    self._debug_response(resp_fb)
                except Exception as e2:
                    print(f"[gemini] fallback prompt attempt failed: {e2}")

            return "No response generated. The image might be unclear or the question might be blocked by safety filters."
        
        except Exception as e:
            error_msg = f"Error analyzing image: {str(e)}"
            print(error_msg)
            return error_msg

    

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
            # Trim transcript to reduce latency
            text_to_use = audio_text
            try:
                max_chars = int(getattr(Config, 'AUDIO_TRANSCRIPT_MAX_CHARS', 1200) or 0)
            except Exception:
                max_chars = 1200
            if max_chars > 0 and len(text_to_use) > max_chars:
                text_to_use = text_to_use[-max_chars:]
            elif Config.AI_BRIEF_MODE and len(text_to_use) > 4000:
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
            brief = (
                "Keep the answer concise: 6-10 bullet points max. "
                "Prefer short, direct phrasing. Avoid lengthy preambles."
            ) if Config.AI_BRIEF_MODE else ""

            response = self._generate_with_failover(
                [Config.AUDIO_PROMPT, brief, directive, transcript_block],
                safety_settings=safety_settings,
                generation_config=self._audio_gen_config(),
            )

            # Extract and possibly auto-continue
            text = self._extract_text(response)
            if not text:
                return "No response generated for the audio question."

            try:
                if getattr(Config, 'AUTO_CONTINUE_ENABLED', True):
                    rounds = int(getattr(Config, 'AUTO_CONTINUE_MAX_ROUNDS', 2) or 0)
                    gen_cfg = self._audio_gen_config()
                    for _ in range(rounds):
                        if not self._looks_truncated(text, gen_cfg.get("max_output_tokens")):
                            break
                        cont_dir = (
                            "Continue the previous answer exactly where you left off. "
                            "Do not repeat earlier content. Finish the full solution."
                        )
                        resp2 = self._generate_with_failover(
                            [Config.AUDIO_PROMPT, cont_dir, directive, transcript_block, f"Previous partial answer:\n{text[-2000:]}"],
                            safety_settings=safety_settings,
                            generation_config=gen_cfg,
                        )
                        t2 = self._extract_text(resp2)
                        if not t2:
                            break
                        text = (text + "\n" + t2).strip()
            except Exception as e:
                print(f"[gemini] audio auto-continue error: {e}")
            return text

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

        aggregated = []
        try:
            directive = (
                "Follow the instructions and produce the formatted response directly. "
                "Do not ask the user to provide a transcript. The transcript is already provided. "
                "Do not include meta-commentary."
            )
            # Brief mode trimming + configured cap for latency
            text_to_use = audio_text
            try:
                max_chars = int(getattr(Config, 'AUDIO_TRANSCRIPT_MAX_CHARS', 1200) or 0)
            except Exception:
                max_chars = 1200
            if max_chars > 0 and len(text_to_use) > max_chars:
                text_to_use = text_to_use[-max_chars:]
            elif Config.AI_BRIEF_MODE and len(text_to_use) > 4000:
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
            # Note: For streaming, we cannot swap the client mid-stream reliably.
            # We try the active key; if it errors immediately, we fall back and retry once.
            try:
                response = self.model.generate_content(
                    [Config.AUDIO_PROMPT, brief, directive, transcript_block],
                    safety_settings=safety_settings,
                    generation_config=self._audio_gen_config(),
                    stream=True,
                )
            except Exception as e:
                if len(self._keys) > 1 and self._should_failover(e):
                    self._active_key_index = 1 if self._active_key_index == 0 else 0
                    self._configure_client(self._keys[self._active_key_index])
                    response = self.model.generate_content(
                        [Config.AUDIO_PROMPT, brief, directive, transcript_block],
                        safety_settings=safety_settings,
                        generation_config=self._audio_gen_config(),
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
            # If the streamed text appears truncated, optionally fetch a continuation (non-stream)
            try:
                if full_text and getattr(Config, 'AUTO_CONTINUE_ENABLED', True):
                    gen_cfg = self._audio_gen_config()
                    if self._looks_truncated(full_text, gen_cfg.get("max_output_tokens")):
                        rounds = int(getattr(Config, 'AUTO_CONTINUE_MAX_ROUNDS', 2) or 0)
                        for _ in range(rounds):
                            cont_dir = (
                                "Continue the previous answer exactly where you left off. "
                                "Do not repeat earlier content. Finish the full solution."
                            )
                            resp2 = self._generate_with_failover(
                                [Config.AUDIO_PROMPT, cont_dir, directive, transcript_block, f"Previous partial answer:\n{full_text[-2000:]}"],
                                safety_settings=safety_settings,
                                generation_config=gen_cfg,
                            )
                            t2 = self._extract_text(resp2)
                            if not t2:
                                break
                            if on_chunk:
                                on_chunk("\n" + t2)
                            full_text = (full_text + "\n" + t2).strip()
                            if not self._looks_truncated(full_text, gen_cfg.get("max_output_tokens")):
                                break
            except Exception as e:
                print(f"[gemini] stream continue error: {e}")
            return full_text or ""
        except Exception as e:
            # Provide detailed error information and fallback to non-streaming
            detail = str(e) or f"{e!r} ({type(e).__name__})"
            err = f"Error streaming audio analysis: {detail}"
            print(err)
            try:
                if on_chunk:
                    on_chunk("\n[Streaming failed — falling back to non-streaming]\n")
                fallback = self.analyze_audio_text(audio_text)
                # If we had partial streamed content, prefer appending fallback
                if aggregated:
                    merged = (''.join(aggregated).strip() + "\n" + fallback).strip()
                    return merged
                return fallback
            except Exception as e2:
                print(f"[gemini] fallback non-stream error: {e2}")
                return err

    # Public wrapper for generating content with failover
    def generate(self, parts, **kwargs):
        return self._generate_with_failover(parts, **kwargs)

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
            resp = self._generate_with_failover(prompt)
            return self._extract_text(resp) or "Unable to generate detailed explanation."
        except Exception as e:
            return f"Error getting detailed explanation: {str(e)}"
