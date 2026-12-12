"""Versioned prompt templates stored as YAML next to this module."""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

PROMPT_DIR = Path(__file__).parent
_DATA_TAGS = ("<article>", "</article>", "<sources>", "</sources>")


@dataclass(frozen=True)
class PromptTemplate:
    version: str
    system: str
    user_template: str
    examples: tuple[dict, ...]

    def build_messages(self, **fields: str) -> list[dict[str, str]]:
        """System prompt + few-shot turns + the real input, as chat messages."""
        messages = [{"role": "system", "content": self.system.strip()}]
        for ex in self.examples:
            header = f"OUTPUT LANGUAGE: {ex['language']}\n" if "language" in ex else ""
            messages.append(
                {
                    "role": "user",
                    "content": f"{header}<article>\n{ex['article'].strip()}\n</article>",
                }
            )
            messages.append(
                {"role": "assistant", "content": json.dumps(ex["output"], ensure_ascii=False)}
            )
        safe = {k: neutralize(v) for k, v in fields.items()}
        messages.append({"role": "user", "content": self.user_template.format(**safe).strip()})
        return messages


LANGUAGE_NAMES = {"ka": "Georgian (ქართული)", "en": "English", "ru": "Russian"}


def neutralize(text: str) -> str:
    """Prevent untrusted text from closing our data delimiters (prompt-injection guard)."""
    for tag in _DATA_TAGS:
        text = text.replace(tag, tag.replace("<", "‹").replace(">", "›"))
    return text


@lru_cache
def load_prompt(name: str) -> PromptTemplate:
    data = yaml.safe_load((PROMPT_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    return PromptTemplate(
        version=data["version"],
        system=data["system"],
        user_template=data["user_template"],
        examples=tuple(data.get("examples", [])),
    )
