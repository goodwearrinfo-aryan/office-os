# The brain: model calls on NVIDIA NIM

Office OS calls models through one door, `office_os/think.py`. There is no local
model: every call goes to NVIDIA NIM's OpenAI-style endpoint
(`https://integrate.api.nvidia.com/v1`) at one of three levels.

| Level | Default model | Max answer | Max prompt | Calls a day |
|---|---|---|---|---|
| `fast` | `nvidia/nemotron-3.5-lightning-30b-a3b` | 512 tokens | 8,000 chars | 500 |
| `medium` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | 1,500 tokens | 32,000 chars | 150 |
| `deep` | `moonshotai/kimi-k3.1-pro` | 4,096 tokens | 200,000 chars | 40 |

All levels share a cap of 2,000,000 tokens a day. A call past any cap, or with a
prompt too long for its level, is refused before anything is sent.

## Set it up

```sh
export NVIDIA_API_KEY=nvapi-...           # or OFFICE_NIM_KEY_FILE=~/.office-os/nim.key (mode 600)
python3 -m office_os think-models         # the names NIM really serves
python3 -m office_os think "Say hi in five words"
python3 -m office_os think "Plan the screener fix" --level deep
python3 -m office_os think-usage          # today's calls and tokens, by level
python3 -m office_os doctor               # shows whether model calls are on
```

Run `think-models` once: the Kimi name is the likely API form of the catalog's
`kimi-k3.1-pro`. If NIM serves another name, set `OFFICE_THINK_MODEL_DEEP`.

## Settings

| Variable | Default |
|---|---|
| `OFFICE_NIM_BASE_URL` | `https://integrate.api.nvidia.com/v1` (https, or a proxy on 127.0.0.1) |
| `OFFICE_THINK_MODEL_FAST`, `_MEDIUM`, `_DEEP` | the models above |
| `OFFICE_THINK_CAP_FAST`, `_MEDIUM`, `_DEEP` | 500, 150, 40 calls a day |
| `OFFICE_THINK_TOKENS_PER_DAY` | 2000000 |
| `OFFICE_THINK_TIMEOUT` | 120 seconds |

## The token log

Every call adds one line to `~/.office-os/think.jsonl`: time, level, model,
tokens in and out, milliseconds, whether it worked, and who called. The prompt,
the answer, the model's reasoning and the key are never written there.

## From Python

```python
from office_os import config, think
s = config.load()
think.think(s, "Which agent fits this task? One word.", level="fast", caller="brain")
think.think_checked(s, "Plan as JSON", check=lambda t: t.lstrip().startswith("{"),
                    start="medium", top="deep", caller="planner")
```

`think_checked` starts at the cheapest level and climbs one level only when
the check (plain code) says the answer won't do.

## Terms

NVIDIA offers these models under its API Trial Terms of Service, with no price
or rate limit on the model pages (checked Dec 2026). Read those terms, or move
to a paid NIM plan or self-hosting, before an office you sell depends on them.
