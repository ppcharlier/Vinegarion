import json
import re

from aider.vinegarion.artifacts import write_review

from .ask_coder import AskCoder
from .review_prompts import ReviewPrompts


class ReviewCoder(AskCoder):
    """Review code changes against a specification (blind review)."""

    edit_format = "review"
    gpt_prompts = ReviewPrompts()

    # Set by PipelineCoder
    pipeline_config = None

    def __init__(self, *args, **kwargs):
        config = kwargs.pop("pipeline_config", None)
        if config is not None:
            self.pipeline_config = config
        super().__init__(*args, **kwargs)

    def reply_completed(self):
        content = self.partial_response_content

        if not content or not content.strip():
            return

        # Write the review artifact
        repo_root = str(self.root) if hasattr(self, "root") else "."
        task_id = self.pipeline_config.current_task_id if self.pipeline_config else "unknown"
        iteration = self.pipeline_config.review_iteration if self.pipeline_config else 1

        review_path = write_review(repo_root, task_id, iteration, content)
        self.io.tool_output(f"Review written to {review_path}")

        # Parse the verdict
        verdict = self._parse_verdict(content)
        status = verdict.get("status", "fail")
        feedback = verdict.get("feedback", "")

        if status == "pass":
            self.io.tool_output("Review PASSED. Changes are ready to commit.")
        elif status == "revise":
            self.io.tool_output(f"Review: REVISE needed. {feedback}")
        else:
            self.io.tool_output(f"Review FAILED. {feedback}")

        self.move_back_cur_messages(f"Review complete: {status}")

    def _parse_verdict(self, content: str) -> dict:
        """Extract the JSON verdict from the review response."""
        # Look for JSON block in code fence
        match = re.search(r"```json\s*\n(.+?)\n\s*```", content, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass

        # Try to find inline JSON with status field
        match = re.search(r'\{[^{}]*"status"\s*:\s*"(pass|fail|revise)"[^{}]*\}', content)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass

        # Fallback: look for keywords
        lower = content.lower()
        if "pass" in lower and "fail" not in lower:
            return {"status": "pass", "feedback": ""}
        if "revise" in lower:
            return {"status": "revise", "feedback": "See review for details."}
        return {"status": "fail", "feedback": "Could not parse verdict."}
