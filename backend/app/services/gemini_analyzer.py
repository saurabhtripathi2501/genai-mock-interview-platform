import asyncio
import json
import os
import re
import tempfile
import time
from typing import List, Dict, Any, Optional, Union
import httpx
from fastapi import HTTPException
from app.utils.logger import logger
from app.services.gemini_service import get_gemini_client, clean_json_response, DEFAULT_MODEL
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

ANALYSIS_MODEL = os.getenv("GEMINI_ANALYSIS_MODEL", os.getenv("GEMINI_MODEL", DEFAULT_MODEL))

NO_ANSWER_PATTERNS = (
    "i don't know",
    "i dont know",
    "idk",
    "no idea",
    "not sure",
    "skip",
    "pass",
    "no answer",
    "nothing",
    "none",
)


def _is_non_substantive_answer(answer: str) -> bool:
    """Return True if the candidate's answer is empty, a refusal, or gibberish/too short."""
    if not answer or not isinstance(answer, str):
        return True
    cleaned = re.sub(r"[^a-zA-Z0-9\s']", " ", answer).strip().lower()
    if not cleaned:
        return True
    if cleaned in NO_ANSWER_PATTERNS or any(
        cleaned.startswith(p) and len(cleaned.split()) <= 6 for p in NO_ANSWER_PATTERNS
    ):
        return True
    words = [w for w in cleaned.split() if len(w) > 1]
    if len(words) < 4:
        return True
    return False


def build_analysis_prompt(
    job_description: str,
    questions: List[str],
    transcripts: Optional[List[str]] = None,
    parsed_resume: Optional[Dict[str, Any]] = None,
) -> str:
    """Construct a strict, calibrated prompt for multimodal video interview evaluation."""
    questions_lines = []
    for i, q in enumerate(questions):
        q_text = q if isinstance(q, str) else q.get("question", f"Question {i+1}")
        stt_note = ""
        if transcripts and i < len(transcripts) and transcripts[i] and transcripts[i].strip():
            stt_note = f"\n   [Captured Browser STT Transcript for Q{i+1}: \"{transcripts[i].strip()}\"]"
        questions_lines.append(f"{i+1}. {q_text}{stt_note}")
    questions_text = "\n".join(questions_lines)

    resume_context = ""
    if parsed_resume and isinstance(parsed_resume, dict):
        skills = [
            s
            for v in (parsed_resume.get("technical_skills") or {}).values()
            if isinstance(v, list)
            for s in v
        ][:10]
        projs = [
            f"{p.get('name', '')} ({', '.join(p.get('tech_stack', [])[:4])})"
            for p in (parsed_resume.get("projects") or [])[:3]
            if isinstance(p, dict)
        ]
        if skills or projs:
            resume_context = (
                f"\nCandidate Resume Context: Skills=[{', '.join(skills)}]; "
                f"Projects=[{'; '.join(projs)}]. Tailor ideal_answer to these skills/projects where relevant.\n"
            )

    return f"""You are a STRICT senior technical interviewer at a top engineering company evaluating a candidate for a '{job_description}' position.
You are NOT an encouraging tutor. Grade rigorously, skeptically, and accurately. Never inflate scores.
{resume_context}
The candidate was asked the following {len(questions)} interview questions:
{questions_text}

STRICT GRADING RUBRIC (0–100 per question):
- 0–25 (Fail / No Attempt / Wrong): Empty, silent, gibberish, "I don't know", off-topic, factually incorrect, or vague buzzwords with zero real explanation. Assign 0–20 for empty, gibberish, "I don't know", or completely irrelevant responses.
- 26–50 (Weak / Superficial): Mentions a couple of related terms but misses core concepts, contains technical inaccuracies, or fails to answer what was actually asked.
- 51–70 (Average / Partial): Understands the basic idea, but lacks depth, misses edge cases or trade-offs, or has noticeable gaps in explanation.
- 71–84 (Good / Solid): Accurate, structured explanation covering core mechanics and practical usage, with only minor omissions.
- 85–100 (Exceptional — Rare): Deep, accurate, well-structured answer covering architecture, trade-offs, edge cases, and concrete examples with zero technical errors.

Instructions:
1. Examine the full video and audio carefully (and cross-check any captured STT transcript). Transcribe the candidate's actual spoken response to each question.
2. For EACH question in the list, return:
   - 'question': Exact question text from the provided list.
   - 'answer': Accurate verbatim transcript of what the candidate actually said in the audio/video (or "" if silent/unanswered).
   - 'score': Strict integer 0–100 calibrated strictly to the rubric above.
   - 'mistakes': List of 1–4 specific, concrete bullet strings naming what the candidate got wrong, missed, or explained vaguely (quote their actual spoken errors where applicable).
   - 'ideal_answer': A direct, concise 2–3 sentence model answer showing what a strong candidate should have said (tailored to their resume skills/projects). NEVER repeat or quote the question (never write "A strong candidate answering '...' should...").
   - 'body_language': Objective assessment of posture, eye contact, and composure (or "No response / not visible" if unanswered).
   - 'communication': Objective assessment of fluency, pacing, and filler words (or "No spoken response" if unanswered).
   - 'time_consumed_seconds': Approximate duration in seconds spent answering this question (0.0 if unanswered).
3. Calculate 'overall_score' strictly as the rounded arithmetic mean (average) of all per-question 'score' values.
4. Provide 3 specific, honest 'insights' (<=25 words each) highlighting concrete technical gaps or strengths observed.
5. Provide a 'communication' summary object:
   - 'score': 0 to 10 communication score calibrated to actual delivery (0–2 if silent/incoherent, 3–5 if hesitant/vague, 6–7 if adequate, 8–10 only if genuinely articulate).
   - 'overallFeedback': 2–3 sentence honest executive summary.
   - 'supportingQuotes': Array of objects with 'quote', 'analysis', and 'type' ('strength' or 'improvement_area') quoting the candidate's actual words.
   - 'strengths': List of observed strengths (empty list if none).
   - 'improvementAreas': List of concrete technical and communication gaps to fix.

Output strictly valid JSON with no markdown wrapping in this exact format:
{{
  "questions": [
    {{
      "question": "Question text",
      "answer": "Candidate's actual spoken response",
      "score": 42,
      "mistakes": [
        "Confused horizontal scaling with vertical scaling when discussing database sharding.",
        "Missed mentioning connection pooling and index selectivity."
      ],
      "ideal_answer": "A strong answer would explain read replicas versus hash-based sharding, mention consistent hashing to minimize rebalancing, and discuss trade-offs in cross-shard joins.",
      "body_language": "Frequent looking away from camera and hesitant posture.",
      "communication": "Multiple filler words ('uh', 'like') and incomplete sentences.",
      "time_consumed_seconds": 28.0
    }}
  ],
  "overall_score": 42,
  "insights": [
    "Surface-level familiarity with terminology but lacks architectural depth.",
    "Failed to address edge cases and concurrency trade-offs.",
    "Reduce filler words and structure answers using problem -> approach -> trade-offs."
  ],
  "communication": {{
    "score": 4.5,
    "overallFeedback": "The candidate spoke hesitantly and relied on vague buzzwords without concrete implementation details.",
    "supportingQuotes": [
      {{
        "quote": "We just used a database and it worked fine",
        "analysis": "Lacks specificity on indexing, schema design, or failure handling.",
        "type": "improvement_area"
      }}
    ],
    "strengths": ["Polite demeanor"],
    "improvementAreas": ["Provide concrete technical mechanisms", "Eliminate vague generalizations"]
  }}
}}
"""


def _normalize_and_enforce_rubric(
    result: Dict[str, Any],
    questions: List[str],
    durations: Optional[List[float]] = None,
) -> Dict[str, Any]:
    """
    Validate LLM evaluation output, clamp non-substantive answers to <=20,
    ensure required fields ('mistakes', 'ideal_answer') exist, and recompute
    overall_score as the true mathematical average of question scores.
    """
    raw_questions = result.get("questions", [])
    normalized_questions = []

    for i, q in enumerate(questions):
        q_text = q if isinstance(q, str) else q.get("question", f"Question {i+1}")
        q_obj = raw_questions[i] if i < len(raw_questions) and isinstance(raw_questions[i], dict) else {}

        answer = (q_obj.get("answer") or "").strip()
        try:
            score = int(round(float(q_obj.get("score", 0))))
        except (TypeError, ValueError):
            score = 0
        score = max(0, min(100, score))

        mistakes = q_obj.get("mistakes")
        if not isinstance(mistakes, list):
            mistakes = [str(mistakes)] if mistakes else []
        mistakes = [str(m).strip() for m in mistakes if str(m).strip()]

        ideal_answer = (q_obj.get("ideal_answer") or "").strip()
        if not ideal_answer:
            ideal_answer = (
                "State the core architectural pattern first, explain how components interact under load, "
                "and justify your key trade-offs with concrete failure-handling and performance metrics."
            )

        # Enforce strict 0-20 cap if answer is empty, gibberish, or "I don't know"
        if _is_non_substantive_answer(answer):
            if not answer:
                score = 0
                if not mistakes:
                    mistakes = ["No audible or substantive response was provided for this question."]
            else:
                score = min(score, 20)
                if not mistakes:
                    mistakes = [f"Response ('{answer}') was too brief, off-topic, or lacked technical substance."]

        if not mistakes and score < 85:
            mistakes = ["Answer lacked deeper edge-case analysis, concrete metrics, or architectural trade-offs."]

        duration = q_obj.get("time_consumed_seconds")
        if duration is None and durations and i < len(durations):
            duration = durations[i]
        try:
            duration = round(float(duration or 0.0), 1)
        except (TypeError, ValueError):
            duration = 0.0

        normalized_questions.append({
            "question": q_obj.get("question") or q_text,
            "answer": answer,
            "score": score,
            "mistakes": mistakes,
            "ideal_answer": ideal_answer,
            "body_language": q_obj.get("body_language") or ("No response captured." if not answer else "Neutral posture."),
            "communication": q_obj.get("communication") or ("No spoken response." if not answer else "Evaluated from recording."),
            "time_consumed_seconds": duration,
        })

    # True mathematical average — no artificial boosting
    if normalized_questions:
        true_overall = round(sum(q["score"] for q in normalized_questions) / len(normalized_questions))
    else:
        true_overall = 0

    raw_comm = result.get("communication") if isinstance(result.get("communication"), dict) else {}
    try:
        comm_score = round(float(raw_comm.get("score", 0)), 1)
    except (TypeError, ValueError):
        comm_score = 0.0
    comm_score = max(0.0, min(10.0, comm_score))
    if all(_is_non_substantive_answer(q["answer"]) for q in normalized_questions):
        comm_score = min(comm_score, 2.0)

    insights = result.get("insights")
    if not isinstance(insights, list) or not insights:
        insights = ["Review the per-question mistakes and ideal answers below to close technical gaps."]

    return {
        "questions": normalized_questions,
        "overall_score": true_overall,
        "insights": [str(x) for x in insights[:5]],
        "communication": {
            "score": comm_score,
            "overallFeedback": raw_comm.get("overallFeedback") or "See per-question breakdown for specific delivery and technical gaps.",
            "supportingQuotes": raw_comm.get("supportingQuotes") if isinstance(raw_comm.get("supportingQuotes"), list) else [],
            "strengths": raw_comm.get("strengths") if isinstance(raw_comm.get("strengths"), list) else [],
            "improvementAreas": raw_comm.get("improvementAreas") if isinstance(raw_comm.get("improvementAreas"), list) else [],
        },
    }


def generate_fallback_analytics(
    job_description: str,
    questions: List[str],
    parsed_resume: Optional[Dict[str, Any]] = None,
    total_duration_seconds: float = 0.0,
    transcripts: Optional[List[str]] = None,
    durations: Optional[List[float]] = None,
) -> Dict[str, Any]:
    """
    Strict, honest fallback evaluator used ONLY when Gemini multimodal and text APIs
    are unreachable. Never inflates scores to 85+; scores empty/non-substantive
    answers 0-15 and caps unverified offline transcripts realistically.
    """
    evaluated_questions = []
    skills = []
    if parsed_resume and isinstance(parsed_resume, dict):
        for v in (parsed_resume.get("technical_skills") or {}).values():
            if isinstance(v, list):
                skills.extend(v)
    skills_hint = ", ".join(skills[:3]) if skills else "the target stack"

    for i, q in enumerate(questions):
        q_text = q if isinstance(q, str) else q.get("question", f"Question {i+1}")
        ans = transcripts[i].strip() if transcripts and i < len(transcripts) and transcripts[i] else ""
        dur = durations[i] if durations and i < len(durations) else (
            round(total_duration_seconds / max(len(questions), 1), 1) if ans else 0.0
        )

        if _is_non_substantive_answer(ans):
            score = 0 if not ans else 10
            mistakes = [
                "No spoken answer was detected."
                if not ans
                else f"Response ('{ans}') is non-substantive, off-topic, or fails to answer the question."
            ]
            comm_note = "No substantive spoken response."
        else:
            # Strict offline heuristic when LLM is unavailable: never inflate above 55
            word_count = len(ans.split())
            score = min(55, max(25, 20 + word_count // 2))
            mistakes = [
                "Automated offline evaluation could not verify deep technical accuracy; answer may lack edge-case coverage and concrete metrics."
            ]
            comm_note = f"Captured {word_count} words; live AI audio-visual scoring was unavailable."

        evaluated_questions.append({
            "question": q_text,
            "answer": ans,
            "score": score,
            "mistakes": mistakes,
            "ideal_answer": (
                f"Outline the end-to-end architecture using {skills_hint}, explain how state and concurrency are managed, "
                "and highlight key trade-offs, bottlenecks, and failure-recovery strategies."
            ),
            "body_language": "Not evaluated (video analysis unavailable)." if not ans else "Recorded; AI video analysis unavailable.",
            "communication": comm_note,
            "time_consumed_seconds": round(float(dur or 0.0), 1),
        })

    overall_score = (
        round(sum(q["score"] for q in evaluated_questions) / len(evaluated_questions))
        if evaluated_questions
        else 0
    )
    has_any_speech = any(q["answer"] for q in evaluated_questions)
    comm_score = round(min(5.0, overall_score / 15.0), 1) if has_any_speech else 0.0

    return {
        "questions": evaluated_questions,
        "overall_score": overall_score,
        "insights": [
            "No audible responses were captured or AI video evaluation failed."
            if not has_any_speech
            else "Fallback text-only scoring applied; live video analysis could not complete.",
            "Ensure microphone permissions are active and provide detailed, structured technical answers.",
            "Review the expected ideal answers for each question to identify missing concepts.",
        ],
        "communication": {
            "score": comm_score,
            "overallFeedback": (
                "No substantive spoken responses were detected in this session."
                if not has_any_speech
                else "Spoken transcripts were captured, but multimodal AI delivery scoring was unavailable."
            ),
            "supportingQuotes": [],
            "strengths": [],
            "improvementAreas": [
                "Provide complete, technically specific verbal answers to every question",
                "Explain architecture, trade-offs, and failure modes explicitly",
            ],
        },
    }


async def _evaluate_transcripts_with_gemini_text(
    job_description: str,
    questions: List[str],
    transcripts: List[str],
    durations: Optional[List[float]] = None,
    parsed_resume: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Secondary Gemini text-only evaluation if video upload/Files API fails,
    still applying the exact strict grading rubric to the captured STT transcripts.
    """
    client = get_gemini_client()
    if not client:
        return None

    prompt = build_analysis_prompt(
        job_description, questions, transcripts=transcripts, parsed_resume=parsed_resume
    )
    prompt += "\nNote: Video stream is unavailable; evaluate strictly based on the [Captured Browser STT Transcript] for each question. Do NOT invent answers where transcript is empty.\n"

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.1,
    )

    for m in ["gemini-2.5-flash", "gemini-2.5-pro", ANALYSIS_MODEL, "gemini-3.5-flash", "gemini-3.1-flash-lite"]:
        if not m:
            continue
        try:
            response = client.models.generate_content(model=m, contents=prompt, config=config)
            cleaned = clean_json_response(response.text or "{}")
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and "questions" in parsed:
                return _normalize_and_enforce_rubric(parsed, questions, durations=durations)
        except Exception as err:
            logger.warning(f"Text-only Gemini evaluation fallback failed on '{m}': {err}")
    return None


async def download_to_temp_file(url: str) -> str:
    """Download video from URL to a temporary local file."""
    temp_file = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    temp_path = temp_file.name
    temp_file.close()

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            with open(temp_path, "wb") as f:
                f.write(response.content)
        return temp_path
    except Exception as e:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise RuntimeError(f"Failed to download video from {url}: {e}")


async def analyze_video(
    video_source: Union[str, Any],
    job_description: str,
    questions: List[str],
    mime_type: str = "video/mp4",
    transcripts: Optional[List[str]] = None,
    durations: Optional[List[float]] = None,
    parsed_resume: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Analyze interview video (and optional STT transcripts) using the Gemini Files API
    with a strict senior-interviewer grading rubric.
    """
    if not questions or not isinstance(questions, list):
        logger.error("No valid questions provided for video analysis")
        raise HTTPException(
            status_code=400, detail="Questions must be a non-empty list of strings"
        )

    temp_path: Optional[str] = None
    uploaded_gemini_file = None
    start_time = time.time()

    try:
        # 1. Resolve local video file path
        if isinstance(video_source, str):
            if video_source.startswith("http://") or video_source.startswith("https://"):
                logger.info(f"Downloading video from URL for Gemini Files API: {video_source}")
                temp_path = await download_to_temp_file(video_source)
                local_file_path = temp_path
            elif os.path.exists(video_source):
                local_file_path = video_source
            else:
                raise ValueError(f"Video file path not found: {video_source}")
        else:
            ext = ".webm" if "webm" in (mime_type or "").lower() else ".mp4"
            tf = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
            temp_path = tf.name
            if hasattr(video_source, "read"):
                content = video_source.read()
                if asyncio.iscoroutine(content):
                    content = await content
                tf.write(content)
            elif isinstance(video_source, (bytes, bytearray)):
                tf.write(video_source)
            else:
                tf.close()
                raise ValueError("Unsupported video_source type")
            tf.close()
            local_file_path = temp_path

        # 2. Upload video via Gemini Files API
        client = get_gemini_client()
        if not client:
            raise RuntimeError("Gemini client not initialized (missing GEMINI_API_KEY)")

        logger.info(f"Uploading video ({os.path.getsize(local_file_path)} bytes) to Gemini Files API...")

        upload_config = types.UploadFileConfig(mime_type=mime_type) if mime_type else None
        uploaded_gemini_file = client.files.upload(
            file=local_file_path,
            config=upload_config,
        )
        logger.info(f"Uploaded to Gemini Files API with name: {uploaded_gemini_file.name}")

        # 3. Poll until Gemini finishes processing the video
        poll_attempts = 0
        max_attempts = 60  # up to 2 minutes
        while (
            getattr(uploaded_gemini_file.state, "name", str(uploaded_gemini_file.state)) == "PROCESSING"
            and poll_attempts < max_attempts
        ):
            await asyncio.sleep(2)
            uploaded_gemini_file = client.files.get(name=uploaded_gemini_file.name)
            poll_attempts += 1

        state_name = getattr(uploaded_gemini_file.state, "name", str(uploaded_gemini_file.state))
        if state_name == "FAILED":
            error_detail = getattr(uploaded_gemini_file, "error", "Unknown error")
            raise RuntimeError(f"Gemini video processing failed: {error_detail}")

        logger.info(f"Gemini video file processing completed in state: {state_name}")

        # 4. Generate strict multimodal analysis with model cascade (gemini-2.5-flash first)
        prompt = build_analysis_prompt(
            job_description, questions, transcripts=transcripts, parsed_resume=parsed_resume
        )
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        )

        candidate_models = [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            ANALYSIS_MODEL,
            "gemini-3.5-flash",
            "gemini-3.1-flash-lite",
            "gemini-3.7-flash",
            "gemini-3.8-flash",
        ]
        unique_models = []
        for m in candidate_models:
            if m and m not in unique_models:
                unique_models.append(m)

        result = None
        last_error = None
        for m in unique_models:
            try:
                logger.info(f"Analyzing video with Gemini model: '{m}'")
                response = client.models.generate_content(
                    model=m,
                    contents=[uploaded_gemini_file, prompt],
                    config=config,
                )
                raw_text = response.text or "{}"
                cleaned = clean_json_response(raw_text)
                parsed = json.loads(cleaned)
                if isinstance(parsed, dict) and "questions" in parsed and "overall_score" in parsed:
                    result = _normalize_and_enforce_rubric(parsed, questions, durations=durations)
                    logger.info(
                        f"Strict video analysis completed with '{m}' | overall_score={result['overall_score']}%"
                    )
                    break
            except Exception as model_err:
                logger.warning(f"Video analysis model '{m}' encountered error: {model_err}")
                last_error = model_err
                await asyncio.sleep(0.5)

        if not result:
            # Inline multimodal fallback for files < 18 MB if Files API reference failed
            if local_file_path and os.path.exists(local_file_path) and os.path.getsize(local_file_path) < 18 * 1024 * 1024:
                try:
                    with open(local_file_path, "rb") as vf:
                        media_bytes = vf.read()
                    inline_part = types.Part.from_bytes(
                        data=media_bytes,
                        mime_type=mime_type or "video/webm",
                    )
                    logger.info("Attempting inline multimodal audio/video evaluation with gemini-2.5-flash...")
                    resp = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=[inline_part, prompt],
                        config=config,
                    )
                    parsed = json.loads(clean_json_response(resp.text or "{}"))
                    if isinstance(parsed, dict) and "questions" in parsed:
                        result = _normalize_and_enforce_rubric(parsed, questions, durations=durations)
                except Exception as inline_err:
                    logger.warning(f"Inline multimodal fallback failed: {inline_err}")

        if not result:
            raise ValueError(f"Model response missing required analysis keys: {last_error}")

        total_duration = time.time() - start_time
        logger.info(f"Video analysis completed in {total_duration:.2f}s")
        return result

    except Exception as e:
        logger.warning(
            f"Gemini video analysis encountered an issue ({e}). "
            f"Attempting strict text-transcript evaluation before offline fallback."
        )
        if transcripts and any(t and t.strip() for t in transcripts):
            text_eval = await _evaluate_transcripts_with_gemini_text(
                job_description=job_description,
                questions=questions,
                transcripts=transcripts,
                durations=durations,
                parsed_resume=parsed_resume,
            )
            if text_eval:
                return text_eval

        return generate_fallback_analytics(
            job_description=job_description,
            questions=questions,
            parsed_resume=parsed_resume,
            total_duration_seconds=0.0,
            transcripts=transcripts,
            durations=durations,
        )
    finally:
        # Clean up Gemini Files API resource
        if uploaded_gemini_file is not None:
            try:
                client = get_gemini_client()
                if client:
                    client.files.delete(name=uploaded_gemini_file.name)
                    logger.info(f"Cleaned up temporary Gemini file: {uploaded_gemini_file.name}")
            except Exception as cleanup_err:
                logger.warning(f"Failed to delete Gemini temporary file: {cleanup_err}")

        # Clean up local temporary file if created
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception as e:
                logger.warning(f"Failed to delete temporary local file {temp_path}: {e}")
