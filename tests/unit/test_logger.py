"""Unit tests for utils.logger helpers."""

from __future__ import annotations

import logging
import sys
from unittest.mock import MagicMock

import pytest

from utils import logger as logger_mod


def test_log_execution_formats_positional_keyword_and_mixed_args(caplog):
    @logger_mod.log_execution
    def sample(*args, **kwargs):
        return (args, kwargs)

    with caplog.at_level(logging.DEBUG, logger=sample.__module__):
        sample(a=1, b="two")
        sample(1, 2)
        sample(1, flag=True)

    entering = [r.getMessage() for r in caplog.records if "Entering sample" in r.getMessage()]
    assert entering == [
        "Entering sample with args: (a=1, b='two')",
        "Entering sample with args: (1, 2)",
        "Entering sample with args: (1, flag=True)",
    ]


def test_log_execution_logs_and_reraises_exception(caplog):
    @logger_mod.log_execution
    def boom():
        raise ValueError("kaboom")

    with caplog.at_level(logging.ERROR, logger=boom.__module__):
        with pytest.raises(ValueError, match="kaboom"):
            boom()

    assert any("Exception in boom" in r.getMessage() and "kaboom" in r.getMessage() for r in caplog.records)


def test_gui_log_handler_emits_formatted_message_and_handles_callback_error():
    received = []
    handler = logger_mod.GuiLogHandler(received.append)
    handler.setFormatter(logging.Formatter("%(levelname)s:%(message)s"))

    record = logging.LogRecord("test", logging.INFO, __file__, 1, "hello", (), None)
    handler.emit(record)
    assert received == ["INFO:hello"]

    def failing_callback(_msg):
        raise RuntimeError("ui closed")

    failing_handler = logger_mod.GuiLogHandler(failing_callback)
    failing_handler.handleError = MagicMock()
    failing_handler.emit(record)
    failing_handler.handleError.assert_called_once_with(record)


def test_handle_exception_logs_critical_and_delegates_keyboard_interrupt(monkeypatch, caplog):
    orig_hook = MagicMock()
    monkeypatch.setattr(sys, "__excepthook__", orig_hook)

    logger_mod.handle_exception(KeyboardInterrupt, KeyboardInterrupt(), None)
    orig_hook.assert_called_once()

    with caplog.at_level(logging.CRITICAL):
        try:
            raise RuntimeError("unhandled")
        except RuntimeError:
            exc_type, exc_val, exc_tb = sys.exc_info()
            logger_mod.handle_exception(exc_type, exc_val, exc_tb)

    assert any("Uncaught exception" in r.getMessage() for r in caplog.records)


def test_setup_logging_creates_log_dir_and_sets_excepthook(tmp_path, monkeypatch):
    log_dir = tmp_path / "nested" / "logs"
    monkeypatch.setattr(logger_mod.gv, "LOG_DIR", str(log_dir))
    basic_config = MagicMock()
    monkeypatch.setattr(logging, "basicConfig", basic_config)
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)

    try:
        logger_mod.setup_logging("unit_test.log")
        assert log_dir.is_dir()
        assert basic_config.call_count == 1
        assert sys.excepthook is logger_mod.handle_exception
    finally:
        if basic_config.call_args:
            for handler in basic_config.call_args.kwargs.get("handlers", []):
                handler.close()
