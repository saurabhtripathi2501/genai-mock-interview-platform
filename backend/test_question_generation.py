"""
Standalone test script for Question Generation using Gemini API.
Can be executed directly: python test_question_generation.py
Or run with pytest: pytest test_question_generation.py
"""

import asyncio
import os
import sys
from dotenv import load_dotenv

# Ensure the backend root is in the python path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

load_dotenv()

from app.services.gemini_service import (
    clean_json_response,
    normalize_questions_list,
    generate_questions,
    DEFAULT_MODEL,
)


def test_clean_json_response():
    """Verify that markdown code fences are properly stripped."""
    raw_markdown = """```json
    [
      "What is your experience with React?",
      "Explain the difference between synchronous and asynchronous code."
    ]
    ```"""
    cleaned = clean_json_response(raw_markdown)
    assert not cleaned.startswith("```")
    assert not cleaned.endswith("```")
    assert "What is your experience with React?" in cleaned
    print("[PASS] test_clean_json_response")


def test_normalize_questions_list_from_strings():
    """Verify normalization of a standard list of strings."""
    input_data = [
        "What is dependency injection?",
        "Describe a challenging bug you fixed."
    ]
    result = normalize_questions_list(input_data)
    assert len(result) == 2
    assert result[0] == "What is dependency injection?"
    print("[PASS] test_normalize_questions_list_from_strings")


def test_normalize_questions_list_from_dicts():
    """Verify normalization when LLM returns list of objects."""
    input_data = [
        {"question": "How do you handle merge conflicts?"},
        {"text": "Explain Python GIL."}
    ]
    result = normalize_questions_list(input_data)
    assert len(result) == 2
    assert result[0] == "How do you handle merge conflicts?"
    assert result[1] == "Explain Python GIL."
    print("[PASS] test_normalize_questions_list_from_dicts")


def test_normalize_questions_list_from_wrapped_dict():
    """Verify normalization when LLM returns a dict containing questions key."""
    input_data = {
        "questions": [
            "Tell me about yourself.",
            "What is your experience with cloud storage?"
        ]
    }
    result = normalize_questions_list(input_data)
    assert len(result) == 2
    assert result[0] == "Tell me about yourself."
    print("[PASS] test_normalize_questions_list_from_wrapped_dict")


async def run_live_question_generation():
    """Run actual live Gemini API call if GEMINI_API_KEY is available."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("\n[SKIP] Live API test skipped: GEMINI_API_KEY environment variable is not set.")
        print("To run live test, add GEMINI_API_KEY to backend/.env and re-run.")
        return

    job_description = "Full Stack Python and React Developer"
    difficulty = "medium"
    num_questions = 3

    print(f"\n--- Testing Live Question Generation ---")
    print(f"Model: {DEFAULT_MODEL}")
    print(f"Role: {job_description}")
    print(f"Difficulty: {difficulty}")
    print(f"Num Questions: {num_questions}")
    print("Calling Gemini API...")

    try:
        questions = await generate_questions(
            job_description=job_description,
            difficulty=difficulty,
            num_questions=num_questions,
        )
        print(f"\nSuccessfully generated {len(questions)} questions:")
        for i, q in enumerate(questions, 1):
            print(f"  {i}. {q}")
        assert len(questions) > 0
        assert all(isinstance(q, str) and len(q) > 0 for q in questions)
        print("\n[PASS] Live Gemini API question generation test succeeded!")
    except Exception as e:
        print(f"\n[FAIL] Live Gemini API question generation failed: {e}")
        raise


def main():
    print("========================================")
    print("  Testing Gemini Question Generation    ")
    print("========================================")
    
    # 1. Run local format & parsing unit tests
    test_clean_json_response()
    test_normalize_questions_list_from_strings()
    test_normalize_questions_list_from_dicts()
    test_normalize_questions_list_from_wrapped_dict()

    # 2. Run live generation if API key is provided
    asyncio.run(run_live_question_generation())
    print("\nAll question generation tests completed successfully!")


if __name__ == "__main__":
    main()
