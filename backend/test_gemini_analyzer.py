"""
Unit tests for Gemini Files API Video Analyzer.
Tests prompt construction, JSON parsing, and analysis structure validation.
"""

import os
import sys
import json
import pytest
from unittest.mock import MagicMock, patch

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from app.services.gemini_analyzer import (
    build_analysis_prompt,
    clean_json_response,
)


def test_build_analysis_prompt():
    """Verify prompt formatting with job description and question list."""
    job_desc = "Senior Backend Engineer"
    questions = [
        "How do you design scalable APIs?",
        "Describe a time you resolved a database deadlock."
    ]
    prompt = build_analysis_prompt(job_desc, questions)

    assert "Senior Backend Engineer" in prompt
    assert "1. How do you design scalable APIs?" in prompt
    assert "2. Describe a time you resolved a database deadlock." in prompt
    assert "overall_score" in prompt
    assert "communication" in prompt
    print("[PASS] test_build_analysis_prompt")


def test_clean_json_response():
    """Verify markdown code fence stripping on mock analysis output."""
    mock_payload = {
        "questions": [
            {
                "question": "How do you design scalable APIs?",
                "answer": "I use caching, rate limiting, and horizontal scaling.",
                "score": 90,
                "body_language": "Good posture and eye contact.",
                "communication": "Fluent and clear.",
                "time_consumed_seconds": 35.0
            }
        ],
        "overall_score": 90,
        "insights": ["Strong architectural insight", "Clear explanations", "Good composure"],
        "communication": {
            "score": 9,
            "overallFeedback": "Excellent communication.",
            "supportingQuotes": [],
            "strengths": ["Articulate"],
            "improvementAreas": []
        }
    }

    markdown_text = f"```json\n{json.dumps(mock_payload)}\n```"
    cleaned = clean_json_response(markdown_text)
    parsed = json.loads(cleaned)

    assert parsed["overall_score"] == 90
    assert len(parsed["questions"]) == 1
    assert parsed["questions"][0]["score"] == 90
    print("[PASS] test_clean_json_response")


if __name__ == "__main__":
    test_build_analysis_prompt()
    test_clean_json_response()
    print("\nAll video analyzer tests passed successfully!")
