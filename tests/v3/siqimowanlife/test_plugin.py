"""思齐魔丸重启人生离线回归测试。"""
import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[3]
CODE = ROOT / "plugins.v3" / "siqimowanlife" / "__init__.py"


def source():
    return CODE.read_text(encoding="utf-8")


def plugin_class():
    return next(node for node in ast.parse(source()).body
                if isinstance(node, ast.ClassDef) and node.name == "SiQiMowanLife")


def isolated(*names):
    methods = [copy.deepcopy(node) for node in plugin_class().body
               if isinstance(node, ast.FunctionDef) and node.name in names]
    module = ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
        name="SiQiMowanLife", bases=[], keywords=[], body=methods, decorator_list=[]
    )], type_ignores=[]))
    ns = {"Any": Any, "Dict": Dict, "List": List, "Optional": Optional,
          "Tuple": Tuple, "json": json, "re": __import__("re"),
          "BeautifulSoup": __import__("bs4").BeautifulSoup, "random": __import__("random"),
          "logger": SimpleNamespace(info=Mock(), warning=Mock(), error=Mock()),
          "requests": __import__("requests"), "time": __import__("time")}
    exec(compile(module, str(CODE), "exec"), ns)
    return ns["SiQiMowanLife"]


def test_metadata_and_market_entry():
    cls = plugin_class()
    attrs = {target.id: item.value.value for item in cls.body
             if isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant)
             for target in item.targets if isinstance(target, ast.Name)}
    market = json.loads((ROOT / "package.v3.json").read_text(encoding="utf-8"))
    entry = market["SiQiMowanLife"]
    assert attrs["plugin_version"] == entry["version"] == "1.0.1"
    assert entry["release"] is True
    assert entry["system_version"] == ">=3.0.0"


def test_default_schedule_and_persist_method_are_correct():
    text = source()
    assert 'cron: str = "0 9 * * *"' in text
    assert 'self._persist()' not in text
    assert 'self.__persist()' in text


def test_reserved_run_honors_max_runs_when_continuous_mode_is_off():
    cls = isolated("__run_reserved")
    plugin = cls()
    plugin._cookie = "c_secure_pass=test"
    plugin._max_runs = 3
    plugin._until_pills_exhausted = False
    plugin._reserve_pills = 0
    plugin._strategies = ["random"] * 5
    plugin._stop_event = __import__("threading").Event()
    plugin._lock = __import__("threading").Lock()
    plugin._lock.acquire()
    plugin._SiQiMowanLife__run_one = Mock(return_value={
        "success": True, "ended": True, "profit": 100, "pills": 10,
        "events": [], "message": "人生已结算",
    })
    plugin._SiQiMowanLife__run_result_log = Mock(return_value="详情")
    plugin._SiQiMowanLife__batch_message = Mock(return_value="已运行3次人生，累计收益300魔力")
    finish = Mock()
    plugin._SiQiMowanLife__finish_run = finish
    plugin._SiQiMowanLife__run_reserved()
    assert plugin._SiQiMowanLife__run_one.call_count == 3
    assert len(finish.call_args.args[1]) == 3


def test_finish_run_calls_private_persist_without_duplicate_statistics():
    cls = isolated("__finish_run", "__safe_int")
    plugin = cls()
    plugin._notify = False
    plugin._stats = {"history": [], "total_runs": 0, "total_profit": 0, "uncertain": False}
    persist = Mock()
    plugin._SiQiMowanLife__persist = persist
    result = plugin._SiQiMowanLife__finish_run(
        {"status": "completed", "message": "已运行1次人生，累计收益100魔力"},
        [{"success": True, "profit": 100, "pills": 9, "events": []}],
    )
    assert result["data"]["profit"] == 100
    assert plugin._stats["total_runs"] == 1
    assert plugin._stats["total_profit"] == 100
    assert len(plugin._stats["history"]) == 1
    persist.assert_called_once()


def test_cookie_parser_and_resume_payload():
    cls = isolated("__cookie_to_dict", "__parse_resume")
    assert cls._SiQiMowanLife__cookie_to_dict("a=b=c; c=two") == {"a": "b=c", "c": "two"}
    with pytest.raises(ValueError):
        cls._SiQiMowanLife__cookie_to_dict("a=b\r\nInjected: x")
    html = "<script>const resumePayload = {\"run_id\":\"abc\",\"round\":2};</script>"
    assert cls._SiQiMowanLife__parse_resume(html) == {"run_id": "abc", "round": 2}
    assert cls._SiQiMowanLife__parse_resume("<script>const resumePayload = null;</script>") is None


def test_stage_strategy_resolves_fixed_and_random_choices(monkeypatch):
    cls = isolated("__choice_for_round")
    plugin = cls()
    plugin._strategies = ["roll", "rest", "random", "random", "roll"]
    monkeypatch.setattr("random.choice", lambda values: values[1])
    assert plugin._SiQiMowanLife__choice_for_round(1) == "roll"
    assert plugin._SiQiMowanLife__choice_for_round(2) == "rest"
    assert plugin._SiQiMowanLife__choice_for_round(3) == "rest"
    assert plugin._SiQiMowanLife__choice_for_round(5) == "roll"


def test_run_one_completes_five_stage_sequence_without_replaying_unknown_writes():
    cls = isolated("__run_one", "__choice_for_round", "__safe_int")
    plugin = cls()
    plugin._strategies = ["roll", "rest", "roll", "rest", "roll"]
    plugin._reserve_pills = 0
    plugin._stop_event = __import__("threading").Event()
    plugin._SiQiMowanLife__fetch_page = Mock(return_value={"success": True, "pills": 10, "resume": None})
    responses = [{"success": True, "run_id": "run-1", "state": {"round": 1, "maxRounds": 5, "happiness": 1000, "wealth": 1000}},
        {"success": True, "event": {"stage": 1, "name": "a", "happiness": 10, "wealth": 20}, "state": {"round": 2, "maxRounds": 5, "happiness": 1010, "wealth": 1020}},
        {"success": True, "event": {"stage": 2, "name": "b", "happiness": 20, "wealth": -10}, "state": {"round": 3, "maxRounds": 5, "happiness": 1030, "wealth": 1010}},
        {"success": True, "event": {"stage": 3, "name": "c", "happiness": -30, "wealth": 100}, "state": {"round": 4, "maxRounds": 5, "happiness": 1000, "wealth": 1110}},
        {"success": True, "event": {"stage": 4, "name": "d", "happiness": 40, "wealth": -20}, "state": {"round": 5, "maxRounds": 5, "happiness": 1040, "wealth": 1090}},
        {"success": True, "event": {"stage": 5, "name": "e", "happiness": 50, "wealth": 200}, "state": {"round": 5, "maxRounds": 5, "happiness": 1090, "wealth": 1290, "magicPills": 9, "final_profit": 1290}, "ended": True},
    ]
    post = Mock(side_effect=responses)
    plugin._SiQiMowanLife__post_action = post
    result = plugin._SiQiMowanLife__run_one("c_secure_pass=test")
    assert result["success"] and result["ended"] and result["profit"] == 1290
    assert [call.args[1]["choice"] for call in post.call_args_list[1:]] == ["roll", "rest", "roll", "rest", "roll"]
    assert len(result["events"]) == 5


def test_run_one_stops_on_uncertain_choice_response():
    cls = isolated("__run_one", "__choice_for_round", "__safe_int")
    plugin = cls()
    plugin._strategies = ["random"] * 5
    plugin._reserve_pills = 0
    plugin._stop_event = __import__("threading").Event()
    plugin._SiQiMowanLife__fetch_page = Mock(side_effect=[
        {"success": True, "pills": 10, "resume": None},
        {"success": True, "pills": 9, "resume": None},
    ])
    plugin._SiQiMowanLife__post_action = Mock(side_effect=[
        {"success": True, "run_id": "run-2", "state": {"round": 1, "maxRounds": 5, "happiness": 1000, "wealth": 1000}},
        {"success": False, "timeout": True},
    ])
    result = plugin._SiQiMowanLife__run_one("c_secure_pass=test")
    assert result["uncertain"] is True
    assert "重复" in result["message"]
