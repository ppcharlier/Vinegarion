# Vinegarion: Dual-LLM Coding Agent

## Context

Les agents de codage actuels (Aider, Claude Code, Cursor) utilisent un seul modele ou, dans le cas d'Aider architect mode, separent "planification" et "edition de fichiers". Aucun ne propose un pipeline structure ou un modele redige les specifications metier, tests et criteres d'acceptation (API #2 / "Spec"), tandis qu'un autre implemente le code (API #1 / "Coder"), suivi d'une review par le premier modele.

L'objectif est de forker Aider pour ajouter ce pipeline multi-phases tout en heritant de son ecosysteme (repo-map, 100+ providers via litellm, git integration, edit formats).

**Motivations**: qualite du code, tracabilite des artefacts, experimentation sur la collaboration inter-modeles, resilience par red-teaming croise.

## Architecture

### Vue d'ensemble du pipeline

```
Utilisateur (prompt)
       |
       v
  [SpecCoder] ---- API #2 (ex: GPT-5.3, temp=0.2)
       |
       | artefacts: spec.md, acceptance_criteria.json, test_plan.md
       v
  [ImplementCoder] ---- API #1 (ex: Claude Opus, temp=0.5)
       |
       | artefacts: code modifie (diffs appliques)
       v
  [ReviewCoder] ---- API #2 (meme provider que SpecCoder)
       |
       | artefacts: review_report.md, verdict (pass/fail/revise)
       v
  Si "revise" --> retour a ImplementCoder (max 3 iterations)
  Si "pass"   --> commit + fin
  Si "fail"   --> rapport a l'utilisateur
```

### Integration dans Aider

Le fork etend Aider en creant 3 nouvelles sous-classes de `Coder`:

#### 1. `SpecCoder` (extends `AskCoder`)
- **Modele**: `spec_model` (configurable, defaut = `main_model`)
- **Role**: Recoit le prompt utilisateur, genere des specs structurees
- **System prompt**: Specialise pour rediger des specifications techniques, criteres d'acceptation, plan de tests
- **Output**: Ecrit `_vinegarion/specs/<task-id>.md` + `_vinegarion/tests/<task-id>_plan.md`
- **Temperature**: Basse (0.1-0.3) pour du determinisme
- **Declenchement**: `reply_completed()` cree un `ImplementCoder` via `SwitchCoder`

#### 2. `ImplementCoder` (extends `EditBlockCoder` ou `WholeFileCoder`)
- **Modele**: `main_model` (le modele "coder")
- **Role**: Recoit les specs comme contexte, implemente le code
- **System prompt**: Standard Aider + "Implemente selon les specs suivantes: {spec_content}"
- **Output**: Diffs appliques aux fichiers du repo
- **Temperature**: Moderee (0.3-0.7)
- **Declenchement**: `reply_completed()` cree un `ReviewCoder` via `SwitchCoder`

#### 3. `ReviewCoder` (extends `AskCoder`)
- **Modele**: `spec_model` (meme que SpecCoder)
- **Role**: Compare le code produit aux specs, verifie la coherence
- **System prompt**: Specialise pour la review de code vs specs
- **Input**: Diffs generes par ImplementCoder + specs originales
- **Output**: `_vinegarion/reviews/<task-id>.md` + verdict JSON `{status: "pass"|"fail"|"revise", feedback: "..."}`
- **Temperature**: Basse (0.1-0.3)
- **Declenchement**: Si "revise", re-cree un `ImplementCoder` (compteur max_iterations=3). Si "pass", commit.

### Nouveaux fichiers dans le fork

```
aider/coders/
  spec_coder.py          # SpecCoder
  implement_coder.py     # ImplementCoder (wrapper autour de l'edit coder existant)
  review_coder.py        # ReviewCoder
  pipeline_coder.py      # Orchestrateur du pipeline complet

aider/vinegarion/
  __init__.py
  artifacts.py           # Gestion des artefacts (specs, reviews, test plans)
  config.py              # Configuration pipeline (modeles, temperatures, max_iterations)
  prompts/
    spec_system.md       # System prompt pour SpecCoder
    review_system.md     # System prompt pour ReviewCoder
```

### Deux modes d'interaction

#### Mode `--pipeline` (automatique)
Pipeline sequentiel sans intervention : SpecCoder → ImplementCoder → ReviewCoder s'enchainent automatiquement. Ideal pour les petites taches bien definies.

#### Mode `--xp` (interactif, Extreme Programming)
Chaque phase est un dialogue. L'utilisateur affine les specs avec le SpecCoder, guide l'implementation avec l'ImplementCoder, challenge la review avec le ReviewCoder. Les transitions sont declenchees par des slash commands :
- `/implement` — valider les specs, passer au codage
- `/review` — valider le code, passer a la review
- `/accept` — accepter la review, committer
- `/revise` — demander une iteration supplementaire
- `/restart` — revenir a la phase de specs

Techniquement, la difference est simple : en `--xp`, `reply_completed()` ne declenche PAS `SwitchCoder`. Le coder reste actif jusqu'a une commande explicite. En `--pipeline`, il enchaine automatiquement.

### Configuration CLI

```bash
# Mode XP interactif (pair programming avec les 3 coders)
aider --xp --spec-model claude-opus-4-6 --impl-model gpt-5.3-codex

# Mode pipeline automatique (spec → code → review sans intervention)
aider --pipeline --spec-model claude-opus-4-6 --impl-model gpt-5.3-codex

# Temperatures custom (applicables aux deux modes)
aider --xp --spec-temp 0.2 --impl-temp 0.5

# Iteration max pour la boucle review (mode pipeline)
aider --pipeline --max-review-iterations 3

# Fallback: mode architect classique (inchange)
aider --architect --model claude-opus-4-6

# Fallback: mode single-model (inchange)
aider --model claude-opus-4-6
```

### Repertoire d'artefacts

```
_vinegarion/
  specs/
    2026-04-05-feat-auth.md          # Spec generee par SpecCoder
  tests/
    2026-04-05-feat-auth_plan.md     # Plan de tests
  reviews/
    2026-04-05-feat-auth_r1.md       # Review iteration 1
    2026-04-05-feat-auth_r2.md       # Review iteration 2 (si revise)
```

Ce repertoire est versionne avec le code. `.aiderignore` est mis a jour pour exclure `_vinegarion/` du repo-map (ces fichiers n'ont pas besoin d'etre dans le contexte du coder).

### Gestion du contexte entre phases

**Probleme cle**: Les deux modeles n'ont pas de memoire partagee. Chaque phase doit recevoir le bon contexte.

**Solution**: Le `PipelineCoder` orchestre le transfert:
- SpecCoder recoit: prompt utilisateur + repo-map
- ImplementCoder recoit: specs generees + repo-map + fichiers concernes (chat history minimale)
- ReviewCoder recoit: specs + diffs generes + fichiers modifies (PAS le chat du coder, pour eviter le biais de confirmation)

Le ReviewCoder ne voit PAS le raisonnement de l'ImplementCoder -- il fait une review "aveugle" en comparant uniquement specs vs code produit.

### Validation executable

La review du ReviewCoder est completee par des checks automatiques:
1. `--lint-cmd` (deja supporte par Aider) -- le code passe le linter
2. `--test-cmd` (deja supporte par Aider) -- les tests existants passent
3. Si le SpecCoder a genere un plan de tests, le ReviewCoder verifie que les tests correspondants existent

## Phases d'implementation

### Phase 1: Pipeline minimal (MVP)
- `SpecCoder` qui genere un `spec.md` a partir du prompt
- `ImplementCoder` qui code en utilisant les specs comme contexte
- Pas de ReviewCoder, pas de boucle iterative
- Configuration: `--pipeline --spec-model <model>`

### Phase 2: Review et iteration
- Ajouter `ReviewCoder` avec verdict pass/fail/revise
- Boucle iterative avec max_iterations
- Repertoire `_vinegarion/` pour les artefacts

### Phase 3: Tests et tracabilite
- Generation de plan de tests par le SpecCoder
- Verification par le ReviewCoder que les tests existent
- Historique des artefacts pour tracabilite

### Phase 4: Slash commands et UX
- `/spec` -- generer des specs sans coder
- `/review` -- review du code existant sans le modifier
- `/pipeline-status` -- voir l'etat du pipeline et les artefacts

## Verification

### Comment tester le fork

1. **Cloner et builder Aider**
   ```bash
   git clone https://github.com/Aider-AI/aider.git
   cd aider && pip install -e .
   ```

2. **Tester le pipeline minimal (Phase 1)**
   ```bash
   # Avec modeles locaux (gratuit)
   aider --pipeline --spec-model ollama/qwen3:8b --impl-model ollama/phi
   # Prompt: "Create a Python function that validates email addresses"
   # Verifier: un spec.md est cree AVANT le code
   ```

3. **Tester avec modeles cloud (quand les API keys sont dispo)**
   ```bash
   aider --pipeline --spec-model gpt-4o --impl-model claude-sonnet-4-20250514
   ```

4. **Valider la non-regression**
   ```bash
   # Les modes existants doivent fonctionner identiquement
   aider --architect --model claude-sonnet-4-20250514
   aider --model claude-sonnet-4-20250514
   python -m pytest tests/
   ```

## Risques et mitigations

| Risque | Mitigation |
|--------|------------|
| Merge conflicts avec upstream Aider | Garder les modifications dans des fichiers separes (`aider/vinegarion/`), toucher le minimum de fichiers existants |
| Telephone arabe entre modeles | Specs en format structure (sections obligatoires, criteres mesurables) |
| Cout API x2-x3 | Mode `--pipeline-dry` qui montre les specs sans coder, modeles locaux pour le dev |
| Latence cumulative | Streaming a chaque phase, future option de parallelisation (tests pendant le code) |
| Review LLM pas fiable | Toujours coupler avec lint + test automatiques, ne jamais se fier uniquement a la review narrative |

## Decisions ouvertes

1. **Nom du fork**: Vinegarion ? Ou garder "aider" avec un flag `--pipeline` ?
2. **Format des specs**: Markdown libre vs JSON schema strict vs template hybride ?
3. **Persistence inter-sessions**: Les specs d'une session doivent-elles etre reutilisables dans une autre ?
