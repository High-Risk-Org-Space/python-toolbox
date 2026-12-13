"""This script combines all YAML files in a directory into a single YAML file.

When executed directly, this script prompts the user for a directory path
and then combines all the YAML files in that directory into a single file.
"""
import os
from core.patterns import run_batch_operation, CombineYAMLStrategy

def combine_yml_files(directory: str) -> str:
    """Combines all YAML files in a directory into a single 'combined.yml' file.

    Args:
        directory: The directory path containing YAML files.

    Returns:
        A message indicating success and the output file path.
    """
    if not os.path.isdir(directory):
        return f"Error: {directory} is not a valid directory."

    output_file = os.path.join(directory, 'combined.yml')

    # ⚛️ Catalyst: Declarative "After" state.
    # The complex, imperative logic has been replaced by a simple, declarative
    # call to the batch processing framework.
    strategy = CombineYAMLStrategy(output_file)
    run_batch_operation(directory, strategy)

    return f"YAML combination complete. Output saved to {output_file}"

def main():
    """Prompts the user for a directory and runs the YAML combination."""
    dir_path = input("Enter the directory path containing YAML files: ").strip()
    result = combine_yml_files(dir_path)
    print(result)

if __name__ == "__main__":
    main()
