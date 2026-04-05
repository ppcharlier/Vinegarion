from aider.vinegarion.artifacts import (
    ensure_aiderignore,
    generate_task_id,
    write_spec,
)

from .ask_coder import AskCoder
from .base_coder import Coder
from .spec_prompts import SpecPrompts


class SpecCoder(AskCoder):
    """Generate structured technical specifications before implementation."""

    edit_format = "spec"
    gpt_prompts = SpecPrompts()

    # Set by PipelineCoder or main.py
    pipeline_config = None

    def __init__(self, *args, **kwargs):
        config = kwargs.pop("pipeline_config", None)
        if config is not None:
            self.pipeline_config = config
        super().__init__(*args, **kwargs)
        if hasattr(self, "original_kwargs"):
            self.original_kwargs.pop("pipeline_config", None)

    def reply_completed(self):
        content = self.partial_response_content

        if not content or not content.strip():
            return

        # Write the spec artifact
        repo_root = str(self.root) if hasattr(self, "root") else "."
        ensure_aiderignore(repo_root)

        # Generate task ID from the original user prompt
        user_prompt = ""
        if self.cur_messages:
            for msg in self.cur_messages:
                if msg.get("role") == "user":
                    user_prompt = msg.get("content", "")
                    break

        task_id = generate_task_id(user_prompt or "task")
        spec_path = write_spec(repo_root, task_id, content)
        self.io.tool_output(f"Spec written to {spec_path}")

        # Store for the next coder
        if self.pipeline_config:
            self.pipeline_config.current_spec_content = content
            self.pipeline_config.current_task_id = task_id

        # In pipeline mode: auto-switch to ImplementCoder
        # In xp mode: stay here, wait for /implement command
        if self.pipeline_config and not self.pipeline_config.interactive:
            self._switch_to_implement(content)
        else:
            self.io.tool_output(
                "Specs ready. Type /implement to proceed to implementation."
            )
            self.move_back_cur_messages("I have written the technical specification.")

    def _switch_to_implement(self, spec_content):
        """Hand off to ImplementCoder with the spec as context."""
        from aider import models

        if hasattr(self, "original_kwargs"):
            self.original_kwargs.pop("pipeline_config", None)

        impl_model_name = (
            self.pipeline_config.impl_model if self.pipeline_config else ""
        )
        impl_model = (
            models.Model(impl_model_name) if impl_model_name else self.main_model
        )

        kwargs = dict(
            main_model=impl_model,
            edit_format=impl_model.edit_format,
            suggest_shell_commands=False,
            total_cost=self.total_cost,
            summarize_from_coder=False,
        )

        new_kwargs = dict(io=self.io, from_coder=self)
        new_kwargs.update(kwargs)

        editor_coder = Coder.create(**new_kwargs)
        editor_coder.cur_messages = []
        editor_coder.done_messages = []

        # Inject spec as the implementation instruction
        instruction = (
            "Implement the following technical specification.\n"
            "Follow it precisely — it defines what to build.\n\n"
            f"{spec_content}"
        )

        if self.verbose:
            editor_coder.show_announcements()

        editor_coder.run(with_message=instruction, preproc=False)

        self.move_back_cur_messages("I implemented the specification.")
        self.total_cost = editor_coder.total_cost
        self.aider_commit_hashes = editor_coder.aider_commit_hashes
