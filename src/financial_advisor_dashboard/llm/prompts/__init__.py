"""Jinja2 prompt loader.

Prompts are plain markdown (`.md`) files; Jinja is the renderer that
substitutes variables in user-message templates. System prompts have no
variables and must render byte-stable across calls — they form the cached
prefix sent with `cache_control: ephemeral`.
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_TEMPLATE_DIR = Path(__file__).parent

_env = Environment(
    loader=FileSystemLoader(_TEMPLATE_DIR),
    autoescape=False,  # plaintext for an LLM, not HTML
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)


def render(template_name: str, **ctx: object) -> str:
    """Render a `.md` prompt by filename. Raises on missing variables."""
    return _env.get_template(template_name).render(**ctx)
