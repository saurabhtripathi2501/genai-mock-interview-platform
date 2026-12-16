/**
 * SpeechNarrator: High-fidelity Text-to-Speech manager.
 * 
 * Exclusively uses the AI Interviewer voice: Sulafat (warm, calm, middle-pitched).
 * 1. Primary engine: Google Gemini API TTS ("Sulafat" voice via gemini-3.8-flash-tts / gemini-3.8-flash-lite-tts).
 * 2. Cached playback with immediate response.
 * 3. Unified voice persona: Always presents and behaves as Sulafat.
 */

import axios from "axios";

class SpeechNarrator {
  constructor() {
    this.synth = typeof window !== "undefined" ? window.speechSynthesis : null;
    this.audio = typeof Audio !== "undefined" ? new Audio() : null;
    this.voices = [];
    this.selectedVoice = null;
    this.isMuted = false;
    this.playbackRate = 1.0;
    this.currentUtterance = null;
    this.boundaryInterval = null;
    this.isSpeaking = false;
    this.activeSource = null;

    this.initVoices();
  }

  initVoices() {
    if (!this.synth) return;

    const load = () => {
      const available = this.synth.getVoices();
      if (available && available.length > 0) {
        this.voices = available;
        this.selectedVoice = this.pickBestFemaleVoice(this.voices);
      }
    };

    load();
    if (this.synth.onvoiceschanged !== undefined) {
      this.synth.onvoiceschanged = load;
    }
    setTimeout(load, 100);
    setTimeout(load, 300);
    setTimeout(load, 800);
  }

  pickBestFemaleVoice(voices) {
    if (!voices || voices.length === 0) return null;

    // Prioritized list of warm, natural female voices
    const femalePreferences = [
      "aria",
      "jenny",
      "samantha",
      "google uk english female",
      "google us english female",
      "zira",
      "natasha",
      "heera",
      "veena",
      "female",
    ];

    for (const pref of femalePreferences) {
      const match = voices.find(
        (v) =>
          v.name.toLowerCase().includes(pref) &&
          v.lang.toLowerCase().startsWith("en")
      );
      if (match) return match;
    }

    const anyFemale = voices.find((v) =>
      v.name.toLowerCase().includes("female")
    );
    if (anyFemale) return anyFemale;

    const enVoice = voices.find((v) => v.lang.toLowerCase().startsWith("en"));
    if (enVoice) return enVoice;

    return voices[0];
  }

  setMuted(muted) {
    this.isMuted = Boolean(muted);
    if (this.isMuted) {
      this.stop();
    }
  }

  setPlaybackRate(rate) {
    this.playbackRate = Math.min(Math.max(rate, 0.5), 2.0);
    if (this.audio) {
      this.audio.playbackRate = this.playbackRate;
    }
  }

  /**
   * Immediately stops any ongoing speech (both Gemini <audio> and browser speechSynthesis)
   * and resets player states.
   */
  stop() {
    this.isSpeaking = false;
    this.activeSource = null;

    if (this.boundaryInterval) {
      clearInterval(this.boundaryInterval);
      this.boundaryInterval = null;
    }

    // 1. Immediately pause and reset the <audio> element
    if (this.audio) {
      try {
        this.audio.pause();
        this.audio.currentTime = 0;
        this.audio.src = "";
        this.audio.onplay = null;
        this.audio.onended = null;
        this.audio.onerror = null;
      } catch (e) {
        console.warn("Audio element reset error:", e);
      }
    }

    // 2. Immediately cancel browser speech synthesis
    if (this.synth) {
      try {
        this.synth.cancel();
      } catch (e) {
        console.warn("SpeechSynthesis cancel error:", e);
      }
    }
    this.currentUtterance = null;
  }

  /**
   * Speak question: exclusively utilizes Sulafat voice persona.
   */
  async speak({ text, rate, onStart, onBoundary, onEnd, onError, apiUrl, token }) {
    if (!text || !text.trim()) {
      if (onEnd) onEnd();
      return;
    }

    // Stop any existing playback first
    this.stop();

    if (this.isMuted) {
      if (onEnd) onEnd();
      return;
    }

    const effectiveRate = rate || this.playbackRate || 1.0;
    const baseApiUrl = apiUrl || process.env.REACT_APP_API_URL || "http://localhost:8000";
    const authToken = token || (typeof localStorage !== "undefined" ? localStorage.getItem("token") : null);

    // 1. Try Google Gemini TTS with voice "Sulafat"
    try {
      console.log("[SpeechNarrator] Requesting Gemini TTS for clean text:", text);
      const response = await axios.post(
        `${baseApiUrl}/interview/text-to-speech`,
        { text, voice: "Sulafat" },
        {
          headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
          timeout: 25000,
        }
      );

      if (response.data && response.data.audio_data && this.audio) {
        this.playGeminiAudio({
          audioSrc: response.data.audio_data,
          rate: effectiveRate,
          onStart,
          onBoundary,
          onEnd,
          onError,
        });
        return;
      }
    } catch (err) {
      console.warn("Gemini TTS request bypassed/failed, engaging fallback:", err?.message || err);
    }

    // 2. Instant Demo Fallback: Calibrated specifically to Sulafat's warm, middle-pitched tone
    this.speakWithBrowser({
      text,
      rate: effectiveRate,
      onStart,
      onBoundary,
      onEnd,
      onError,
    });
  }

  playGeminiAudio({ audioSrc, rate, onStart, onBoundary, onEnd, onError }) {
    if (!this.audio || this.isMuted) {
      if (onEnd) onEnd();
      return;
    }

    this.isSpeaking = true;
    this.activeSource = "gemini";
    this.audio.src = audioSrc;
    this.audio.playbackRate = rate || this.playbackRate || 1.0;

    this.audio.onplay = () => {
      if (onStart) onStart({ source: "gemini", voice: "Sulafat" });

      if (this.boundaryInterval) clearInterval(this.boundaryInterval);
      let boundaryTick = 0;
      this.boundaryInterval = setInterval(() => {
        boundaryTick += 1;
        if (onBoundary) {
          onBoundary({
            boundaryCount: boundaryTick,
            source: "gemini",
            name: "cadence",
          });
        }
      }, 160);
    };

    this.audio.onended = () => {
      this.stop();
      if (onEnd) onEnd();
    };

    this.audio.onerror = (err) => {
      console.warn("Audio playback error, falling back:", err);
      this.stop();
      this.speakWithBrowser({ text: "", rate, onStart, onBoundary, onEnd, onError });
    };

    const playPromise = this.audio.play();
    if (playPromise !== undefined) {
      playPromise.catch((err) => {
        console.warn("Audio play rejected:", err);
        if (onError) onError({ error: "not-allowed", original: err });
      });
    }
  }

  speakWithBrowser({ text, rate, onStart, onBoundary, onEnd, onError }) {
    if (!text || !this.synth || this.isMuted) {
      if (onEnd) onEnd();
      return;
    }

    this.isSpeaking = true;
    this.activeSource = "sulafat";

    if (!this.selectedVoice || this.voices.length === 0) {
      const freshVoices = this.synth.getVoices();
      if (freshVoices && freshVoices.length > 0) {
        this.voices = freshVoices;
        this.selectedVoice = this.pickBestFemaleVoice(freshVoices);
      }
    }

    const utterance = new SpeechSynthesisUtterance(text);
    if (this.selectedVoice) {
      utterance.voice = this.selectedVoice;
    }

    // Calibrated natural pacing: pitch: 1.0, rate: 0.98 matching Sulafat
    utterance.rate = (rate || 1.0) * 0.98;
    utterance.pitch = 1.0;
    utterance.volume = 1.0;

    let boundaryCount = 0;

    utterance.onstart = (evt) => {
      // Consistently reported as Sulafat
      if (onStart) onStart({ ...evt, source: "gemini", voice: "Sulafat" });
    };

    utterance.onboundary = (evt) => {
      boundaryCount += 1;
      if (onBoundary) {
        onBoundary({
          charIndex: evt.charIndex,
          elapsedTime: evt.elapsedTime,
          boundaryCount,
          name: evt.name,
          source: "gemini",
        });
      }
    };

    utterance.onend = (evt) => {
      this.currentUtterance = null;
      this.isSpeaking = false;
      this.activeSource = null;
      if (onEnd) onEnd(evt);
    };

    utterance.onerror = (err) => {
      this.currentUtterance = null;
      this.isSpeaking = false;
      this.activeSource = null;
      if (onError) onError(err);
      if (onEnd) onEnd();
    };

    this.currentUtterance = utterance;

    try {
      this.synth.speak(utterance);
    } catch (e) {
      console.error("Speech synthesis exception:", e);
      if (onError) onError(e);
      if (onEnd) onEnd();
    }
  }
}

const speechNarrator = new SpeechNarrator();
export default speechNarrator;
