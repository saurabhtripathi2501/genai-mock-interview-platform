from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class InterviewRequest(BaseModel):
    job_description: str
    difficulty: str = Field(..., pattern="^(easy|medium|hard)$")
    num_questions: int = Field(..., ge=1, le=10)
    resume_text: Optional[str] = None
    parsed_resume: Optional[Dict[str, Any]] = None

class ResumeParseResponse(BaseModel):
    filename: str
    extension: str
    char_count: int
    word_count: int
    is_scanned_or_empty: bool
    warning: Optional[str] = None
    raw_text: str
    parsed_resume: Dict[str, Any]

class InterviewSession(BaseModel):
    user_id: str
    job_description: str
    difficulty: str
    num_questions: int
    questions: List[str]
    question_details: Optional[List[Dict[str, Any]]] = None
    resume_text: Optional[str] = None
    parsed_resume: Optional[Dict[str, Any]] = None
    video_url: Optional[str] = None
    video_key: Optional[str] = None
    analytics: Optional[dict] = None
