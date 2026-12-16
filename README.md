# 🤖  Gen AI Mock Interview Platform

A cutting-edge, AI-powered web application for mock interviews, enabling users to practice job interviews with AI-generated questions and receive detailed video analysis. Powered by the Google Gemini Files API (`gemini-2.5-flash`), Cloudflare R2 object storage with secure presigned playback URLs, and FastAPI.

---

## 🚀 Features

- **Resume Parsing & Context-Aware Question Generation:**
  - Drag-and-drop resume upload supporting **`.pdf`**, **`.docx`**, and **`.txt`** files right before the interview begins.
  - Intelligent entity extraction powered by Google Gemini (with robust regex/heuristic fallback): parses **Technical Skills**, **Projects** (architecture, tech stack, challenges), **Work Experience**, and **Achievements**.
  - Dynamic **4-Stage Interview Progression**:
    1. *Warmup / Intro* — Background and role alignment.
    2. *Resume Project Deep-Dive* — Probes exact projects, architectures, and tech stacks listed on the resume.
    3. *Core Technical & Edge Cases* — Tests whether candidate genuinely built what they claimed through scenario-based hurdles and concurrency edge cases.
    4. *Behavioral / Situational* — Practical engineering leadership, trade-offs, and communication.
- **Interactive AI Avatar Narrator:**
  - Sleek, presentation-ready SVG interviewer avatar component directly inside the active interview screen.
  - 3 dynamic visual states:
    - **Idle**: Ambient breathing and subtle eye blink animation.
    - **Speaking**: Real-time mouth lip-sync synchronized to spoken word cadence + reactive audio waveform equalizer bars.
    - **Listening**: Focused aura ring and pulsating headset mic indicator while candidate responds.
  - Zero-key browser-native Text-to-Speech (`window.speechSynthesis`) automatically selecting optimal natural voices, with extensible backend TTS integration (`/interview/text-to-speech`).
  - Practical interviewer controls: Mute/Unmute, Replay Question, Speed dropdown (0.75x, 1x, 1.25x, 1.5x), and live captions box with stage badge.
- **Multimodal Video & Audio Response Analysis:**
  - Record video responses with dynamic question overlays on HTML5 canvas.
  - AI-driven video evaluation via Google Gemini Files API (`gemini-2.5-flash`), analyzing body language, eye contact, fluency, technical correctness, and pacing.
- **Enterprise-Grade Storage & Security:**
  - Secure Cloudflare R2 / AWS S3 video storage with private presigned playback URLs, plus local storage fallback.
  - Responsive UI with complete Dark/Light mode theme integration.
  - Session history and analytical drill-down dashboard.

---

## 🛠️ Tech Stack

| 🖥️ Frontend           | ⚙️ Backend       | 🤖 AI & Storage          |
|------------------------|------------------|--------------------------|
| React.js               | FastAPI          | Google Gemini Files API  |
| Ant Design (UI Library)| Uvicorn (ASGI)   | Gemini 2.5 Flash         |
| Axios (API Calls)      | Python 3.12+     | Cloudflare R2 / AWS S3   |
| React Toastify         | Pydantic         | MongoDB Atlas            |

---

## ⚙️ Setup Instructions

### 1. Clone the Repo

```bash
git clone https://github.com/narender-rk10/ai-mock-interview.git
cd ai-mock-interview
```

### 2. Setup Backend

```bash
cd backend
pip install -r requirements.txt
```

Create a `.env` file in the `backend` folder (see `.env.example`):

```env
MONGODB_URI=mongodb+srv://...
SECRET_KEY=your_jwt_secret_key

# Google Gemini API
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash

# Cloudflare R2 Storage (or AWS S3)
R2_ACCOUNT_ID=your_cloudflare_account_id
R2_ACCESS_KEY_ID=your_r2_access_key_id
R2_SECRET_ACCESS_KEY=your_r2_secret_access_key
R2_BUCKET_NAME=mock-interview-videos
```

Run the server:

```bash
uvicorn app.main:app --reload
```

### 3. Setup Frontend

Create a `.env` file and add in frontend:

```
REACT_APP_API_URL=http://localhost:8000
```

```bash
cd frontend
npm install
npm start
```

Access at `http://localhost:3000`.

---

## 📦 API Endpoints

- **POST `/interview/parse-resume`**  
  - Input: Multipart file upload (`.pdf`, `.docx`, `.txt`), `target_role`, `difficulty`  
  - Output: Extracted raw text, word count, scanned PDF detection warning, and structured entities (`candidate_name`, `technical_skills`, `projects`, `work_experience`, `achievements`, `recommended_interview_focus`)

- **POST `/interview/generate-questions`**  
  - Input: `job_description`, `difficulty`, `num_questions`, optional `resume_text` and `parsed_resume`  
  - Output: List of tailored questions, structured `question_details` (with stage mapping and intent), session ID, and parsed resume summary

- **POST `/interview/text-to-speech`**  
  - Input: `text` payload  
  - Output: Low-latency TTS mode instructions or synthesized audio payload

- **POST `/interview/upload-video`**  
  - Input: `file` (video), `session_id`  
  - Output: Storage URL and Gemini multimodal analysis results

- **GET `/interview/dashboard`**  
  - Output: List of completed sessions with question stage details, parsed candidate skills, and video playback URLs

---

## 📁 Project Structure

```
/frontend       # React + Ant Design UI
/backend        # FastAPI + Vertex AI + MongoDB
/screenshots    # UI screenshots
```

---

## 🤝 Contributing

Pull requests are welcome! For major changes, open an issue to discuss. Ensure code follows project style and includes tests.

---

## 📄 LICENSE
<a rel="license" href="http://creativecommons.org/licenses/by-nc-nd/4.0/"><img alt="Creative Commons Licence" style="border-width:0" src="https://i.creativecommons.org/l/by-nc-nd/4.0/88x31.png" /></a><br />This work is licensed under a <a rel="license" href="http://creativecommons.org/licenses/by-nc-nd/4.0/">Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International License</a>.

---

## 🙋‍♂️ Author

**Narender Keswani**  
🔗 [GitHub](https://github.com/narender-rk10) | 💼 [LinkedIn](https://linkedin.com/in/narender-keswani) | 🌐 [Website](https://www.narenderkeswani.com)
