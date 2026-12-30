
import logging
import time
import json
import re
from pathlib import PurePosixPath
from openai import OpenAI, APITimeoutError, RateLimitError
from html import escape
from .config import settings
from .workflow_progress import WorkflowProgress
from .agent_monitor import observe_agent, current_model, current_owner
from .cloud_limits import pace_ai, reserve_ai_call

logger = logging.getLogger("codepilot.agents")

MAX_FILES = 20
MAX_RETRIES = 3
# Local Ollama requests should not silently repeat a long timeout.
AI_REQUEST_TIMEOUT = 60.0

REACT_FASTAPI_FILES = [
    "backend/main.py",
    "backend/requirements.txt",
    "frontend/package.json",
    "frontend/index.html",
    "frontend/src/main.jsx",
    "frontend/src/App.jsx",
    "frontend/src/style.css",
    "README.md",
]


class AgentError(RuntimeError):
    pass


class AgentTimeout(AgentError):
    """A stalled model request; do not retry automatically."""


@observe_agent
def ask_agent(role, instruction, context, max_tokens=500):
    if not settings.openai_api_key:
        raise AgentError("AI provider is not configured.")

    owner = current_owner()
    if owner is None:
        raise AgentError("AI calls require an authenticated project workflow.")
    context = context[:11500]
    max_tokens = min(max_tokens, 3000)
    if len(context) // 3 + max_tokens + 400 > 7300:
        context = context[:max(2000, (6900 - max_tokens) * 3)]
    try:
        reserve_ai_call(owner)
    except Exception as exc:
        raise AgentError("Shared AI usage limit reached. Saved files are preserved.") from exc
    pace_ai(min(7300, len(context)//3 + max_tokens + 400))
    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url or None,
        timeout=AI_REQUEST_TIMEOUT,
        max_retries=0,
    )

    start = time.time()
    logger.info("AGENT START: %s", role)

    try:
        response = client.chat.completions.create(
            model=current_model(),
            temperature=0.1,
            max_tokens=max_tokens,
            extra_body={"reasoning_effort":"none"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"You are the {role} agent in DevRely AI. "
                        f"{instruction}"
                    ),
                },
                {
                    "role": "user",
                    "content": context[:20000],
                },
            ],
        )

        choice = response.choices[0]
        result = (choice.message.content or "").strip()

        if not result:
            raise AgentError(f"{role} returned empty output.")

        if choice.finish_reason == "length":
            if role.startswith("Coder") or role == "Architect":
                raise AgentError(f"{role} output was truncated.")

            logger.warning("OUTPUT TRUNCATED: %s", role)

        logger.info(
            "AGENT DONE: %s (%.1f seconds)",
            role,
            time.time() - start,
        )

        return result

    except RateLimitError as exc:
        raise AgentTimeout("Groq free-tier rate limit reached. Wait a minute and resume your workflow.") from exc
    except APITimeoutError as exc:
        logger.warning("AGENT TIMEOUT: %s (%.1f seconds)", role, time.time() - start)
        raise AgentTimeout(
            f"{role} timed out waiting for the model (request timeout {int(AI_REQUEST_TIMEOUT)}s). "
            "Saved files are preserved; try again when the model is responsive."
        ) from exc
    except AgentError:
        raise
    except Exception as exc:
        logger.warning("AGENT FAILED: %s (%s)", role, type(exc).__name__)
        raise AgentError(f"{role}: cloud AI request failed. Check the model and Groq account limits in the provider dashboard.") from exc
    finally:
        client.close()


def clean_code(text):
    text = text.strip()

    match = re.fullmatch(
        r"```[^\n]*\n(.*?)\n?```",
        text,
        re.DOTALL,
    )

    if match:
        return match.group(1).strip()

    return text


def is_react_fastapi(prompt):
    text = prompt.lower()

    return (
        "react" in text
        and ("fastapi" in text or "fast api" in text)
        and "next.js" not in text
        and "nextjs" not in text
        and "typescript" not in text
    )


def parse_file_list(result):
    result = clean_code(result)

    try:
        files = json.loads(result)

    except json.JSONDecodeError:
        match = re.search(r"\[.*?\]", result, re.DOTALL)

        if not match:
            raise AgentError("Architect returned no JSON array.")

        try:
            files = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise AgentError("Invalid Architect JSON.") from exc

    if isinstance(files, dict):
        files = files.get("files")

    if not isinstance(files, list):
        raise AgentError("File list must be a JSON array.")

    validated = []

    for filename in files:
        if isinstance(filename, dict):
            filename = filename.get("path") or filename.get("filename")

        if not isinstance(filename, str):
            raise AgentError("Invalid filename.")

        filename = filename.strip()
        path = PurePosixPath(filename)

        if (
            not filename
            or filename == "."
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in filename
            or ":" in filename
            or any(ord(c) < 32 for c in filename)
            or filename.endswith("/")
        ):
            raise AgentError("Unsafe project filename.")

        if any(
            part.lower() in {
                "node_modules",
                ".git",
                "__pycache__",
                ".venv",
                "venv",
            }
            for part in path.parts
        ):
            continue

        filename = path.as_posix()

        if filename not in validated:
            validated.append(filename)

    logger.info("ARCHITECT FILE COUNT: %s", len(validated))

    if not 1 <= len(validated) <= MAX_FILES:
        raise AgentError(
            f"Invalid number of project files: {len(validated)}. "
            f"Expected 1 to {MAX_FILES}."
        )

    return validated


def generate_file_list(prompt, plan, progress=None):
    if is_react_fastapi(prompt):
        files = REACT_FASTAPI_FILES.copy()

        logger.info("ARCHITECT: Using React + FastAPI template")

        logger.info(
            "ARCHITECT VALIDATED FILES: %s",
            json.dumps(files),
        )

        return files

    last_error = ""

    for attempt in range(1, MAX_RETRIES + 1):
        if progress is not None:
            progress.update("Choosing essential project files", attempt=attempt)
        logger.info(
            "ARCHITECT ATTEMPT: %s/%s",
            attempt,
            MAX_RETRIES,
        )

        try:
            result = ask_agent(
                "Architect",
                (
                    "Return ONLY a JSON array of relative file paths. "
                    "Choose essential files for a minimal runnable project. "
                    "Use no more than 20 files. "
                    "Include dependencies and entry points. "
                    "Do not include generated directories or markdown."
                ),
                (
                    f"Request:\n{prompt}\n\n"
                    f"Architecture:\n{plan}\n\n"
                    f"Previous error:\n{last_error}"
                ),
                1000,
            )

            files = parse_file_list(result)

            logger.info(
                "ARCHITECT VALIDATED FILES: %s",
                json.dumps(files),
            )

            return files

        except AgentTimeout:
            raise
        except AgentError as exc:
            last_error = str(exc)

            logger.warning(
                "ARCHITECT RETRY %s: %s",
                attempt,
                last_error,
            )

    raise AgentError(
        f"Architect failed after {MAX_RETRIES} attempts: {last_error}"
    )


def validate_source(filename, code):
    if not code.strip():
        raise AgentError(f"Empty source file: {filename}")

    if code.startswith("### File List"):
        raise AgentError(f"Missing source code: {filename}")

    if filename.endswith(".json"):
        try:
            json.loads(code)
        except json.JSONDecodeError as exc:
            raise AgentError(
                f"Invalid JSON in {filename}: {exc}"
            ) from exc

    if filename.endswith(".py"):
        try:
            compile(code, filename, "exec")
        except SyntaxError as exc:
            raise AgentError(
                f"Invalid Python syntax in {filename}: {exc}"
            ) from exc


def template_guidance(filename):
    guidance = {
        "backend/main.py": (
            "Use FastAPI with app = FastAPI(). "
            "Implement all backend functionality in this file. "
            "Configure CORS for localhost:5173 and localhost:3000. "
            "Expose a GET /health endpoint. "
            "Use SQLite for persistence when appropriate. "
            "Use a new SQLite connection per operation with context management; initialize tables. Use separate request and response models with server-generated IDs. Only fastapi, pydantic, sqlalchemy, sqlite3 and stdlib. Do not import nonexistent local modules."
        ),
        "backend/requirements.txt": (
            "Return plain pip requirements only. "
            "Include fastapi, uvicorn and all external dependencies "
            "used by backend/main.py."
        ),
        "frontend/package.json": (
            "Return valid JSON only. "
            "Use React, React DOM and Vite. "
            "Include dev, build and preview scripts. "
            "The dev script must use vite. "
            "Do not require additional configuration files."
        ),
        "frontend/index.html": (
            "Create a complete HTML document with a root div "
            "and a module script pointing to /src/main.jsx."
        ),
        "frontend/src/main.jsx": (
            "Import React, createRoot from react-dom/client, "
            "App from ./App.jsx and ./style.css. "
            "Render App into the root element."
        ),
        "frontend/src/App.jsx": (
            "Export a default React App component. "
            "Implement the requested user interface. "
            "Use React hooks and fetch. Use only React/React DOM, axios and lucide-react dependencies. Avoid routing packages. "
            "Use http://localhost:8000 as the backend API base URL. "
            "Match the actual routes in backend/main.py. "
            "Include loading, error and empty states. "
            "Do not import nonexistent local components."
        ),
        "frontend/src/style.css": (
            "Write complete responsive CSS. "
            "Match the class names used in App.jsx. "
            "Do not require Tailwind or external CSS frameworks."
        ),
        "README.md": (
            "Write setup and run instructions for the generated project. "
            "Backend: install requirements.txt and run "
            "uvicorn main:app --reload from backend. "
            "Frontend: run npm install and npm run dev from frontend. "
            "Explain features and limitations. "
            "Do not claim that tests have been executed."
        ),
    }

    return guidance.get(filename, "")


def standard_entrypoint(prompt, filename):
    """Use known boilerplate only for a simple, unqualified React/FastAPI request.
    Requests with custom requirements keep their normal AI generation path.
    """
    match = re.fullmatch(
        r"(?:build|create|make)\s+a\s+simple\s+([a-z0-9 -]{1,60})\s+(?:app|application|website)\s+with\s+react\s+and\s+fastapi\.?",
        prompt.strip(), re.IGNORECASE,
    )
    if not match:
        return None
    if filename == "frontend/index.html":
        title = escape(match.group(1).strip().title() + " App")
        return (
            '<!doctype html>\n<html lang="en">\n<head>\n'
            '  <meta charset="UTF-8" />\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1" />\n'
            f'  <title>{title}</title>\n</head>\n<body>\n'
            '  <div id="root"></div>\n'
            '  <script type="module" src="/src/main.jsx"></script>\n'
            '</body>\n</html>\n'
        )
    if filename == "frontend/src/main.jsx":
        return (
            "import React from 'react';\n"
            "import { createRoot } from 'react-dom/client';\n"
            "import App from './App.jsx';\n"
            "import './style.css';\n"
            "createRoot(document.getElementById('root')).render(<App />);\n"
        )
    return None


def previous_for_file(filename, previous):
    """Keep the relevant earlier source first, avoiding unrelated boilerplate.
    In particular, App.jsx gets the actual API and CSS gets the actual App.jsx.
    """
    sections = {}
    for section in re.split(r"^FILE:[ \t]*", previous, flags=re.MULTILINE)[1:]:
        path, sep, body = section.partition("\n")
        if sep:
            sections[path.strip()] = clean_code(body)
    order = {
        "backend/requirements.txt": ["backend/main.py"],
        "frontend/package.json": ["backend/requirements.txt"],
        "frontend/index.html": [],
        "frontend/src/main.jsx": ["frontend/package.json", "frontend/index.html"],
        "frontend/src/App.jsx": ["backend/main.py", "frontend/package.json", "frontend/src/main.jsx"],
        "frontend/src/style.css": ["frontend/src/App.jsx"],
        "README.md": ["backend/main.py", "frontend/src/App.jsx", "frontend/package.json", "backend/requirements.txt"],
    }.get(filename)
    if order is None:
        return previous[:10000]
    selected = []
    remaining = 9000
    for path in order:
        if path in sections and remaining > 0:
            chunk = f"FILE: {path}\n{sections[path]}"
            selected.append(chunk[:remaining])
            remaining -= len(selected[-1]) + 2
    return "\n\n".join(selected)


def generate_file(
    prompt,
    plan,
    filename,
    files,
    previous,
    use_template=False,
    progress=None,
):
    if use_template:
        standard = standard_entrypoint(prompt, filename)
        if standard is not None:
            if progress is not None:
                progress.start_file(filename)
                progress.update(f"Preparing standard template: {filename}", attempt=1)
            logger.info("STANDARD TEMPLATE: %s (no AI request)", filename)
            validate_source(filename, standard)
            return standard

    last_error = ""
    relevant_previous = previous_for_file(filename, previous) if use_template else previous[:14000]
    focused_plan = plan[:3000] if use_template else plan

    for attempt in range(1, MAX_RETRIES + 1):
        if progress is not None:
            progress.start_file(filename, attempt)
        logger.info(
            "CODER ATTEMPT: %s (%s/%s)",
            filename,
            attempt,
            MAX_RETRIES,
        )

        instruction = (
            "Generate the complete contents of exactly ONE file. "
            "Return only source code or configuration. "
            "Do not return a file list. "
            "Do not include markdown fences or explanations. "
            "Do not use incomplete placeholders. "
            "Include all required imports and implementations. "
            "Keep the code compact and consistent with existing files. "
            "Never include real credentials or secrets."
        )

        if filename.endswith(".md"):
            instruction = (
                "Generate the complete requested Markdown document. "
                "Return Markdown content only. "
                "Do not wrap the entire document in a code fence."
            )

        if use_template:
            instruction += " " + template_guidance(filename)
            if filename == "frontend/src/App.jsx":
                instruction += (
                    " Keep the component concise, preferably under 120 lines. "
                    "Do not repeat backend code, setup instructions or CSS. "
                    "Use the provided backend routes and request fields exactly."
                )

        context = (
            f"Project request:\n{prompt}\n\n"
            f"Architecture:\n{focused_plan}\n\n"
            f"Project files:\n{json.dumps(files)}\n\n"
            f"Generate ONLY this file: {filename}\n\n"
            f"Relevant previously generated files:\n{relevant_previous}\n\n"
            f"Previous validation error:\n{last_error}"
        )

        # The first attempt for a small standard application has a compact
        # output budget. If the model reports truncation, the normal retry
        # uses the original larger budget rather than saving incomplete code.
        budget = 3000
        if use_template and attempt == 1 and standard_entrypoint(prompt, "frontend/index.html"):
            budget = {
                "backend/requirements.txt": 500,
                "frontend/package.json": 800,
                "frontend/src/App.jsx": 1800,
                "frontend/src/style.css": 1400,
                "README.md": 1200,
            }.get(filename, 3000)

        try:
            code = clean_code(
                ask_agent(
                    f"Coder - {filename}",
                    instruction,
                    context,
                    budget,
                )
            )

            validate_source(filename, code)

            return code

        except AgentTimeout:
            raise
        except AgentError as exc:
            last_error = str(exc)

            logger.warning(
                "CODER RETRY: %s - %s",
                filename,
                last_error,
            )

    raise AgentError(
        f"Could not generate {filename} after "
        f"{MAX_RETRIES} attempts: {last_error}"
    )


def run_workflow(prompt: str, checkpoint=None, progress=None, resume=None) -> dict:
    progress = progress or WorkflowProgress()
    logger.info("WORKFLOW START")

    use_template = is_react_fastapi(prompt)

    if resume:
        manager = "Requirements were prepared in the previous interrupted workflow."
        plan = resume["plan"]
        progress.finish("manager", "Reusing previous requirements", "skipped")
        progress.finish("planner", "Reusing saved plan", "skipped")
        logger.info("RESUMING SAVED WORKFLOW: %s source files", len(resume["files"]))
    else:
        progress.start("manager", "Understanding requirements and acceptance criteria")
        manager = ask_agent(
            "AI Manager",
            (
                "Define concise requirements and acceptance criteria. "
                "Keep the project simple and practical. Return concise bullets, not code."
            ),
            prompt,
            500,
        )

        progress.finish("manager", "Requirements prepared")
        progress.start("planner", "Designing architecture and API contracts")
        planner_instruction = (
            "Design a minimal runnable application. "
            "Describe architecture, dependencies, API contracts "
            "and testing criteria. Use short bullets; do not generate source code."
        )

        if use_template:
            planner_instruction += (
                " Use React with Vite and FastAPI. "
                "Use exactly these files: "
                + json.dumps(REACT_FASTAPI_FILES)
                + ". Do not require additional source files. "
                "Keep backend functionality inside backend/main.py. "
                "Keep frontend functionality inside App.jsx. "
                "Backend port is 8000 and frontend port is 5173."
            )

        plan = ask_agent(
            "Planner",
            planner_instruction,
            f"Request:\n{prompt}\n\nRequirements:\n{manager}",
            800,
        )

        progress.finish("planner", "Project plan prepared")
    progress.start("architect", "Choosing the project file list")
    files = generate_file_list(prompt, plan, progress=progress)
    progress.set_files(files)
    progress.finish("architect", f"{len(files)} files selected" + (" using React + FastAPI template" if use_template else ""))
    progress.start("coder", "Generating source files")

    generated = []
    if resume:
        saved = resume["files"]
        if not use_template or not 0 < len(saved) < len(files) or list(saved) != files[:len(saved)]:
            raise AgentError("Saved checkpoint does not match the project architecture.")
        for filename, content in saved.items():
            validate_source(filename, content)
            generated.append(f"FILE: {filename}\n```\n{content}\n```")
            progress.finish_file(filename)
            logger.info("RESUMED FILE: %s", filename)

    for index, filename in enumerate(files[len(generated):], start=len(generated) + 1):
        logger.info(
            "GENERATING FILE %s/%s: %s",
            index,
            len(files),
            filename,
        )

        content = generate_file(
            prompt,
            plan,
            filename,
            files,
            "\n\n".join(generated),
            use_template,
            progress=progress,
        )

        generated.append(
            f"FILE: {filename}\n```\n{content}\n```"
        )

        logger.info(
            "FILE GENERATED %s/%s: %s",
            index,
            len(files),
            filename,
        )

        if checkpoint is not None:
            checkpoint(plan, "\n\n".join(generated))
        progress.finish_file(filename)

    progress.finish("coder", f"Generated {len(files)} source files")
    progress.start("validation", "Inspecting source and attempting static repairs")
    from .auto_repair import validate_and_repair

    source_files = {}

    for section in generated:
        filename, _, content = section.partition("\n")
        filename = filename.removeprefix("FILE: ").strip()
        source_files[filename] = clean_code(content)

    def repair_file(filename, source, errors):
        progress.update(f"Repairing static issues in {filename}")
        logger.info("AUTO REPAIR START: %s", filename)

        candidate = clean_code(
            ask_agent(
                f"Coder Repair - {filename}",
                (
                    "Fix the reported issues in this file. "
                    "Preserve existing functionality and API contracts. "
                    "Return only the complete corrected file. "
                    "Do not omit any required code."
                ),
                (
                    f"Project request:\n{prompt}\n\n"
                    f"Filename: {filename}\n\n"
                    f"Detected issues:\n{json.dumps(errors)}\n\n"
                    f"Current source:\n{source}"
                ),
                3000,
            )
        )

        validate_source(filename, candidate)

        if re.search(r"^FILE:[ \t]*", candidate, re.MULTILINE):
            raise AgentError("Invalid repair output.")

        return candidate

    repaired, validation_report = validate_and_repair(
        source_files,
        repair_file,
        max_attempts=2,
    )

    generated = [
        f"FILE: {filename}\n```\n{content}\n```"
        for filename, content in repaired.items()
    ]

    code = "\n\n".join(generated)

    if checkpoint is not None:
        checkpoint(plan, code)

    logger.info("AUTOMATIC VALIDATION COMPLETE")
    issue_count = sum(bool(item.get("issues")) for item in validation_report["results"])
    progress.finish("validation", f"Static issues remain in {issue_count} file(s)" if issue_count else "No issues detected by available static checks", "warning" if issue_count else "completed")

    progress.start("tester", "Reviewing code statically (not executing tests)")
    try:
        test = ask_agent(
            "Tester",
            "Perform static code review. Do not claim tests were executed.",
            f"Request:\n{prompt}\n\nCode:\n{code}",
            800,
        )
    except Exception as exc:
        logger.exception("TESTER FAILED - CODE PRESERVED")
        test = f"Static review incomplete: {type(exc).__name__}."
        fix = "Fixer skipped because static review failed."
        progress.finish("tester", "Static review unavailable", "warning")
        progress.finish("fixer", "Skipped because static review failed", "skipped")
    else:
        progress.finish("tester", "Static AI review completed")
        progress.start("fixer", "Preparing correction suggestions")
        try:
            fix = ask_agent(
                "Fixer",
                "Suggest corrections. Do not claim fixes were applied.",
                f"Review:\n{test}\n\nCode:\n{code}",
                700,
            )
        except Exception as exc:
            logger.exception("FIXER FAILED - CODE PRESERVED")
            fix = f"Correction suggestions unavailable: {type(exc).__name__}."
            progress.finish("fixer", "Correction suggestions unavailable", "warning")
        else:
            progress.finish("fixer", "Correction suggestions prepared")

    test = (
        "AUTOMATED STATIC VALIDATION\n"
        + json.dumps(validation_report, indent=2)
        + "\n\nAI STATIC REVIEW\n"
        + test
    )

    logger.info("WORKFLOW COMPLETE")

    return {
        "manager": manager,
        "plan": plan,
        "code": code,
        "test": test,
        "fix": fix,
    }






