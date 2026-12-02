import importlib.util
import os
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SPEC = importlib.util.spec_from_file_location(
    "rerun_failed_tests", os.path.join(_ROOT, "rerun_failed_tests.py")
)
rerun = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rerun)


def test_rerun_failed_tests_does_not_use_a_shell():
    names = ["test_a", "test_b; echo injected", "test_c$(id)"]
    with mock.patch.object(rerun.subprocess, "run") as run:
        run.return_value = mock.Mock(stdout="", stderr="")
        rerun.rerun_failed_tests(names)

    args, kwargs = run.call_args
    assert not kwargs.get("shell")
    assert args[0] == ["pytest", "--headless", *names]


def test_parse_test_results_returns_failed_names(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text(
        "<testsuite>"
        '<testcase name="test_ok"/>'
        '<testcase name="test_bad"><failure message="x"/></testcase>'
        "</testsuite>"
    )
    assert rerun.parse_test_results(str(report)) == ["test_bad"]
