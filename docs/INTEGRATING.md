# Integrating the interaction system in your robot

This page explains how a robot's software uses the interaction system: what to launch, how a
behavior asks for a conversation, and how it acts on the result. To the robot's architecture, the
interaction system is one more subsystem, like navigation, with the
[same contract](ARCHITECTURE.md#interaction-as-a-capability-with-the-robots-layers-inside).

Before reading this page, you need a built workspace ([INSTALLATION.md](INSTALLATION.md)), an LLM
served by Ollama ([MODELS.md](MODELS.md)), and the speech package that the robot provides,
optionally with embodiment and user perception ([ADDING_A_ROBOT.md](ADDING_A_ROBOT.md)).

## 1. Launch

```sh
ros2 launch interaction_system main.launch.py                 # speech (simple_hri), interaction system
ros2 launch perception_system perception_system.launch.py orchestrator:=false user:=true body:=false markers:=false autostart_skills:=lip_activity image_topic:=<your camera>   # optional, from the perception system's workspace
```

If the robot serves its own speech recognition and synthesis through simple_hri's actions, start
the stack without speech nodes (`main.launch.py speech:=none`,
[SPEECH.md](SPEECH.md#using-your-robots-own-speech)). Every launch argument is in
[LAUNCH_ARGUMENTS.md](LAUNCH_ARGUMENTS.md).

## 2. Ask for a conversation

From a robot behavior, send a goal to the action `/dialog/execute_task`
(`ros2_dialog_interfaces/action/DialogTask`; every field in
[ROS_INTERFACES.md](ROS_INTERFACES.md#dialogtask-goal)):

- `task_description` says what the conversation is for, in natural language, with any useful
  context ("You are a care robot. Register the patient for the physiotherapy session").
- `dialog_mode` names the dialogue behavior; left empty, the system chooses
  ([ARCHITECTURE.md](ARCHITECTURE.md#the-choice-of-the-dialogue-behavior)).
- `frame_schema_json`, `initial_frame_json`, `resources_json`, `domain` and `skip_intro` are
  optional; what each dialogue behavior needs in `resources_json` is on its page
  ([docs/behaviors](behaviors/README.md)).
- The limits `max_turns`, `max_silence` (seconds) and `max_stalled` (turns in a row without
  progress) are optional: leave them at `USE_DEFAULT` / `USE_DEFAULT_SECONDS` to use the system's
  values, set `UNLIMITED` (0) to remove one, or give the value the task needs (e.g. a longer
  `max_silence` for a task in which the user must look something up). The other limits and
  settings of the shared mechanisms travel in the goal in the same way.

The result says how the conversation ended (`outcome`; `success` is true only for `completed`),
its data (`final_frame_json`, also when it did not complete), why it did not complete
(`failure_reason`) and its turns. The action's feedback, on every robot utterance, carries the
phase and the data so far; `/interaction_system/status` gives the state of the system.

The outcome is what the behavior acts on. The meaning of each outcome is in
[Endings and outcome](behaviors/endings.md#the-outcomes); typical reactions are:

| `outcome` | What a behavior might do |
|---|---|
| `completed` | Go on |
| `partial` | Use what was obtained (`failure_reason` lists what is missing); ask a person for the rest |
| `failed` | Try another way, or tell a person |
| `cancelled` | Respect it: the user asked to stop (`Cancelled by the user`), or the behavior cancelled the goal (`Cancelled`) |
| `user_silent` | Check whether the user is still there |
| `breakdown` | Try later, change the modality, or call a person |
| `turn_limit` | Resume later, passing the data as `initial_frame_json` (slot filling) |
| `error` | Retry, or report it; `failure_reason` says what failed |
| `not_feasible` | Fix the request: nothing was said. Either no dialogue behavior fits the task, or the request lacks the material of the one it needs (`failure_reason`, e.g. "The task needs a procedure, but no steps were provided") |

In practice:

- One conversation runs at a time. A goal sent while another runs is rejected; cancel the running
  one first (e.g. when the phase of the mission changes).
- Canceling the goal stops the robot's voice and its listening at once and returns `canceled`.
- To chain conversations without greeting again, set `skip_intro: true` from the second one on.
- An interrupted slot filling can be resumed: pass its `final_frame_json` as the
  `initial_frame_json` of the next goal.

### From a Behavior Tree of the robot

The `ExecuteDialog` node of [`dialostack_bt_client`](../dialostack_bt_client/README.md) sends the
goal and stays `RUNNING` until the conversation ends, then returns `SUCCESS` (outcome
`completed`) or `FAILURE`, and writes the data, the outcome and the reason to the blackboard:

```xml
<Sequence>
  <ExecuteDialog task_description="Register the patient for the physiotherapy session"
                 dialog_mode="slot_filling"
                 frame_schema_json='{"slots": [{"name": "full_name", "type": "str"}, {"name": "age", "type": "int", "minimum": 18}]}'
                 final_frame_json="{patient}"/>
  <ExecuteDialog task_description="Explain the exercise: raise both arms to shoulder height and hold"
                 dialog_mode="explanation" skip_intro="true"
                 resources_json='[{"name": "exercise", "description": "instructions", "content": "Raise both arms to shoulder height and hold them there for five seconds."}]'/>
</Sequence>
```

Halting the node cancels the conversation. Its ports, its plugin library and a generic runner are
in [dialostack_bt_client](../dialostack_bt_client/README.md).

### From an FSM of koch2

A state of the robot's orchestrator activates a runner whose tree contains `ExecuteDialog`, as for
any other capability; koch2's runners already put the `rclcpp::Node` that
`ExecuteDialog` needs on the blackboard. Since the interaction system is itself built on
koch2, both can run in the same robot, each with its own `mission_executor`.

### Single steps: the basic skills

A step that only needs to say a sentence, listen once, read a yes or no, or pick a value out of
a sentence uses the basic skills, not a conversation: `/interaction/say`, `/interaction/listen`,
`/interaction/yesno` and `/interaction/extract`, with simple_hri's types
([ROS_INTERFACES.md](ROS_INTERFACES.md#the-basic-skills)). The interaction nodes of
`social_bt_nodes` (`Speak`, `Listen`, `AskYesNoQuestion`, `Extract`...) use them by default, as
koch2's example `collect_order.xml` does. Call the interaction system, never simple_hri: it
refuses to speak or listen while it holds a conversation, so a step never talks over one.

```bash
ros2 action send_goal /interaction/say simple_hri_interfaces/action/Say "{text: 'Hello'}"
ros2 service call /interaction/yesno simple_hri_interfaces/srv/YesNo "{text: 'Yes, please'}"
ros2 service call /interaction/extract simple_hri_interfaces/srv/Extract \
  "{interest: 'drink', text: 'A coffee and a croissant'}"
```

## Goals for every dialogue behavior

**Slot filling** collects data and confirms it:

```sh
ros2 action send_goal --feedback /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Take a coffee order: drink type, size and customer name',
    dialog_mode: 'slot_filling', domain: 'coffee shop'}"
```

**Explanation** explains something and verifies it was understood with teach-back. It needs the
content to explain: a reference text, the key points the user must say back, or both (with only
the text, the LLM lists the key points from it):

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Explain the pre-surgery fasting instructions',
    dialog_mode: 'explanation',
    resources_json: '[{\"name\": \"instructions\", \"description\": \"fasting protocol\", \"content\": \"No solid food from midnight. Water until 6 am.\"}, {\"name\": \"key points\", \"description\": \"to say back\", \"content\": \"{\\\"key_points\\\": [\\\"No solid food from midnight\\\", \\\"Water until 6 am\\\"]}\"}]',
    domain: 'hospital'}"
```

**Quiz** runs questions with known answers and scores them:

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Run a short geography quiz',
    dialog_mode: 'quiz',
    resources_json: '[{\"name\": \"questions\", \"description\": \"quiz bank\", \"content\": \"[{\\\"question\\\": \\\"Capital of France?\\\", \\\"answer\\\": \\\"Paris\\\"}]\"}]'}"
```

**Procedure** guides the user step by step; the user can repeat, go back or skip:

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Guide a short shoulder warm-up',
    dialog_mode: 'procedure',
    resources_json: '[{\"name\": \"steps\", \"description\": \"Procedure steps\", \"content\": \"[\\\"Sit up straight with your feet flat on the floor\\\", {\\\"step\\\": \\\"Roll your shoulders back slowly five times\\\", \\\"check\\\": \\\"no pain\\\"}]\"}]'}"
```

**Role play** plays a character; the user can ask for a hint at any moment, and at the end the
robot steps out of the role and scores each criterion from 1 to 5:

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Practice a job interview',
    dialog_mode: 'roleplay',
    resources_json: '[{\"name\": \"scene\", \"description\": \"Roleplay scene\", \"content\": \"{\\\"scenario\\\": \\\"Interview for a robotics internship\\\", \\\"role\\\": \\\"The HR interviewer: demanding but kind\\\", \\\"criteria\\\": [\\\"Answers clearly\\\", \\\"Gives concrete examples\\\"]}\"}]'}"
```

**Grounded question answering** answers only from the given information; the `handover` resource
is optional:

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Answer the questions of the visitors at the museum entrance',
    dialog_mode: 'grounded_qa',
    resources_json: '[{\"name\": \"information\", \"description\": \"visitor information\", \"content\": \"The museum opens from Tuesday to Sunday, 10:00 to 19:00. Admission costs 8 euros.\"}, {\"name\": \"handover\", \"description\": \"who can help\", \"content\": \"The staff at the ticket desk can help you with that.\"}]'}"
```

**Questionnaire** administers an instrument word for word and returns the score:

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Ask the visitor the satisfaction survey',
    dialog_mode: 'questionnaire',
    resources_json: '[{\"name\": \"instrument\", \"description\": \"survey\", \"content\": \"{\\\"options\\\": [\\\"Not at all\\\", \\\"A little\\\", \\\"Quite\\\", \\\"Very much\\\"], \\\"items\\\": [\\\"I enjoyed the visit\\\", \\\"I would recommend the museum\\\"]}\"}]'}"
```

**Topic-bounded social conversation** talks with the user about a topic, with nothing to
collect; the material, the supporting questions, the topics to avoid and the limits are optional:

```sh
ros2 action send_goal /dialog/execute_task ros2_dialog_interfaces/action/DialogTask \
  "{task_description: 'Talk with the resident about the dance hall of their youth',
    dialog_mode: 'topic_chat',
    resources_json: '[{\"name\": \"topic\", \"description\": \"topic of the conversation\", \"content\": \"{\\\"topic\\\": \\\"The dance hall where you went as a young person\\\", \\\"questions\\\": [\\\"What music did they play?\\\"], \\\"max_minutes\\\": 10}\"}]'}"
```

Without `dialog_mode`, the LLM chooses, over the whole catalog, the dialogue behavior that the
task needs, or none. Describe in `task_description` the phase the robot is in (e.g. "Gait speed
test: explaining the walk to the participant"). Named or chosen, the behavior runs only if the
request carries its material (a reference text or key points, a question bank, steps, a scene,
plain-text material, an instrument, a topic; slot filling needs none); otherwise the goal ends at
once with outcome `not_feasible`
([ARCHITECTURE.md](ARCHITECTURE.md#the-choice-of-the-dialogue-behavior)).

## 3. Check it

```sh
ros2 topic echo /interaction_system/status       # 0 IDLE, 1 REASONING, 2 RUNNING, 3 FAILED
ros2 topic echo /robot_utterance
```

More checks: [VALIDATION_AND_TROUBLESHOOTING.md](VALIDATION_AND_TROUBLESHOOTING.md).
