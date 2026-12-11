# Launch files and their arguments

This page lists every launch file of the system, what it starts, and its arguments with their
defaults. The [README](../README.md#running-the-system) shows which command to run for each case,
and [CONFIGURATION.md](CONFIGURATION.md) lists the parameters of the nodes.

## The interaction system

### The whole stack: `interaction_system main.launch.py`

This launch file starts speech (simple_hri) and the interaction system
(`interaction_system.launch.py`, with its interpretation server), all with the same parameter
file. The GUI starts it too, with `speech:=none` or with `speech:=simple_hri` and the `stt`,
`tts` and `whisper_model` of its Configuration page.

| Argument | Default value | Description |
|---|---|---|
| `speech` | `simple_hri` | The speech package: `simple_hri` or `none` (no speech nodes; see below) |
| `stt` | `faster_whisper` | simple_hri's speech-to-text: `faster_whisper` (`stt_faster_whisper`: faster-whisper with Silero VAD) or `whisper` (`stt_whisper`: Whisper with WebRTC VAD) |
| `tts` | `piper` | simple_hri's text-to-speech: `piper` (`tts_piper`: the Piper voice of the language) or `mms` (`tts_mms`: MMS-TTS) |
| `whisper_model` | `small` | Whisper model of simple_hri: `tiny`, `base`, `small`, `medium`, `large-v3` |
| `input_device` | `''` | The microphone of `stt_faster_whisper` (its `input_device`): a sounddevice device name; empty: PortAudio's default. `stt_whisper` ignores it |
| `background_noise` | `medium` | The noise of the room for simple_hri's speech recognition (its `noise_margin`): a sound is voice only if it is `low` 4, `medium` 6 or `high` 8 dB louder than the background measured while waiting for the person, or a number of dB. Low for a quiet room, high for a noisy one, where the person must speak close to the microphone ([how listening works in a noisy room](https://github.com/rodperex/simple_hri#how-listening-works-in-a-noisy-room)) |
| `language` | `''` | The language of the conversation: a language file, by code or name (`en`, `es`, `English`, `Spanish`). Empty: the intelligence's `language` of the parameter files, or English if none |
| `params_file` | `''` (`config/app_params.yaml` of `interaction_system`) | The parameters of the intelligence and the orchestrator, and the model binding of the interpretation server |
| `config_file` | `''` (`config/interaction_behaviors_config.yaml`) | The koch2 runtime: the orchestrator and the runners (e.g. the trees of an ablation) |
| `catalog_file` | `''` (`config/interaction_orchestrator_params.yaml`) | The catalog of dialogue behaviors and the default limits |
| `ollama_host` | `''` (the parameter files: `127.0.0.1:11434`) | The Ollama of the interpretation server (the model binding's `ollama.host` and `ollama.port`), as `host[:port]`; it takes precedence over the parameter files and the GUI's. Empty: Ollama on this computer. `localhost:11439`: a GPU server through its SSH tunnel |
| `yesno` | `interaction` | Who answers `/interaction/yesno`: `interaction` (the system's own model), `none` (not offered), or a simple_hri engine started by this launch file: `keywords` (word lists, no model), `local`, `ollama`, `hf` or `openai` ([the basic skills](#the-basic-skills)) |
| `extract` | `interaction` | Who answers `/interaction/extract`: `interaction`, `none`, or a simple_hri engine: `local`, `ollama`, `hf` or `openai` |
| `yesno_model` | `''` | The model of `yesno`: with `interaction`, a model of the binding's provider (empty: the model of the questions); with a simple_hri engine, its model (empty: the engine's default) |
| `extract_model` | `''` | The model of `extract`, as `yesno_model` |

With `speech:=simple_hri`, the launch file starts simple_hri's speech-to-text node as
`stt_service_node` and its text-to-speech node as `tts_service_node`. With `speech:=none`, another
node provides speech, e.g. the simulation of `interaction_sim` or your robot.

Two local ports keep the two places of Ollama apart: 11434 is Ollama on this computer (the
official installer's service, and the default), 11439 a GPU server through its SSH tunnel
(`ssh -N -L 11439:localhost:11436 <user>@<server>`). `ollama_host:=localhost:11439` selects the
server; without it the interpretation server uses this computer's Ollama. If a port is taken,
`ss -ltnp | grep 11434` (or `11439`) shows the process that holds it
([GPU_SERVER.md](GPU_SERVER.md#the-tunnel)).

`input_device:=default` goes through the system's sound server, which converts the sample rate.
Use it when the default device is a raw ALSA device that does not record at 16 kHz ("Invalid
sample rate" in the speech-to-text's log).

`language` sets the intelligence's `language` (the file's name: `English`, `Spanish`), the
language of the speech-to-text and the voice, from the file's `speech` settings
([CONFIGURATION.md](CONFIGURATION.md#simple_hris-speech-nodes),
[ADDING_A_LANGUAGE.md](ADDING_A_LANGUAGE.md)). A language without a file stops the launch.

When the environment variable `DIALOSTACK_GUI_PARAMS` points to a YAML file (the GUI writes one
from its Configuration page), it is applied after `params_file`, so its values take precedence;
`interaction_system.launch.py` does the same. The argument `language` is applied after both: it
sets the intelligence's `language` whatever the files say.

### The basic skills

The launch configuration says which engine, and which model, answers each basic skill
([ROS_INTERFACES.md](ROS_INTERFACES.md#the-basic-skills)); the node `basic_skills` serves them
under the interaction system's names whatever the engine:

| Skill | Engine | What is started |
|---|---|---|
| `/interaction/say`, `/interaction/listen` | `speech` (`stt`, `tts`, `whisper_model`) | Forwarded to the speech capability, `/tts_action` and `/stt_action` |
| `/interaction/yesno`, `/interaction/extract` | `interaction` (default) | Nothing more: the interaction intelligence asks the interpretation server, with the model binding of the parameter files; `yesno_model` or `extract_model` routes the question to another model of the same provider |
| | `keywords`, `local`, `ollama`, `hf`, `openai` | simple_hri's node for that engine (`yesno_<engine>`, `extract_<engine>`, or one `llm_local` for both with `local`), with its prompts in the language of the conversation and the model of `yesno_model` or `extract_model`; its service is remapped to a hidden name, `/interaction/_simple_hri/...`. `ollama` uses `ollama_host` too |
| | `none` | Nothing: the skill is not offered |

The system's own model is the default because it is already loaded for the conversations: no
second model takes memory on the GPU, and the skills speak the same languages as the
conversations. simple_hri's engines have prompts and word lists only in Spanish and English.

```bash
ros2 launch interaction_system main.launch.py                              # the system's model
ros2 launch interaction_system main.launch.py yesno:=keywords              # yes/no without a model
ros2 launch interaction_system main.launch.py extract:=ollama extract_model:=qwen2.5:7b
```

### Only the interaction system: `interaction_system interaction_system.launch.py`

This launch file starts `mission_executor` (the orchestrator and the runners of the dialogue
behaviors, in one process), `/interaction_intelligence` and koch2's
`/interaction/interpretation_server`, which asks the model the intelligence's questions, with
its parameters written from the parameter files
([CONFIGURATION.md](CONFIGURATION.md#the-interpretation-server)), and `basic_skills`, which serves
the [basic skills](#the-basic-skills). When the Ollama provider is enabled,
`interpretation_warmup` loads `ollama.model` into the server's memory and exits. Speech
(simple_hri) is started separately.

| Argument | Default value | Description |
|---|---|---|
| `params_file` | `config/app_params.yaml` | The parameters of the orchestrator and the intelligence |
| `config_file` | `config/interaction_behaviors_config.yaml` | The koch2 runtime (positional argument of `mission_executor`) |
| `catalog_file` | `config/interaction_orchestrator_params.yaml` | The catalog and the default limits of the orchestrator; `params_file` is applied after it |
| `prompts_file` | `config/prompts.yaml` of `interaction_intelligence` | The prompt templates ([PROMPTS.md](PROMPTS.md)) |
| `language` | `''` | The language of the conversation for the LLM, e.g. `English`, `Spanish` (empty: `language` of the parameter files) |
| `interpretation` | `true` | Start the interpretation server (`false`: another one serves the questions, at the intelligence's `interpretation_service`) |
| `interpretation_log_dir` | `''` | Directory of the server's call log, `calls.jsonl` (empty: none) |
| `yesno`, `extract` | `interaction` | Who answers the basic skills: `interaction`, `simple_hri` (the node that `main.launch.py` started for it, at its hidden name) or `none` |
| `yesno_model`, `extract_model` | `''` | With `interaction`, the model that answers it (empty: the model of the questions) |

No server is started when the intelligence uses a test double (`llm_client_factory`) or no
provider is configured.

## The former LLM gateway: `ros2_llm_manager llm_manager.launch.py`

The interaction system no longer starts or uses it.

| Argument | Default value | Description |
|---|---|---|
| `params` | `config/params.yaml` of `ros2_llm_manager` | Parameters of `llm_manager_node` |

Its `params.yaml` ships the same values as the `llm_manager_node` section of `app_params.yaml`
([CONFIGURATION.md](CONFIGURATION.md#llm_manager_node)).

## The perception of the user

It is the perception system ([`perception_system`](https://github.com/geriabot/perception_system)), started from its own workspace. For barge-in, its lip activity (the skill
`lip_activity`) on the robot's camera, without its orchestrator or a detection model:

```bash
ros2 launch perception_system perception_system.launch.py orchestrator:=false user:=true body:=false markers:=false autostart_skills:=lip_activity image_topic:=<camera topic>
```

`autostart_skills:=lip_activity,facial_expression` also starts the facial expression, the source of the emotion estimate (experimental, not validated). Every
argument is in its `docs/LAUNCH_ARGUMENTS.md`.

The emotion estimate reaches the conversation only if the intelligence's `user_state_service`
is set to `/perception_system/get_user_state` (it is empty by default).

## simple_hri

`main.launch.py` starts simple_hri's nodes itself. To use its other backends and options (cloud
services, another Piper voice, the audio forwarding to the robot's speakers), start simple_hri
with its own launch file and the interaction system with `main.launch.py speech:=none`:

| Launch file | Arguments | Nodes |
|---|---|---|
| `simple_hri simple_hri.launch.py` | `stt`, `tts`, `piper_voice`, `whisper_model`, `language`, `backend`, ... ([simple_hri's README](https://github.com/rodperex/simple_hri)) | its speech-to-text and text-to-speech nodes (and Extract and Yes/No; `main.launch.py` starts those itself when `yesno` or `extract` names a simple_hri engine) |

## NAO

| Launch file | Arguments | Nodes |
|---|---|---|
| `nao_pose_manager arm_gesture_manager.launch.py` | `poses_file` (the package's `config/nao_saved_poses.yaml`), `transition_speed` (`0.05`), `idle_interval` (`3.0`), `hold_time_min` (`1.0`), `hold_time_max` (`2.5`), `stiffness` (`0.8`) | `arm_gesture_manager`, `eye_led_feedback` |
| `nao_pose_manager nao_sim.launch.py` | — | RViz with the NAO model and the pose tooling |
| `nao_description everything_launch.py` | `use_sim_time` (`false`) | The NAO model |

## The BehaviorTree.CPP client

| Launch file | Arguments | Nodes |
|---|---|---|
| `dialostack_bt_client example.launch.py` | — | `bt_runner` (node `dialostack_bt_runner`) with `bt_xml` set to `config/example.xml` (a slot-filling conversation as a step of a tree) |

## The evaluation: `interaction_ablations llm_led.launch.py`

This launch file starts the whole stack with the LLM-led conversation, the `monolithic` ablation
of [evaluation/README.md](../evaluation/README.md#ablations). It includes `main.launch.py` with
the arguments below, the ablation's `config_file`, and a copy of the parameter file in which the
ablation's skills module (`interaction_ablations.skills`) is added to the intelligence's
`skill_modules`.

| Argument | Default value | Description |
|---|---|---|
| `speech`, `stt`, `tts`, `whisper_model`, `input_device`, `background_noise`, `language` | as `main.launch.py` | Passed to `main.launch.py` |
| `params_file` | `''` (`interaction_system`'s `config/app_params.yaml`) | Parameters of the nodes; the skills module is added to a copy, written to a temporary file |
| `catalog_file` | `''` (as `main.launch.py`) | The catalog of dialogue behaviors |
