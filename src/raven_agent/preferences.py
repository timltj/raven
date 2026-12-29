"""What the owner can choose in `/settings`, and what they chose. It counts from their next message."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, get_args

from raven_agent.skills import Skills
from raven_agent.storage.disk import write_whole
from raven_interface.work import Choices, Effort, ModelChoice, Settings, ToolChoice

# The default tools of the SDK, by what they are for. The ids are stored, so never change one.
# `test_agent_in_docker.py` fails if the SDK has one that isn't here.
TOOLS: dict[str, tuple[str, tuple[str, ...]]] = {
    "web_search": ("Search the web", ("WebSearch",)),
    "web_pages": ("Open web pages", ("WebFetch",)),
    "read": ("Read files and chats", ("Read", "Glob", "Grep")),  # The SDK has the last two only without a shell.
    "write": ("Write files", ("Write", "Edit", "NotebookEdit")),
    "commands": ("Run commands and code", ("Bash", "Monitor", "TaskStop")),
    "subagents": ("Use subagents", ("Agent", "SendMessage", "ListAgents")),
    "code": ("Work on code projects", ("EnterWorktree", "ExitWorktree", "ReportFindings")),
}
# With `ToolSearch`, Claude only finds the other tools. The page has the skills one by one. A question only goes to the
# owner.
NOT_OFFERED = ("ToolSearch", "Skill", "AskUserQuestion")
# Always off. Claude works only while it answers, so a reminder would come late or never. A workflow, such as the deep research
# of the SDK, starts many agents, and uses much of the owner's plan.
NEVER = ("CronCreate", "CronDelete", "CronList", "ScheduleWakeup", "RemoteTrigger", "Workflow")
HIDDEN_MODELS = ("fable",)  # What the engine offers and the owner doesn't want.


class WrongChoiceError(Exception):
    """This can't be chosen."""


def names_of(tools_off: list[str]) -> list[str]:
    """What the SDK calls these tools."""
    return [name for each in tools_off if each in TOOLS for name in TOOLS[each][1]]


def models_from(info: dict[str, Any] | None) -> list[ModelChoice]:
    """From what the engine says at its start. It has an entry "default" too, which is one of the others. The conversation needs
    the mode `auto`, so a model without it is left out."""
    return [
        ModelChoice(
            id=each.get("resolvedModel") or each["value"],
            name=each["displayName"],
            about=each.get("description", ""),
            efforts=[level for level in get_args(Effort) if level in (each.get("supportedEffortLevels") or [])],
        )
        for each in (info or {}).get("models", [])
        if each["value"] not in ("default", *HIDDEN_MODELS) and each.get("supportsAutoMode")
    ]


def _read(path: Path) -> Settings:
    """An older Raven had a second model, for drafts. The model and the effort of such a file go back to the defaults, and all
    else stays."""
    its = json.loads(path.read_bytes())
    if "drafts_model" in its:
        its = {name: value for name, value in its.items() if name not in ("model", "effort")}
        its["skills_off"] = [each for each in its.get("skills_off", []) if each != "deep-research"]
    return Settings.model_validate(its)


class Preferences:
    """The settings on the disk."""

    def __init__(self, path: Path, ask_models: Callable[[], Awaitable[list[ModelChoice]]], skills: Skills) -> None:
        """`ask_models` starts an engine, so it is called once. That can take longer than the bot waits, so the program does
        it at its start."""
        self._path = path
        self._ask_models = ask_models
        self.skills = skills
        self._models: list[ModelChoice] = []
        self._asks = asyncio.Lock()
        self.now = _read(path) if path.exists() else Settings()

    async def choices(self) -> Choices:
        async with self._asks:
            self._models = self._models or await self._ask_models()
        tools = [ToolChoice(id=each, name=name) for each, (name, _) in TOOLS.items()]
        return Choices(settings=self.now, models=self._models, tools=tools, skills=self.skills.choices())

    async def change(self, new: Settings) -> Choices:
        can = await self.choices()
        # A model that is chosen already can stay, also if a new SDK doesn't list it any more.
        if new.model not in {self.now.model, *(each.id for each in can.models)}:
            raise WrongChoiceError
        if {*new.tools_off} - TOOLS.keys():
            raise WrongChoiceError
        # One that is off can stay so, also if it is gone.
        if {*new.skills_off} - {each.id for each in can.skills} - {*self.now.skills_off}:
            raise WrongChoiceError
        write_whole(self._path, new.model_dump_json())
        self.now = new
        return await self.choices()
