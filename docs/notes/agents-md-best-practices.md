# AGENTS.md Best Practices & Context-Engineering Notes

Date: 2026-12-08
Scope: Improving `AGENTS.md` structure, length, boundaries, and progressive disclosure prior to code refactoring.

## Sources Consulted

1. **GitHub Blog — "How to write a great agents.md: Lessons from over 2,500 repositories"** (Matt Nigh / GitHub Blog, 2025)
   - Key findings: Effective `AGENTS.md` files specify exact tech stack + executable commands early, use concrete constraints rather than vague style prose, and rely heavily on explicit 3-tier boundaries (always do / ask first / never do) plus repository-specific gotchas.
   - Reference via `https://github.blog` ("How to write a great agents.md").
2. **agents.md Open Standard** (`https://agents.md/`)
   - Universal root convention shared across coding agents; favors scannable Markdown headers for setup/test commands, environment quirks, code boundaries, and PR/git rules while staying focused on project-specific overrides rather than generic advice.
3. **Anthropic Engineering — `CLAUDE.md` & Effective Context Engineering for AI Agents** (`https://www.anthropic.com` / `https://docs.anthropic.com`, 2025)
   - Target root instruction file length under ~200 lines to prevent context rot ("lost in the middle") and always-loaded token bloat; apply progressive disclosure for low-frequency deep documentation; update rules organically only to prevent real repeated mistakes.
4. **Progressive Disclosure & Prompt-Caching Token Tradeoff Analysis** (`agent-context.org` / `humanlayer.dev`, 2025)
   - Root `AGENTS.md` sits in the cached prompt prefix across turns, whereas forcing agents to call `read_file` on tiny 15-35 line files just to learn routine workflow rules adds full extra LLM turns and latency. Inline short universal rules (~2-3 lines each) in `AGENTS.md` and reserve sub-files under `docs/References/` for larger, task-specific context (<20% of tasks).
