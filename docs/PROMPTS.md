# The questions to the LLM

This page describes the questions the interaction system asks the LLM: the template of each,
the skill that asks it, how its answer is handled, and how to change them. Every question is
built from a template of `interaction_system_core/interaction_intelligence/config/prompts.yaml`
(parameters `prompts.*` of `/interaction_intelligence`) by `PromptBuilder`, asked by
`LLMDialogClient` and answered by the interaction system's interpretation server, which builds
the same prompt with `PromptBuilder` from the arguments that the client sends
([ARCHITECTURE.md](ARCHITECTURE.md#the-interpretation-server)). The trees never write prompts:
they ask the intelligence a skill, and the skill asks the questions below
([ARCHITECTURE.md](ARCHITECTURE.md#the-interaction-intelligence)). Which model answers each
question is in [MODELS.md](MODELS.md).

## Understanding and generation

- **Understanding** questions are classifications or extractions. They are asked with a JSON
  schema (enforced by the provider; with Ollama, at temperature 0, so the same utterance always
  gets the same answer), are parsed tolerantly, validated (the slot exists, the value has the
  slot's type, is allowed and within range), retried once on an unusable answer, and fall back to
  a safe answer.
- **Generation** questions ask for one utterance. They are asked without a schema (at the model's
  temperature), are retried when the answer is too short, and fall back to a fixed phrase of the
  conversation's language (the `phrases` of its language file,
  [ADDING_A_LANGUAGE.md](ADDING_A_LANGUAGE.md); editable in the GUI's Strategies page, or as
  `phrases.*` parameters).

No example in a template comes from a scenario of the evaluation
(`evaluation/experiments/scenarios/`), so that no scenario is answered from an example: the
examples use situations that no scenario uses. Check a new example, or a new scenario, against the
other side ([evaluation/doc/EXPERIMENTS.md](../evaluation/doc/EXPERIMENTS.md#rules-for-every-campaign)).

## The templates and the skills that ask them

| Template | Kind | Asked by |
|---|---|---|
| `choose_dialogue_behavior` | Understanding | The dialogue behavior the task needs, over the whole catalog, or none (`-1`); the material is checked afterwards in code ([ARCHITECTURE.md](ARCHITECTURE.md#the-choice-of-the-dialogue-behavior)) |
| `classify_task_mode` | Understanding | Not used by the system: the original classifier between slot filling and explanation, kept for the offline benchmark that compares it with the choice above |
| `create_frame`, `audit_frame` | Understanding | `slot_filling.prepare`, when the request has no schema: design the slots from the task, then check their allowed values against the resources |
| `opening`, `opening_direct`, `resume_opening` | Generation | `slot_filling.opening`, `.opening_direct` (`skip_intro`), `.resume_opening` |
| `extract_slots` | Understanding | `slot_filling.update`: what the turn does (`act`: `values`, `question`, `skip`, `repeat`, `between` (an answer between values of the closed slot asked, with no extraction for it), `other`) and the slots it gives or corrects, with list operations |
| `generate_response` | Generation | `slot_filling.next_question`: acknowledge, say why a value was rejected, ask for what is missing |
| `ask_confirmation` | Generation | `slot_filling.confirmation_question`: read the frame back, saying which slots are left blank (unanswered) |
| `classify_intent` | Understanding | `slot_filling.classify_confirmation`: `confirms`, `corrects` (with the corrections), `question`, `repeat` (asks to hear the data again), `unclear` |
| `rephrase_slot_question` | Generation | `slot_filling.repeat_question`, the second time the user asks to hear the question of a slot again (simpler words), and from the third time for an open slot (with an example of the kind of answer); the first time the question is said again as it was, and a closed slot gets its options, both by code |
| `response_to_intent`, `answer_confirmation_question` | Generation | `slot_filling.confirmed`, `.correction_reply`; `.answer_question` |
| `extract_key_points` | Understanding | When the dialogue begins, if the request has no key points: list them from the task and the reference text, marking the critical ones |
| `explanation_opening`, `explanation_opening_direct` | Generation | `explanation.open`, `.open_direct` (end before the check: the teach-back question is the fixed phrase `teach_back`) |
| `judge_teach_back` | Understanding | `explanation.check`: what the reply is and the status of every key point in it |
| `repair_explanation`, `rephrase_explanation` | Generation | `explanation.repair`: only the points missing, incomplete or wrong (`points`), or the whole topic in another way (`all`); both end before the check (`teach_back_again`) |
| `ask_missing_points` | Generation | `explanation.ask_missing`: after a partial teach-back with progress, confirms the points said right (with their own text, never the person's words) and asks only for the critical points still missing, without giving them away |
| `targeted_question` | Generation | `explanation.targeted`: the fallback, a direct question whose answer is the most critical point not yet verified, without giving the answer away |
| `answer_explanation_question`, `understanding_confirmed` | Generation | `explanation.answer` (then the last check again), `.confirmed`. The closing after the last failed check (`.give_up`) uses fixed phrases and the critical points themselves |
| `quiz_opening`, `quiz_next_question`, `quiz_rephrase_question`, `quiz_summary` | Generation | `quiz.open`, `.next_question`, `.repeat` (the question in simpler words, from the second time; never revealing the answer), `.summary` |
| `evaluate_quiz_answer` | Understanding | `quiz.evaluate`: whether the reply is an answer, whether it is correct, and short feedback (asked for every reply; when the expected answer is a number and the answer says exactly one, the number decides whether it is correct, with fixed feedback: [Quiz](behaviors/quiz.md)) |
| `procedure_opening`, `procedure_step` | Generation | `procedure.open`; `procedure_step` for every presentation of a step (first, next, back), from that step only, without the context. `procedure.repeat` uses fixed phrases and no LLM |
| `classify_step_turn` | Understanding | `procedure.classify`: `done`, `question`, `problem`, `repeat`, `back`, `skip`, `unclear` |
| `procedure_answer_question`, `procedure_help_step`, `procedure_remind`, `procedure_summary` | Generation | `procedure.answer`, `.help`, `.remind`, `.advance` (after the last step) |
| `roleplay_intro`, `roleplay_reply`, `roleplay_coach` | Generation | `roleplay.open`; the character's lines (`.open`, `.open_direct`, `.reply`, and `.repeat` from the second request to repeat); `.coach` |
| `classify_roleplay_turn` | Understanding | `roleplay.classify`: `continue`, `repeat`, `coach`, `end`, `scene_end`, `unclear` (words that make no sense; also when there is no valid answer: a request to repeat, not an exchange of the scene) |
| `evaluate_roleplay`, `roleplay_feedback` | Understanding | `roleplay.finish`: one question per criterion (score 1 to 5, the numbers of the user's lines as evidence), then the closing, the highlight and the advice |
| `qa_opening` | Generation | `grounded_qa.open`: the greeting and the invitation to ask, with no facts |
| `answer_from_material` | Understanding | `grounded_qa.answer`: what the person does, what a request is and, if it is answerable, the answer and the sentences that support it |
| `verify_finished` | Understanding | `grounded_qa.answer`: before a closing, whether the person said they want nothing more |
| `verify_answer` | Understanding | `grounded_qa.answer`: whether every claim of the drafted answer is supported by the material; an answer that is not is replaced by the abstention |
| `detect_wrong_check` | Understanding | `grounded_qa.answer`: for a turn read as a reaction after an answer from the material, whether it repeats back a value of that answer with a different value; if so, the last answer is said again |
| `check_intelligible` | Understanding | `grounded_qa.answer`: for a turn that would get an abstention, whether it is intelligible (a question, request or statement that makes sense) or words without meaning; if not intelligible, the turn is not understood |
| `qa_topics` | Generation | `grounded_qa.answer`: from the second turn not understood in a row, one sentence naming two to four topics of the material, without their facts (generated once per dialogue) |
| `map_scale_answer` | Understanding | `questionnaire.record`: the option the answer clearly chooses, or `ambiguous`, `meaning`, `refuses`, `repeat`, `corrects_previous` (a new option for the previous item, which it is given), `other`. A chosen option is taken as `ambiguous` by code when the reply says another option in full, with a word the chosen one does not have. The items, the options, the clarifications and the closing are read without the LLM |
| `topic_chat_opening` | Generation | `topic_chat.open`, `.open_direct` (`skip_intro`: without the greeting): the topic and one open question on it; only the first question is kept |
| `classify_topic_turn` | Understanding | `topic_chat.classify`: `on_topic`, `drifting`, `avoid`, `end`, `repeat` (no valid answer: `unclear`, a request to repeat) |
| `topic_chat_reply` | Generation | `topic_chat.reply`: a comment on what the user said and one open question on the topic; what to do with the turn's kind (follow up, bridge back, move away from a topic to avoid) comes last, after the conversation, so that the cached prefix stays the same. Only the first question is kept |
| `topic_chat_closing`, `review_topic_chat` | Generation; Understanding | `topic_chat.finish`: a short summary of what the user shared and a goodbye (a closing that asks something is replaced by the fixed one); then the reading of the whole conversation for the result: the supporting questions covered and the topics that came up |
| `detect_urgency` | Understanding | `cancel_check`, first on every user turn: whether the user tells of something happening now that needs a person ([Urgencies](behaviors/urgencies.md)) |
| `detect_cancel_intent`, `classify_cancel_reply` | Understanding | `cancel_check`: the cancel request, and the answer to the confirmation |
| `cancel_confirmed_response` | Generation | `cancel_check`: the closing after a confirmed cancellation (the question whether the user wants to stop is the fixed phrase `cancel_ask`; the template `ask_cancel_confirmation` is kept but no longer called) |
| `detect_yes_no`, `extract_interest` | Understanding | The basic skills `/interaction/yesno` (`yes`, `no` or `unknown`; a bare yes or no is read without the model) and `/interaction/extract` (the values of one kind of thing, as the person said them: every thing mentioned is judged of the kind or not), asked outside any conversation and without its context ([basic skills](ROS_INTERFACES.md#the-basic-skills)) |

Notes on some of the templates:

- `extract_slots`: the act `skip` means that the user cannot or will not give the value asked.
- `generate_response`: the acknowledgment phrase itself is added by the code. Only when the slot
  it asks for is a list (`list_str`) does the code add `list_slot_rule`, which says that several
  values may be given and invites more items.
- `judge_teach_back`: the reply is `restates`, `question`, `declines`, `not_understood`,
  `repeat` (asks to hear it again, or did not hear it: not a failed check) or `other`. Each key point is `correct`, `incomplete` (with the part said, which adds or changes
  nothing that the point does not say; handled as missing, never as wrong), `wrong` (with what was
  said; also a part right with something added or changed) or `missing`. It first says whether
  the words make sense (`sense`): a reply that does not is `other`, even when one of its words is
  a word of a key point. The schema requires one entry per
  key point, because small models renumbered a shorter list.
- `repair_explanation`: the points are reworded and address the person; an incomplete point is
  explained again whole, without quoting or confirming the person's words, and never corrected.
  The repair is told only how many points were already said right, and never restates them.
- `evaluate_quiz_answer`: `kind` is `answer`, or `repeat` when the user asks to repeat or
  clarify, or did not hear or understand the question; "I don't know" is an answer, and so is a
  tentative answer said as a question ("Is it Rome?"), graded on what it names. If the LLM
  fails every retry, the reply is right only when it equals the expected answer, after
  normalization.
- `roleplay_reply`: a line that repeats an earlier question is asked again once.
- `answer_from_material`: the LLM first says what the person does (`act`: `asks`, `finished` or
  `reacts`). Only `asks` can be answered, and the code enforces it: `finished` becomes `done` and
  `reacts` becomes `comment`. It then says what a request is (`answerable`, `not_in_material`,
  `off_task`, `repeat`, `other`) and, if it is answerable, gives the answer with only facts of the
  material. A check that repeats the last answer back is a reaction only when its value matches;
  with another value the person has misunderstood, and the turn is a request to repeat, so that
  the robot gives the answer again instead of letting the mistake pass (models of three families
  answered a wrong check with only the invitation to ask more). Its limit: a wrong check followed
  by a comment ("Seven o'clock? Oh dear, that's late." after 17:00) is still read as a reaction by
  the models tried, whatever the wording; the plain check is corrected. That case is handled by
  `detect_wrong_check`.
- `detect_wrong_check`: a narrow question of its own for the turns `answer_from_material` reads as
  a reaction, asked only when the last question was answered from the material (it compares the
  turn with that answer only). It asks whether the turn repeats back a value of the answer (a time,
  a price, a day, a date, a place, a number) with a different value; the same value in another
  form (a 12-hour or a 24-hour time, digits or words) is not different, and a comment before or
  after the value does not change the decision. Its answer is `{"wrong_check": true | false}`: true
  turns the reaction into a request to repeat (the last answer again). Without a boolean answer
  after its retries the turn stays a reaction, so the question never leaves the robot worse off
  than without it. It is not one of the questions on which the model may reason.
- `verify_answer`: an immediate inference (17:00 is in the afternoon) and an answer with only the
  part asked for count as supported.
- `detect_cancel_intent` is asked for every utterance that is not exactly a stop command of the
  conversation's language (`cancel_commands` of its language file), and is given the task
  description, the stage of the dialogue behavior (`DialogueMode.cancel_stage`: in slot filling,
  that nothing has been booked, ordered or sent yet) and the robot's last line. The LLM first says
  what the words are about (`conversation` or `task`); words about the task, such as "cancel my
  card", are never a cancel request, and the code enforces it. Dropping what the conversation is
  preparing ("cancel the booking") is about the conversation.
  It then chooses `cancel`, `finished` (nothing more to ask or add: the normal end, not a cancel
  request) or `none`.
- `classify_cancel_reply` reads the answer to the confirmation: `yes`, `no`, `finished` (a normal
  end, where the dialogue behavior lets the user end it) or `other` (the answer does not say
  whether to stop). Only `yes` stops; `no` and `other` both resume. It is given the task
  description and the user's words that led to the question, so that a "yes" about something the
  task deals with ("Yes, I need to cancel my card" in a bank task) is `other`.
  A bare yes ("Yes.", "Yes, please") is `yes` without the model (`utils.local_yes_no`): even with
  the rule in its prompt, the small model read a plain "Yes." as `other` in about one
  confirmation in four.
- The question whether the user wants to stop is the fixed phrase `cancel_ask` ("Do you want to
  end our conversation here?"), in which "yes" means stopping, as `classify_cancel_reply` reads
  it; it names the conversation so that, in a task about stopping or canceling something, the
  answer is not about that thing. A generated
  one was at times an alternative ("Want to stop or need more info?"), whose "no" could not be
  read. After a `no`, the robot says the fixed phrase `cancel_no` and repeats its last line,
  without the `cancel_no` of an earlier denial.

The skills `begin`, `silence`, `closing`, `result`, `quiz.repeat` (the first time: the question
itself), `quiz.unanswered` and `finish`, and every operation on the frame, ask no question: the
prompts while the user is silent, the closing lines of the endings, the acknowledgment of a slot
left blank and of a question left unanswered are fixed phrases of the conversation's language
(`timeout`, `silence_ready`, `close_user_silent`, `close_breakdown`, `close_turn_limit`,
`close_error`, `cancel_no`, `slot_skipped`, `quiz_unanswered`; editable in the GUI's Strategies
page or as `phrases.*`), so that they never depend on the LLM.

## Placeholders, context and caching

Templates use Python `str.format` placeholders (`{task}`, `{user_text}`, `{history}`...). A literal
brace must be doubled (`{{`, `}}`). `{language}` (the parameter `language`) is available in every
template, and so is `{address}`. The node validates every template at startup and refuses to start
with a malformed one.

Two entries of `prompts.yaml` are not questions but shared rules that `PromptBuilder` inserts
into the questions, so that what does not depend on the LLM is decided by the code:

- `address_rule` fills `{address}`: how every spoken line addresses the user. The person the robot
  talks to is the user of the task (the customer, the patient, the student...), so the line speaks
  to them directly, never about them in the third person or by their role, and in the informal
  register (the familiar form of address where the language has one; English is unaffected). The
  rule describes the register and quotes no phrase or word: with quoted examples, models copied
  them literally (a question for the user's name in tasks that ask for none, a Spanish pronoun in
  English lines), and a test keeps it free of quotes. Every template that writes a line the
  user hears has it among its rules (the openings, the next question, the read-back and the
  closings, the quiz feedback, the procedure, the explanation, the grounded answers, the role
  play, the cancellation question and its closing). It is the same text in every turn, so it is
  part of the cached prefix. The LLM-led baseline of the ablations gets the same rule.
- `list_slot_rule` is appended to `generate_response` only when the slot asked for is a list,
  because small models applied a list instruction to single-value slots too ("you can tell me
  several options" when asking for a name).

The offline benchmark `wording` measures these properties of the spoken lines, such as the slot
name echoed in the third person ("what is the customer's name?") or a mixed register
([evaluation/offline/README.md](../evaluation/offline/README.md)).

Templates that use the context get the `[CONTEXT]` block after their fixed instructions: the
domain, the resources that are not hidden (a role play's scene is hidden), and the user's emotion
only when `user_state_service` is set (off by default) and the emotion is notable (not neutral,
confident enough and recent). Each template puts its fixed instructions first and the data of the
turn last, so that the leading part is the same across turns: providers that cache prompt
prefixes (Ollama, OpenAI) reuse it. Keep new templates in that order.

## Changing the questions

- Edit `prompts.yaml` and restart the intelligence (no rebuild with `--symlink-install`), or
  pass another file: `interaction_system.launch.py prompts_file:=/path/to/prompts.yaml`.
- Override some templates with `prompts.<name>` parameters under `interaction_intelligence` in
  your copy of `app_params.yaml` (launch argument `params_file`, applied after `prompts_file`):
  only those change.
- In the GUI, the Prompts page shows the defaults (read from the installed `prompts.yaml`) and
  sends only the valid, changed templates as parameters when it starts the stack (the shared rules
  are listed separately, under "Shared rules").
- The language of the conversation is the parameter `language` (or `main.launch.py
  language:=es`): the templates ask for replies in that language, and the fixed phrases follow it.
  The templates are written in English for every language: `{language}` is the name of the
  language file (`English`, `Spanish`). The shared address rule names the informal register
  without examples; the role-play templates give Spanish examples of gender-neutral wording. A
  language with another system of formality or gender may need its own description there. That
  is a change of the prompts, after which phase 1 of the model choice is run again
  ([ADDING_A_LANGUAGE.md](ADDING_A_LANGUAGE.md#4-the-prompts)).

The prompts and the raw answers are not stored. The skills asked, their labels and their times are
published on `/interaction/skill_trace`, and the conversation's transcript is written to
`conversation_log_path`.
