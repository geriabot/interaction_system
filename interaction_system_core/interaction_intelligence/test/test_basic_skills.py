# Copyright 2026 Rodrigo Pérez-Rodríguez
#
# Licensed under the MIT License. See the LICENSE file of the repository.

"""The basic skills: yes/no and extract answered by the system's model, their results as
simple_hri gives them, the engine of each, the conversations that hold the voice, and the
routes of the models chosen for them."""

import json
import os

import pytest
import yaml
from action_msgs.msg import GoalStatus

from interaction_intelligence.basic_skills import (
    BASIC_EXTRACT_SERVICE, BASIC_YESNO_SERVICE, SIMPLE_HRI_YESNO_SERVICE, conversation_active,
    extract_result, service_target, yesno_result)
from interaction_intelligence.interpretation_config import with_routes
from interaction_intelligence.llm_client import LLMDialogClient
from interaction_intelligence.prompt_builder import PromptBuilder

_PROMPTS = os.path.join(os.path.dirname(__file__), "..", "config", "prompts.yaml")


def client(answers, language="English"):
    """A real client whose model gives these answers in turn (None: no answer)."""
    with open(_PROMPTS) as f:
        data = yaml.safe_load(f)
    pb = PromptBuilder(data["interaction_intelligence"]["ros__parameters"]["prompts"],
                       language=language)
    calls = []

    def infer(session, prompt, max_tokens, schema, **kwargs):
        calls.append(prompt)
        return answers[min(len(calls), len(answers)) - 1] if answers else None

    return LLMDialogClient("nlu", "nlg", infer, pb, language=language), calls


# ==== Yes/no ====

@pytest.mark.parametrize("answer", ["yes", "no", "unknown"])
def test_yes_no_is_the_model_answer(answer):
    llm, calls = client([f'{{"answer": "{answer}"}}'])
    assert llm.detect_yes_no("I think I'm ready to order now") == answer
    assert "I think I'm ready to order now" in calls[0]


@pytest.mark.parametrize("language,text,answer", [
    ("English", "Yes.", "yes"), ("English", "No!", "no"), ("Spanish", "Sí.", "yes")])
def test_a_bare_yes_or_no_needs_no_model(language, text, answer):
    llm, calls = client([], language)
    assert llm.detect_yes_no(text) == answer
    assert calls == []


def test_no_usable_answer_is_none():
    llm, calls = client(['{"answer": "maybe"}', "not json"])
    assert llm.detect_yes_no("Well, it depends on the day") is None
    assert len(calls) == LLMDialogClient.MAX_RETRIES


# ==== Extract ====

def mention(text, of_kind, what="a thing"):
    return {"text": text, "what": what, "of_kind": of_kind}


def test_extract_returns_the_things_judged_of_the_kind():
    answer = {"mentions": [mention("a coffee with milk", True), mention(" orange juice ", True),
                           mention("a croissant", False, "a pastry")]}
    llm, calls = client([json.dumps(answer)])
    assert llm.extract_interest("drink", "A coffee with milk and an orange juice, and a "
                                "croissant") == ["a coffee with milk", "orange juice"]
    assert '"drink"' in calls[0]


def test_extract_with_no_thing_of_the_kind_is_an_empty_list():
    llm, _ = client([json.dumps({"mentions": [mention("the croissant", False)]})])
    assert llm.extract_interest("drink", "Just the croissant") == []
    llm, _ = client(['{"mentions": []}'])
    assert llm.extract_interest("drink", "Hello") == []


def test_extract_drops_the_word_of_the_kind():
    answer = {"mentions": [mention("Drinks", True), mention("water", True)]}
    llm, _ = client([json.dumps(answer)])
    assert llm.extract_interest("drink", "What drinks do you have? Water?") == ["water"]
    llm, _ = client([json.dumps({"mentions": [mention("ciudades", True)]})])
    assert llm.extract_interest("Ciudad", "¿Qué ciudades conoces?") == []


def test_extract_without_usable_answer_is_none():
    bad = [{"mentions": "coffee"}, {"mentions": [{"text": "coffee", "of_kind": "yes"}]},
           {"values": ["coffee"]}]
    for answer in bad:
        llm, _ = client([json.dumps(answer), None])
        assert llm.extract_interest("drink", "Coffee") is None


# ==== The results, as simple_hri gives them ====

def test_yes_no_results():
    assert yesno_result("Sure", "yes") == "YES"
    assert yesno_result("Not yet", "no") == "NO"
    assert yesno_result("Hmm", "unknown") == "UNKNOWN"
    assert yesno_result("Hmm", None).startswith("ERROR")
    assert yesno_result("  ", "yes") == "ERROR: Empty text"


def test_extract_results():
    assert extract_result("drink", "coffee and tea", ["coffee", "tea"]) == "coffee;tea"
    assert extract_result("drink", "a croissant", []) == "NONE"
    # The separator never appears inside a value
    assert extract_result("drink", "x", ["gin; tonic"]) == "gin, tonic"
    assert extract_result("drink", "x", None).startswith("ERROR")
    assert extract_result("", "x", ["a"]) == "ERROR: Empty interest"
    assert extract_result("drink", "", ["a"]) == "ERROR: Empty text"


# ==== Engines ====

def test_each_engine_has_its_service():
    assert service_target("interaction", BASIC_YESNO_SERVICE,
                          SIMPLE_HRI_YESNO_SERVICE) == BASIC_YESNO_SERVICE
    assert service_target("simple_hri", BASIC_YESNO_SERVICE,
                          SIMPLE_HRI_YESNO_SERVICE) == SIMPLE_HRI_YESNO_SERVICE
    assert service_target("none", BASIC_EXTRACT_SERVICE, "") == ""
    with pytest.raises(ValueError):
        service_target("ollama", BASIC_YESNO_SERVICE, SIMPLE_HRI_YESNO_SERVICE)


def test_the_hidden_names_are_hidden():
    # A name with a token that starts with "_" is not listed by default (ros2 service list)
    for name in (BASIC_YESNO_SERVICE, BASIC_EXTRACT_SERVICE, SIMPLE_HRI_YESNO_SERVICE):
        assert any(token.startswith("_") for token in name.split("/"))


# ==== Conversations ====

def _status(*codes):
    return [GoalStatus(status=c) for c in codes]


def test_a_conversation_is_in_progress_while_its_goal_is_alive():
    assert conversation_active(_status(GoalStatus.STATUS_EXECUTING))
    assert conversation_active(_status(GoalStatus.STATUS_SUCCEEDED, GoalStatus.STATUS_ACCEPTED))
    assert conversation_active(_status(GoalStatus.STATUS_CANCELING))
    assert not conversation_active(_status(GoalStatus.STATUS_SUCCEEDED,
                                           GoalStatus.STATUS_ABORTED,
                                           GoalStatus.STATUS_CANCELED))
    assert not conversation_active([])


# ==== Routes of the models chosen for them ====

def test_the_chosen_models_are_routes(tmp_path):
    params = tmp_path / "params.yaml"
    params.write_text(yaml.safe_dump({"interaction_intelligence": {"ros__parameters": {
        "routes": ["classify_intent=qwen2.5:14b", "detect_yes_no=old:1b", ""]}}}))
    assert with_routes([str(params)], {"detect_yes_no": "qwen2.5:3b",
                                       "extract_interest": " "}) == [
        "classify_intent=qwen2.5:14b", "detect_yes_no=qwen2.5:3b"]
