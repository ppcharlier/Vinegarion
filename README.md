# Vinegarion

> Experimental fork of [Aider](https://github.com/Aider-AI/aider) — dual-LLM coding pipeline that separates specification, implementation, and review into distinct phases.

## The Idea

Instead of one LLM doing everything, Vinegarion splits the work like an XP team:

```
You (prompt)
     |
     v
 [SpecCoder] ------- API #2 (specs & review, temp=0.2)
     |
     | structured specs + acceptance criteria
     v
 [ImplementCoder] -- API #1 (code, temp=0.5)
     |
     | code changes (diffs)
     v
 [ReviewCoder] ----- API #2 (blind review)
     |
     v
 pass   --> commit
 revise --> back to ImplementCoder (max 3 iterations)
 fail   --> stop, report to user
```

The reviewer never sees the coder's reasoning — it compares specs vs code output only. Two different model families catch each other's blind spots.

## Why

- **Quality**: the model that specifies is not the one that implements
- **Traceability**: specs, code, and reviews are distinct versioned artifacts in `_vinegarion/`
- **Red-teaming**: two models from different families challenge each other
- **Research**: is dual-LLM collaboration better than single-model? Now you can test it

## Usage

```bash
# Install
git clone https://github.com/ppcharlier/Vinegarion.git
cd Vinegarion
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

# Pipeline mode (automatic: spec -> code -> review)
aider --pipeline --spec-model ollama/qwen3:8b --impl-model ollama/qwen3-coder:30b

# XP mode (interactive: you control phase transitions)
aider --xp --spec-model ollama/qwen3:8b --impl-model ollama/qwen3-coder:30b

# Mix providers freely
aider --pipeline --spec-model openai/gpt-4o --impl-model anthropic/claude-sonnet-4-20250514
```

### XP Mode Slash Commands

| Command | Action |
|---------|--------|
| `/implement` | Validate specs, switch to coding phase |
| `/review` | Validate code, switch to review phase |
| `/accept` | Accept review, commit changes |
| `/revise` | Request revision with feedback |
| `/restart` | Go back to spec phase |

### CLI Flags

| Flag | Description |
|------|-------------|
| `--pipeline` | Automatic Spec -> Implement -> Review |
| `--xp` | Interactive XP mode with manual transitions |
| `--spec-model MODEL` | Model for specs and review (API #2) |
| `--impl-model MODEL` | Model for implementation (API #1) |
| `--spec-temp FLOAT` | Temperature for spec/review (default: 0.2) |
| `--impl-temp FLOAT` | Temperature for implementation (default: 0.5) |
| `--max-review-iterations N` | Max review loops (default: 3) |

## Artifacts

All pipeline artifacts are saved in `_vinegarion/` at the repo root:

```
_vinegarion/
  specs/
    2026-04-05-add-auth-middleware.md
  reviews/
    2026-04-05-add-auth-middleware_r1.md
    2026-04-05-add-auth-middleware_r2.md
```

## How It Differs from Aider Architect Mode

| | Aider Architect | Vinegarion |
|---|---|---|
| Split | Think vs Edit | Specify vs Implement vs Review |
| Review pass | None | Blind review against specs |
| Iteration | One-shot | Up to N review-revise loops |
| Artifacts | None | Versioned specs + reviews |
| Interactive mode | No | XP mode with slash commands |

## Status

**Experimental.** The pipeline runs end-to-end but:

- Small local models struggle with Aider's edit format (they describe changes instead of applying them)
- Cloud APIs or larger local models (30B+) work much better as the implementation model
- All existing Aider modes (`--architect`, single-model) are unchanged and pass their test suites

## License

Same as Aider: [Apache-2.0](LICENSE)

## Credits

Fork of [Aider](https://github.com/Aider-AI/aider) by Paul Gauthier.
Vinegarion pipeline by [@ppcharlier](https://github.com/ppcharlier), built with Claude.
