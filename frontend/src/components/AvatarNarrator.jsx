import React, { useState, useEffect, useRef, useCallback, useContext } from "react";
import { Button, Tooltip, Select, Tag, Typography } from "antd";
import {
  SoundOutlined,
  MutedOutlined,
  ReloadOutlined,
  PlayCircleOutlined,
  AudioOutlined,
} from "@ant-design/icons";
import speechNarrator from "../utils/speechNarrator";
import { ThemeContext } from "../context/ThemeContext";
import "./AvatarNarrator.css";

const { Text } = Typography;
const { Option } = Select;

const NUM_WAVE_BARS = 16;

const AvatarNarrator = ({
  currentQuestion = "",
  questionIndex = 0,
  totalQuestions = 1,
  stage = "Core Technical",
  isCandidateResponding = false,
  autoSpeak = true,
  isCompleted = false,
  onSpeechEnd,
}) => {
  const { isDarkMode } = useContext(ThemeContext);
  const [avatarState, setAvatarState] = useState("idle"); // 'idle' | 'speaking' | 'listening'
  const [isMuted, setIsMuted] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState(1.0);
  const [mouthOpenness, setMouthOpenness] = useState(0); // 0 (closed) to 1 (wide open)
  const [isBlinking, setIsBlinking] = useState(false);
  const [waveHeights, setWaveHeights] = useState(
    Array(NUM_WAVE_BARS).fill(4)
  );
  const [needsAutoplayClick, setNeedsAutoplayClick] = useState(false);

  const animationLoopRef = useRef(null);
  const isSpeakingRef = useRef(false);

  // Natural eye blinking interval
  useEffect(() => {
    const blinkInterval = setInterval(() => {
      setIsBlinking(true);
      setTimeout(() => setIsBlinking(false), 170);
    }, 3600);
    return () => clearInterval(blinkInterval);
  }, []);

  // Play question speech narration
  const speakCurrentQuestion = useCallback(() => {
    if (!currentQuestion || isCompleted) {
      speechNarrator.stop();
      isSpeakingRef.current = false;
      setAvatarState("idle");
      return;
    }

    speechNarrator.setMuted(isMuted);
    speechNarrator.setPlaybackRate(playbackSpeed);
    setNeedsAutoplayClick(false);

    speechNarrator.speak({
      text: currentQuestion,
      rate: playbackSpeed,
      onStart: () => {
        isSpeakingRef.current = true;
        setAvatarState("speaking");
      },
      onBoundary: () => {
        // Toggle mouth aperture on syllables/cadence
        setMouthOpenness((prev) => (prev > 0.4 ? 0.12 : 0.85));
      },
      onEnd: () => {
        isSpeakingRef.current = false;
        setMouthOpenness(0);
        setAvatarState(isCandidateResponding ? "listening" : "idle");
        if (onSpeechEnd) onSpeechEnd();
      },
      onError: (err) => {
        isSpeakingRef.current = false;
        setMouthOpenness(0);
        setAvatarState("idle");
        if (err && (err.error === "not-allowed" || err?.original?.name === "NotAllowedError")) {
          setNeedsAutoplayClick(true);
        }
      },
    });
  }, [currentQuestion, isMuted, playbackSpeed, isCandidateResponding, isCompleted, onSpeechEnd]);

  // Handle question progression or completion changes
  useEffect(() => {
    if (isCompleted) {
      speechNarrator.stop();
      isSpeakingRef.current = false;
      setMouthOpenness(0);
      setAvatarState("idle");
      return;
    }

    if (currentQuestion && autoSpeak) {
      const timer = setTimeout(() => {
        speakCurrentQuestion();
      }, 350);
      return () => {
        clearTimeout(timer);
        speechNarrator.stop();
      };
    }
  }, [currentQuestion, questionIndex, autoSpeak, isCompleted, speakCurrentQuestion]);

  // Unmount cleanup: halt all audio immediately
  useEffect(() => {
    return () => {
      speechNarrator.stop();
      if (animationLoopRef.current) {
        cancelAnimationFrame(animationLoopRef.current);
      }
    };
  }, []);

  // Sync candidate responding state when not actively speaking
  useEffect(() => {
    if (!isSpeakingRef.current && !isCompleted) {
      if (isCandidateResponding) {
        setAvatarState("listening");
      } else {
        setAvatarState("idle");
      }
    }
  }, [isCandidateResponding, isCompleted]);

  // Waveform visualizer & smooth mouth jitter animation loop
  useEffect(() => {
    const updateWaveform = () => {
      if (isSpeakingRef.current) {
        setWaveHeights(
          Array.from({ length: NUM_WAVE_BARS }, () =>
            Math.floor(Math.random() * 22 + 6)
          )
        );
        setMouthOpenness((prev) => {
          const jitter = (Math.random() - 0.5) * 0.35;
          return Math.min(Math.max(prev + jitter, 0.08), 0.95);
        });
      } else if (isCandidateResponding && !isCompleted) {
        setWaveHeights(
          Array.from({ length: NUM_WAVE_BARS }, () =>
            Math.floor(Math.random() * 12 + 4)
          )
        );
        setMouthOpenness(0);
      } else {
        setWaveHeights(Array(NUM_WAVE_BARS).fill(4));
        setMouthOpenness(0);
      }

      animationLoopRef.current = requestAnimationFrame(updateWaveform);
    };

    animationLoopRef.current = requestAnimationFrame(updateWaveform);
    return () => {
      if (animationLoopRef.current) {
        cancelAnimationFrame(animationLoopRef.current);
      }
    };
  }, [isCandidateResponding, isCompleted]);

  const handleToggleMute = () => {
    const newMuted = !isMuted;
    setIsMuted(newMuted);
    speechNarrator.setMuted(newMuted);
    if (newMuted) {
      isSpeakingRef.current = false;
      setAvatarState(isCandidateResponding ? "listening" : "idle");
    } else {
      speakCurrentQuestion();
    }
  };

  const handleSpeedChange = (speed) => {
    setPlaybackSpeed(speed);
    speechNarrator.setPlaybackRate(speed);
  };

  const handleReplay = () => {
    speakCurrentQuestion();
  };

  // Dynamic mouth dimensions based on mouthOpenness (0 to 1)
  const mouthOpen = mouthOpenness;
  const mouthCavityHeight = 4 + mouthOpen * 13;

  return (
    <div
      className={`avatar-card-container ${
        isDarkMode ? "avatar-card-dark" : "avatar-card-light"
      }`}
    >
      {/* Top Header Ribbon: Stage Tag & Question Index */}
      <div
        style={{
          width: "100%",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 10,
        }}
      >
        <Tag
          color="cyan"
          style={{
            borderRadius: 12,
            padding: "2px 10px",
            fontWeight: 600,
            fontSize: 12,
          }}
        >
          {stage || "Interview Question"}
        </Tag>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <Tag color="purple" style={{ borderRadius: 10, fontSize: 11, fontWeight: 600 }}>
            AI Voice: Sulafat
          </Tag>
          <Text
            type="secondary"
            style={{
              fontSize: 12,
              color: isDarkMode ? "#a0aec0" : "#718096",
            }}
          >
            {questionIndex + 1} of {totalQuestions}
          </Text>
        </div>
      </div>

      {/* Visual Avatar with Interactive Status Aura Ring */}
      <div className="avatar-visual-wrap" style={{ width: 150, height: 150 }}>
        <div
          className={`avatar-aura-ring avatar-aura-${avatarState}`}
          style={{ width: 144, height: 144 }}
        />

        {/* Crisp Flat-Vector Corporate Female AI Interviewer SVG */}
        <svg
          className="avatar-svg"
          viewBox="0 0 200 200"
          xmlns="http://www.w3.org/2000/svg"
          style={{ width: 130, height: 130, shapeRendering: "geometricPrecision" }}
        >
          <defs>
            {/* Background plate gradient */}
            <linearGradient id="vectorBgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor={isDarkMode ? "#1e293b" : "#f8fafc"} />
              <stop offset="100%" stopColor={isDarkMode ? "#0f172a" : "#e2e8f0"} />
            </linearGradient>

            {/* Hair highlight */}
            <linearGradient id="hairSheen" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#5d3931" />
              <stop offset="60%" stopColor="#432721" />
              <stop offset="100%" stopColor="#321a15" />
            </linearGradient>
          </defs>

          {/* Background circular frame */}
          <circle cx="100" cy="100" r="95" fill="url(#vectorBgGrad)" />

          {/* 1. Back Layer: Silhouette of back hair flowing behind neck */}
          <path
            d="M 52 82 C 44 105, 42 135, 54 150 C 65 158, 135 158, 146 150 C 158 135, 156 105, 148 82 Z"
            fill="#321b16"
          />

          {/* 2. Clothing Base: Shoulders & Corporate Navy Blazer */}
          <path
            d="M 22 200 C 26 168, 52 152, 100 152 C 148 152, 174 168, 178 200 Z"
            fill="#16273a"
          />

          {/* 3. Inner Coral-Orange Top (Scoop Neckline with Vertical Split) */}
          {/* Left half inner top: bright coral */}
          <path
            d="M 76 152 Q 100 174 100 174 L 100 200 L 70 200 Z"
            fill="#f95f24"
          />
          {/* Right half inner top: shaded deep coral */}
          <path
            d="M 100 174 Q 100 174 124 152 L 130 200 L 100 200 Z"
            fill="#dc4913"
          />

          {/* 4. Blazer Lapels & Accents */}
          {/* Inner slate collar accents */}
          <path d="M 72 152 L 88 185 L 94 182 L 80 152 Z" fill="#475569" />
          <path d="M 128 152 L 112 185 L 106 182 L 120 152 Z" fill="#334155" />

          {/* Left Navy Lapel */}
          <path
            d="M 56 158 L 84 196 L 75 200 L 44 168 Z"
            fill="#1f3752"
          />
          {/* Right Navy Lapel */}
          <path
            d="M 144 158 L 116 196 L 125 200 L 156 168 Z"
            fill="#182c42"
          />

          {/* 5. Slender Neck (Vertical Split Shading) */}
          {/* Left half neck: light warm tone */}
          <path
            d="M 88 122 L 100 122 L 100 158 L 88 154 Z"
            fill="#f7c8b0"
          />
          {/* Right half neck: deeper shadow tone */}
          <path
            d="M 100 122 L 112 122 L 112 154 L 100 158 Z"
            fill="#df9d7c"
          />
          {/* Neck shadow under jaw */}
          <ellipse cx="100" cy="125" rx="14" ry="4" fill="#c47b57" opacity="0.32" />

          {/* 6. Ears */}
          {/* Left ear */}
          <ellipse cx="58" cy="94" rx="5" ry="9" fill="#fedcc2" />
          <path d="M 58 90 Q 56 94 58 97" stroke="#f4ba98" strokeWidth="1.2" fill="none" />
          {/* Right ear */}
          <ellipse cx="142" cy="94" rx="5" ry="9" fill="#f0b695" />
          <path d="M 142 90 Q 144 94 142 97" stroke="#d98c64" strokeWidth="1.2" fill="none" />

          {/* 7. Contoured Face with Exact Signature Vertical Split Shading */}
          {/* Left half of face: radiant warm light tone */}
          <path
            d="M 100 50 C 72 50, 58 68, 58 92 C 58 116, 80 132, 100 132 Z"
            fill="#fedcc2"
          />
          {/* Right half of face: deeper warm shadow tone */}
          <path
            d="M 100 50 C 128 50, 142 68, 142 92 C 142 116, 120 132, 100 132 Z"
            fill="#f0b695"
          />

          {/* Soft Feminine Cheek Blush */}
          <ellipse cx="76" cy="104" rx="7" ry="4" fill="#f43f5e" opacity="0.22" />
          <ellipse cx="124" cy="104" rx="7" ry="4" fill="#e11d48" opacity="0.26" />

          {/* 8. Expressive Eyebrows */}
          <path
            d="M 68 79 Q 79 73 91 78"
            stroke="#2e1814"
            strokeWidth="2.8"
            strokeLinecap="round"
            fill="none"
          />
          <path
            d="M 109 78 Q 121 73 132 79"
            stroke="#2e1814"
            strokeWidth="2.8"
            strokeLinecap="round"
            fill="none"
          />

          {/* 9. Almond Eyes with Catchlights & Blinking Animation */}
          {/* Left Eye */}
          {isBlinking ? (
            <path
              d="M 69 90 Q 79 94 89 90"
              stroke="#1f1614"
              strokeWidth="2.4"
              strokeLinecap="round"
              fill="none"
            />
          ) : (
            <g>
              <path
                d="M 69 90 Q 79 83 89 90 Q 79 97 69 90 Z"
                fill="#ffffff"
              />
              <circle cx="79" cy="90" r="5" fill="#1b2a3d" />
              <circle cx="79" cy="90" r="2.5" fill="#090d14" />
              <circle cx="77.5" cy="88.5" r="1.4" fill="#ffffff" />
              <path
                d="M 68 90 Q 79 82 90 90"
                stroke="#1f1614"
                strokeWidth="2.2"
                strokeLinecap="round"
                fill="none"
              />
            </g>
          )}

          {/* Right Eye */}
          {isBlinking ? (
            <path
              d="M 111 90 Q 121 94 131 90"
              stroke="#1f1614"
              strokeWidth="2.4"
              strokeLinecap="round"
              fill="none"
            />
          ) : (
            <g>
              <path
                d="M 111 90 Q 121 83 131 90 Q 121 97 111 90 Z"
                fill="#ffffff"
              />
              <circle cx="121" cy="90" r="5" fill="#1b2a3d" />
              <circle cx="121" cy="90" r="2.5" fill="#090d14" />
              <circle cx="119.5" cy="88.5" r="1.4" fill="#ffffff" />
              <path
                d="M 110 90 Q 121 82 132 90"
                stroke="#1f1614"
                strokeWidth="2.2"
                strokeLinecap="round"
                fill="none"
              />
            </g>
          )}

          {/* 10. Minimalist Flat-Vector Nose Contour */}
          <path
            d="M 98 107 L 100 110 L 103 108"
            stroke="#d48862"
            strokeWidth="1.6"
            strokeLinecap="round"
            fill="none"
          />

          {/* 11. Dynamic Morphing Mouth & Lip Sync */}
          {mouthOpen < 0.1 ? (
            /* Closed / Serene Corporate Smile */
            <g>
              {/* Upper lip */}
              <path
                d="M 87 119 Q 93 117 100 119 Q 107 117 113 119 Q 100 121 87 119 Z"
                fill="#c82b24"
              />
              {/* Teeth sliver */}
              <path
                d="M 89 120 Q 100 125 111 120 Q 100 121 89 120 Z"
                fill="#ffffff"
              />
              {/* Lower lip outline */}
              <path
                d="M 90 122 Q 100 127 110 122"
                stroke="#dc2626"
                strokeWidth="1.8"
                strokeLinecap="round"
                fill="none"
              />
            </g>
          ) : (
            /* Open Speech / Vowel Cadence */
            <g>
              {/* Oral cavity */}
              <path
                d={`M 88 119 Q 100 120 112 119 Q 100 ${120 + mouthCavityHeight} 88 119 Z`}
                fill="#450a0a"
              />
              {/* Upper teeth */}
              <path
                d="M 90 119 Q 100 122 110 119 L 109 122 Q 100 124 91 122 Z"
                fill="#ffffff"
              />
              {/* Tongue accent */}
              <ellipse
                cx="100"
                cy={119 + mouthCavityHeight * 0.72}
                rx={6 + mouthOpen * 3}
                ry={2 + mouthOpen * 2.2}
                fill="#f43f5e"
              />
              {/* Upper lip */}
              <path
                d="M 87 118 Q 93 116 100 118 Q 107 116 113 118 Q 100 120 87 118 Z"
                fill="#c82b24"
              />
              {/* Lower lip contour */}
              <path
                d={`M 89 ${119 + mouthCavityHeight} Q 100 ${122 + mouthCavityHeight * 1.15} 111 ${119 + mouthCavityHeight}`}
                stroke="#dc2626"
                strokeWidth="2"
                strokeLinecap="round"
                fill="none"
              />
            </g>
          )}

          {/* 12. Signature Front Hair Bob with Side Part (Matching Uploaded Image) */}
          {/* Main chocolate brown bob sweeping smoothly across the forehead and framing jawline */}
          <path
            d="M 76 43 C 98 42, 126 46, 142 62 C 158 78, 160 108, 154 130 C 150 144, 138 142, 134 130 C 130 118, 138 88, 130 74 C 122 62, 102 58, 86 64 C 74 68, 64 80, 62 94 C 58 114, 46 138, 40 126 C 34 114, 40 82, 48 64 C 56 48, 68 44, 76 43 Z"
            fill="url(#hairSheen)"
          />

          {/* Sweeping side bangs accent */}
          <path
            d="M 76 43 C 92 45, 114 52, 126 68 C 114 62, 94 60, 80 66 Z"
            fill="#5d3931"
            opacity="0.85"
          />
        </svg>
      </div>

      {/* State Badge Pill */}
      <div className={`avatar-state-badge avatar-badge-${avatarState}`}>
        <span className="state-dot" />
        <span>
          {avatarState === "speaking"
            ? "Narrating Question..."
            : avatarState === "listening"
            ? "Listening to Candidate..."
            : "Interviewer Ready"}
        </span>
      </div>

      {/* Audio-Reactive Waveform Visualizer */}
      <div className="waveform-visualizer">
        {waveHeights.map((h, idx) => (
          <div
            key={idx}
            className={`wave-bar wave-bar-${avatarState}`}
            style={{
              height: `${h}px`,
              opacity: avatarState === "idle" ? 0.4 : 1,
            }}
          />
        ))}
      </div>

      {/* Autoplay restriction fallback banner */}
      {needsAutoplayClick && (
        <div style={{ marginBottom: 10 }}>
          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            size="small"
            onClick={handleReplay}
            style={{ borderRadius: 6 }}
          >
            Click to Listen to Interviewer
          </Button>
        </div>
      )}

      {/* Interactive Controls Ribbon */}
      <div className="avatar-controls-ribbon">
        <Tooltip title={isMuted ? "Unmute Avatar Voice" : "Mute Avatar Voice"}>
          <Button
            type={isMuted ? "primary" : "default"}
            danger={isMuted}
            shape="circle"
            icon={isMuted ? <MutedOutlined /> : <SoundOutlined />}
            onClick={handleToggleMute}
            size="middle"
          />
        </Tooltip>

        <Tooltip title="Replay Question Audio">
          <Button
            shape="circle"
            icon={<ReloadOutlined />}
            onClick={handleReplay}
            disabled={isMuted || isCompleted}
            size="middle"
          />
        </Tooltip>

        <Select
          value={playbackSpeed}
          onChange={handleSpeedChange}
          size="middle"
          style={{ width: 90 }}
          disabled={isMuted || isCompleted}
        >
          <Option value={0.85}>0.85x</Option>
          <Option value={1.0}>1.0x</Option>
          <Option value={1.25}>1.25x</Option>
          <Option value={1.5}>1.5x</Option>
        </Select>
      </div>

      {/* Live Captions / Subtitle Box displaying the spoken question */}
      {currentQuestion && (
        <div
          className={`live-captions-box ${
            isDarkMode ? "live-captions-dark" : "live-captions-light"
          }`}
        >
          <div className="captions-header">
            <span>
              <AudioOutlined style={{ marginRight: 4 }} />
              Spoken Question
            </span>
            <span>{avatarState === "speaking" ? "Active" : "Paused"}</span>
          </div>
          <div className="captions-text">"{currentQuestion}"</div>
        </div>
      )}
    </div>
  );
};

export default AvatarNarrator;
