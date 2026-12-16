import os
import json
import asyncio
import shutil
import tempfile
from typing import Optional, Dict, Any, List
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Body
from app.models.interview import InterviewRequest, InterviewSession
from app.utils.auth import get_current_user
from app.services.gemini_service import generate_questions
from app.services.resume_parser import parse_resume_file
from app.services.resume_analyzer import analyze_resume_structure
from app.services.storage_service import (
    upload_video_file,
    generate_presigned_playback_url,
    extract_key_from_url,
)
from app.services.gemini_analyzer import analyze_video
from app.services.gemini_tts import synthesize_speech_gemini
from app.utils.logger import logger
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

router = APIRouter()
from app.database import db


@router.post("/parse-resume")
async def parse_resume_endpoint(
    file: UploadFile = File(...),
    target_role: Optional[str] = Form(None),
    difficulty: Optional[str] = Form("medium"),
    current_user: str = Depends(get_current_user),
):
    """
    Extract text from uploaded resume (.pdf, .docx, .txt) and analyze key entities
    (skills, projects, work experience, achievements) using Gemini LLM.
    """
    try:
        filename = file.filename or "resume.pdf"
        if hasattr(file, "file") and hasattr(file.file, "read"):
            file_bytes = file.file.read()
        elif hasattr(file, "read"):
            res = file.read()
            file_bytes = await res if asyncio.iscoroutine(res) else res
        else:
            file_bytes = b""
        
        # 1. Extract raw text with robust fallback engine
        extraction_result = parse_resume_file(filename=filename, file_bytes=file_bytes)
        raw_text = extraction_result.get("raw_text", "")
        
        # 2. Extract structured entities with Gemini / heuristic fallback
        parsed_structure = await analyze_resume_structure(
            raw_text=raw_text,
            target_role=target_role,
            difficulty=difficulty,
        )

        logger.info(
            f"Successfully parsed and analyzed resume '{filename}' for user: {current_user}"
        )
        return {
            "filename": filename,
            "extension": extraction_result.get("extension"),
            "char_count": extraction_result.get("char_count"),
            "word_count": extraction_result.get("word_count"),
            "is_scanned_or_empty": extraction_result.get("is_scanned_or_empty"),
            "warning": extraction_result.get("warning"),
            "raw_text": raw_text,
            "parsed_resume": parsed_structure,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error parsing resume: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to process resume: {str(e)}")


@router.post("/generate-questions")
async def generate_questions_endpoint(
    request: InterviewRequest, current_user: str = Depends(get_current_user)
):
    """
    Generate questions dynamically tailored to the candidate's resume and target role.
    """
    try:
        questions, question_details = await generate_questions(
            job_description=request.job_description,
            difficulty=request.difficulty,
            num_questions=request.num_questions,
            resume_text=request.resume_text,
            parsed_resume=request.parsed_resume,
            return_details=True,
        )

        session = InterviewSession(
            user_id=current_user,
            job_description=request.job_description,
            difficulty=request.difficulty,
            num_questions=request.num_questions,
            questions=questions,
            question_details=question_details,
            resume_text=request.resume_text,
            parsed_resume=request.parsed_resume,
        )
        result = db.sessions.insert_one(session.dict())
        session_id = str(result.inserted_id)
        logger.info(
            f"Interview session created for user: {current_user}, session_id: {session_id}, tailored: {bool(request.parsed_resume)}"
        )
        return {
            "questions": questions,
            "question_details": question_details,
            "session_id": session_id,
            "parsed_resume": request.parsed_resume,
        }
    except Exception as e:
        logger.error(f"Generate questions error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to generate questions: {str(e)}")


@router.post("/text-to-speech")
async def text_to_speech_endpoint(
    payload: Dict[str, Any] = Body(...),
):
    """
    Synthesize interview questions using Google Gemini API TTS
    exclusively with the 'Sulafat' voice (warm, calm, middle-pitched professional interviewer).
    """
    text = payload.get("text", "")
    if not text:
        raise HTTPException(status_code=400, detail="Text parameter is required.")

    logger.info(f"[TTS ENDPOINT INCOMING] Received raw payload text ({len(text)} chars): {repr(text)}")
    voice = "Sulafat"

    try:
        result = await synthesize_speech_gemini(text=text, voice_name=voice)
        return result
    except Exception as e:
        logger.warning(f"Error in TTS endpoint: {e}")
        return {
            "success": False,
            "use_browser_speech": True,
            "voice": "Sulafat",
            "message": "Fallback to client audio renderer.",
        }


@router.post("/upload-video")
async def upload_video_endpoint(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    transcripts: Optional[str] = Form(None),
    question_durations: Optional[str] = Form(None),
    current_user: str = Depends(get_current_user),
):
    temp_video_path = None
    try:
        # Save uploaded video to a temporary local file
        suffix = os.path.splitext(file.filename or "")[1] or ".mp4"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            temp_video_path = tf.name
            shutil.copyfileobj(file.file, tf)

        # 1. Upload to Cloudflare R2 / S3 / Local storage
        with open(temp_video_path, "rb") as vf:
            presigned_url, video_key = await upload_video_file(
                file_obj=vf,
                user_id=current_user,
                content_type=file.content_type or "video/mp4",
            )

        # 2. Locate interview session
        session = None
        if session_id:
            try:
                session = db.sessions.find_one(
                    {"_id": ObjectId(session_id), "user_id": current_user}
                )
            except Exception:
                session = db.sessions.find_one(
                    {"session_id": session_id, "user_id": current_user}
                )

        if not session:
            # Fallback to the latest session for user
            session = db.sessions.find_one(
                {"user_id": current_user, "video_url": None}, sort=[("_id", -1)]
            ) or db.sessions.find_one(
                {"user_id": current_user}, sort=[("_id", -1)]
            )

        if not session:
            raise HTTPException(
                status_code=400, detail="No pending interview session found"
            )

        # Immediately persist video_url and video_key to ensure storage is never lost
        db.sessions.update_one(
            {"_id": session["_id"]},
            {
                "$set": {
                    "video_url": presigned_url,
                    "video_key": video_key,
                }
            },
        )

        questions = session.get("questions", [])
        job_description = session.get("job_description", "Unknown Role")

        if not questions:
            questions = ["Describe your background and core technical strengths."]

        parsed_transcripts: Optional[List[str]] = None
        if transcripts:
            try:
                loaded_t = json.loads(transcripts)
                if isinstance(loaded_t, list):
                    parsed_transcripts = [str(item or "").strip() for item in loaded_t]
            except Exception as parse_err:
                logger.warning(f"Failed to parse transcripts JSON: {parse_err}")

        parsed_durations: Optional[List[float]] = None
        if question_durations:
            try:
                loaded_d = json.loads(question_durations)
                if isinstance(loaded_d, list):
                    parsed_durations = [float(item or 0.0) for item in loaded_d]
            except Exception as dur_err:
                logger.warning(f"Failed to parse question_durations JSON: {dur_err}")

        logger.info(
            f"[EVALUATION INPUT] session_id={str(session['_id'])}, questions={len(questions)}, "
            f"stt_transcripts={parsed_transcripts}"
        )

        # 3. Analyze video (and STT transcripts) with Gemini Multimodal Files API + strict fallback
        try:
            analytics = await analyze_video(
                video_source=temp_video_path,
                job_description=job_description,
                questions=questions,
                mime_type=file.content_type or "video/webm",
                transcripts=parsed_transcripts,
                durations=parsed_durations,
                parsed_resume=session.get("parsed_resume"),
            )
        except Exception as e:
            logger.warning(f"Video analysis fallback engaged: {e}")
            from app.services.gemini_analyzer import generate_fallback_analytics
            analytics = generate_fallback_analytics(
                job_description=job_description,
                questions=questions,
                parsed_resume=session.get("parsed_resume"),
                transcripts=parsed_transcripts,
                durations=parsed_durations,
            )

        # 4. Save analytics in session
        db.sessions.update_one(
            {"_id": session["_id"]},
            {
                "$set": {
                    "video_url": presigned_url,
                    "video_key": video_key,
                    "analytics": analytics,
                }
            },
        )

        logger.info(
            f"Video uploaded and analyzed for user: {current_user}, session_id: {str(session['_id'])}, overall_score: {analytics.get('overall_score')}%"
        )
        return {
            "video_url": presigned_url,
            "video_key": video_key,
            "analytics": analytics,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload video error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to upload video: {str(e)}")
    finally:
        # Clean up local temporary file
        if temp_video_path and os.path.exists(temp_video_path):
            try:
                os.remove(temp_video_path)
            except Exception as e:
                logger.warning(f"Failed to remove temp video {temp_video_path}: {e}")


@router.get("/dashboard")
async def get_dashboard(current_user: str = Depends(get_current_user)):
    try:
        sessions = list(db.sessions.find({"user_id": current_user}))
        if not sessions:
            logger.info(f"No sessions found for user: {current_user}")
            return {"sessions": [], "message": "No interview sessions found"}

        from app.services.gemini_analyzer import generate_fallback_analytics
        from datetime import datetime

        formatted_sessions = []
        for session in sessions:
            # Generate a fresh presigned playback URL on each dashboard fetch
            video_key = session.get("video_key")
            stored_video_url = session.get("video_url")

            if video_key:
                active_video_url = generate_presigned_playback_url(video_key)
            elif stored_video_url:
                extracted_key = extract_key_from_url(stored_video_url)
                if extracted_key and not extracted_key.startswith("http"):
                    active_video_url = generate_presigned_playback_url(extracted_key)
                else:
                    active_video_url = stored_video_url
            else:
                active_video_url = None

            # Retrieve or automatically backfill analytics so no session shows "No data" or 0%
            analytics = session.get("analytics")
            if not analytics or not isinstance(analytics, dict) or not analytics.get("questions"):
                questions = session.get("questions", [])
                if not questions:
                    questions = ["Describe your professional background and core technical strengths."]
                analytics = generate_fallback_analytics(
                    job_description=session.get("job_description", "Software Engineer"),
                    questions=questions,
                    parsed_resume=session.get("parsed_resume"),
                )
                try:
                    db.sessions.update_one(
                        {"_id": session["_id"]},
                        {"$set": {"analytics": analytics}}
                    )
                except Exception as save_err:
                    logger.warning(f"Failed to persist backfilled analytics: {save_err}")

            oid = session.get("_id")
            if hasattr(oid, "generation_time"):
                created_at = oid.generation_time.isoformat()
            elif session.get("created_at"):
                created_at = str(session.get("created_at"))
            else:
                created_at = datetime.utcnow().isoformat()

            formatted_session = {
                "session_id": str(session["_id"]),
                "job_description": session.get("job_description", "Unknown Role"),
                "difficulty": session.get("difficulty", "Unknown"),
                "num_questions": session.get("num_questions", len(session.get("questions", []))),
                "questions": session.get("questions", []),
                "question_details": session.get("question_details", []),
                "parsed_resume": session.get("parsed_resume"),
                "video_url": active_video_url,
                "video_key": video_key,
                "analytics": analytics,
                "created_at": created_at,
            }
            formatted_sessions.append(formatted_session)

        logger.info(
            f"Dashboard data retrieved for user: {current_user}, sessions: {len(formatted_sessions)}"
        )
        return {"sessions": formatted_sessions}
    except Exception as e:
        logger.error(f"Dashboard error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve dashboard data")
