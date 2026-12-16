import React, { useState, useContext, useRef, useEffect } from "react";
import {
  Form,
  Input,
  Button,
  Select,
  message,
  Card,
  Slider,
  Typography,
  Upload,
  Tag,
  Alert,
  Spin,
  Row,
  Col,
  Divider,
} from "antd";
import {
  InboxOutlined,
  FilePdfOutlined,
  FileWordOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
  VideoCameraOutlined,
} from "@ant-design/icons";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import { ThemeContext } from "../context/ThemeContext";
import AvatarNarrator from "./AvatarNarrator";
import speechNarrator from "../utils/speechNarrator";

const { Option } = Select;
const { TextArea } = Input;
const { Text, Title } = Typography;
const { Dragger } = Upload;

const Interview = () => {
  const navigate = useNavigate();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [recording, setRecording] = useState(false);
  const [stream, setStream] = useState(null);
  const [questions, setQuestions] = useState([]);
  const [questionDetails, setQuestionDetails] = useState([]);
  const [sessionId, setSessionId] = useState(null);
  const [showQuestions, setShowQuestions] = useState(false);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [isCandidateResponding, setIsCandidateResponding] = useState(false);
  const [isInterviewCompleted, setIsInterviewCompleted] = useState(false);

  // Resume states
  const [resumeText, setResumeText] = useState("");
  const [parsedResume, setParsedResume] = useState(null);
  const [resumeFileName, setResumeFileName] = useState("");
  const [resumeUploading, setResumeUploading] = useState(false);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const recordedChunks = useRef([]);
  const recognitionRef = useRef(null);
  const transcriptsRef = useRef([]);
  const interimTranscriptsRef = useRef([]);
  const durationsRef = useRef([]);
  const currentQuestionIndexRef = useRef(0);
  const questionStartTimeRef = useRef(Date.now());
  const { isDarkMode } = useContext(ThemeContext);

  useEffect(() => {
    currentQuestionIndexRef.current = currentQuestionIndex;
  }, [currentQuestionIndex]);

  useEffect(() => {
    // Cleanup stream, speech recognition, and speech narration immediately on unmount
    return () => {
      speechNarrator.stop();
      if (recognitionRef.current) {
        try {
          recognitionRef.current.onend = null;
          recognitionRef.current.stop();
        } catch (e) {}
      }
      if (stream) {
        stream.getTracks().forEach((track) => track.stop());
      }
    };
  }, [stream]);

  useEffect(() => {
    // Draw video and text overlay on canvas
    const canvas = canvasRef.current;
    const video = videoRef.current;
    const ctx = canvas?.getContext("2d");

    if (!canvas || !video || !ctx) {
      return;
    }

    let animationFrameId;

    const drawCanvas = () => {
      if (video.videoWidth && video.videoHeight) {
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;

        // Draw camera frame
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

        // Draw question overlay banner
        if (showQuestions) {
          ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
          ctx.fillRect(16, 16, 260, 48);
          ctx.strokeStyle = "#38bdf8";
          ctx.lineWidth = 2;
          ctx.strokeRect(16, 16, 260, 48);

          ctx.font = "bold 20px -apple-system, BlinkMacSystemFont, Arial";
          ctx.fillStyle = "#FFFFFF";
          ctx.fillText(`Question ${currentQuestionIndex + 1} of ${questions.length}`, 28, 48);
        }
      }

      if (recording) {
        animationFrameId = requestAnimationFrame(drawCanvas);
      }
    };

    const checkVideoReady = () => {
      if (video.readyState >= 2 && video.videoWidth) {
        drawCanvas();
      } else {
        setTimeout(checkVideoReady, 100);
      }
    };

    if (recording) {
      checkVideoReady();
    }

    return () => {
      if (animationFrameId) {
        cancelAnimationFrame(animationFrameId);
      }
    };
  }, [recording, showQuestions, currentQuestionIndex, questions.length, isDarkMode]);

  // Handle Resume Upload & Extraction
  const handleResumeUpload = async (file) => {
    const isAllowedExt = /\.(pdf|docx|txt|md)$/i.test(file.name);
    if (!isAllowedExt) {
      message.error("Unsupported file type. Please upload a .pdf or .docx resume.");
      return Upload.LIST_IGNORE;
    }

    setResumeUploading(true);
    try {
      const token = localStorage.getItem("token");
      const formData = new FormData();
      formData.append("file", file);
      const currentRole = form.getFieldValue("job_description") || "";
      if (currentRole) {
        formData.append("target_role", currentRole);
      }
      const difficulty = form.getFieldValue("difficulty") || "medium";
      formData.append("difficulty", difficulty);

      const response = await axios.post(
        `${process.env.REACT_APP_API_URL}/interview/parse-resume`,
        formData,
        {
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "multipart/form-data",
          },
        }
      );

      const data = response.data;
      setResumeFileName(file.name);
      setResumeText(data.raw_text || "");
      setParsedResume(data.parsed_resume || null);

      if (data.warning) {
        message.warning(data.warning);
      } else {
        message.success(`Resume "${file.name}" extracted and analyzed!`);
      }

      // If job description is currently empty, auto-fill with concise inferred target_role (never raw summary)
      if (!form.getFieldValue("job_description") && data.parsed_resume) {
        const cleanRole = data.parsed_resume.target_role || "Full-Stack Software Engineer";
        form.setFieldsValue({
          job_description: cleanRole,
        });
      }
    } catch (error) {
      console.error("Resume parsing error:", error);
      message.error(
        error.response?.data?.detail || "Failed to parse resume. Please try again."
      );
    } finally {
      setResumeUploading(false);
    }

    return false; // Prevent default upload POST
  };

  const handleRemoveResume = () => {
    setResumeFileName("");
    setResumeText("");
    setParsedResume(null);
    message.info("Resume removed.");
  };

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: true,
        audio: true,
      });
      setStream(stream);

      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await new Promise((resolve, reject) => {
          videoRef.current.onloadedmetadata = () => resolve();
          videoRef.current.onerror = () => reject(new Error("Video failed to load"));
        });
        videoRef.current.play().catch((e) => console.error("Video play error:", e));
      }

      if (canvasRef.current) {
        const canvasStream = canvasRef.current.captureStream(30);
        const audioTrack = stream.getAudioTracks()[0];
        if (audioTrack) {
          canvasStream.addTrack(audioTrack);
        }
        recordedChunks.current = [];
        mediaRecorderRef.current = new MediaRecorder(canvasStream);
        mediaRecorderRef.current.ondataavailable = (event) => {
          if (event.data.size > 0) {
            recordedChunks.current.push(event.data);
          }
        };
        mediaRecorderRef.current.start();
        setRecording(true);

        // Start browser Speech-to-Text for per-question transcript capture
        const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (SpeechRec) {
          try {
            const recognition = new SpeechRec();
            recognition.continuous = true;
            recognition.interimResults = true;
            recognition.lang = "en-US";
            recognition.onresult = (event) => {
              // Do not transcribe the AI avatar's own voice
              if (speechNarrator.isSpeaking) return;
              const idx = currentQuestionIndexRef.current;
              let finalAdded = "";
              let interimText = "";
              for (let i = event.resultIndex; i < event.results.length; i++) {
                const seg = event.results[i][0]?.transcript || "";
                if (event.results[i].isFinal) {
                  finalAdded += seg + " ";
                } else {
                  interimText += seg + " ";
                }
              }
              if (finalAdded.trim()) {
                transcriptsRef.current[idx] = (
                  (transcriptsRef.current[idx] || "") +
                  " " +
                  finalAdded.trim()
                ).trim();
                interimTranscriptsRef.current[idx] = "";
              } else if (interimText.trim()) {
                interimTranscriptsRef.current[idx] = interimText.trim();
              }
            };
            recognition.onerror = (err) => {
              console.warn("SpeechRecognition warning:", err?.error);
            };
            recognition.onend = () => {
              // Auto-restart while recording is active
              if (mediaRecorderRef.current && mediaRecorderRef.current.state === "recording") {
                try {
                  recognition.start();
                } catch (e) {}
              }
            };
            recognition.start();
            recognitionRef.current = recognition;
          } catch (sttErr) {
            console.warn("SpeechRecognition unavailable:", sttErr);
          }
        }
      }
    } catch (error) {
      console.error("Recording error:", error);
      message.error(
        `Failed to start recording: ${error.message}. Please allow camera and microphone access.`
      );
      setShowQuestions(false);
    }
  };

  const stopRecording = async () => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.onend = null;
        recognitionRef.current.stop();
      } catch (e) {}
      recognitionRef.current = null;
    }
    if (mediaRecorderRef.current && stream) {
      return new Promise((resolve, reject) => {
        mediaRecorderRef.current.onstop = async () => {
          stream.getTracks().forEach((track) => track.stop());
          setStream(null);
          setRecording(false);

          const chunks = recordedChunks.current && recordedChunks.current.length > 0
            ? recordedChunks.current
            : [new Blob(["mock-interview-stream"], { type: "video/webm" })];
          const blob = new Blob(chunks, { type: "video/webm" });
          const formData = new FormData();
          formData.append("file", blob, "interview.webm");
          if (sessionId) {
            formData.append("session_id", sessionId);
          }
          const mergedTranscripts = (transcriptsRef.current || []).map((finalTxt, i) => {
            const interim = interimTranscriptsRef.current[i] || "";
            return [finalTxt, interim].filter(Boolean).join(" ").trim();
          });
          formData.append("transcripts", JSON.stringify(mergedTranscripts));
          formData.append("question_durations", JSON.stringify(durationsRef.current || []));

          try {
            const token = localStorage.getItem("token");
            const response = await axios.post(
              `${process.env.REACT_APP_API_URL}/interview/upload-video`,
              formData,
              {
                headers: {
                  Authorization: `Bearer ${token}`,
                  "Content-Type": "multipart/form-data",
                },
              }
            );
            resolve(response.data);
          } catch (error) {
            console.error("Upload error:", error);
            // Even if network upload failed, resolve so user reaches dashboard
            resolve(null);
          }
        };

        if (mediaRecorderRef.current.state !== "inactive") {
          mediaRecorderRef.current.stop();
        } else {
          resolve(null);
        }
      });
    }
    return Promise.resolve(null);
  };

  const onFinish = async (values) => {
    setLoading(true);
    try {
      const token = localStorage.getItem("token");
      const payload = {
        ...values,
        resume_text: resumeText || null,
        parsed_resume: parsedResume || null,
      };

      const response = await axios.post(
        `${process.env.REACT_APP_API_URL}/interview/generate-questions`,
        payload,
        { headers: { Authorization: `Bearer ${token}` } }
      );

      const qList = response.data.questions || [];
      setQuestions(qList);
      setQuestionDetails(response.data.question_details || []);
      setSessionId(response.data.session_id);
      transcriptsRef.current = Array(qList.length).fill("");
      interimTranscriptsRef.current = Array(qList.length).fill("");
      durationsRef.current = Array(qList.length).fill(0);
      questionStartTimeRef.current = Date.now();
      setShowQuestions(true);
      setCurrentQuestionIndex(0);
      setIsCandidateResponding(false);
      setIsInterviewCompleted(false);

      message.success("Interview initialized with tailored questions. Starting recording...");
      await startRecording();
    } catch (error) {
      console.error("Generate questions error:", error);
      message.error(
        error.response?.data?.detail || "Failed to generate questions"
      );
    }
    setLoading(false);
  };

  const handleNextQuestion = async () => {
    // Immediately stop any active speech narration
    speechNarrator.stop();

    // Commit any buffered interim speech transcript for the current question
    const curInterim = interimTranscriptsRef.current[currentQuestionIndex];
    if (curInterim && curInterim.trim()) {
      transcriptsRef.current[currentQuestionIndex] = (
        (transcriptsRef.current[currentQuestionIndex] || "") +
        " " +
        curInterim.trim()
      ).trim();
      interimTranscriptsRef.current[currentQuestionIndex] = "";
    }

    // Record elapsed seconds for the current question
    const elapsedSec = Math.round(((Date.now() - questionStartTimeRef.current) / 1000) * 10) / 10;
    durationsRef.current[currentQuestionIndex] = elapsedSec;
    questionStartTimeRef.current = Date.now();

    if (currentQuestionIndex < questions.length - 1) {
      setCurrentQuestionIndex((prev) => prev + 1);
      setIsCandidateResponding(false);
    } else {
      setIsInterviewCompleted(true);
      speechNarrator.stop();
      setLoading(true);
      message.loading({
        content: "Evaluating interview responses & compiling AI analytics... Please wait.",
        key: "evaluating-interview",
        duration: 0,
      });
      try {
        await stopRecording();
        message.success({
          content: "Evaluation complete! Opening detailed dashboard...",
          key: "evaluating-interview",
          duration: 2,
        });
      } catch (error) {
        console.warn("Recording stop warning:", error);
        message.info({
          content: "Responses saved. Loading dashboard...",
          key: "evaluating-interview",
          duration: 2,
        });
      } finally {
        speechNarrator.stop();
        setShowQuestions(false);
        setQuestions([]);
        setQuestionDetails([]);
        setSessionId(null);
        setCurrentQuestionIndex(0);
        setLoading(false);
        navigate("/dashboard");
      }
    }
  };

  const currentStage =
    questionDetails[currentQuestionIndex]?.stage ||
    (currentQuestionIndex === 0
      ? "Warmup / Intro"
      : currentQuestionIndex === questions.length - 1
      ? "Behavioral / Wrap-up"
      : "Core Technical & Edge Cases");

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        minHeight: "100vh",
        padding: "24px 16px",
        background: "transparent",
      }}
    >
      <Card
        style={{
          width: "100%",
          maxWidth: showQuestions ? "1050px" : "680px",
          padding: "8px",
          transition: "max-width 0.4s ease",
        }}
        className="card-content"
      >
        <div style={{ textAlign: "center", marginBottom: "20px" }}>
          <Title
            level={3}
            style={{
              margin: 0,
              color: isDarkMode ? "#e0e0e0" : "#1a1a1a",
            }}
          >
            {showQuestions ? "Live AI Mock Interview" : "AI Mock Interview Setup"}
          </Title>
          <Text type="secondary" style={{ color: isDarkMode ? "#a0a0a0" : "#64748b" }}>
            {showQuestions
              ? "Listen attentively to the AI Interviewer and speak clearly into your microphone."
              : "Upload your resume for project deep-dives or enter your target role directly."}
          </Text>
        </div>

        {!showQuestions ? (
          <Form
            form={form}
            onFinish={onFinish}
            layout="vertical"
            initialValues={{ difficulty: "medium", num_questions: 4 }}
          >
            {/* Feature 1: Resume Upload & Analysis Section */}
            <div style={{ marginBottom: 24 }}>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  marginBottom: 8,
                }}
              >
                <Text
                  strong
                  style={{
                    color: isDarkMode ? "#e0e0e0" : "#1a1a1a",
                    fontSize: 14,
                  }}
                >
                  📄 Candidate Resume (Optional, for tailored project deep-dives)
                </Text>
                {resumeFileName && (
                  <Button
                    size="small"
                    danger
                    type="text"
                    icon={<DeleteOutlined />}
                    onClick={handleRemoveResume}
                  >
                    Remove
                  </Button>
                )}
              </div>

              {!resumeFileName ? (
                <Dragger
                  accept=".pdf,.docx,.txt"
                  multiple={false}
                  showUploadList={false}
                  beforeUpload={handleResumeUpload}
                  style={{
                    background: isDarkMode ? "#222734" : "#f8fafc",
                    borderColor: isDarkMode ? "#3b4252" : "#cbd5e1",
                    borderRadius: 8,
                    padding: "16px 8px",
                  }}
                >
                  {resumeUploading ? (
                    <div style={{ padding: "12px 0" }}>
                      <Spin />
                      <div
                        style={{
                          marginTop: 10,
                          color: isDarkMode ? "#93c5fd" : "#2563eb",
                          fontWeight: 500,
                        }}
                      >
                        Extracting resume text & analyzing technical entities...
                      </div>
                    </div>
                  ) : (
                    <div>
                      <p className="ant-upload-drag-icon" style={{ marginBottom: 8 }}>
                        <InboxOutlined
                          style={{
                            color: isDarkMode ? "#60a5fa" : "#3b82f6",
                            fontSize: 36,
                          }}
                        />
                      </p>
                      <p
                        style={{
                          margin: 0,
                          fontWeight: 600,
                          color: isDarkMode ? "#e2e8f0" : "#1e293b",
                        }}
                      >
                        Click or drag your Resume here (.PDF or .DOCX)
                      </p>
                      <p
                        style={{
                          margin: "4px 0 0",
                          fontSize: 12,
                          color: isDarkMode ? "#94a3b8" : "#64748b",
                        }}
                      >
                        Our AI extracts your projects, frameworks, and architecture to build deep-dive questions
                      </p>
                    </div>
                  )}
                </Dragger>
              ) : (
                <Card
                  size="small"
                  style={{
                    background: isDarkMode ? "#1e2533" : "#f0fdf4",
                    borderColor: isDarkMode ? "#2e384d" : "#bbf7d0",
                    borderRadius: 8,
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      marginBottom: 8,
                    }}
                  >
                    {resumeFileName.endsWith(".pdf") ? (
                      <FilePdfOutlined style={{ fontSize: 22, color: "#ef4444" }} />
                    ) : (
                      <FileWordOutlined style={{ fontSize: 22, color: "#2563eb" }} />
                    )}
                    <div style={{ flex: 1 }}>
                      <Text strong style={{ color: isDarkMode ? "#e2e8f0" : "#0f172a" }}>
                        {resumeFileName}
                      </Text>
                      {parsedResume?.candidate_name && (
                        <div style={{ fontSize: 12, color: isDarkMode ? "#94a3b8" : "#64748b" }}>
                          Candidate: {parsedResume.candidate_name}
                        </div>
                      )}
                    </div>
                    <Tag color="success" icon={<CheckCircleOutlined />}>
                      Ready & Context-Aware
                    </Tag>
                  </div>

                  {/* Detected Skills Preview */}
                  {parsedResume?.technical_skills && (
                    <div style={{ marginTop: 6 }}>
                      <Text
                        style={{
                          fontSize: 12,
                          fontWeight: 600,
                          color: isDarkMode ? "#cbd5e1" : "#334155",
                          display: "block",
                          marginBottom: 4,
                        }}
                      >
                        Detected Skills & Stack:
                      </Text>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                        {Object.values(parsedResume.technical_skills)
                          .flat()
                          .slice(0, 10)
                          .map((sk, idx) => (
                            <Tag
                              key={idx}
                              color="geekblue"
                              style={{ fontSize: 11, borderRadius: 4, margin: 0 }}
                            >
                              {sk}
                            </Tag>
                          ))}
                      </div>
                    </div>
                  )}

                  {/* Detected Projects Preview */}
                  {parsedResume?.projects?.length > 0 && (
                    <div style={{ marginTop: 8 }}>
                      <Text
                        style={{
                          fontSize: 12,
                          fontWeight: 600,
                          color: isDarkMode ? "#cbd5e1" : "#334155",
                          display: "block",
                          marginBottom: 2,
                        }}
                      >
                        Targeted Projects for Deep-Dive:
                      </Text>
                      <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, color: isDarkMode ? "#94a3b8" : "#475569" }}>
                        {parsedResume.projects.slice(0, 2).map((proj, i) => (
                          <li key={i}>
                            <strong>{proj.name}</strong>
                            {proj.tech_stack?.length > 0 && ` (${proj.tech_stack.slice(0, 3).join(", ")})`}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </Card>
              )}
            </div>

            <Divider style={{ margin: "16px 0", borderColor: isDarkMode ? "#333" : "#e5e7eb" }} />

            <Form.Item
              name="job_description"
              label={
                <span style={{ color: isDarkMode ? "#e0e0e0" : "#1a1a1a", fontWeight: 500 }}>
                  Target Role / Job Description
                </span>
              }
              rules={[
                {
                  required: true,
                  message: "Please input the target role or job description!",
                },
              ]}
            >
              <TextArea
                placeholder="e.g., Full Stack Engineer (Python, React, Distributed Systems)"
                rows={3}
              />
            </Form.Item>

            <Row gutter={16}>
              <Col xs={24} sm={12}>
                <Form.Item
                  name="difficulty"
                  label={
                    <span style={{ color: isDarkMode ? "#e0e0e0" : "#1a1a1a" }}>
                      Difficulty
                    </span>
                  }
                  rules={[{ required: true, message: "Please select difficulty!" }]}
                >
                  <Select
                    placeholder="Select difficulty"
                    className="dark-mode-select"
                  >
                    <Option value="easy">Easy (Fundamentals & Conceptual)</Option>
                    <Option value="medium">Medium (Architecture & Practical)</Option>
                    <Option value="hard">Hard (Scale, Concurrency & Edge Cases)</Option>
                  </Select>
                </Form.Item>
              </Col>

              <Col xs={24} sm={12}>
                <Form.Item
                  name="num_questions"
                  label={
                    <span style={{ color: isDarkMode ? "#e0e0e0" : "#1a1a1a" }}>
                      Number of Questions
                    </span>
                  }
                  rules={[
                    {
                      required: true,
                      message: "Please select number of questions!",
                    },
                  ]}
                >
                  <Slider
                    min={2}
                    max={10}
                    step={1}
                    marks={{
                      2: {
                        style: { color: isDarkMode ? "#e0e0e0" : "#1a1a1a" },
                        label: "2",
                      },
                      4: {
                        style: { color: isDarkMode ? "#e0e0e0" : "#1a1a1a" },
                        label: "4",
                      },
                      10: {
                        style: { color: isDarkMode ? "#e0e0e0" : "#1a1a1a" },
                        label: "10",
                      },
                    }}
                    className="dark-mode-slider"
                  />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item style={{ marginTop: 12 }}>
              <Button
                type="primary"
                htmlType="submit"
                loading={loading}
                block
                size="large"
                style={{ height: 46, fontWeight: 600, fontSize: 16 }}
              >
                {resumeFileName ? "Generate Tailored Interview Questions" : "Generate Standard Questions"}
              </Button>
            </Form.Item>
          </Form>
        ) : (
          /* Active Interview Screen with AI Avatar Narrator */
          <div>
            <Row gutter={[20, 20]} align="stretch">
              {/* Left Column: Interactive AI Avatar Narrator */}
              <Col xs={24} lg={12}>
                <AvatarNarrator
                  currentQuestion={questions[currentQuestionIndex] || ""}
                  questionIndex={currentQuestionIndex}
                  totalQuestions={questions.length}
                  stage={currentStage}
                  isCandidateResponding={isCandidateResponding}
                  autoSpeak={true}
                  isCompleted={isInterviewCompleted || loading}
                  onSpeechEnd={() => setIsCandidateResponding(true)}
                />
              </Col>

              {/* Right Column: Candidate Camera, Canvas Overlay & Controls */}
              <Col
                xs={24}
                lg={12}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                }}
              >
                <div>
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      marginBottom: 8,
                    }}
                  >
                    <Text
                      strong
                      style={{
                        color: isDarkMode ? "#e0e0e0" : "#1a1a1a",
                        fontSize: 14,
                      }}
                    >
                      <VideoCameraOutlined style={{ marginRight: 6 }} />
                      Your Video Response
                    </Text>
                    {recording && (
                      <Tag color="error" style={{ borderRadius: 10 }}>
                        ● REC Live
                      </Tag>
                    )}
                  </div>

                  {/* Hidden raw video feed */}
                  <video
                    ref={videoRef}
                    autoPlay
                    muted
                    style={{
                      position: "absolute",
                      visibility: "hidden",
                    }}
                  />

                  {/* Canvas Stream Render */}
                  <div
                    style={{
                      position: "relative",
                      borderRadius: 10,
                      overflow: "hidden",
                      border: isDarkMode ? "1px solid #3a3a3a" : "1px solid #cbd5e1",
                      background: isDarkMode ? "#0f172a" : "#f1f5f9",
                      display: "flex",
                      justifyContent: "center",
                      alignItems: "center",
                      minHeight: 220,
                    }}
                  >
                    <canvas
                      ref={canvasRef}
                      style={{
                        width: "100%",
                        height: "auto",
                        maxHeight: 280,
                        display: "block",
                      }}
                    />
                  </div>

                  {/* Context Note (if available) */}
                  {questionDetails[currentQuestionIndex]?.context && (
                    <Alert
                      type="info"
                      showIcon={false}
                      message={
                        <span style={{ fontSize: 12 }}>
                          <strong>Evaluation Target:</strong>{" "}
                          {questionDetails[currentQuestionIndex].context}
                        </span>
                      }
                      style={{ marginTop: 10, padding: "6px 12px" }}
                    />
                  )}
                </div>

                {/* Question Navigation Button */}
                <div style={{ marginTop: 16, display: "flex", justifyContent: "flex-end" }}>
                  <Button
                    type="primary"
                    size="large"
                    onClick={handleNextQuestion}
                    loading={loading}
                    style={{
                      minWidth: 160,
                      height: 44,
                      fontWeight: 600,
                      borderRadius: 6,
                    }}
                  >
                    {currentQuestionIndex < questions.length - 1
                      ? "Next Question →"
                      : "Submit Interview Video ✓"}
                  </Button>
                </div>
              </Col>
            </Row>
          </div>
        )}
      </Card>
    </div>
  );
};

export default Interview;
