import os

# The root directory of the project.
ROOT_DIR  = os.getcwd()
# The temporary directory, used for intermediate files.
TEMP_DIR  = os.path.join(ROOT_DIR, "temp")
# The working directory, used for processing files.
WORK_DIR  = os.path.join(ROOT_DIR, "work")
# The data directory, used for storing input and output data.
DATA_DIR  = os.path.join(ROOT_DIR, "data")
# The log directory, used for storing log files.
LOG_DIR   = os.path.join(ROOT_DIR, "logs")
