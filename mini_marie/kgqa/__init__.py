"""KGQA ReAct agent with dynamic MCP loading and online/offline workflow replay."""

__all__ = ["run_kgqa"]


def __getattr__(name: str):
    if name == "run_kgqa":
        from mini_marie.kgqa.orchestrator import run_kgqa

        return run_kgqa
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
