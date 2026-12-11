# ROS interfaces

This page lists every action, service, topic and message of the interaction system and of the
subsystems around it, with its type, its server or publisher and its users.
[ARCHITECTURE.md](ARCHITECTURE.md) explains how the nodes fit together, and
[CONFIGURATION.md](CONFIGURATION.md) lists the parameters of each node.

## The public interface

These are the interfaces that robot behaviors use.

| Name | Type | Server / publisher | Purpose |
|---|---|---|---|
| `/dialog/execute_task` | action `ros2_dialog_interfaces/action/DialogTask` | `/interaction_orchestrator` | Hold a conversation |
| `/interaction_system/status` | topic `interaction_system_interfaces/msg/InteractionSystemStatus` | `/interaction_orchestrator` | The state of the system, every control cycle |
| `/robot_utterance` | topic `std_msgs/String` | `Speak` (tree node) | Each robot line, when it starts to be said |
| `/robot_filler` | topic `std_msgs/String` | `WithFillers` (tree node) | Each conversational filler ("Hmm…"), when it starts to be said; kept off `/robot_utterance` because a filler is not a line of the conversation ([Conversational fillers](behaviors/fillers.md)) |
| `/barge_in` | topic `ros2_dialog_interfaces/msg/BargeIn` | `Speak` | The user cut the robot off (experimental): `utterance` (the text cut short) and `spoken_ms` (`uint32`, how long it had been said, in ms) |
| `/interaction/say` | action `simple_hri_interfaces/action/Say` | `/basic_skills` | Say a text ([basic skills](#the-basic-skills)) |
| `/interaction/listen` | action `simple_hri_interfaces/action/Listen` | `/basic_skills` | Listen once and transcribe |
| `/interaction/yesno` | service `simple_hri_interfaces/srv/YesNo` | `/basic_skills` | Whether a sentence says yes or no |
| `/interaction/extract` | service `simple_hri_interfaces/srv/Extract` | `/basic_skills` | The values of one kind of thing in a sentence |

`/interaction_intelligence` reads `/robot_utterance` and `/robot_filler` for the transcript, where
the fillers are marked `filler`; the GUI also reads `/robot_utterance`.

### `DialogTask` goal

| Field | Type | Meaning |
|---|---|---|
| `task_description` | `string` | What the robot must accomplish, in natural language; without `dialog_mode`, best as the phase the robot is in (e.g. "Gait speed test: explaining the walk to the participant"). Required |
| `dialog_mode` | `string` | `slot_filling`, `explanation`, `quiz`, `procedure`, `roleplay`, `grounded_qa`, `questionnaire` or `topic_chat`; empty: the system chooses the one the task needs, or none. Named or chosen, the request must carry its material, or it ends with outcome `not_feasible` ([ARCHITECTURE.md](ARCHITECTURE.md#the-choice-of-the-dialogue-behavior)) |
| `frame_schema_json` | `string` | Slot filling: the slot schema ([SLOT_SCHEMA.md](SLOT_SCHEMA.md)); empty: the LLM designs it from the task |
| `initial_frame_json` | `string` | Slot filling: a JSON object of values that pre-fill the frame (to resume) |
| `resources_json` | `string` | A JSON array of `{name, description, content}`: reference text for any dialogue behavior, and what each dialogue behavior needs (formats below the table) |
| `domain` | `string` | A hint injected into the context of the prompts (e.g. "hospital", "coffee shop") |
| `skip_intro` | `bool` | Skip the greeting (chained conversations) |
| `max_turns` | `int32` | Maximum number of user turns (outcome `turn_limit`). Default `-1` |
| `max_silence` | `float64` | Seconds of continuous user silence that end the conversation (outcome `user_silent`). Default `-1.0` |
| `max_stalled` | `int32` | User turns in a row without progress (not understood, asked to repeat) that end the conversation (outcome `breakdown`). Default `-1` |
| `filler_after_s` | `float64` | Seconds the robot may take to answer before it says a fixed conversational filler ("Hmm…") ([Conversational fillers](behaviors/fillers.md)); `0`: no fillers. Default `-1.0` |
| `max_attempts` | `int32` | Attempts per element (explanations of a topic, helps with a step, attempts at a slot, repetitions of a quiz question) ([recovery and breakdown](behaviors/no_progress.md)). Default `-1` |
| `max_off_task` | `int32` | Requests in a row outside the task, in grounded question answering, that end the conversation (outcome `breakdown`, reason `Off-task: …`) ([grounded QA](behaviors/grounded_qa.md)); `0`: unlimited. Default `-1` |
| `filler_repeat_s` | `float64` | After the ladder of fillers (2, 5, 9 and 14 s), seconds between fillers. Default `-1.0` |
| `reasoning` | `int32` | Whether the LLM may reason before the critical understanding questions: `-1` the system's value (the intelligence's `reasoning`), `0` no reasoning at all, `1` on the critical questions. Default `-1` |
| `wait_timeout` | `float64` | Seconds of user silence before each prompt saying that the robot is waiting ([silence](behaviors/silence.md)); `-1.0` or `0`: the system's value. Default `-1.0` |
| `reply_budget`, `opening_budget` | `float64` | Seconds the intelligence may spend asking the LLM for a reply (the opening) before it answers with the fallbacks ([the wait for the model](behaviors/endings.md#the-wait-for-the-model)); `0`: no budget. Default `-1.0` |
| `acknowledgments` | `int32` | Whether the robot prefixes its replies with a short acknowledgment ("Noted."): `1` yes, `0` no. Default `-1` |

The `resources_json` entries follow the format on the page of each dialogue behavior: the
reference text or the key points ([explanation](behaviors/explanation.md#what-it-needs-and-returns)), the question bank
([quiz](behaviors/quiz.md#what-it-needs-and-returns)), the steps
([procedure](behaviors/procedure.md#what-it-needs-and-returns)), the scene
([role play](behaviors/roleplay.md#what-it-needs-and-returns)), the material and the `handover`
sentence ([grounded question answering](behaviors/grounded_qa.md#what-it-needs-and-returns)), the
instrument ([questionnaire](behaviors/questionnaire.md#what-it-needs-and-returns)), and the topic
([topic-bounded social conversation](behaviors/topic_chat.md#what-it-needs-and-returns)).

For `max_off_task`, a question within the task resets the count, but a reaction does not.
Selective reasoning (`reasoning`) makes the critical questions more reliable and the turns
slower; the requesting behavior may switch it off, e.g. when the turns are too slow.

Every configurable limit of the mechanisms travels in the goal, so that each request can adapt
them to its task. `-1` (`USE_DEFAULT`) takes the system's value, that is, the parameters of the
orchestrator and the intelligence ([CONFIGURATION.md](CONFIGURATION.md)). The safety limits of
the system itself (`tts_timeout`, `intelligence_timeout`, `llm_timeout`) are not per request.

The limits are optional. The constants of the goal name their special values:

| Constant | Value | Meaning |
|---|---|---|
| `DialogTask.Goal.USE_DEFAULT` | `-1` (`int32`) | Use the parameter of the orchestrator of the same name ([CONFIGURATION.md](CONFIGURATION.md#interaction_orchestrator)) |
| `DialogTask.Goal.USE_DEFAULT_SECONDS` | `-1.0` (`float64`) | The same, for the `float64` fields: `max_silence`, `filler_after_s`, `filler_repeat_s`, `wait_timeout`, `reply_budget` and `opening_budget` |
| `DialogTask.Goal.UNLIMITED` | `0` | No limit (for `max_silence`: the conversation never ends on silence; for `filler_after_s`: no fillers) |

The mechanisms behind each limit are in [docs/behaviors](behaviors/README.md).

### `DialogTask` feedback (on every robot utterance) and result

The feedback is sent when each robot utterance starts to be said (not for a conversational
filler, which is not an utterance of the conversation):

| Feedback field | Type | Meaning |
|---|---|---|
| `state` | `string` | The phase of the conversation (e.g. `gathering`, `confirming`, `question_2_of_5`, `step_3_of_6`, `done`) |
| `current_frame_json` | `string` | The data so far (the frame, the quiz results...), JSON |
| `last_utterance` | `string` | What the robot is saying |
| `turns` | `int32` | User turns so far |

| Result field | Type | Meaning |
|---|---|---|
| `success` | `bool` | `true` only when `outcome` is `completed` |
| `outcome` | `string` | How the conversation ended: one of the `DialogTask.Result.OUTCOME_*` constants listed below the table ([Endings and outcome](behaviors/endings.md#the-outcomes)) |
| `final_frame_json` | `string` | The data of the conversation (the frame, the quiz results, the step statuses, the scores), also when it did not complete. Its fields are on the page of each dialogue behavior |
| `failure_reason` | `string` | Why it did not complete; empty when `completed` ([examples](behaviors/endings.md#the-outcomes)) |
| `total_turns` | `int32` | User turns |

The outcome constants are `DialogTask.Result.OUTCOME_COMPLETED` (`completed`),
`OUTCOME_PARTIAL` (`partial`), `OUTCOME_FAILED` (`failed`), `OUTCOME_CANCELLED` (`cancelled`),
`OUTCOME_ESCALATED` (`escalated`: an urgency, handed over to a person), `OUTCOME_USER_SILENT` (`user_silent`), `OUTCOME_BREAKDOWN` (`breakdown`), `OUTCOME_TURN_LIMIT`
(`turn_limit`), `OUTCOME_ERROR` (`error`) and `OUTCOME_NOT_FEASIBLE` (`not_feasible`: refused
before any conversation, with `total_turns` 0, because no dialogue behavior fits the task or the
request lacks the material of the one it needs;
[ARCHITECTURE.md](ARCHITECTURE.md#the-choice-of-the-dialogue-behavior)).

The goal is rejected when another conversation is being prepared or run. A goal that completes
succeeds, and any other outcome aborts it. Canceling the goal stops the conversation within a
control cycle (the voice and the listening are halted) and returns `canceled` with outcome
`cancelled`.

### `InteractionSystemStatus`

| Field | Type | Meaning |
|---|---|---|
| `status` | `int8` | `IDLE` (0), `REASONING` (1: deciding the dialogue behavior and checking the material, preparing the request), `RUNNING` (2), `FAILED` (3: the last conversation did not succeed; until the next request) |
| `behavior` | `string` | The running dialogue behavior (e.g. `SlotFilling`), while `RUNNING` |
| `phase` | `string` | Its phase, while `RUNNING` |

### The basic skills

Besides holding conversations, the interaction system offers the four basic skills of the speech
capability, so that the robot's behaviors use the interaction system and never simple_hri
directly. Their types are simple_hri's, so a client of simple_hri moves to the interaction system
by changing only the names (e.g. the interaction nodes of `social_bt_nodes` use these names by
default). The node `/basic_skills` maps each one to the engine that the launch configuration
chose for it ([LAUNCH_ARGUMENTS.md](LAUNCH_ARGUMENTS.md#the-basic-skills)):

| Skill | Request | Result | Engine |
|---|---|---|---|
| `/interaction/say` | `text` | `success`, `message`; feedback `remaining` (s) | The speech capability (`/tts_action`) |
| `/interaction/listen` | `max_wait` (s; 0: the server's default) | `success`, `timed_out`, `text`, `message`; feedback `status` | The speech capability (`/stt_action`) |
| `/interaction/yesno` | `text` | `result`: `YES`, `NO`, `UNKNOWN` or `ERROR: ...` | `yesno`: the system's model, a simple_hri engine, or none |
| `/interaction/extract` | `interest` (e.g. `drink`), `text` | `result`: the values, separated by `;`, `NONE` or `ERROR: ...` | `extract`: the system's model, a simple_hri engine, or none |

The interaction system owns the voice and the microphone. While a conversation is in progress (a
goal of `/dialog/execute_task` accepted, executing or being cancelled), a goal of
`/interaction/say` or `/interaction/listen` is aborted at once with `success` false and the
reason in `message`; a goal in progress when a conversation starts is cancelled in the speech
capability and aborted in the same way. Two clients that speak at once would talk over each
other, and a conversation must not lose its turns to another client's listening. Yes/no and
extract use neither, so they are served at any time. Canceling a goal cancels it in the speech
capability, and the speech capability's feedback is forwarded.

With the system's model, a bare yes or no (the whole sentence, normalised, one of the language's
`yes_words` or `no_words`) is read without asking the model; any other sentence goes to the model,
and the result is `ERROR: No answer from the model` when it gives no usable answer. For extract,
the model lists every thing the sentence mentions, says what each one is and whether it is of the
kind asked for, and the values are those judged of the kind: judging the things one by one keeps
the values of other kinds out (a drink is not returned when the kind is food). A value that is only
the word of the kind (`drinks` in "what drinks do you have?") is dropped. The questions are
`detect_yes_no` and `extract_interest` ([PROMPTS.md](PROMPTS.md)), asked without the context of a
conversation.

## Inside the interaction system

| Name | Type | Server / publisher | Client / subscriber | Purpose |
|---|---|---|---|---|
| `/interaction/ask_intelligence_for_behavior` | service `interaction_system_interfaces/srv/AskForDialogueBehavior` | `/interaction_intelligence` | `/interaction_orchestrator` | The first phase of every request: the dialogue behavior it needs (chosen by the LLM when `dialog_mode` is empty) and whether it carries its material |
| `/interaction/ask_intelligence` | service `interaction_system_interfaces/srv/AskIntelligence` | `/interaction_intelligence` | `AskIntelligence` (tree node), `/interaction_orchestrator` (`finish`) | One skill of a tree |
| `/behavior_status` | topic `std_msgs/String` | behavior runners | `/interaction_orchestrator` | `RUNNING`, `SUCCESS`, `FAILURE`, `DEACTIVATED` |
| `/interaction/user_utterance` | topic `std_msgs/String` | `/interaction_intelligence` | `Listen` | The transcriptions that are not noise |
| `/interaction/user_turn` | topic `std_msgs/String` | `Listen` | `/interaction_intelligence` (transcript) | The utterances taken as turns |
| `/interaction/skill_trace` | topic `std_msgs/String` (JSON) | `/interaction_intelligence` | tools, evaluation | Every skill asked, with its timing and its LLM calls (fields below the table) |
| `/interaction/urgency` | topic `std_msgs/String` (JSON) | `/interaction_intelligence` | the robot's architecture | An urgency in the user's turn: the conversation is handed over to a person ([Urgencies](behaviors/urgencies.md)). JSON with `dialogue_id`, `user_text` and `time` (seconds since the epoch) |
| `/llm/error` | topic `ros2_llm_interfaces/msg/LlmError` | `/interaction_intelligence` | the GUI's Monitor | A question the model could not answer (the interpretation server unavailable, no answer in time, the model down, an invalid answer); the conversation goes on with its fallback |
| `/interaction/_intelligence/yesno`, `/interaction/_intelligence/extract` | services `simple_hri_interfaces/srv/YesNo`, `Extract` | `/interaction_intelligence` | `/basic_skills` | Yes/no and extract answered by the system's model (hidden names: clients use `/interaction/yesno` and `/interaction/extract`) |
| `/interaction/_simple_hri/yesno_service`, `/interaction/_simple_hri/extract_service` | services `YesNo`, `Extract` | the simple_hri nodes started for them (`yesno_service_node`, `extract_service_node` or `llm_local_node`) | `/basic_skills` | Yes/no and extract answered by a simple_hri engine, remapped to hidden names |
| lifecycle services of `/interaction_orchestrator` and the runners | `lifecycle_msgs` | | `mission_executor` | Activation |

The JSON of `/interaction/skill_trace` has `dialogue_id`, `skill`, `label`, `success`, `time_s`,
`message`, `budget_s` (the time budget the skill got; 0: none), `llm_timeouts` (its calls to the
LLM that timed out) and `llm_skipped` (its calls that were not made).

`AskForDialogueBehavior`: request `task_description`, `domain`, `resources_json`, `dialog_mode`
(empty: choose it from the task), `behaviors` (`DialogueBehaviorDetails[]`: `behavior_id`
(`int8`), `name`, `mode`, `explanation`, `needs`); response `success` (`false`: the decision
itself failed, with `message`), `message`, `behavior_id` (`int8`: the behavior the task needs, `-1`
if none fits), `feasible` (`bool`: the request carries its material) and `reason` (why it is not
feasible, the `failure_reason` of the request).

`AskIntelligence`: request `dialogue_id`, `skill`, `state` (JSON), `user_text`, `option`, `number`
(`int32`), `args` (JSON), `budget_s` (`float64`); response `success`, `message`, `state`, `reply`,
`label`, `phase`, `data`. `budget_s` is what is left of the time budget of the reply being
prepared; once it is spent, the skill's questions fall back without asking the LLM. With 0 there
is no budget, and each call waits at most `llm_timeout`.

## Speech (simple_hri)

Speech, the low-level sub-capability that the trees call to listen and to speak, is provided by
simple_hri ([SPEECH.md](SPEECH.md)). Only the interaction system calls these interfaces: the rest of
the robot uses its [basic skills](#the-basic-skills).

| Name | Type | Server / publisher | Used by |
|---|---|---|---|
| `/stt_action` | action `simple_hri_interfaces/action/Listen` (goal `max_wait`; result `success`, `timed_out`, `text`, `message`) | simple_hri `stt_faster_whisper` or `stt_whisper` (node `stt_service_node`) | `Listen`, `/basic_skills` |
| `/listened_text` | topic `std_msgs/String` | simple_hri's speech-to-text | `/interaction_intelligence` |
| `/tts_action` | action `simple_hri_interfaces/action/Say` (goal `text`; result `success`, `message`) | simple_hri `tts_piper` or `tts_mms` (node `tts_service_node`) | `Speak`, `WithFillers`, `/basic_skills` |
| `/transcription` | topic `std_msgs/String` | typed text (the GUI's composer, tests) | `/interaction_intelligence` |
| `/is_speaking` | topic `std_msgs/Bool` (reliable, transient local) | `Speak`, `WithFillers` | the NAO's gesture managers and eye LEDs, the GUI |

## The perception of the user

| Name | Type | Server / publisher | Used by |
|---|---|---|---|
| `/perception_system/get_user_state` | service `perception_system_interfaces/srv/GetUserState` (response `available`, `state`) | `/perception_system` (the perception system) | `/interaction_intelligence`, when `user_state_service` is set (off by default) |
| `/user_speaking` | topic `std_msgs/Bool` | `/lip_activity_detector` (the perception system's skill `lip_activity`) | `Speak` (barge-in; `user_speaking_topic`), `/perception_system`, the GUI |
| `/user_emotion` | topic `std_msgs/String` (JSON `{emotion, confidence, source}`) | `/emotion_detector` (the perception system's skill `facial_expression`) | `/perception_system` |
| `/lip_activity` | topic `std_msgs/Float32` (the lip-gap ratio) | `/lip_activity_detector` | debugging |
| `/camera/image_raw` | topic `sensor_msgs/Image` | the camera | both detectors (`image_topic`, `input_topic`) |

`UserState`: `stamp`, `emotion`, `confidence` (`float32`), `source`, `speaking` (`bool`).

## The interpretation server

Every question of the interaction intelligence to the model is a request to
koch2's interpretation server, which the interaction system launches in the
namespace `interaction` ([CONFIGURATION.md](CONFIGURATION.md#the-interpretation-server)).

| Name | Type | Server | Client |
|---|---|---|---|
| `/interaction/interpretation/interpret` | service `koch2/srv/Interpret` | `/interaction/interpretation_server` | `/interaction_intelligence` |
| `/interaction/interpretation/cancel` | service `koch2/srv/CancelInterpretation` | `/interaction/interpretation_server` | `/interaction_intelligence`, when a dialogue ends |

`Interpret` (koch2's
[INTERPRETATION.md](https://github.com/geriabot/koch2/blob/devel/docs/INTERPRETATION.md#the-service)):
request `question`, `request_id`, `context`, `text`, `images`, `budget_s`, `variant`,
`max_tokens`; response `success`, `answer`, `source`, `fallback_reason`, `message`. The
intelligence sends:

| Field | Value |
|---|---|
| `question` | The method of `LLMDialogClient` that asks (`extract_turn`, `classify_intent`, `get_opening`...; `roleplay_reply`; `monolithic_turn` for the LLM-led baseline), a question of `config/interpretation/questions.yaml`. |
| `request_id` | The dialogue's id (`select_<n>` for the choice of the dialogue behavior). |
| `context` | `{"language": ..., "args": {...}}`: the dialogue's language and the arguments of the PromptBuilder method that writes the prompt (`interpretation_context.py`), from which the server builds it. |
| `budget_s` | The time the client waits for this call: `llm_timeout`, or what is left of the reply's budget if that is shorter; `reasoning_timeout` for a call that may reason. |
| `variant` | `reasoning` for a call on which the model may reason (`reasoning: critical`), else empty. |
| `max_tokens` | The token cap of the call. |

The answer is `{"text": <the model's text>}`; the intelligence reads it as it read the former
gateway's answers. Source `invalid` (the model did not answer in time, could not be reached,
or the call was cancelled) is no answer.

`CancelInterpretation`: request `request_id`; response `success`, `cancelled`, `message`. The
intelligence cancels the questions in progress of a dialogue when it ends (skill `finish`).

The former LLM gateway (`ros2_llm_manager`: the action `/llm/inference` and the services
`/llm/session/*`) is still in the repository, but the interaction system does not start or use
it.

## The embodiment (NAO)

The nodes of `robots/nao/nao_pose_manager` ([robots/nao](../robots/nao/README.md)):

| Name | Type | Publisher | Subscriber |
|---|---|---|---|
| `/is_speaking` | `std_msgs/Bool` | `Speak`, `WithFillers` | `gesture_manager`, `arm_gesture_manager`, `eye_led_feedback` |
| `/user_vad` | `std_msgs/Float32` | nothing in the stack (optional) | `eye_led_feedback` |
| `/target_pose` | `std_msgs/String` | any node (force a pose; `AUTO` resumes) | `gesture_manager`, `arm_gesture_manager` |
| `/pose_tester_joints` | `sensor_msgs/JointState` | `gesture_manager`, `pose_tester` | RViz (simulation) |
| `/joint_states` | `sensor_msgs/JointState` | the robot or the simulation | `pose_saver` |
| `/save_pose_trigger` | `std_msgs/String` | `keyboard_trigger`, `gui_trigger` | `pose_saver` |
| `/selected_pose_name` | `std_msgs/String` | `pose_tester` | `gui_trigger` |
| `/effectors/joint_positions`, `/effectors/joint_stiffnesses` | `nao_lola_command_msgs` | `arm_gesture_manager` | the nao_lola bridge |
| `/effectors/left_eye_leds`, `/effectors/right_eye_leds` | `nao_lola_command_msgs` | `eye_led_feedback` | the nao_lola bridge |
