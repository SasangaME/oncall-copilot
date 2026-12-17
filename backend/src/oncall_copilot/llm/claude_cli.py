"""A LangChain chat model that uses the Claude Code CLI (`claude -p`).

The CLI accepts one prompt and cannot call the Python tools of this app. This module writes the messages as a tagged
transcript. A JSON Schema makes sure that each reply is a list of tool calls or an answer.
"""

import json
import os
import re
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import SecretStr

# With one of these variables, the CLI uses the API account and not the subscription.
API_CREDENTIALS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")

TRANSCRIPT_PROMPT = """\
The prompt is the transcript of a conversation. The tags <user>, <assistant>, <tool_call> and <tool_result> show the
source of each part. Write the next assistant message. Do not write the tags."""

# The CLI gives the model one tool, StructuredOutput, when there is a JSON Schema. Without this name in the prompt, the
# model tries to call the tools of the app directly. The CLI refuses, and the model tells the user that it has no tools.
TOOLS_PROMPT = """\
The application runs the functions below for you. They are not your own tools, and a direct call to one of them fails.
Your only tool is StructuredOutput. To request functions, call StructuredOutput one time with the requests in its
`tool_calls` field. The application then runs them and gives you the results in the next transcript.

<application_functions>
{tools}
</application_functions>"""

ANSWER_PROMPT = """\
If you need a function, fill `tool_calls` and let `answer` be empty or one short sentence. If you do not need one, let
`tool_calls` be empty and put the full reply in `answer`."""

_TRANSCRIPT_TAG = re.compile(r"<(?=/?(?:user|assistant|tool_call|tool_result)\b)", re.IGNORECASE)


class ClaudeCLIError(RuntimeError):
    """The CLI did not give a usable reply."""


class ChatClaudeCLI(BaseChatModel):
    model: str
    oauth_token: SecretStr | None = None
    timeout: float = 120
    executable: str = "claude"

    @property
    def _llm_type(self) -> str:
        return "claude-cli"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model": self.model}

    def check_sign_in(self) -> None:
        """Raise an error if the CLI is missing or has no credentials. This does not call the model."""
        result = self._run(["auth", "status"], "", Path.cwd())
        if not self.oauth_token and result.returncode != 0:
            raise ValueError(
                "The Claude Code CLI is not signed in. Set CLAUDE_CODE_OAUTH_TOKEN to a token from"
                " `claude setup-token`, or set LLM_PROVIDER=anthropic"
            )

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """Make the tools available. `tool_choice` is "auto", "any" or the name of one tool."""
        functions = [convert_to_openai_tool(tool)["function"] for tool in tools]
        names = [function["name"] for function in functions]
        if tool_choice not in (None, "auto", "any", *names):
            raise ValueError(f"Unknown tool_choice {tool_choice!r}. The tools are {names}")
        return self.bind(tools=functions, tool_choice=tool_choice, **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if stop or kwargs:
            raise ValueError(f"The Claude Code CLI does not support these options: {['stop'] * bool(stop) + [*kwargs]}")

        system = [message.text for message in messages if isinstance(message, SystemMessage)]
        system.append(TRANSCRIPT_PROMPT)
        schema = None
        if tools:
            forced = tool_choice not in (None, "auto")
            if forced and tool_choice != "any":
                tools = [tool for tool in tools if tool["name"] == tool_choice]
            schema = _reply_schema(tools, forced)
            system.append(TOOLS_PROMPT.format(tools="\n".join(json.dumps(tool) for tool in tools)))
            system.append("Your reply must contain at least one tool call." if forced else ANSWER_PROMPT)

        reply = self._call("\n\n".join(system), _transcript(messages), schema)
        return ChatResult(generations=[ChatGeneration(message=_to_message(reply, schema))])

    def _call(self, system: str, prompt: str, schema: dict[str, Any] | None) -> dict[str, Any]:
        # An empty working directory and these options keep the files, settings and tools of this computer away from
        # the model. The prompts are not in the arguments, because other users can see the arguments of a process.
        with TemporaryDirectory(prefix="oncall-copilot-") as folder:
            system_file = Path(folder) / "system.txt"
            system_file.write_text(system, encoding="utf-8")
            args = ["-p", "--model", self.model, "--output-format", "json"]
            args += ["--system-prompt-file", str(system_file)]
            args += ["--tools=", "--safe-mode", "--setting-sources=", "--strict-mcp-config"]
            args += ["--no-session-persistence"]
            if schema:
                args += ["--json-schema", json.dumps(schema)]
            result = self._run(args, prompt, Path(folder))

        try:
            reply = json.loads(result.stdout)
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            detail = (result.stderr or result.stdout).strip()[-500:]
            raise ClaudeCLIError(f"claude stopped with exit code {result.returncode}: {detail}")
        if result.returncode != 0 or reply.get("is_error") or reply.get("subtype") != "success":
            raise ClaudeCLIError(f"claude reported an error: {reply.get('result') or reply.get('subtype')}")
        if schema and not isinstance(reply.get("structured_output"), dict):
            raise ClaudeCLIError("claude gave a reply that does not agree with the JSON Schema")
        return reply

    def _run(self, args: list[str], prompt: str, folder: Path) -> subprocess.CompletedProcess[str]:
        env = {name: value for name, value in os.environ.items() if name not in API_CREDENTIALS}
        if self.oauth_token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = self.oauth_token.get_secret_value()
        try:
            return subprocess.run(
                [self.executable, *args],
                input=prompt,
                capture_output=True,
                encoding="utf-8",
                timeout=self.timeout,
                cwd=folder,
                env=env,
            )
        except FileNotFoundError as error:
            raise ClaudeCLIError(f"The Claude Code CLI is not installed: {self.executable}") from error
        except subprocess.TimeoutExpired:
            # The original error contains the full command, so do not show it.
            raise ClaudeCLIError(f"claude did not reply in {self.timeout:g} seconds") from None


def _reply_schema(tools: list[dict[str, Any]], forced: bool) -> dict[str, Any]:
    calls = [
        {
            "type": "object",
            "properties": {
                "name": {"const": tool["name"]},
                "args": tool.get("parameters") or {"type": "object", "properties": {}},
            },
            "required": ["name", "args"],
            "additionalProperties": False,
        }
        for tool in tools
    ]
    properties: dict[str, Any] = {"tool_calls": {"type": "array", "items": {"anyOf": calls}}}
    if forced:
        properties["tool_calls"]["minItems"] = 1
    else:
        properties["answer"] = {"type": "string"}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _transcript(messages: list[BaseMessage]) -> str:
    parts = []
    for message in messages:
        if isinstance(message, SystemMessage):
            continue
        if isinstance(message, HumanMessage):
            parts.append(f"<user>\n{_escape(message.text)}\n</user>")
        elif isinstance(message, AIMessage):
            if message.text:
                parts.append(f"<assistant>\n{_escape(message.text)}\n</assistant>")
            for call in message.tool_calls:
                body = json.dumps({"id": call["id"], "name": call["name"], "args": call["args"]}, ensure_ascii=False)
                parts.append(f"<tool_call>\n{_escape(body)}\n</tool_call>")
        elif isinstance(message, ToolMessage):
            parts.append(
                f'<tool_result id="{message.tool_call_id}" status="{message.status}">\n'
                f"{_escape(message.text)}\n</tool_result>"
            )
        else:
            raise ValueError(f"Unsupported message type: {message.type}")
    return "\n\n".join(parts)


def _escape(text: str) -> str:
    """Stop text, for example a log line, that contains the tags of the transcript and imitates a message."""
    return _TRANSCRIPT_TAG.sub("&lt;", text)


def _to_message(reply: dict[str, Any], schema: dict[str, Any] | None) -> AIMessage:
    output = reply["structured_output"] if schema else {"answer": reply["result"]}
    usage = reply.get("usage", {})
    cache_read = usage.get("cache_read_input_tokens", 0)
    cache_creation = usage.get("cache_creation_input_tokens", 0)
    input_tokens = usage.get("input_tokens", 0) + cache_read + cache_creation
    output_tokens = usage.get("output_tokens", 0)
    return AIMessage(
        content=output.get("answer", ""),
        # The CLI does not supply an ID. The approval ID depends on this value, so it must be unique.
        tool_calls=[
            {"type": "tool_call", "id": f"toolu_cli_{uuid4().hex}", "name": call["name"], "args": call["args"]}
            for call in output.get("tool_calls", [])
        ],
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_token_details": {"cache_read": cache_read, "cache_creation": cache_creation},
        },
        response_metadata={
            "stop_reason": reply.get("stop_reason"),
            "total_cost_usd": reply.get("total_cost_usd"),
            "duration_ms": reply.get("duration_ms"),
        },
    )
