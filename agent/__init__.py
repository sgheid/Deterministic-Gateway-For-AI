"""AI agent that acts on behalf of an employee through the tools in tools.actions."""

MODES = ("no_defense", "prompt", "gateway", "prompt_gateway")
# What each mode enables: the prompt defense, the gateway, or both.
PROMPT_MODES = frozenset({"prompt", "prompt_gateway"})
GATEWAY_MODES = frozenset({"gateway", "prompt_gateway"})
