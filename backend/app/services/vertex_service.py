"""
Backward compatibility wrapper:
Redirects video analysis from Vertex AI to the native Gemini Files API implementation.
"""

from app.services.gemini_analyzer import analyze_video, build_analysis_prompt

__all__ = ["analyze_video", "build_analysis_prompt"]
