import asyncio
import json
import os
import re
from typing import List, Dict, Any, Optional, Tuple, Union
from fastapi import HTTPException
from app.utils.logger import logger
from google import genai
from google.genai import types
from dotenv import load_dotenv, find_dotenv

backend_env = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")
if os.path.exists(backend_env):
    load_dotenv(backend_env)
else:
    load_dotenv(find_dotenv())

# Prioritized list of active models: gemini-2.5-flash and 3.x models
DEFAULT_MODELS_POOL = [
    "gemini-2.5-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
]

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

_client: Optional[genai.Client] = None

def get_gemini_client() -> Optional[genai.Client]:
    """Initialize and return the Google GenAI client lazily."""
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            logger.warning("GEMINI_API_KEY environment variable is not set. Gemini API calls will be skipped.")
            return None
        try:
            # HttpOptions.timeout is in milliseconds (90000 ms = 90 seconds)
            _client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=90000),
            )
        except Exception as e:
            logger.error(f"Failed to initialize GenAI client: {e}")
            return None
    return _client


def clean_role_title(job_description: str, parsed_resume: Optional[Dict[str, Any]] = None) -> str:
    """Return a clean, concise role title instead of a verbose resume summary string."""
    jd = (job_description or "").strip()
    is_summary_like = (
        not jd
        or len(jd) > 65
        or "demonstrated skills" in jd.lower()
        or "candidate with" in jd.lower()
        or jd.count(",") >= 2
    )
    if is_summary_like and parsed_resume and isinstance(parsed_resume, dict):
        tr = (parsed_resume.get("target_role") or "").strip()
        if tr and len(tr) <= 65:
            return tr
        return "Full-Stack Software Engineer"
    return jd or "Software Engineer"


def generate_fallback_questions(
    job_description: str,
    difficulty: str,
    num_questions: int,
    parsed_resume: Optional[Dict[str, Any]] = None,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    """
    Fallback deterministic question generator adhering to the 4-stage progression
    when Gemini API is offline or unreachable.
    """
    role_title = clean_role_title(job_description, parsed_resume)
    skills = []
    projects = []
    if parsed_resume:
        for sk_list in parsed_resume.get("technical_skills", {}).values():
            if isinstance(sk_list, list):
                skills.extend(sk_list)
        projects = parsed_resume.get("projects", [])

    primary_skill = skills[0] if skills else "core system architecture"
    secondary_skill = skills[1] if len(skills) > 1 else "database transactions"
    proj_name = projects[0].get("name", "Key Project") if projects else "your recent production system"

    stage_pool = [
        {
            "stage": "Warmup / Intro",
            "question": f"Can you walk me through your engineering background and how your experience aligns with a {role_title} role?",
            "context": "Candidate background and role alignment",
        },
        {
            "stage": "Resume Project Deep-Dive",
            "question": f"In {proj_name}, how did you design the architecture using {primary_skill}, and what technical trade-offs did you make?",
            "context": "Verification of stated project architecture and frameworks",
        },
        {
            "stage": "Core Technical & Edge Cases",
            "question": f"When scaling {secondary_skill} under concurrent load at {difficulty} level, how do you handle race conditions and failure recovery?",
            "context": "In-depth technical verification and edge-case handling",
        },
        {
            "stage": "Behavioral / Situational",
            "question": "Tell me about a challenging technical hurdle or disagreement you encountered during a critical sprint, and how you navigated it.",
            "context": "Engineering collaboration and problem solving",
        },
    ]

    selected_details = stage_pool[:num_questions]
    while len(selected_details) < num_questions:
        idx = len(selected_details) + 1
        selected_details.append({
            "stage": "Core Technical & Edge Cases",
            "question": f"Explain your approach to monitoring, profiling, and mitigating latency bottlenecks in a distributed {role_title} service.",
            "context": "System observability and optimization",
        })

    questions = [item["question"] for item in selected_details]
    return questions, selected_details


def clean_json_response(raw_text: str) -> str:
    """Clean markdown code fences from LLM responses."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def normalize_questions_list(data) -> List[str]:
    """Ensure returned questions are a list of non-empty strings."""
    if isinstance(data, dict):
        for key in ["questions", "interview_questions", "items", "data"]:
            if key in data and isinstance(data[key], list):
                data = data[key]
                break

    if not isinstance(data, list):
        raise ValueError(f"Expected a list of questions, got {type(data).__name__}")

    questions: List[str] = []
    for item in data:
        if isinstance(item, str):
            q_str = item.strip()
            if q_str:
                questions.append(q_str)
        elif isinstance(item, dict):
            val = item.get("question") or item.get("text") or item.get("question_text")
            if not val and len(item.values()) > 0:
                val = list(item.values())[0]
            if val and isinstance(val, str):
                questions.append(val.strip())
        else:
            q_str = str(item).strip()
            if q_str:
                questions.append(q_str)

    if not questions:
        raise ValueError("No questions could be extracted from the model response.")
    return questions


def extract_question_details(data) -> List[Dict[str, Any]]:
    """Extract detailed objects with question, stage, and context."""
    if isinstance(data, dict):
        for key in ["questions", "interview_questions", "items", "data"]:
            if key in data and isinstance(data[key], list):
                data = data[key]
                break

    if not isinstance(data, list):
        data = []

    stage_defaults = [
        "Warmup / Intro",
        "Resume Project Deep-Dive",
        "Core Technical & Edge Cases",
        "Behavioral / Situational",
    ]

    details: List[Dict[str, Any]] = []
    for idx, item in enumerate(data):
        default_stage = stage_defaults[min(idx, len(stage_defaults) - 1)]
        if isinstance(item, str):
            q_str = item.strip()
            if q_str:
                details.append({
                    "question": q_str,
                    "stage": default_stage,
                    "context": "General assessment",
                })
        elif isinstance(item, dict):
            val = item.get("question") or item.get("text") or item.get("question_text")
            if not val and len(item.values()) > 0:
                val = list(item.values())[0]
            if val and isinstance(val, str):
                details.append({
                    "question": val.strip(),
                    "stage": item.get("stage") or default_stage,
                    "context": item.get("context") or "Resume-tailored assessment",
                })
        else:
            q_str = str(item).strip()
            if q_str:
                details.append({
                    "question": q_str,
                    "stage": default_stage,
                    "context": "General assessment",
                })
    return details


def build_question_prompt(
    job_description: str,
    difficulty: str,
    num_questions: int,
    resume_text: Optional[str] = None,
    parsed_resume: Optional[Dict[str, Any]] = None,
) -> str:
    """Build structured question generation prompt incorporating resume context and structured progression."""
    has_resume = bool(resume_text or (parsed_resume and parsed_resume.get("technical_skills")))

    if has_resume:
        resume_summary_lines = []
        if parsed_resume:
            skills = parsed_resume.get("technical_skills", {})
            if isinstance(skills, dict):
                all_skills = []
                for cat, sk_list in skills.items():
                    if isinstance(sk_list, list) and sk_list:
                        all_skills.extend(sk_list)
                if all_skills:
                    resume_summary_lines.append(f"- Identified Skills: {', '.join(all_skills[:12])}")
            
            projects = parsed_resume.get("projects", [])
            if isinstance(projects, list) and projects:
                for p in projects[:3]:
                    if isinstance(p, dict):
                        p_name = p.get("name", "Project")
                        p_tech = ", ".join(p.get("tech_stack", [])) if isinstance(p.get("tech_stack"), list) else ""
                        p_arch = p.get("architecture", "")
                        p_challenges = ", ".join(p.get("challenges_or_edge_cases", [])) if isinstance(p.get("challenges_or_edge_cases"), list) else ""
                        resume_summary_lines.append(f"- Project '{p_name}': Tech [{p_tech}], Arch: {p_arch}, Challenges: {p_challenges}")

            focus_areas = parsed_resume.get("recommended_interview_focus", [])
            if isinstance(focus_areas, list) and focus_areas:
                resume_summary_lines.append(f"- Recommended Drill Areas: {'; '.join(focus_areas[:3])}")

        resume_summary_block = "\n".join(resume_summary_lines)
        raw_snippet = (resume_text or "")[:4000]

        return f"""You are an expert technical interviewer conducting a structured mock interview.
Target Role: {job_description}
Difficulty Level: {difficulty}
Number of Questions: {num_questions}

CANDIDATE'S RESUME CONTEXT:
\"\"\"
{resume_summary_block}

Raw Excerpt:
{raw_snippet}
\"\"\"

INSTRUCTIONS:
1. Dynamically tailor questions based on the candidate's actual resume against the target role.
2. Structure the {num_questions} questions across a strict interview progression:
   - Stage 1: 'Warmup / Intro' - Overview of their relevant experience and transition into this role.
   - Stage 2: 'Resume Project Deep-Dive' - Deep-dive technical questions targeting the EXACT projects, architecture, and frameworks claimed on their resume.
   - Stage 3: 'Core Technical & Edge Cases' - Scenario-based and edge-case questions testing whether they truly built what they claimed (concurrency, bottlenecks, data integrity, failure modes).
   - Stage 4: 'Behavioral / Wrap-up' - Situational questions evaluating project conflict resolution, trade-offs, or leadership.

3. Return ONLY a valid JSON array of objects with 'question', 'stage', and 'context' keys:
[
  {{
    "question": "In your [Project Name] project, you utilized [Tech/Framework]. How did you structure the architecture and handle [specific challenge/edge case]?",
    "stage": "Resume Project Deep-Dive",
    "context": "Testing project architecture and claim verification"
  }},
  {{
    "question": "When scaling [Technology] under high concurrent load, how do you handle race conditions and database connection pooling?",
    "stage": "Core Technical & Edge Cases",
    "context": "Testing technical depth on stated skills"
  }}
]
"""
    else:
        return f"""You are an expert technical interviewer conducting a structured mock interview.
Target Role: {job_description}
Difficulty Level: {difficulty}
Number of Questions: {num_questions}

INSTRUCTIONS:
1. Generate an appropriate mix of role-specific technical skills, system design/architecture, and behavioral/situational questions.
2. Structure the questions in a logical progression: Warmup -> Core Technical -> System Edge Cases -> Behavioral.
3. Return ONLY a valid JSON array of objects with 'question', 'stage', and 'context' keys:
[
  {{
    "question": "Can you walk me through your background and the most complex system you have engineered?",
    "stage": "Warmup / Intro",
    "context": "Candidate background and communication"
  }},
  {{
    "question": "How would you design a scalable service to handle high read/write throughput in a {job_description} environment?",
    "stage": "Core Technical & Edge Cases",
    "context": "System design and edge-case evaluation"
  }}
]
"""


async def generate_questions(
    job_description: str,
    difficulty: str,
    num_questions: int,
    model_name: Optional[str] = None,
    resume_text: Optional[str] = None,
    parsed_resume: Optional[Dict[str, Any]] = None,
    return_details: bool = False,
) -> Union[List[str], Tuple[List[str], List[Dict[str, Any]]]]:
    """
    Generate interview questions with structured JSON output, resume tailoring,
    and cascading model fallback to prevent 503 UNAVAILABLE / high-demand errors.
    """
    client = get_gemini_client()
    if not client:
        logger.info("GenAI client not available. Generating structured questions via fallback generator.")
        fb_q, fb_det = generate_fallback_questions(
            job_description=job_description,
            difficulty=difficulty,
            num_questions=num_questions,
            parsed_resume=parsed_resume,
        )
        if return_details:
            return fb_q, fb_det
        return fb_q

    role_title = clean_role_title(job_description, parsed_resume)

    prompt = build_question_prompt(
        job_description=role_title,
        difficulty=difficulty,
        num_questions=num_questions,
        resume_text=resume_text,
        parsed_resume=parsed_resume,
    )

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.7,
        http_options=types.HttpOptions(timeout=15000),
    )

    # Build model candidate list (prefer gemini-2.5-flash first)
    initial_model = model_name or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
    candidate_models = ["gemini-2.5-flash"]
    if initial_model and initial_model not in candidate_models:
        candidate_models.append(initial_model)
    for m in DEFAULT_MODELS_POOL:
        if m not in candidate_models:
            candidate_models.append(m)

    last_error = None
    for model in candidate_models:
        try:
            logger.info(f"Attempting question generation with model: '{model}' (has_resume={bool(resume_text or parsed_resume)})")
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=model,
                    contents=prompt,
                    config=config,
                ),
                timeout=15.0,
            )

            raw_text = response.text or ""
            cleaned = clean_json_response(raw_text)
            parsed_json = json.loads(cleaned)
            questions = normalize_questions_list(parsed_json)
            question_details = extract_question_details(parsed_json)

            logger.info(f"Successfully generated {len(questions)} questions using model '{model}' for role: {job_description}")
            if return_details:
                return questions, question_details
            return questions

        except asyncio.TimeoutError:
            logger.warning(f"Model '{model}' timed out after 8s.")
            break
        except Exception as e:
            err_msg = str(e)
            logger.warning(f"Model '{model}' failed: {err_msg}")
            last_error = e

            if any(net_err in err_msg for net_err in ["getaddrinfo", "Failed to establish", "NameResolutionError", "ConnectError", "NetworkError", "11001"]):
                logger.info("Network/DNS unavailable for LLM call. Stopping candidate loop.")
                break

            if "503" in err_msg or "UNAVAILABLE" in err_msg or "404" in err_msg or "NOT_FOUND" in err_msg:
                logger.info(f"Cascading to next available Gemini model due to capacity/availability on '{model}'...")
                await asyncio.sleep(0.5)
                continue
            else:
                continue

    logger.warning(f"All candidate models exhausted ({last_error}). Falling back to structured progression questions.")
    fb_q, fb_det = generate_fallback_questions(
        job_description=job_description,
        difficulty=difficulty,
        num_questions=num_questions,
        parsed_resume=parsed_resume,
    )
    if return_details:
        return fb_q, fb_det
    return fb_q
