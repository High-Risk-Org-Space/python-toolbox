import os
from pathlib import Path

def load_env_file(env_path=None):
    """Loads environment variables from a .env file into the os.environ dictionary.

    This function reads a .env file, parses each line to extract key-value
    pairs, and sets them as environment variables. It skips comments and
    empty lines.

    Args:
        env_path (str, optional): The path to the .env file. If not provided,
                                  it defaults to '.env' in the parent directory
                                  of this script.
    """
    if env_path is None:
        env_path = Path(__file__).parent.parent / '.env'

    if not os.path.exists(env_path):
        return

    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                key = key.strip()
                if key:
                    os.environ[key] = value.strip()

def get_env_var(key, default=None):
    """Gets an environment variable with an optional default value.

    Args:
        key (str): The name of the environment variable to retrieve.
        default (any, optional): The value to return if the environment
                                 variable is not found. Defaults to None.

    Returns:
        str: The value of the environment variable, or the default value if
             the variable is not found.
    """
    return os.environ.get(key, default)

# Load environment variables when module is imported
load_env_file()
