import pyaudio
import wave
import threading
import tempfile
import numpy as np
import speech_recognition as sr
from config import Config
from ai_handler import AIHandler

class AudioHandler:
    """Handles audio capture and speech-to-text conversion"""
    
    def __init__(self, ai_handler=None):
        # Make ai_handler optional; default to our AIHandler if not provided
        self.ai_handler = ai_handler or AIHandler()
        self.is_recording = False
        self.audio = pyaudio.PyAudio()
        self.frames = []
        self.stream = None
        self.current_source = 'speaker'  # 'speaker' or 'mic'
        
    def start_recording(self, source: str = 'speaker'):
        """Start recording audio from the selected source ('speaker' or 'mic')."""
        if self.is_recording:
            return False
            
        try:
            self.is_recording = True
            self.frames = []
            self.current_source = (source or 'speaker').strip().lower()

            # Choose device based on source
            if self.current_source == 'mic':
                dev_idx = self._get_mic_device_index()
            else:
                dev_idx = self._get_speaker_device_index()
            try:
                dev_info = self.audio.get_device_info_by_index(dev_idx)
            except Exception:
                dev_info = {}
            # Prefer the device default sample rate when available
            rate = int(dev_info.get('defaultSampleRate', 44100) or 44100)
            # Prefer up to stereo for input channels
            max_in = int(dev_info.get('maxInputChannels', 2) or 2)
            channels = 2 if max_in >= 2 else 1

            # Remember configuration for processing
            self._dev_idx = dev_idx
            self._rate = rate
            self._channels = channels
            try:
                self._dev_name = dev_info.get('name', str(dev_idx))
            except Exception:
                self._dev_name = str(dev_idx)

            # Try to open the stream with safe fallbacks
            stream = self._open_stream_safely(device_index=dev_idx, base_rate=rate, base_channels=channels)
            if stream is None and self.current_source != 'mic':
                # For speaker capture only: try WASAPI loopback on the default output as a fallback (Windows)
                stream = self._open_wasapi_loopback()
            if stream is None:
                raise OSError("Unable to open audio input stream on the selected device.")
            self.stream = stream
            
            # Start recording in a separate thread
            self.recording_thread = threading.Thread(target=self._record_audio)
            self.recording_thread.start()
            return True
            
        except Exception as e:
            print(f"Error starting recording: {e}")
            self.is_recording = False
            return False
    
    def stop_recording(self):
        """Stop recording and process audio"""
        if not self.is_recording:
            return None
            
        self.is_recording = False
        if self.recording_thread:
            self.recording_thread.join()
        
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
        
        # Process the recorded audio
        return self._process_audio()
    
    def _record_audio(self):
        """Record audio in a separate thread"""
        while self.is_recording:
            try:
                data = self.stream.read(1024, exception_on_overflow=False)
                self.frames.append(data)
            except Exception as e:
                print(f"Error recording audio: {e}")
                break

    def _open_stream_safely(self, device_index: int, base_rate: int, base_channels: int):
        """
        Attempt to open a PyAudio input stream, probing supported combinations to
        avoid common Windows -9999 host errors on Stereo Mix / loopback devices.
        Updates self._rate and self._channels to the working values.
        Returns an open stream or None on failure.
        """
        # Candidate parameters to try (ordered by preference)
        candidate_rates = []
        for r in [base_rate, 48000, 44100, 32000]:
            try:
                rv = int(r)
            except Exception:
                continue
            if rv not in candidate_rates and rv > 0:
                candidate_rates.append(rv)

        candidate_channels = [base_channels]
        if 1 not in candidate_channels:
            candidate_channels.append(1)
        if 2 not in candidate_channels:
            candidate_channels.append(2)

        candidate_buffers = [1024, 2048, 4096]

        for rate in candidate_rates:
            for ch in candidate_channels:
                # Check if format is supported before attempting to open
                try:
                    if self.audio.is_format_supported(
                        rate,
                        input_device=device_index,
                        input_channels=ch,
                        input_format=pyaudio.paInt16,
                    ):
                        # Try each buffer size for stability
                        for fpb in candidate_buffers:
                            try:
                                stream = self.audio.open(
                                    format=pyaudio.paInt16,
                                    channels=ch,
                                    rate=rate,
                                    input=True,
                                    frames_per_buffer=fpb,
                                    input_device_index=device_index,
                                )
                                # Success
                                self._rate = rate
                                self._channels = ch
                                print(f"Opened stream: rate={rate}, channels={ch}, frames_per_buffer={fpb}")
                                return stream
                            except OSError as oe:
                                # Common on misconfigured devices; try next combination
                                print(f"Open failed (rate={rate}, ch={ch}, fpb={fpb}): {oe}")
                            except Exception as e:
                                print(f"Open error (rate={rate}, ch={ch}, fpb={fpb}): {e}")
                except ValueError as ve:
                    # Format not supported
                    print(f"Format not supported (rate={rate}, ch={ch}): {ve}")
                except Exception as e:
                    print(f"Support check failed (rate={rate}, ch={ch}): {e}")

        # If we reach here, all attempts failed; provide hints
        try:
            dinfo = self.audio.get_device_info_by_index(device_index)
            dname = dinfo.get('name', str(device_index))
        except Exception:
            dname = str(device_index)
        print(
            "Could not open audio stream on device '" + dname + "'. "
            "Tips: Ensure 'Stereo Mix' is enabled in Recording devices, it's not in use by another app, "
            "and try matching the device sample rate (Control Panel > Sound > Recording > Device > Properties > Advanced)."
        )
        return None

    def _get_mic_device_index(self):
        """Find a microphone/input device index for direct mic recording."""
        try:
            print("Searching for microphone devices...")
            count = self.audio.get_device_count()

            # List all available input devices
            input_devices = []
            for i in range(count):
                try:
                    d = self.audio.get_device_info_by_index(i)
                    max_in = int(d.get('maxInputChannels', 0))
                    if max_in > 0:
                        name = d.get('name', 'Unknown')
                        input_devices.append((i, name, max_in))
                        print(f"  Input Device {i}: {name} - Channels: {max_in}")
                except Exception:
                    continue

            # Prefer devices that clearly indicate they're microphones (exclude generic aliases)
            for i, name, channels in input_devices:
                lower_name = name.lower()
                if any(k in lower_name for k in ("sound mapper", "primary sound capture driver")):
                    continue
                if any(keyword in lower_name for keyword in [
                    "microphone", "mic", "headset", "headphones", "array"
                ]):
                    print(f"Selected microphone: {name}")
                    return i

            # Second pass: allow generic input/line in if nothing better (still exclude generic aliases)
            for i, name, channels in input_devices:
                lower_name = name.lower()
                if any(k in lower_name for k in ("sound mapper", "primary sound capture driver")):
                    continue
                if any(keyword in lower_name for keyword in ["input", "line in"]):
                    print(f"Selected input device: {name}")
                    return i

            # Fallback: use first available input device
            if input_devices:
                i, name, channels = input_devices[0]
                print(f"Using fallback input device: {name}")
                return i

            print("No input devices found!")
            return 0
        except Exception as e:
            print(f"Mic device selection error: {e}")
            return 0
    
    def _get_speaker_device_index(self):
        """Find the speaker/output device index for loopback recording"""
        try:
            print("Searching for speaker capture devices...")
            count = self.audio.get_device_count()

            # List all devices for debugging
            for i in range(count):
                try:
                    device_info = self.audio.get_device_info_by_index(i)
                    name = device_info.get('name', 'Unknown')
                    max_in = int(device_info.get('maxInputChannels', 0))
                    max_out = int(device_info.get('maxOutputChannels', 0))
                    print(f"  Device {i}: {name} - In: {max_in}, Out: {max_out}")
                except Exception as e:
                    print(f"  Device {i}: Error reading - {e}")

            # Look for stereo mix/loopback devices first
            for i in range(count):
                try:
                    device_info = self.audio.get_device_info_by_index(i)
                    name = device_info.get('name', '').lower()
                    max_in = int(device_info.get('maxInputChannels', 0))
                    if any(keyword in name for keyword in [
                        "stereo mix", "loopback", "what u hear", "wave out", "speaker"
                    ]):
                        print(f"Selected speaker device: {device_info.get('name', 'Unknown')}")
                        return i
                except Exception:
                    continue

            # Fallback: try to find any device with input channels
            for i in range(count):
                try:
                    device_info = self.audio.get_device_info_by_index(i)
                    max_in = int(device_info.get('maxInputChannels', 0))
                    if max_in > 0:
                        name = device_info.get('name', 'Unknown')
                        # Avoid devices that sound like microphones
                        if not any(keyword in name.lower() for keyword in ["microphone", "mic", "headset"]):
                            print(f"Selected fallback input device: {name}")
                            return i
                except Exception:
                    continue

            print("No suitable device found, using default")
            return 0

        except Exception as e:
            print(f"Speaker device selection error: {e}")
            return 0

    def _open_wasapi_loopback(self):
        """
        Windows-only fallback: open WASAPI loopback on the default output device
        using PyAudio's as_loopback flag. Returns a stream or None.
        """
        # Check for WASAPI support in PyAudio
        host_api_index = None
        try:
            if hasattr(pyaudio, 'paWASAPI'):
                hai = self.audio.get_host_api_info_by_type(pyaudio.paWASAPI)
                host_api_index = hai.get('index') if hai else None
        except Exception as e:
            print(f"WASAPI host API lookup failed: {e}")
            host_api_index = None

        if host_api_index is None:
            return None

        # Find a suitable output device on WASAPI
        try:
            dev_count = self.audio.get_device_count()
        except Exception as e:
            print(f"Device count failed (WASAPI): {e}")
            return None

        candidates = []
        for i in range(dev_count):
            try:
                d = self.audio.get_device_info_by_index(i)
            except Exception:
                continue
            try:
                if d.get('hostApi') != host_api_index:
                    continue
                max_out = int(d.get('maxOutputChannels', 0) or 0)
                if max_out <= 0:
                    continue
                name = str(d.get('name', ''))
                candidates.append((i, name, max_out, int(d.get('defaultSampleRate', 48000) or 48000)))
            except Exception:
                continue

        # Prefer Realtek/Headphones/Speakers
        def score(c):
            _, name, max_out, _ = c
            s = 0
            ln = name.lower()
            if 'speaker' in ln or 'realtek' in ln or 'headphone' in ln:
                s += 10
            s += min(max_out, 2)
            return s

        candidates.sort(key=score, reverse=True)

        for i, name, max_out, rate in candidates:
            ch_try = 2 if max_out >= 2 else 1
            for ch in [ch_try, 1]:
                for fpb in [1024, 2048, 4096]:
                    try:
                        stream = self.audio.open(
                            format=pyaudio.paInt16,
                            channels=ch,
                            rate=int(rate),
                            input=True,
                            frames_per_buffer=fpb,
                            input_device_index=i,
                            as_loopback=True,
                        )
                        self._dev_idx = i
                        self._rate = int(rate)
                        self._channels = ch
                        print(f"Opened WASAPI loopback on '{name}': rate={rate}, ch={ch}, fpb={fpb}")
                        return stream
                    except OSError as oe:
                        print(f"WASAPI open failed on '{name}' (rate={rate}, ch={ch}, fpb={fpb}): {oe}")
                    except Exception as e:
                        print(f"WASAPI open error on '{name}' (rate={rate}, ch={ch}, fpb={fpb}): {e}")
        return None
    
    def _process_audio(self):
        """Convert recorded audio to text using speech recognition"""
        if not self.frames:
            return "No audio recorded"

        try:
            # Assemble raw buffer
            raw = b''.join(self.frames)
            if not raw:
                return "No audio recorded"

            # Convert to numpy, downmix to mono, normalize
            arr = np.frombuffer(raw, dtype=np.int16)
            channels_used = getattr(self, '_channels', 2)
            try:
                if channels_used > 1:
                    arr = arr.reshape(-1, channels_used).mean(axis=1).astype(np.int16)
            except Exception:
                # Fallback to mono if reshape mismatched
                pass

            peak = np.max(np.abs(arr)) if arr.size else 0
            if peak > 0 and peak < 2000:
                # Low level signal, apply simple gain
                gain = min(10.0, 20000.0 / peak)
                arr = np.clip(arr.astype(np.float32) * gain, -32767.0, 32767.0).astype(np.int16)

            # Resample to 16 kHz mono to speed up cloud STT
            src_rate = int(getattr(self, '_rate', 44100) or 44100)
            dst_rate = 16000
            if src_rate != dst_rate and arr.size > 0:
                try:
                    # Linear resampling using numpy (fast and dependency-free)
                    src_len = arr.shape[0]
                    dst_len = int(src_len * (dst_rate / float(src_rate)))
                    x_old = np.linspace(0.0, 1.0, num=src_len, endpoint=False, dtype=np.float32)
                    x_new = np.linspace(0.0, 1.0, num=dst_len, endpoint=False, dtype=np.float32)
                    arr_f = arr.astype(np.float32)
                    arr = np.interp(x_new, x_old, arr_f).astype(np.int16)
                    src_rate = dst_rate
                except Exception as e:
                    print(f"Resample failed, keeping original rate {src_rate}: {e}")

            # Save WAV to temp file using the same sample rate when known
            rate = int(src_rate or 44100)
            with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as temp_file:
                with wave.open(temp_file.name, 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(self.audio.get_sample_size(pyaudio.paInt16))
                    wf.setframerate(rate)
                    wf.writeframes(arr.tobytes())

                # Optionally persist a copy for debugging
                if getattr(Config, 'DEBUG_SAVE_AUDIO', False):
                    import os, shutil
                    os.makedirs('debug_captures', exist_ok=True)
                    dbg_name = os.path.join('debug_captures', f"audio_{self.current_source}_{rate}.wav")
                    try:
                        shutil.copyfile(temp_file.name, dbg_name)
                        print(f"Saved debug audio to {dbg_name}")
                    except Exception as e:
                        print(f"Failed to save debug audio: {e}")

                # Convert speech to text with better error handling
                recognizer = sr.Recognizer()
                recognizer.energy_threshold = 300  # Adjust sensitivity
                recognizer.dynamic_energy_threshold = True
                recognizer.pause_threshold = 0.8

                # Quick heuristic: if the waveform is very quiet, hint the user
                rms = float(np.sqrt(np.mean((arr.astype(np.float32))**2))) if arr.size else 0.0
                if rms < getattr(Config, 'MIN_SPEECH_RMS', 60.0):
                    print(f"Low audio RMS detected: {rms:.2f}")

                with sr.AudioFile(temp_file.name) as source:
                    # Optional ambient noise adjustment (adds latency); disabled by default
                    try:
                        if getattr(Config, 'AUDIO_NOISE_ADJUST_ENABLED', False):
                            dur = float(getattr(Config, 'AUDIO_AMBIENT_NOISE_DURATION', 0.10) or 0.0)
                            if dur > 0.0:
                                recognizer.adjust_for_ambient_noise(source, duration=dur)
                    except Exception:
                        pass
                    audio_data = recognizer.record(source)

                    try:
                        # Use language from config and request alternatives
                        text = recognizer.recognize_google(
                            audio_data,
                            language=getattr(Config, 'SPEECH_LANGUAGE', 'en-US'),
                            show_all=False
                        )
                        print(f"Transcribed text: {text}")
                        return text
                    except sr.UnknownValueError:
                        hint = " Low audio level." if rms < getattr(Config, 'MIN_SPEECH_RMS', 60.0) else ""
                        return "Could not understand the audio. Please speak more clearly or check audio levels." + hint
                    except sr.RequestError as e:
                        return f"Speech recognition error: {e}"

        except Exception as e:
            print(f"Audio processing error: {e}")
            return f"Error processing audio: {e}"
    
    def analyze_audio_transcript(self, transcript):
        """Send transcript to AI for analysis using the interview prompt"""
        if not transcript or "error" in transcript.lower() or "could not understand" in transcript.lower():
            return transcript  # Return the error message
        
        try:
            # Use the AI handler with failover-aware generate()
            response = self.ai_handler.generate([Config.AUDIO_PROMPT, transcript])
            return response.text if response and response.text else "No response generated"
        
        except Exception as e:
            return f"Error analyzing audio: {str(e)}"
    
    def cleanup(self):
        """Clean up audio resources"""
        if self.audio:
            self.audio.terminate()

    # --- Diagnostics ---
    def check_audio_levels(self):
        """Check if audio is being captured"""
        try:
            # Attempt a short open using the same safe logic as recording
            dev_idx = getattr(self, '_dev_idx', None)
            if dev_idx is None:
                # Respect current source preference if set
                if getattr(self, 'current_source', 'speaker') == 'mic':
                    dev_idx = self._get_mic_device_index()
                else:
                    dev_idx = self._get_speaker_device_index()
            try:
                dev_info = self.audio.get_device_info_by_index(dev_idx)
            except Exception:
                dev_info = {}
            rate = int(dev_info.get('defaultSampleRate', 44100) or 44100)

            test_stream = self._open_stream_safely(device_index=dev_idx, base_rate=rate, base_channels=1)
            if test_stream is None and getattr(self, 'current_source', 'speaker') != 'mic':
                test_stream = self._open_wasapi_loopback()
            if test_stream is None:
                raise OSError("Could not open any stream for level check")

            data = test_stream.read(1024, exception_on_overflow=False)
            test_stream.stop_stream()
            test_stream.close()

            audio_data = np.frombuffer(data, dtype=np.int16)
            if audio_data.size == 0:
                print("Audio level: 0 (no samples)")
                return False
            rms = float(np.sqrt(np.mean((audio_data.astype(np.float32))**2)))
            print(f"Audio level (RMS): {rms:.2f}")
            return rms > 100.0
        except Exception as e:
            print(f"Audio level check failed: {e}")
            return False

    def test_audio_capture(self):
        """Test audio capture and transcription"""
        print("Testing audio capture...")
        # Check audio levels
        if not self.check_audio_levels():
            print("WARNING: No audio detected. Check your audio device configuration.")
            return "No audio detected. Please check audio settings."

        print("Recording 3 seconds of audio...")
        if not self.start_recording():
            return "Audio already recording; stop first and try again."
        try:
            import time
            time.sleep(3)
        finally:
            transcript = self.stop_recording()
        print(f"Test result: {transcript}")
        return transcript