import asyncio
import json
import os
import re
from typing import Dict, Any, Optional
from app.utils.logger import logger
from app.services.gemini_service import (
    get_gemini_client,
    clean_json_response,
    DEFAULT_MODELS_POOL,
    DEFAULT_MODEL,
)
from google.genai import types


def infer_target_role(detected_skills: list, raw_text: str = "", explicit_role: Optional[str] = None) -> str:
    """Infer a clean, concise role title instead of using a verbose resume summary."""
    if explicit_role and len(explicit_role.strip()) <= 60 and "demonstrated skills" not in explicit_role.lower():
        return explicit_role.strip()
    skills_lower = {s.lower() for s in detected_skills}
    has_fe = bool(skills_lower & {"react", "next.js", "html", "css", "tailwind", "angular", "vue"})
    has_be = bool(skills_lower & {"python", "fastapi", "django", "flask", "node.js", "express", "java", "go", "c#", "sql", "postgresql", "mongodb"})
    has_ml = bool(re.search(r"\b(machine learning|deep learning|pytorch|tensorflow|nlp|llm|genai|data science)\b", raw_text, re.IGNORECASE))
    if has_ml:
        return "AI / ML Engineer"
    if has_fe and has_be:
        return "Full-Stack Software Engineer"
    if has_be:
        return "Backend Software Engineer"
    if has_fe:
        return "Frontend Software Engineer"
    return "Software Engineer"


def heuristic_resume_fallback(raw_text: str, target_role: Optional[str] = None) -> Dict[str, Any]:
    """
    Lightweight heuristic fallback parser using regex/text scanning
    if the LLM is temporarily unreachable or rate-limited.
    """
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    name = lines[0] if lines else "Candidate"
    
    # Common skill keywords
    known_skills = [
        "Python", "JavaScript", "TypeScript", "React", "Node.js", "FastAPI", "Django",
        "Flask", "Java", "C++", "C#", "Go", "Rust", "SQL", "PostgreSQL", "MongoDB",
        "Redis", "Docker", "Kubernetes", "AWS", "Azure", "GCP", "GraphQL", "Git",
        "HTML", "CSS", "Tailwind", "Next.js", "Express", "Linux", "CI/CD", "Kafka"
    ]
    detected_skills = [s for s in known_skills if re.search(r"\b" + re.escape(s) + r"\b", raw_text, re.IGNORECASE)]
    clean_role = infer_target_role(detected_skills, raw_text, target_role)

    return {
        "candidate_name": name if len(name.split()) <= 4 else "Candidate",
        "target_role": clean_role,
        "summary": f"Candidate with demonstrated skills in {', '.join(detected_skills[:5]) if detected_skills else 'software development'}.",
        "technical_skills": {
            "languages": [s for s in detected_skills if s in ["Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust", "SQL"]],
            "frameworks": [s for s in detected_skills if s in ["React", "FastAPI", "Django", "Flask", "Node.js", "Express", "Next.js"]],
            "databases": [s for s in detected_skills if s in ["MongoDB", "PostgreSQL", "Redis", "SQL"]],
            "cloud_and_devops": [s for s in detected_skills if s in ["AWS", "Azure", "GCP", "Docker", "Kubernetes", "CI/CD", "Linux"]],
            "tools_and_libraries": [s for s in detected_skills if s in ["Git", "GraphQL", "Kafka", "Tailwind"]],
        },
        "projects": [
            {
                "name": "Featured Project",
                "role": "Developer",
                "tech_stack": detected_skills[:4],
                "architecture": "Full-stack client-server architecture",
                "key_features": ["Core application functionality and business logic"],
                "challenges_or_edge_cases": ["Performance optimization and concurrency handling"],
            }
        ],
        "work_experience": [],
        "achievements": [],
        "recommended_interview_focus": [
            f"Hands-on experience with {s}" for s in detected_skills[:3]
        ] or ["Architecture and technical problem solving"],
    }


async def analyze_resume_structure(
    raw_text: str,
    target_role: Optional[str] = None,
    difficulty: Optional[str] = "medium",
) -> Dict[str, Any]:
    """
    Analyze raw resume text using Gemini LLM to extract structured entities:
    Technical Skills, Projects (architecture, tech stack, challenges),
    Work Experience/Internships, and Achievements.
    """
    if not raw_text or len(raw_text.strip()) < 20:
        return heuristic_resume_fallback(raw_text or "", target_role)

    prompt = f"""You are an elite technical recruiter and system design interviewer.
Analyze the following candidate resume text in the context of a '{target_role or "Software Engineer"}' role (Target difficulty: {difficulty}).

Resume Text:
\"\"\"
{raw_text[:12000]}
\"\"\"

Extract and structure all key candidate entities into strictly valid JSON.
Pay special attention to extracting:
1. 'candidate_name': Name of the candidate.
2. 'target_role': Concise 2-4 word role title matching the candidate's profile (e.g., "Full-Stack Software Engineer", "Backend Engineer", "AI/ML Engineer"). Never include candidate name or a paragraph.
3. 'summary': 2-3 sentence executive summary of background and strengths.
3. 'technical_skills': Categorized into 'languages', 'frameworks', 'databases', 'cloud_and_devops', 'tools_and_libraries'.
4. 'projects': Array of objects, each containing:
   - 'name': Project title
   - 'role': Candidate's role in the project
   - 'tech_stack': Array of frameworks, languages, libraries used
   - 'architecture': Architectural pattern (e.g. Event-driven, Microservices, Monolith, Serverless, RESTful)
   - 'key_features': Key features delivered
   - 'challenges_or_edge_cases': Stated or implied complex technical hurdles, concurrency, scaling, data consistency, or security challenges
5. 'work_experience': Array of objects (company, role, duration, key_contributions, technologies_used).
6. 'achievements': Array of awards, hackathons, publications, or measurable accolades.
7. 'recommended_interview_focus': 3 to 4 specific technical focus areas to challenge and verify if they genuinely built what they claimed.

Return ONLY a valid JSON object matching this schema:
{{
  "candidate_name": "Full Name",
  "summary": "Professional summary...",
  "technical_skills": {{
    "languages": ["Python", "TypeScript"],
    "frameworks": ["React", "FastAPI"],
    "databases": ["PostgreSQL", "Redis"],
    "cloud_and_devops": ["Docker", "AWS"],
    "tools_and_libraries": ["Git", "Kafka"]
  }},
  "projects": [
    {{
      "name": "Project Name",
      "role": "Lead Architect / Developer",
      "tech_stack": ["React", "FastAPI", "MongoDB"],
      "architecture": "Microservices with async message queue",
      "key_features": ["Real-time data synchronization", "JWT authentication"],
      "challenges_or_edge_cases": ["Race conditions during high concurrent traffic", "Presigned S3 upload timeouts"]
    }}
  ],
  "work_experience": [
    {{
      "company": "Company Name",
      "role": "Software Engineer",
      "duration": "2023 - Present",
      "key_contributions": ["Reduced latency by 35%"],
      "technologies_used": ["Python", "FastAPI"]
    }}
  ],
  "achievements": ["First place in National Hackathon"],
  "recommended_interview_focus": [
    "Verify database transaction isolation and indexing choices in Project X",
    "Probe memory management and caching strategies in Python microservice"
  ]
}}
"""

    client = get_gemini_client()
    if not client:
        logger.info("No Gemini client available. Using heuristic resume analysis.")
        return heuristic_resume_fallback(raw_text, target_role)

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.2,
        http_options=types.HttpOptions(timeout=15000),
    )

    candidate_models = [
        "gemini-2.5-flash",
        os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
    ]
    unique_models = []
    for m in candidate_models:
        if m and m not in unique_models:
            unique_models.append(m)

    for model in unique_models:
        try:
            logger.info(f"Analyzing resume entities using Gemini model: '{model}'")
            # Run blocking SDK call in thread with timeout to avoid freezing event loop
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=model,
                    contents=prompt,
                    config=config,
                ),
                timeout=15.0,
            )
            raw_response = response.text or "{}"
            cleaned = clean_json_response(raw_response)
            parsed = json.loads(cleaned)

            if isinstance(parsed, dict) and "technical_skills" in parsed:
                if not parsed.get("target_role") or len(str(parsed.get("target_role"))) > 60:
                    all_sk = [s for v in parsed.get("technical_skills", {}).values() if isinstance(v, list) for s in v]
                    parsed["target_role"] = infer_target_role(all_sk, raw_text, target_role)
                logger.info(f"Successfully extracted structured resume entities using '{model}'")
                return parsed
        except asyncio.TimeoutError:
            logger.warning(f"Resume analysis model '{model}' timed out after 15s.")
            break
        except Exception as e:
            err_msg = str(e)
            logger.warning(f"Resume analysis model '{model}' failed: {err_msg}")
            # If network or DNS resolution failure, break immediately to fallback
            if any(net_err in err_msg for net_err in ["getaddrinfo", "Failed to establish", "NameResolutionError", "ConnectError", "NetworkError", "11001"]):
                logger.info("Network/DNS unavailable for LLM call. Engaging heuristic fallback immediately.")
                break
            await asyncio.sleep(0.5)

    logger.warning("All Gemini models failed for resume analysis. Utilizing heuristic fallback.")
    return heuristic_resume_fallback(raw_text, target_role)
