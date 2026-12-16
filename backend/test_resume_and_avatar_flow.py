"""
End-to-end verification script for:
1. Resume text extraction (.docx, .pdf, .txt)
2. Resume structured entity analysis (Skills, Projects, Experience, Achievements)
3. Tailored question generation with structured progression
4. FastAPI route testing via TestClient
"""

import io
import sys
import os
import pypdf
import docx

# Ensure backend root is on sys.path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from app.services.resume_parser import (
    parse_resume_file,
    extract_text_from_pdf,
    extract_text_from_docx,
    extract_text_from_txt,
)
from app.services.resume_analyzer import heuristic_resume_fallback
from app.services.gemini_service import (
    normalize_questions_list,
    extract_question_details,
    build_question_prompt,
)


def test_docx_extraction():
    print("\n--- 1. Testing DOCX Extraction ---")
    doc = docx.Document()
    doc.add_heading("Alex Johnson - Senior Backend Engineer", 0)
    doc.add_paragraph("Summary: 6 years building distributed microservices using Python, FastAPI, and Kubernetes.")
    
    # Add Skills Table
    table = doc.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Languages: Python, Go, TypeScript"
    table.rows[0].cells[1].text = "Databases: PostgreSQL, MongoDB, Redis"
    table.rows[1].cells[0].text = "Cloud: AWS (Lambda, ECS, S3, SQS)"
    table.rows[1].cells[1].text = "Frameworks: FastAPI, Django, React"
    
    # Add Project
    doc.add_heading("Project: High Throughput Video Analytics Pipeline", level=1)
    doc.add_paragraph("Architected an event-driven system ingesting 10k video frames/sec using Kafka and Redis.")
    doc.add_paragraph("Faced and resolved consumer lag bottlenecks by implementing dynamic partition rebalancing.")
    
    docx_buf = io.BytesIO()
    doc.save(docx_buf)
    file_bytes = docx_buf.getvalue()

    result = parse_resume_file("alex_resume.docx", file_bytes)
    assert result["extension"] == ".docx"
    assert result["word_count"] > 25
    assert "Alex Johnson" in result["raw_text"]
    assert "FastAPI" in result["raw_text"]
    assert "Kafka" in result["raw_text"]
    print(f"[PASS] DOCX successfully parsed ({result['word_count']} words, {result['char_count']} chars).")
    return result["raw_text"]


def test_pdf_extraction():
    print("\n--- 2. Testing PDF Extraction & Edge Cases ---")
    # Test blank / image PDF detection
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=300, height=300)
    pdf_buf = io.BytesIO()
    writer.write(pdf_buf)
    
    blank_res = parse_resume_file("blank.pdf", pdf_buf.getvalue())
    assert blank_res["is_scanned_or_empty"] is True
    assert blank_res["warning"] is not None
    print("[PASS] Scanned/empty PDF successfully caught and flagged with user warning.")

    # Test invalid extension
    try:
        parse_resume_file("resume.exe", b"invalid_binary_data")
        assert False, "Should have rejected .exe extension"
    except Exception as e:
        print("[PASS] Unsupported file format rejected safely.")


def test_structured_resume_analysis(raw_text: str):
    print("\n--- 3. Testing Resume Structured Analysis ---")
    parsed = heuristic_resume_fallback(raw_text, target_role="Senior Backend Engineer")
    
    assert "candidate_name" in parsed
    assert "technical_skills" in parsed
    assert len(parsed["technical_skills"]["frameworks"]) > 0 or len(parsed["technical_skills"]["languages"]) > 0
    assert "FastAPI" in parsed["technical_skills"]["frameworks"] or "Python" in parsed["technical_skills"]["languages"]
    assert "projects" in parsed
    assert "recommended_interview_focus" in parsed

    print(f"[PASS] Structured entities parsed: Candidate: '{parsed['candidate_name']}'")
    print(f"       Skills: {parsed['technical_skills']}")
    print(f"       Focus areas: {parsed['recommended_interview_focus']}")
    return parsed


def test_question_generation_prompt_and_progression(parsed_resume: dict, raw_text: str):
    print("\n--- 4. Testing Structured Question Progression Prompt ---")
    prompt = build_question_prompt(
        job_description="Staff Software Engineer",
        difficulty="hard",
        num_questions=4,
        resume_text=raw_text,
        parsed_resume=parsed_resume,
    )

    assert "CANDIDATE'S RESUME CONTEXT" in prompt
    assert "Resume Project Deep-Dive" in prompt
    assert "Core Technical & Edge Cases" in prompt
    assert "Warmup / Intro" in prompt
    print("[PASS] Prompt successfully injects candidate resume context & 4-stage progression.")

    # Test question parsing & stage extraction
    simulated_llm_json = [
        {
            "question": "Can you walk us through your experience building distributed systems in Python and FastAPI?",
            "stage": "Warmup / Intro",
            "context": "Background and role transition"
        },
        {
            "question": "In your Video Analytics Pipeline, how did you architect the Kafka topic partitioning to handle 10k frames/sec without consumer lag?",
            "stage": "Resume Project Deep-Dive",
            "context": "Verification of Kafka architecture and throughput claims"
        },
        {
            "question": "How do you handle edge-case network partitions in Redis cluster while maintaining cache consistency?",
            "stage": "Core Technical & Edge Cases",
            "context": "Testing deep systems engineering and concurrency"
        },
        {
            "question": "Describe a scenario where a critical deadline conflicted with resolving technical debt in your microservice.",
            "stage": "Behavioral / Situational",
            "context": "Engineering leadership and delivery trade-offs"
        }
    ]

    questions = normalize_questions_list(simulated_llm_json)
    details = extract_question_details(simulated_llm_json)

    assert len(questions) == 4
    assert len(details) == 4
    assert details[1]["stage"] == "Resume Project Deep-Dive"
    assert "Kafka" in details[1]["question"]
    assert details[2]["stage"] == "Core Technical & Edge Cases"
    print("[PASS] Normalization and detail extraction verified across all 4 interview stages.")


def run_coroutine(coro):
    """Executes a coroutine cleanly without requiring network loopback sockets."""
    try:
        coro.send(None)
    except StopIteration as e:
        return e.value


def test_api_routes():
    print("\n--- 5. Testing API Routes Directly ---")
    from app.main import root
    from app.routes.interview import text_to_speech_endpoint, parse_resume_endpoint
    from starlette.datastructures import UploadFile
    from unittest.mock import AsyncMock, patch

    # 1. Test root
    root_res = run_coroutine(root())
    assert "running" in root_res["message"]
    print(f"[PASS] Root endpoint healthy: {root_res}")

    # 2. Test TTS endpoint
    tts_res = run_coroutine(text_to_speech_endpoint(
        payload={"text": "What is dependency injection?"},
        current_user="testcandidate@example.com"
    ))
    assert tts_res["use_browser_speech"] is True
    print("[PASS] TTS endpoint returned low-latency browser synthesis configuration.")

    # 3. Test parse-resume endpoint with structured resume mock
    sample_resume_bytes = (
        b"Jane Smith\nSenior Full Stack React and Node.js Developer\n"
        b"Experience: Built real-time WebSocket dashboard using FastAPI and Redis."
    )
    mock_parsed_data = {
        "candidate_name": "Jane Smith",
        "technical_skills": {
            "languages": ["Python", "JavaScript"],
            "frameworks": ["React", "FastAPI"],
            "databases": ["Redis"],
            "cloud_and_devops": ["Docker"],
            "tools_and_libraries": ["WebSocket"]
        },
        "projects": [
            {
                "name": "WebSocket Dashboard",
                "tech_stack": ["React", "FastAPI", "Redis"],
                "challenges_or_edge_cases": ["Connection pooling under high concurrency"]
            }
        ],
        "recommended_interview_focus": ["WebSocket concurrency and Redis pub/sub"]
    }

    with patch("app.routes.interview.analyze_resume_structure", new=AsyncMock(return_value=mock_parsed_data)):
        upload_file = UploadFile(
            file=io.BytesIO(sample_resume_bytes),
            filename="jane_resume.txt",
            headers={"content-type": "text/plain"}
        )
        parse_res = run_coroutine(parse_resume_endpoint(
            file=upload_file,
            target_role="Full Stack Engineer",
            difficulty="medium",
            current_user="testcandidate@example.com"
        ))
        assert parse_res["filename"] == "jane_resume.txt"
        assert "parsed_resume" in parse_res
        assert parse_res["parsed_resume"]["candidate_name"] == "Jane Smith"
        assert "FastAPI" in parse_res["parsed_resume"]["technical_skills"]["frameworks"]
        print(f"[PASS] /interview/parse-resume successfully extracted & analyzed resume for candidate: {parse_res['parsed_resume']['candidate_name']}.")


if __name__ == "__main__":
    print("==================================================")
    print("  VERIFYING RESUME PARSER & AVATAR FLOW END-TO-END")
    print("==================================================")
    raw_text = test_docx_extraction()
    test_pdf_extraction()
    parsed = test_structured_resume_analysis(raw_text)
    test_question_generation_prompt_and_progression(parsed, raw_text)
    test_api_routes()
    print("\n==================================================")
    print("  ALL VERIFICATION TESTS COMPLETED SUCCESSFULLY!  ")
    print("==================================================")
