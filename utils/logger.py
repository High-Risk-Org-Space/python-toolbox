import logging
import os
import sys
import time
import functools
import traceback
from datetime import datetime
from utils import global_variables as gv

def setup_logging(log_file_name="application.log"):
    """
    Sets up the central logging configuration.
    """
    if not os.path.exists(gv.LOG_DIR):
        os.makedirs(gv.LOG_DIR)

    log_path = os.path.join(gv.LOG_DIR, log_file_name)

    # improved logging format
    log_format = "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s"
    
    # Root logger configuration
    logging.basicConfig(
        level=logging.INFO,
        format=log_format,
        handlers=[
            logging.FileHandler(log_path, encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    # Set exception hook to log unhandled exceptions
    sys.excepthook = handle_exception

def handle_exception(exc_type, exc_value, exc_traceback):
    """
    Global exception handler to log unhandled exceptions.
    """
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    logging.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))

def log_execution(func):
    """
    Decorator to log function entry, exit, and execution time.
    Also logs exceptions raised within the function.
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        logger = logging.getLogger(func.__module__)
        start_time = time.time()
        
        # Log arguments (be careful with large objects, maybe truncate or skip)
        arg_str = ", ".join([repr(a) for a in args])
        kwarg_str = ", ".join([f"{k}={v!r}" for k, v in kwargs.items()])
        params = f"{arg_str}"
        if kwarg_str:
            params += f", {kwarg_str}"
        
        logger.debug(f"Entering {func.__name__} with args: ({params})")
        
        try:
            result = func(*args, **kwargs)
            elapsed_time = time.time() - start_time
            logger.info(f"Exiting {func.__name__} (took {elapsed_time:.4f}s)")
            return result
        except Exception as e:
            elapsed_time = time.time() - start_time
            logger.error(f"Exception in {func.__name__} after {elapsed_time:.4f}s: {e}", exc_info=True)
            raise
            
    return wrapper

class GuiLogHandler(logging.Handler):
    """
    A logging handler that emits records to a callback function.
    Useful for redirecting logs to a GUI widget.
    """
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def emit(self, record):
        msg = self.format(record)
        try:
            self.callback(msg)
        except Exception:
            self.handleError(record)
