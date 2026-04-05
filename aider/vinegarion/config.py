from dataclasses import dataclass, field


@dataclass
class PipelineConfig:
    """Configuration for the Vinegarion dual-LLM pipeline."""

    spec_model: str = ""
    impl_model: str = ""
    spec_temp: float = 0.2
    impl_temp: float = 0.5
    max_review_iterations: int = 3
    interactive: bool = False  # True for --xp mode, False for --pipeline

    # Internal state
    current_spec_content: str = ""
    current_task_id: str = ""
    review_iteration: int = 0
