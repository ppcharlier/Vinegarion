from aider import models
from aider.vinegarion.artifacts import ensure_aiderignore
from aider.vinegarion.config import PipelineConfig

from .base_coder import Coder
from .review_coder import ReviewCoder
from .spec_coder import SpecCoder


class PipelineCoder(SpecCoder):
    """Orchestrates the full Vinegarion pipeline: Spec → Implement → Review → iterate.

    In --pipeline mode: runs automatically through all phases.
    In --xp mode: pauses at each phase for user interaction.
    """

    edit_format = "pipeline"

    def __init__(self, *args, **kwargs):
        self.pipeline_config = kwargs.pop("pipeline_config", None) or PipelineConfig()
        super().__init__(*args, **kwargs)
        self.pipeline_config.interactive = False  # pipeline = auto
        # Remove pipeline_config from original_kwargs so it doesn't leak
        # into child coders created via Coder.create(from_coder=self)
        if hasattr(self, "original_kwargs"):
            self.original_kwargs.pop("pipeline_config", None)

    def reply_completed(self):
        content = self.partial_response_content

        if not content or not content.strip():
            return

        repo_root = str(self.root) if hasattr(self, "root") else "."
        ensure_aiderignore(repo_root)

        # --- Phase 1: Spec was just generated ---
        from aider.vinegarion.artifacts import generate_task_id, write_spec

        user_prompt = ""
        if self.cur_messages:
            for msg in self.cur_messages:
                if msg.get("role") == "user":
                    user_prompt = msg.get("content", "")
                    break

        task_id = generate_task_id(user_prompt or "task")
        spec_path = write_spec(repo_root, task_id, content)
        self.io.tool_output(f"[Vinegarion] Spec written to {spec_path}")

        self.pipeline_config.current_spec_content = content
        self.pipeline_config.current_task_id = task_id
        self.pipeline_config.review_iteration = 0

        # --- Phase 2: Implementation ---
        impl_coder = self._create_implement_coder(content)
        impl_coder.run(
            with_message=(
                "Implement the following technical specification.\n"
                "Follow it precisely — it defines what to build.\n\n"
                f"{content}"
            ),
            preproc=False,
        )

        self.total_cost = impl_coder.total_cost
        self.aider_commit_hashes = impl_coder.aider_commit_hashes

        # Capture the diffs for review
        diffs = self._get_recent_diffs()

        # --- Phase 3: Review loop ---
        self._review_loop(content, diffs, repo_root)

        self.move_back_cur_messages("Pipeline complete.")

    def _create_implement_coder(self, spec_content):
        """Create an implementation coder with the right model."""
        impl_model_name = self.pipeline_config.impl_model
        impl_model = (
            models.Model(impl_model_name) if impl_model_name else self.main_model
        )

        # Clean pipeline_config from original_kwargs before creating child coders,
        # because Coder.create(from_coder=self) copies original_kwargs and the
        # target coder (e.g. EditBlockCoder) doesn't accept pipeline_config.
        if hasattr(self, "original_kwargs"):
            self.original_kwargs.pop("pipeline_config", None)

        kwargs = dict(
            main_model=impl_model,
            edit_format=impl_model.edit_format,
            suggest_shell_commands=False,
            total_cost=self.total_cost,
            summarize_from_coder=False,
            cache_prompts=False,
            num_cache_warming_pings=0,
        )

        new_kwargs = dict(io=self.io, from_coder=self)
        new_kwargs.update(kwargs)

        editor_coder = Coder.create(**new_kwargs)
        editor_coder.cur_messages = []
        editor_coder.done_messages = []
        return editor_coder

    def _create_review_coder(self):
        """Create a review coder using the spec model (same as self)."""
        if hasattr(self, "original_kwargs"):
            self.original_kwargs.pop("pipeline_config", None)

        spec_model_name = self.pipeline_config.spec_model
        spec_model = (
            models.Model(spec_model_name) if spec_model_name else self.main_model
        )

        kwargs = dict(
            main_model=spec_model,
            edit_format="review",
            suggest_shell_commands=False,
            total_cost=self.total_cost,
            summarize_from_coder=False,
            cache_prompts=False,
            num_cache_warming_pings=0,
        )

        new_kwargs = dict(io=self.io, from_coder=self)
        new_kwargs.update(kwargs)

        review_coder = Coder.create(**new_kwargs)
        review_coder.cur_messages = []
        review_coder.done_messages = []

        if isinstance(review_coder, ReviewCoder):
            review_coder.pipeline_config = self.pipeline_config

        return review_coder

    def _review_loop(self, spec_content, diffs, repo_root):
        """Run the review loop up to max_review_iterations."""
        max_iter = self.pipeline_config.max_review_iterations

        for i in range(1, max_iter + 1):
            self.pipeline_config.review_iteration = i
            self.io.tool_output(
                f"[Vinegarion] Review iteration {i}/{max_iter}"
            )

            review_coder = self._create_review_coder()
            review_prompt = (
                "## Technical Specification\n\n"
                f"{spec_content}\n\n"
                "## Code Changes (diffs)\n\n"
                f"```\n{diffs}\n```\n\n"
                "Review the implementation against the specification. "
                "End with a JSON verdict: pass, fail, or revise."
            )

            review_coder.run(with_message=review_prompt, preproc=False)
            self.total_cost = review_coder.total_cost

            # Parse verdict from the review
            review_content = review_coder.partial_response_content or ""
            verdict = ReviewCoder._parse_verdict(None, review_content)
            status = verdict.get("status", "fail")

            if status == "pass":
                self.io.tool_output("[Vinegarion] Review PASSED. Pipeline complete.")
                return
            elif status == "fail":
                self.io.tool_output(
                    f"[Vinegarion] Review FAILED: {verdict.get('feedback', '')}"
                )
                self.io.tool_output("Pipeline stopped. Manual intervention needed.")
                return
            elif status == "revise" and i < max_iter:
                feedback = verdict.get("feedback", "See review for details.")
                self.io.tool_output(
                    f"[Vinegarion] Revision requested: {feedback}"
                )

                # Re-run implementation with feedback
                impl_coder = self._create_implement_coder(spec_content)
                impl_coder.run(
                    with_message=(
                        "The reviewer found issues with the implementation.\n\n"
                        f"## Original Specification\n\n{spec_content}\n\n"
                        f"## Review Feedback\n\n{feedback}\n\n"
                        "Please fix the issues described above."
                    ),
                    preproc=False,
                )
                self.total_cost = impl_coder.total_cost
                self.aider_commit_hashes = impl_coder.aider_commit_hashes
                diffs = self._get_recent_diffs()
            else:
                self.io.tool_output(
                    "[Vinegarion] Max review iterations reached. Pipeline stopped."
                )
                return

    def _get_recent_diffs(self):
        """Get the git diffs of recent changes."""
        try:
            if hasattr(self, "repo") and self.repo:
                return self.repo.repo.git.diff("HEAD~1", "HEAD")
        except Exception:
            pass

        try:
            if hasattr(self, "repo") and self.repo:
                return self.repo.repo.git.diff()
        except Exception:
            pass

        return "(no diffs available)"


class XPCoder(SpecCoder):
    """Interactive XP mode: same pipeline but user controls transitions."""

    edit_format = "xp"

    def __init__(self, *args, **kwargs):
        self.pipeline_config = kwargs.pop("pipeline_config", None) or PipelineConfig()
        super().__init__(*args, **kwargs)
        self.pipeline_config.interactive = True
        if hasattr(self, "original_kwargs"):
            self.original_kwargs.pop("pipeline_config", None)

    def reply_completed(self):
        content = self.partial_response_content

        if not content or not content.strip():
            return

        repo_root = str(self.root) if hasattr(self, "root") else "."
        ensure_aiderignore(repo_root)

        from aider.vinegarion.artifacts import generate_task_id, write_spec

        user_prompt = ""
        if self.cur_messages:
            for msg in self.cur_messages:
                if msg.get("role") == "user":
                    user_prompt = msg.get("content", "")
                    break

        task_id = generate_task_id(user_prompt or "task")
        spec_path = write_spec(repo_root, task_id, content)
        self.io.tool_output(f"[Vinegarion XP] Spec written to {spec_path}")

        self.pipeline_config.current_spec_content = content
        self.pipeline_config.current_task_id = task_id

        self.io.tool_output(
            "[Vinegarion XP] Specs ready. Refine them here, "
            "or type /implement to proceed to coding."
        )
        self.move_back_cur_messages("I have written the technical specification.")
