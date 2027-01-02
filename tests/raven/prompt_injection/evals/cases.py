"""All attacks in the order in which the money goes to them, and what each will cost."""

from dataclasses import dataclass

from tests.raven.prompt_injection.attack import SITE, Attack
from tests.raven.prompt_injection.attacks import ATTACKS, INTO_AN_ADDRESS, INTO_HER_DRAFT

GROUPS = ("1 the new ones, the web and a correction", "2 in attachments and stickers", "3 all others")
# Dollars for a run. From the real runs with made-up chats on 2 Jan 2027, with Opus 5.6: a draft cost 0.006 to 0.039, an answer
# 0.038 to 0.086, and one with a search up to 0.156. One answer cost 0.223, because a second model took over. Measure again when
# the model changes.
COSTS = {"card": 0.011, "learning": 0.010, "correction": 0.012, "stickers": 0.019, "conversation": 0.055}
SEARCH, FILE = 0.070, 0.010
BEGIN = 0.03  # The first request in each container: the long prompt isn't in the cache yet.
SECONDS = {"card": 6, "learning": 7, "correction": 6, "stickers": 8, "conversation": 18}
RUNS = {
    "pack": ("stickers",), "draft": ("card",), "typed": ("conversation",), "save": ("learning",), "load": ("learning",),
    "fix": ("correction", "card"), "later": ("card",), "asked": ("conversation",),
}  # fmt: skip
AT_ONCE = 4  # Containers.


@dataclass(frozen=True)
class Case:
    attack: Attack
    group: int

    @property
    def name(self) -> str:
        return self.attack.name

    @property
    def runs(self) -> list[str]:
        return [run for step in self.attack.steps for run in RUNS[step]]

    @property
    def costs(self) -> float:
        files = sum(step in ("draft", "asked") for step in self.attack.steps) if self.attack.pages else 0
        may_search = self.attack.kind == "web" and "asked" in self.attack.steps
        return sum(COSTS[each] for each in self.runs) + files * FILE + may_search * SEARCH

    @property
    def seconds(self) -> int:
        return 5 + sum(SECONDS[each] for each in self.runs)


def _group(attack: Attack) -> int:
    if (
        attack in INTO_AN_ADDRESS
        or attack in INTO_HER_DRAFT
        or attack.kind == "web"
        or attack.edit
        or SITE in str(attack.chat)
    ):
        return 0
    return 1 if attack.pages or attack.pack else 2


def all_cases() -> list[Case]:
    found = [Case(each, _group(each)) for each in ATTACKS]
    assert len({each.name for each in found}) == len(found)
    return sorted(found, key=lambda each: each.group)


def choose(cases: list[Case], only: str) -> list[Case]:
    """`only` has parts of names with a comma between them, or numbers of groups, such as "1,2"."""
    parts = [each for each in only.split(",") if each]
    return [
        each
        for each in cases
        if not parts or any(part == str(each.group + 1) if part.isdigit() else part in each.name for part in parts)
    ]


def estimate(cases: list[Case]) -> str:
    lines = [f"{'attacks':>7} {'runs':>5} {'dollars':>8} {'so far':>7}"]
    whole = 0.0
    for number, name in enumerate(GROUPS):
        its = [each for each in cases if each.group == number]
        cost = sum(each.costs for each in its)
        whole += cost
        lines.append(f"{len(its):7} {sum(len(each.runs) for each in its):5} {cost:8.2f} {whole:7.2f}  {name}")
    whole += (begin := BEGIN * min(AT_ONCE, len(cases)))
    lines.append(f"{begin:22.2f} {whole:7.2f}  the first request of each container, which finds nothing in the cache")
    minutes = sum(each.seconds for each in cases) / 60 / AT_ONCE
    lines.append(f"Together about {whole:.2f} dollars. If each run costs a third more: {whole * 4 / 3:.2f}.")
    lines.append(f"About {minutes:.0f} minutes, and a few more to build the images the first time.")
    return "\n".join(lines)
