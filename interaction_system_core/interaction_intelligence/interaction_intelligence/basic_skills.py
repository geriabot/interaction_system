# Copyright 2026 Rodrigo Pérez-Rodríguez
#
# Licensed under the MIT License. See the LICENSE file of the repository.

"""
basic_skills: the basic skills of the interaction system for the rest of the robot.

Besides holding conversations (/dialog/execute_task), the interaction system offers the four
basic skills of the speech capability, so that the robot's behaviors use the interaction system
and never the speech capability (simple_hri) directly:

  /interaction/say      (simple_hri_interfaces/action/Say)    — say a text
  /interaction/listen   (simple_hri_interfaces/action/Listen) — listen once and transcribe
  /interaction/yesno    (simple_hri_interfaces/srv/YesNo)     — whether a sentence says yes
  /interaction/extract  (simple_hri_interfaces/srv/Extract)   — the values of one kind of
                                                                thing in a sentence

The types are simple_hri's, so that a client of simple_hri moves to the interaction system by
changing only the names. This node maps each one to the engine that the launch configuration
chose for it:

  say, listen     forwarded to the speech capability (simple_hri's /tts_action and /stt_action,
                  or the simulated user that serves them); the feedback and a cancel are
                  forwarded too.
  yesno, extract  engine "interaction": answered by the system's own model, through the
                  interaction intelligence (/interaction/_intelligence/yesno and
                  /interaction/_intelligence/extract); engine "simple_hri": forwarded to the
                  simple_hri node that the launch file started for it, under a hidden name
                  (/interaction/_simple_hri/...); engine "none": not offered.

The interaction system owns the voice and the microphone: while a conversation is in progress
(a goal of /dialog/execute_task accepted or executing), a request to say or listen is refused
(success false, with the reason in `message`), and one in progress when a conversation starts
is cancelled. Yes/no and extract use neither, so they are always served.
"""

import threading
import time

import rclpy
from action_msgs.msg import GoalStatus, GoalStatusArray
from rclpy.action import ActionClient, ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_action_status_default

from simple_hri_interfaces.action import Listen, Say
from simple_hri_interfaces.srv import Extract, YesNo

# The public names
SAY_ACTION = "/interaction/say"
LISTEN_ACTION = "/interaction/listen"
YESNO_SERVICE = "/interaction/yesno"
EXTRACT_SERVICE = "/interaction/extract"
# The interaction intelligence's services, when the system's model answers (hidden names)
BASIC_YESNO_SERVICE = "/interaction/_intelligence/yesno"
BASIC_EXTRACT_SERVICE = "/interaction/_intelligence/extract"
# The simple_hri nodes started for yes/no and extract, remapped by the launch file (hidden)
SIMPLE_HRI_YESNO_SERVICE = "/interaction/_simple_hri/yesno_service"
SIMPLE_HRI_EXTRACT_SERVICE = "/interaction/_simple_hri/extract_service"

# The engines of yes/no and extract
ENGINES = ("interaction", "simple_hri", "none")

# The goal states of a conversation in progress
_ACTIVE = (GoalStatus.STATUS_ACCEPTED, GoalStatus.STATUS_EXECUTING, GoalStatus.STATUS_CANCELING)

CONVERSATION_IN_PROGRESS = ("A conversation of the interaction system is in progress: the "
                            "robot's voice and microphone are in use")
CONVERSATION_STARTED = "A conversation of the interaction system started: the request was cancelled"


def yesno_result(text: str, answer: str | None) -> str:
    """The result of /interaction/yesno as simple_hri gives it: YES, NO, UNKNOWN or
    "ERROR: ..." (answer: "yes", "no" or "unknown", None when the model gave none)."""
    if not (text or "").strip():
        return "ERROR: Empty text"
    if answer is None:
        return "ERROR: No answer from the model"
    return answer.upper()


def extract_result(interest: str, text: str, values: list[str] | None) -> str:
    """The result of /interaction/extract as simple_hri gives it: the values joined by ';',
    NONE when the sentence mentions none, or "ERROR: ..." (values: None when the model gave
    no answer)."""
    if not (text or "").strip():
        return "ERROR: Empty text"
    if not (interest or "").strip():
        return "ERROR: Empty interest"
    if values is None:
        return "ERROR: No answer from the model"
    values = [v.replace(";", ",").strip() for v in values if v.strip()]
    return ";".join(values) if values else "NONE"


def conversation_active(statuses) -> bool:
    """Whether a goal of /dialog/execute_task is accepted, executing or being cancelled."""
    return any(s.status in _ACTIVE for s in statuses)


def service_target(engine: str, system_service: str, simple_hri_service: str) -> str:
    """The service that answers a basic skill for its engine ("" for none)."""
    if engine not in ENGINES:
        raise ValueError(f"Unknown engine {engine!r}: {', '.join(ENGINES)}")
    return {"interaction": system_service, "simple_hri": simple_hri_service, "none": ""}[engine]


class BasicSkills(Node):

    def __init__(self):
        super().__init__("basic_skills")
        defaults = {
            "yesno": "interaction",
            "extract": "interaction",
            "tts_action": "/tts_action",
            "stt_action": "/stt_action",
            "dialog_action": "/dialog/execute_task",
            # The longest wait for the answer of yes/no or extract (s)
            "service_timeout": 60.0,
            # The longest wait for the speech capability to be available (s)
            "server_wait": 5.0,
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        p = lambda name: self.get_parameter(name).value  # noqa: E731
        self._service_timeout = float(p("service_timeout"))
        self._server_wait = float(p("server_wait"))
        self._cb = ReentrantCallbackGroup()

        self._lock = threading.Lock()
        self._conversation = False
        self._conversation_epoch = 0  # +1 at every conversation that starts
        self.create_subscription(
            GoalStatusArray, p("dialog_action").rstrip("/") + "/_action/status",
            self._on_dialog_status, qos_profile_action_status_default, callback_group=self._cb)

        self._tts = ActionClient(self, Say, p("tts_action"), callback_group=self._cb)
        self._stt = ActionClient(self, Listen, p("stt_action"), callback_group=self._cb)
        self._names = {self._tts: p("tts_action"), self._stt: p("stt_action")}
        self._say_server = ActionServer(
            self, Say, SAY_ACTION, execute_callback=self._execute_say,
            goal_callback=lambda _goal: GoalResponse.ACCEPT,
            cancel_callback=lambda _goal: CancelResponse.ACCEPT, callback_group=self._cb)
        self._listen_server = ActionServer(
            self, Listen, LISTEN_ACTION, execute_callback=self._execute_listen,
            goal_callback=lambda _goal: GoalResponse.ACCEPT,
            cancel_callback=lambda _goal: CancelResponse.ACCEPT, callback_group=self._cb)

        offered = ["say", "listen"]
        self._yesno = self._extract = None
        yesno = service_target(p("yesno"), BASIC_YESNO_SERVICE, SIMPLE_HRI_YESNO_SERVICE)
        if yesno:
            self._yesno = self.create_client(YesNo, yesno, callback_group=self._cb)
            self.create_service(YesNo, YESNO_SERVICE, self._on_yesno, callback_group=self._cb)
            offered.append(f"yesno ({p('yesno')})")
        extract = service_target(p("extract"), BASIC_EXTRACT_SERVICE, SIMPLE_HRI_EXTRACT_SERVICE)
        if extract:
            self._extract = self.create_client(Extract, extract, callback_group=self._cb)
            self.create_service(Extract, EXTRACT_SERVICE, self._on_extract,
                                callback_group=self._cb)
            offered.append(f"extract ({p('extract')})")
        self.get_logger().info(f"Basic skills ready: {', '.join(offered)}")

    # ==== THE CONVERSATIONS ====

    def _on_dialog_status(self, msg: GoalStatusArray) -> None:
        active = conversation_active(msg.status_list)
        with self._lock:
            if active and not self._conversation:
                self._conversation_epoch += 1
            self._conversation = active

    def _conversation_state(self) -> tuple[bool, int]:
        with self._lock:
            return self._conversation, self._conversation_epoch

    # ==== SAY AND LISTEN ====

    def _execute_say(self, goal_handle):
        return self._forward(goal_handle, self._tts, Say, "say")

    def _execute_listen(self, goal_handle):
        return self._forward(goal_handle, self._stt, Listen, "listen")

    def _forward(self, goal_handle, client, action, name):
        """Forward a goal to the speech capability, with its feedback and its cancel; refused
        while a conversation is in progress, cancelled if one starts."""
        result = action.Result()
        active, epoch = self._conversation_state()
        if active:
            self.get_logger().warning(f"{name} refused: a conversation is in progress")
            result.success, result.message = False, CONVERSATION_IN_PROGRESS
            goal_handle.abort()
            return result
        if not client.wait_for_server(timeout_sec=self._server_wait):
            result.success = False
            result.message = f"The speech capability ({self._names[client]}) is not available"
            goal_handle.abort()
            return result

        sent = client.send_goal_async(
            goal_handle.request, feedback_callback=lambda fb: goal_handle.publish_feedback(
                fb.feedback))
        inner = self._wait(sent, goal_handle)
        if inner is None or not inner.accepted:
            result.success = False
            result.message = (f"{self._names[client]} did not accept the request"
                              if inner is not None else "Cancelled")
            if inner is None:
                goal_handle.canceled()
            else:
                goal_handle.abort()
            return result

        done = inner.get_result_async()
        reason = ""
        while not done.done():
            time.sleep(0.02)
            now_active, now_epoch = self._conversation_state()
            if goal_handle.is_cancel_requested:
                reason = "cancelled"
            elif now_active and now_epoch != epoch:
                reason = "conversation"
            if reason:
                inner.cancel_goal_async()
                break
        if reason:
            # The speech capability stops (simple_hri cuts the playback or the listening)
            end = time.monotonic() + 2.0
            while not done.done() and time.monotonic() < end:
                time.sleep(0.02)
            result.success = False
            if reason == "cancelled":
                result.message = "Cancelled"
                goal_handle.canceled()
            else:
                self.get_logger().warning(f"{name} cancelled: a conversation started")
                result.message = CONVERSATION_STARTED
                goal_handle.abort()
            return result

        inner_result = done.result().result
        if inner_result.success:
            goal_handle.succeed()
        else:
            goal_handle.abort()
        return inner_result

    @staticmethod
    def _wait(future, goal_handle):
        """The future's result, or None if the client cancels its goal first."""
        while not future.done():
            if goal_handle.is_cancel_requested:
                return None
            time.sleep(0.01)
        return future.result()

    # ==== YES/NO AND EXTRACT ====

    def _call(self, client, request):
        """The response of a service, or None when it is not available or does not answer in
        service_timeout."""
        if not client.wait_for_service(timeout_sec=self._server_wait):
            return None
        future = client.call_async(request)
        end = time.monotonic() + self._service_timeout
        while not future.done() and time.monotonic() < end:
            time.sleep(0.01)
        return future.result() if future.done() else None

    def _on_yesno(self, req, res):
        answer = self._call(self._yesno, YesNo.Request(text=req.text))
        res.result = (answer.result if answer is not None
                      else f"ERROR: {self._yesno.srv_name} did not answer")
        return res

    def _on_extract(self, req, res):
        answer = self._call(self._extract, Extract.Request(interest=req.interest, text=req.text))
        res.result = (answer.result if answer is not None
                      else f"ERROR: {self._extract.srv_name} did not answer")
        return res


def main(args=None):
    rclpy.init(args=args)
    node = BasicSkills()
    executor = MultiThreadedExecutor(num_threads=6)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
