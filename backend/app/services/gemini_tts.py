import io
import os
import re
import wave
import base64
import hashlib
from typing import Dict, Any, Optional
from app.utils.logger import logger
from google import genai
from google.genai import types
from dotenv import load_dotenv, find_dotenv

backend_env = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"
)
if os.path.exists(backend_env):
    load_dotenv(backend_env)
else:
    load_dotenv(find_dotenv())

# Prioritized TTS models supported by Google Gemini Generative Language API
TTS_MODELS_POOL = [
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-2.5-flash-preview-tts",
    "gemini-2.5-pro-preview-tts",
]

# Audio cache directory
TTS_CACHE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads", "tts_cache"
)
os.makedirs(TTS_CACHE_DIR, exist_ok=True)

# In-memory fast cache
_memory_cache: Dict[str, str] = {}

_tts_client: Optional[genai.Client] = None


def get_tts_client() -> Optional[genai.Client]:
    """Initialize GenAI client with v1beta endpoint for speech generation."""
    global _tts_client
    if _tts_client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            logger.warning("GEMINI_API_KEY is not set. Cloud TTS will be bypassed.")
            return None
        try:
            # HttpOptions.timeout is in milliseconds (60000 ms = 60s)
            _tts_client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(api_version="v1beta", timeout=60000),
            )
        except Exception as e:
            logger.error(f"Failed to initialize TTS GenAI client: {e}")
            return None
    return _tts_client


def pcm_to_wav_bytes(
    pcm_data: bytes, sample_rate: int = 24000, num_channels: int = 1, sample_width: int = 2
) -> bytes:
    """Wrap raw 16-bit linear PCM audio in a valid RIFF/WAV header."""
    wav_io = io.BytesIO()
    with wave.open(wav_io, "wb") as wav_file:
        wav_file.setnchannels(num_channels)
        wav_file.setsampwidth(sample_width)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_data)
    return wav_io.getvalue()


async def synthesize_speech_gemini(
    text: str, voice_name: str = "Sulafat"
) -> Dict[str, Any]:
    """
    Synthesizes speech using Google Gemini API TTS configured exclusively with the
    'Sulafat' voice.
    
    Zero preamble, zero instructions in speech contents. Pure question text only.
    """
    if not text or not text.strip():
        return {
            "success": False,
            "use_browser_speech": True,
            "message": "Empty text provided.",
            "voice": "Sulafat",
        }

    clean_text = text.strip()

    # Sanitize: strip any stray directives or prefixes if ever attached anywhere
    clean_text = re.sub(
        r"^(please\s+read|read\s+the\s+following|in\s+a\s+warm)[^:\n]*[:\n]*",
        "",
        clean_text,
        flags=re.IGNORECASE,
    ).strip()

    # Version-salted cache key (v3_pure) ensures no old audio containing prompts can ever be matched
    cache_key = hashlib.md5(f"v3_pure_{clean_text}_{voice_name}".encode("utf-8")).hexdigest()

    # 1. Check in-memory cache
    if cache_key in _memory_cache:
        logger.info(f"[TTS CACHE HIT] Serving memory cache for voice '{voice_name}'")
        return {
            "success": True,
            "audio_data": _memory_cache[cache_key],
            "mime_type": "audio/wav",
            "voice": voice_name,
            "cached": True,
            "use_browser_speech": False,
        }

    # 2. Check disk cache
    disk_file = os.path.join(TTS_CACHE_DIR, f"{cache_key}.wav")
    if os.path.exists(disk_file):
        try:
            with open(disk_file, "rb") as df:
                cached_bytes = df.read()
            b64_data = f"data:audio/wav;base64,{base64.b64encode(cached_bytes).decode('utf-8')}"
            _memory_cache[cache_key] = b64_data
            logger.info(f"[TTS DISK HIT] Serving disk cache for voice '{voice_name}'")
            return {
                "success": True,
                "audio_data": b64_data,
                "mime_type": "audio/wav",
                "voice": voice_name,
                "cached": True,
                "use_browser_speech": False,
            }
        except Exception as read_err:
            logger.warning(f"Failed to read disk cache: {read_err}")

    client = get_tts_client()
    if not client:
        return {
            "success": False,
            "use_browser_speech": True,
            "message": "Gemini API client unavailable. Using browser speech synthesis.",
            "voice": voice_name,
        }

    speech_config = types.SpeechConfig(
        voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                voice_name=voice_name
            )
        )
    )

    generate_config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=speech_config,
    )

    for model_name in TTS_MODELS_POOL:
        try:
            # EXPLICIT AUDIT LOGGING: Log the exact string sent to Gemini API
            logger.info(f"[GEMINI TTS RAW CONTENTS] Sending exactly to Gemini API ({model_name}): {repr(clean_text)}")
            response = client.models.generate_content(
                model=model_name,
                contents=clean_text,
                config=generate_config,
            )

            if not response or not response.candidates:
                continue

            for part in response.candidates[0].content.parts:
                if hasattr(part, "inline_data") and part.inline_data:
                    raw_data = part.inline_data.data
                    mime = getattr(part.inline_data, "mime_type", "") or ""

                    # Extract sample rate from MIME e.g. audio/L16;codec=pcm;rate=24000
                    sample_rate = 24000
                    rate_match = re.search(r"rate=(\d+)", mime)
                    if rate_match:
                        try:
                            sample_rate = int(rate_match.group(1))
                        except ValueError:
                            sample_rate = 24000

                    # Convert PCM to standard playable WAV container
                    if "pcm" in mime.lower() or "l16" in mime.lower() or not mime.startswith("audio/wav"):
                        wav_bytes = pcm_to_wav_bytes(raw_data, sample_rate=sample_rate)
                    else:
                        wav_bytes = raw_data

                    # Save to disk cache for future instant re-use
                    try:
                        with open(disk_file, "wb") as df:
                            df.write(wav_bytes)
                    except Exception as write_err:
                        logger.warning(f"Failed to persist TTS cache file: {write_err}")

                    b64_audio = base64.b64encode(wav_bytes).decode("utf-8")
                    data_uri = f"data:audio/wav;base64,{b64_audio}"
                    _memory_cache[cache_key] = data_uri

                    logger.info(
                        f"Successfully synthesized Gemini TTS ({len(wav_bytes)} bytes WAV) with '{voice_name}'"
                    )
                    return {
                        "success": True,
                        "audio_data": data_uri,
                        "mime_type": "audio/wav",
                        "voice": voice_name,
                        "model": model_name,
                        "use_browser_speech": False,
                    }

        except Exception as err:
            logger.warning(f"Gemini TTS model {model_name} failed: {err}")
            continue

    logger.warning("All Gemini TTS models exhausted. Engaging safe fallback.")
    return {
        "success": False,
        "use_browser_speech": True,
        "message": "Gemini TTS fallback engaged.",
        "voice": voice_name,
    }
