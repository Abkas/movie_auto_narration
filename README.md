<div align="center">

# 🎬 movie_auto_narration

**AI-narrated movie recaps, built stage by stage.**

</div>

---

The actual project - pipeline code, stage docs, setup instructions -  lives
in **[`workflow_space/`](workflow_space/)**. Start here:

- **[workflow_space/README.md](workflow_space/README.md)** - setup, the
  pipeline stage-by-stage, and what's actually built so far.
- **[workflow_space/pipeline.md](workflow_space/pipeline.md)** - the
  authoritative description of the workflow's order and why it's shaped
  that way.
- **[workflow_space/CLAUDE.md](workflow_space/CLAUDE.md)** - conventions
  for working in this repo.

## Repo layout

| Folder | What it is |
|---|---|
| [`workflow_space/`](workflow_space/) | The real project - every pipeline stage, its docs, and its code. |
| [`test_space/`](test_space/) | Scratch tooling (e.g. a YouTube downloader) used to source test footage - not part of the pipeline itself. |

`data/` and `raw_footage_library/` (per-movie working files and source
footage) exist locally under `workflow_space/` but are gitignored - never
committed.
