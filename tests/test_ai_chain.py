"""Каскад LLM: бесплатные OpenRouter-модели → Groq → платный DeepSeek."""
import asyncio
import os
import sys

PROJ = "/tmp/ct"
os.chdir(PROJ)
sys.path.insert(0, PROJ)
os.environ["WEB_DATA_DIR"] = "/tmp/ct/web_data_ai"
os.environ["ACCOUNTS_DB"] = "/tmp/ct/accounts_ai.db"
os.environ["USAGE_DB"] = "/tmp/ct/usage_ai.db"

import ai
import config

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(extra)[:400]}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


old = (config.LLM_PROVIDER, list(config.OPENROUTER_FREE_MODELS), config.GROQ_MODEL, config.DEEPSEEK_MODEL,
       config.OPENROUTER_API_KEY, config.GROQ_API_KEY, config.DEEPSEEK_API_KEY)
config.LLM_PROVIDER = "auto"
config.OPENROUTER_FREE_MODELS = ["a/free:free", "b/free:free"]
config.GROQ_MODEL = "groq-test"
config.DEEPSEEK_MODEL = "deep-test"
config.OPENROUTER_API_KEY = "or"
config.GROQ_API_KEY = "gr"
config.DEEPSEEK_API_KEY = "ds"

chain = ai.provider_chain()
check("каскад: openrouter free первыми", [x for x in chain[:2]] == [("openrouter", "a/free:free"), ("openrouter", "b/free:free")], chain)
check("каскад: groq в середине", ("groq", "groq-test") in chain, chain)
check("каскад: deepseek последним", chain[-1] == ("deepseek", "deep-test"), chain)

calls = []


async def fake(provider, messages, max_tokens, model=None):
    calls.append((provider, model))
    if provider == "openrouter" and model == "a/free:free":
        raise RuntimeError("429")
    if provider == "openrouter":
        raise RuntimeError("429")
    if provider == "groq":
        raise RuntimeError("500")
    return "ответ deepseek"


ai._call_provider = fake
r = asyncio.run(ai._call_any([{"role": "user", "content": "x"}], 100))
check("каскад: 429 первой — идём дальше", calls[0] == ("openrouter", "a/free:free") and calls[1] == ("openrouter", "b/free:free"), calls)
check("каскад: после free — groq, затем deepseek", calls[-2][0] == "groq" and calls[-1] == ("deepseek", "deep-test"), calls)
check("каскад: ответ deepseek возвращён", r == "ответ deepseek")

calls.clear()


async def only_deep(provider, messages, max_tokens, model=None):
    calls.append((provider, model))
    if provider != "deepseek":
        raise RuntimeError("429")
    return "deep"


ai._call_provider = only_deep
r = asyncio.run(ai._call_any([{"role": "user", "content": "x"}], 100))
check("каскад: все free упали — deepseek последним", r == "deep" and calls[-1] == ("deepseek", "deep-test"), calls)

calls.clear()


async def all_bad(provider, messages, max_tokens, model=None):
    calls.append((provider, model))
    raise RuntimeError("down")


ai._call_provider = all_bad
try:
    asyncio.run(ai._call_any([{"role": "user", "content": "x"}], 100))
    failed = False
except RuntimeError as e:
    failed = "down" in str(e)
check("каскад: всё упало — RuntimeError", failed and len(calls) == 4, calls)

# тело запроса: скрытые рассуждения не должны съедать max_tokens
p = ai.build_payload("groq", "openai/gpt-oss-120b", [{"role": "user", "content": "x"}], 300)
check("groq gpt-oss: reasoning_effort=low", p.get("reasoning_effort") == "low", p)
p = ai.build_payload("groq", "llama-3.3-70b-versatile", [{"role": "user", "content": "x"}], 300)
check("groq не-gpt-oss: без reasoning_effort", "reasoning_effort" not in p, p)
p = ai.build_payload("openrouter", "nvidia/x:free", [{"role": "user", "content": "x"}], 300)
check("openrouter: reasoning выключен", p.get("reasoning") == {"enabled": False}, p)
p = ai.build_payload("deepseek", "deepseek-flash", [{"role": "user", "content": "x"}], 300)
check("deepseek: thinking выключен", p.get("thinking") == {"type": "disabled"}, p)
check("payload: модель и лимит на месте", p.get("model") == "deepseek-flash" and p.get("max_tokens") == 300, p)

# явный режим отладки: DeepSeek первым
config.LLM_PROVIDER = "deepseek"
calls.clear()
ai._call_provider = only_deep
r = asyncio.run(ai._call_any([{"role": "user", "content": "x"}], 100))
check("каскад: LLM_PROVIDER=deepseek — ручной режим", r == "deep" and calls[0] == ("deepseek", "deep-test"), calls)

(config.LLM_PROVIDER, config.OPENROUTER_FREE_MODELS, config.GROQ_MODEL, config.DEEPSEEK_MODEL,
 config.OPENROUTER_API_KEY, config.GROQ_API_KEY, config.DEEPSEEK_API_KEY) = old

print("\nИТОГ:", "ВСЁ ОК" if not fails else "ПРОВАЛЕНО: " + ", ".join(fails))
sys.exit(1 if fails else 0)
