"""Generate random permutations of a string's unique characters, with optional input scrambling.

The user can provide a string and specify how many permutations to generate.
If no string is entered, a default string is used from the environment variables.
Includes scramble_input_string() to rearrange the input string into a functionally
equivalent (identical unique character set) but unreadable form.
"""

from __future__ import annotations

import os
import secrets
from dotenv import load_dotenv

load_dotenv()

_RNG = secrets.SystemRandom()


def scramble_input_string(input_string: str, trials: int = 32) -> str:
    """Rearrange input_string into a functionally equivalent but unreadable form.

    Because generate_permutations operates only on the set of unique characters,
    deduplicating and thoroughly scrambling those characters preserves exact
    functional equivalence (`set(out) == set(in)`) while destroying readable
    word order and adjacent character pairs (bigrams).
    """
    if not input_string:
        return ""

    # Deduplicate preserving initial order so we can score adjacency against the original
    unique_chars = list(dict.fromkeys(input_string))
    n = len(unique_chars)
    if n <= 1:
        return "".join(unique_chars)

    # Collect original adjacent pairs (both forward and reverse) to avoid preserving readable chunks
    orig_bigrams = set()
    for i in range(len(input_string) - 1):
        a, b = input_string[i], input_string[i + 1]
        if a != b:
            orig_bigrams.add((a, b))
            orig_bigrams.add((b, a))

    orig_positions = {ch: idx for idx, ch in enumerate(unique_chars)}

    def _score(candidate: list[str]) -> tuple[int, int]:
        # Lower is better: (shared bigrams, same-index fixed points)
        bigram_hits = sum(
            1
            for i in range(len(candidate) - 1)
            if (candidate[i], candidate[i + 1]) in orig_bigrams
        )
        fixed_points = sum(
            1 for i, ch in enumerate(candidate) if orig_positions.get(ch) == i
        )
        return (bigram_hits, fixed_points)

    best = list(unique_chars)
    _RNG.shuffle(best)
    best_score = _score(best)

    for _ in range(max(1, trials)):
        if best_score == (0, 0):
            break
        cand = list(unique_chars)
        _RNG.shuffle(cand)
        sc = _score(cand)
        if sc < best_score:
            best = cand
            best_score = sc

    return "".join(best)


def generate_permutations(input_string=None, count=10, scramble_input=False):
    """Generate random permutations of a string's unique characters.

    Args:
        input_string: The string to permute. If None/empty, uses PERMUTATION_DEFAULT env var.
        count: Number of permutations to generate (default: 10).
        scramble_input: If True, returns the scrambled input string as the first line
            before the generated permutations.

    Returns:
        List of permuted strings.
    """
    default_string = os.getenv("PERMUTATION_DEFAULT", "")

    if input_string is None or input_string == "":
        input_string = default_string

    if not input_string:
        return ["No input string provided"]

    unique_chars = list(dict.fromkeys(input_string))
    results = []

    if scramble_input:
        results.append(f"[Scrambled Input] {scramble_input_string(input_string)}")

    for _ in range(int(count)):
        chars = list(unique_chars)
        _RNG.shuffle(chars)
        results.append("".join(chars))

    return results


if __name__ == "__main__":
    input_string = input("Enter a string (leave empty for default): ")
    scramble_choice = input("Scramble input string? (y/N): ").strip().lower() == "y"

    try:
        count_input = input("How many permutations? (default 10): ")
        count = int(count_input) if count_input else 10
    except ValueError:
        count = 10

    permutations = generate_permutations(
        input_string, count, scramble_input=scramble_choice
    )

    for i, perm in enumerate(permutations, 1):
        print(f"{i}: {perm}")

    input("\nPress Enter to exit...")
