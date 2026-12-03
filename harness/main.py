"""
My Coding Harness (phases 0-5) - a terminal coding assistant in one file.

Run:
    python harness/main.py -p "your prompt"     # one-shot
    python harness/main.py                      # chat mode (slash commands: /help)
    add --yes to auto-approve write_file / run_command (practice folders only!)

Settings (env vars or .env): LLM_BASE_URL, LLM_API_KEY, LLM_MODEL,
LLM_COMMAND_TIMEOUT (default 30), LLM_CONTEXT_LIMIT (default 100000).
Standard library only. The agent loop and API calls are written by hand.
"""

import json
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.request

MAX_STEPS = 20           # safety limit for one agent loop
MAX_OUTPUT = 10000       # characters kept from any tool result
AUTO_YES = False         # set by --yes


# --------------------------------------------------------------------------
# Phase 0: settings and talking to the LLM
# --------------------------------------------------------------------------

class LLMError(Exception):
    """Any problem talking to the API (bad status, network down...)."""


def load_dotenv(path):
    """Read KEY=VALUE lines into os.environ without overwriting existing variables."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def call_llm(messages, tools=None, max_retries=3):
    """POST to <base_url>/chat/completions; return the parsed JSON response."""
    base_url = os.environ.get("LLM_BASE_URL", "")
    api_key = os.environ.get("LLM_API_KEY", "")
    model = os.environ.get("LLM_MODEL", "")
    url = base_url.rstrip("/") + "/chat/completions"
    body = {"model": model, "messages": messages}
    if tools:
        body["tools"] = tools
    data = json.dumps(body).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + api_key,
        "User-Agent": "my-coding-harness/0.1",
    }
    for attempt in range(max_retries):
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", errors="replace")
            if e.code == 429 and attempt < max_retries - 1:
                time.sleep(1)       # rate limited: wait briefly, try again
                continue
            raise LLMError("API error %d: %s" % (e.code, text.strip()))
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise LLMError("Could not reach the server at %s: %s" % (url, getattr(e, "reason", e)))
        except json.JSONDecodeError:
            raise LLMError("The server did not return valid JSON.")


def get_message(data):
    """Pull choices[0].message out of a response, or raise a clear LLMError."""
    try:
        return data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise LLMError("Unexpected response format from the server.")


def report_usage(data):
    usage = data.get("usage") or {}
    print("[tokens: %s in, %s out]" % (usage.get("prompt_tokens", "?"),
                                       usage.get("completion_tokens", "?")), file=sys.stderr)


# --------------------------------------------------------------------------
# Phases 1 + 3: tools
# --------------------------------------------------------------------------

def truncate(text, limit=MAX_OUTPUT):
    """Cut long text so one tool result can't flood the context window."""
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[output truncated: %d more characters]" % (len(text) - limit)


def ask_permission(question):
    """Ask y/N on stdin. --yes always says yes; EOF or anything but y/yes says no."""
    if AUTO_YES:
        return True
    print(question + " [y/N] ", end="", flush=True)
    try:
        answer = input()
    except EOFError:
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


def read_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return truncate(f.read())
    except FileNotFoundError:
        return "Error: file not found: " + path
    except (OSError, UnicodeDecodeError) as e:
        return "Error: cannot read %s: %s" % (path, e)


def write_file(path, content):
    if not ask_permission("Allow write_file to %s (%d characters)?" % (path, len(content))):
        return "Denied: the user did not allow this write."
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return "Wrote %d characters to %s" % (len(content), path)
    except OSError as e:
        return "Error: cannot write %s: %s" % (path, e)


def run_command(command):
    if not ask_permission("Allow run_command: %s ?" % command):
        return "Denied: the user did not allow this command."

    try:
        timeout = float(os.environ.get("LLM_COMMAND_TIMEOUT", "10"))
    except ValueError:
        timeout = 10.0

    try:
        proc = subprocess.Popen(
            command,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        )

        try:
            stdout, stderr = proc.communicate(timeout=timeout)

        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5
                )
            else:
                proc.kill()

            try:
                proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()

            return "Error: command timed out after %g seconds" % timeout

    except OSError as e:
        return "Error: could not run command: %s" % e

    return truncate(
        "exit code: %d\n%s%s" % (proc.returncode, stdout, stderr)
    )


def use_skill(name):
    if name not in SKILLS:
        return "Error: unknown skill %s. Available skills: %s" % (name, ", ".join(SKILLS) or "(none)")
    return render_skill(SKILLS[name], "")


def run_subagent(task):
    """Phase 5: same agent loop, but with a brand-new history and no run_subagent tool."""
    sub_messages = [
        {"role": "system", "content": build_system_prompt() +
         "\nYou are a subagent. Do the task, then reply with a short summary of the result."},
        {"role": "user", "content": task},
    ]
    sub_tools = [t for t in TOOLS if t["function"]["name"] != "run_subagent"]
    return agent_loop(sub_messages, sub_tools)


def tool(name, description, props, required):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": props, "required": required}}}


def s(description):
    return {"type": "string", "description": description}


TOOLS = [
    tool("read_file", "Read a text file from the project and return its contents.",
         {"path": s("Path to the file, relative to the project folder")}, ["path"]),
    tool("write_file", "Create a file, or replace it if it exists, with exactly the given content. "
         "Creates missing folders. Asks the user for permission.",
         {"path": s("Path of the file, relative to the project folder"),
          "content": s("The complete new content of the file")}, ["path", "content"]),
    tool("run_command", "Run a shell command in the project folder and return its exit code, "
         "stdout and stderr. Asks the user for permission.",
         {"command": s("The shell command to run")}, ["command"]),
    tool("use_skill", "Load the full instructions of a skill listed in the system prompt.",
         {"name": s("Name of the skill")}, ["name"]),
    tool("run_subagent", "Hand a self-contained task (big searches, separable sub-tasks) to a helper "
         "agent with a fresh history. Only its final answer comes back.",
         {"task": s("A complete description of what the subagent should do")}, ["task"]),
]

TOOL_FUNCTIONS = {"read_file": read_file, "write_file": write_file, "run_command": run_command,
                  "use_skill": use_skill, "run_subagent": run_subagent}


def execute_tool(name, arguments_json, allowed=None):
    """Run one tool call. Never raises: every failure becomes an 'Error: ...' string."""
    try:
        if name not in TOOL_FUNCTIONS or (allowed is not None and name not in allowed):
            return "Error: unknown tool " + str(name)
        args = json.loads(arguments_json) if arguments_json else {}
        if not isinstance(args, dict):
            return "Error: arguments must be a JSON object"
        return str(TOOL_FUNCTIONS[name](**args))
    except json.JSONDecodeError as e:
        return "Error: arguments are not valid JSON: %s" % e
    except TypeError as e:
        return "Error: bad arguments for %s: %s" % (name, e)
    except Exception as e:  # last line of defence: a tool must never crash the loop
        return "Error: %s: %s" % (type(e).__name__, e)


# --------------------------------------------------------------------------
# Phase 4: skills
# --------------------------------------------------------------------------

SKILLS = {}


def split_frontmatter(text):
    """Split '---\\nkey: value\\n---\\nbody' into ({key: value}, body)."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    header = {}
    for line in parts[1].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            header[key.strip()] = value.strip()
    return header, parts[2].strip()


def load_skills():
    skills = {}
    if not os.path.isdir("skills"):
        return skills
    for folder in sorted(os.listdir("skills")):
        path = os.path.join("skills", folder, "SKILL.md")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                header, body = split_frontmatter(f.read())
        except (OSError, UnicodeDecodeError):
            continue
        name = header.get("name") or folder
        skills[name] = {"name": name, "description": header.get("description", ""),
                        "instructions": body, "folder": "skills/" + folder}
    return skills


def render_skill(skill, arguments):
    text = skill["instructions"]
    if "$ARGUMENTS" in text:
        text = text.replace("$ARGUMENTS", arguments)
    elif arguments:
        text += "\n\nARGUMENTS: " + arguments
    return "Skill folder: %s\n\n%s" % (skill["folder"], text)


# --------------------------------------------------------------------------
# System prompt (+ Phase 5: AGENTS.md)
# --------------------------------------------------------------------------

def build_system_prompt():
    prompt = (
        "You are a coding assistant running in the user's terminal.\n"
        "The current working directory is %s. The operating system is %s.\n"
        "You can use tools: read_file, write_file, run_command, use_skill and run_subagent. "
        "Use tools instead of guessing about files.\n"
        "- To change a file, write its complete new content with write_file.\n"
        "- After you write code, run it or its tests with run_command to check that it works.\n"
        "- Commands run in %s on %s. Use commands that work there.\n"
        "- For big searches or separable sub-tasks, use run_subagent so your own history stays small.\n"
        "- If the user denies a tool, don't retry it; adapt your plan.\n"
        "Keep your answers short."
    ) % (os.getcwd(), platform.system(), os.getcwd(), platform.system())
    if SKILLS:
        prompt += "\n\nAvailable skills (load one with the use_skill tool when it fits the task):\n"
        prompt += "\n".join("- %s: %s" % (k["name"], k["description"]) for k in SKILLS.values())
    if os.path.isfile("AGENTS.md"):
        try:
            with open("AGENTS.md", encoding="utf-8") as f:
                prompt += "\n\nProject instructions (from AGENTS.md):\n" + f.read()
        except (OSError, UnicodeDecodeError):
            pass
    return prompt


# --------------------------------------------------------------------------
# Phase 2: the agent loop
# --------------------------------------------------------------------------

def agent_loop(messages, tools=None):
    """Call the model; run any tools it asks for; repeat until it answers with text."""
    tools = TOOLS if tools is None else tools
    allowed = {t["function"]["name"] for t in tools}
    for _ in range(MAX_STEPS):
        data = call_llm(messages, tools)
        report_usage(data)
        message = get_message(data)
        entry = {"role": "assistant", "content": message.get("content")}
        tool_calls = message.get("tool_calls")
        if tool_calls:
            entry["tool_calls"] = tool_calls   # copied exactly: arguments stay a string
        messages.append(entry)
        if not tool_calls:
            return message.get("content") or ""
        for call in tool_calls:
            fn = call.get("function") or {}
            print("  -> %s(%s)" % (fn.get("name"), fn.get("arguments")), file=sys.stderr)
            result = execute_tool(fn.get("name"), fn.get("arguments"), allowed)
            messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": result})
    return "Stopped: reached the step limit (%d steps)." % MAX_STEPS


# --------------------------------------------------------------------------
# Phase 5: compaction
# --------------------------------------------------------------------------

def estimate_tokens(messages):
    return len(json.dumps(messages)) // 4      # rough rule: 1 token ~ 4 characters


def context_limit():
    try:
        return int(os.environ.get("LLM_CONTEXT_LIMIT", "100000"))
    except ValueError:
        return 100000


def compact(messages):
    """Replace everything between the system message and the newest user message with a summary.
    Cutting just before a user message never splits a tool call from its tool results."""
    if len(messages) < 3:
        return
    system, middle, newest = messages[0], messages[1:-1], messages[-1]
    request = [
        {"role": "system", "content": "You summarise conversations."},
        {"role": "user", "content": "Summarise this conversation. Keep the important facts, "
         "decisions and file names.\n\n" + json.dumps(middle)},
    ]
    data = call_llm(request)      # no tools: the model must answer with text
    summary = get_message(data).get("content") or "(no summary)"
    messages[:] = [system,
                   {"role": "user", "content": "Summary of the earlier conversation: " + summary},
                   {"role": "assistant", "content": "Understood."},
                   newest]
    print("[history compacted]", file=sys.stderr)


# --------------------------------------------------------------------------
# Chat loop and slash commands
# --------------------------------------------------------------------------

QUIT = "quit"


def help_text():
    lines = ["Commands: /help, /clear, /exit, /tokens, /compact"]
    if SKILLS:
        lines.append("Skills:")
        for k in SKILLS.values():
            lines.append("  /%-14s - %s" % (k["name"], k["description"]))
    return "\n".join(lines)


def handle_input(line, messages):
    if line.startswith("/"):
        word, _, rest = line[1:].partition(" ")
        rest = rest.strip()
        if word == "exit":
            return QUIT
        if word == "clear":
            del messages[1:]
            print("Conversation cleared.")
            return None
        if word == "help":
            print(help_text())
            return None
        if word == "tokens":
            print("Estimated history size: ~%d tokens (limit %d)" % (estimate_tokens(messages), context_limit()))
            return None
        if word == "compact":
            if len(messages) > 2:
                messages.append({"role": "user", "content": "(compacting)"})
                compact(messages)
                messages.pop()      # drop the placeholder; the summary now holds the history
            return None
        if word in SKILLS:
            line = render_skill(SKILLS[word], rest)      # sent to the model as a user message
        else:
            print("Unknown command: /" + word)
            return None
    messages.append({"role": "user", "content": line})
    if estimate_tokens(messages) > context_limit():
        compact(messages)
    print(agent_loop(messages))
    return None


def parse_args(argv):
    global AUTO_YES
    prompt = None
    i = 0
    while i < len(argv):
        if argv[i] == "--yes":
            AUTO_YES = True
        elif argv[i] == "-p" and i + 1 < len(argv):
            prompt = argv[i + 1]
            i += 1
        i += 1
    return prompt


def main():
    global SKILLS
    load_dotenv(".env")
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
    if not os.environ.get("LLM_BASE_URL") or not os.environ.get("LLM_MODEL"):
        print("Error: please set LLM_BASE_URL and LLM_MODEL (see .env.example).", file=sys.stderr)
        return 1

    prompt = parse_args(sys.argv[1:])
    SKILLS = load_skills()
    messages = [{"role": "system", "content": build_system_prompt()}]

    try:
        if prompt is not None:
            handle_input(prompt.strip(), messages)
            return 0
        while True:
            print("> ", end="", flush=True)
            try:
                line = input().strip()
            except EOFError:
                print()
                return 0
            if not line:
                continue
            if handle_input(line, messages) == QUIT:
                return 0
    except LLMError as e:
        print("Error: " + str(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())

