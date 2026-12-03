# My harness: quick map (read before the evaluation)

All code is in `harness/main.py` (standard library only). Sections, in order:
- Phase 0  `call_llm`, `LLMError`: plain HTTP POST, retry on 429, friendly errors
- Phase 1/3 tools: `read_file`, `write_file`, `run_command` (+ `ask_permission`, `truncate`, timeout)
- Phase 4  skills: `load_skills`, `split_frontmatter`, `render_skill`, `use_skill`
- Phase 2  `agent_loop` (call model -> run tools -> repeat, MAX_STEPS=20), `execute_tool` never raises
- Phase 5  `run_subagent` (fresh history, no nested subagents), AGENTS.md in system prompt, `compact`
- Chat loop: `handle_input` (slash commands), `main`

Try it in a practice folder (never your home folder):
    cp -r examples/playground ~/practice && cd ~/practice
    python /path/to/harness/main.py            # chat mode, then /help
Tests: python tests/run.py all   (and 5 for the stretch goals)
