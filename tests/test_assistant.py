"""The assistant's loop with a stand-in for Anthropic: read tools run at once, changes wait for the person."""
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import assistant  # noqa: E402


def block(**k):
    return types.SimpleNamespace(**k)


def reply(content, stop):
    return types.SimpleNamespace(content=content, stop_reason=stop,
                                 usage=types.SimpleNamespace(input_tokens=100, output_tokens=20, cache_read_input_tokens=0, cache_creation_input_tokens=0))


class Host:
    def __init__(self):
        self.calls, self.usage = [], []

    def _assistant_key(self):
        return "sk-ant-test"

    def _assistant_model(self):
        return "claude-haiku-5-5"

    def _assistant_usage(self, model, u):
        self.usage.append((model, u))

    def _assistant_tool(self, name, inp):
        self.calls.append((name, inp))
        return {"count": 1, "games": [{"name": "Hades"}]}


def run(monkeypatch, script):
    host = Host()
    a = assistant.Assistant(host)
    sent = []

    class Msgs:
        def create(self, **kw):
            sent.append([dict(m) if isinstance(m, dict) else m for m in kw["messages"]])
            return script.pop(0)
    monkeypatch.setattr(a, "_client", lambda: types.SimpleNamespace(messages=Msgs()))
    return host, a, sent


def test_read_tools_run_and_answer(monkeypatch):
    host, a, sent = run(monkeypatch, [
        reply([block(type="tool_use", id="t1", name="find_games", input={"query": "hades"})], "tool_use"),
        reply([block(type="text", text="You have Hades.")], "end_turn")])
    out = a.ask("c", "do I have hades?")
    assert out["text"] == "You have Hades." and host.calls == [("find_games", {"query": "hades"})]
    assert sent[1][-1]["content"][0]["tool_use_id"] == "t1"
    assert len(host.usage) == 2


def test_changes_wait_for_the_person(monkeypatch):
    host, a, sent = run(monkeypatch, [
        reply([block(type="text", text="Here's the change."), block(type="tool_use", id="t2", name="update_game", input={"name": "Hades", "changes": {"status": "Completed"}})], "tool_use"),
        reply([block(type="text", text="Done.")], "end_turn")])
    out = a.ask("c", "mark hades completed")
    assert out["confirm"][0]["tool"] == "update_game" and not host.calls     # nothing ran yet
    out = a.answer("c", "t2", "Confirmed and saved.")
    assert out["text"] == "Done."
    assert sent[1][-1]["content"] == [{"type": "tool_result", "tool_use_id": "t2", "content": "Confirmed and saved."}]


def test_cost_uses_list_prices():
    assert assistant.cost("claude-haiku-5-5", {"in": 1_000_000, "out": 1_000_000}) == 0.6


def test_the_page_cannot_read_the_assistants_key():
    """pywebview hands the page every public method of Api, so the assistant's helpers (its key above all) stay private."""
    import main
    public = {n for n in dir(main.Api) if not n.startswith("_") and callable(getattr(main.Api, n))}
    assert not public & {"get_key", "model", "add_usage", "tool"}
    assert all(hasattr(main.Api, n) for n in ("_assistant_key", "_assistant_model", "_assistant_usage", "_assistant_tool"))
