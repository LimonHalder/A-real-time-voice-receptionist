"""A scripted chat model so the REAL LangChain agent loop (tools, streaming, memory) runs offline."""
import json
import re

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult


def tool_call(name: str, **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{name}"}])


class ScriptedModel(BaseChatModel):
    script: list
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _next(self) -> AIMessage:
        msg = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        return msg

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self._next())])

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        msg = self._next()
        if msg.tool_calls:
            chunks = [{"name": t["name"], "args": json.dumps(t["args"]), "id": t["id"], "index": i}
                      for i, t in enumerate(msg.tool_calls)]
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=chunks))
        else:
            for word in re.findall(r"\S+\s*", msg.content):
                yield ChatGenerationChunk(message=AIMessageChunk(content=word))
