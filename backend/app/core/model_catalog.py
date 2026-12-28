"""Model IDs: their format, and those offered in the inquiry model catalog.

Migration d7fec49c16de seeds the same IDs into ``inquiry_models``; a unit test
keeps the two lists equal.
"""

# An OpenRouter id: ``author/model``, optionally with a ``:variant``. Each part
# starts with a letter or digit, so an id cannot change the path of a URL.
MODEL_ID_PATTERN = r"^~?[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._:-]*$"

INQUIRY_CATALOG_MODELS: tuple[str, ...] = (
    "openai/gpt-6.2-sol",
    "openai/gpt-6.1-sol",
    "openai/gpt-6.1-terra",
    "openai/gpt-6-luna",
    "openai/gpt-6.2-sol-pro",
    "openai/gpt-6.1-sol-pro",
    "openai/gpt-6.1-terra-pro",
    "openai/gpt-6-luna-pro",
)
