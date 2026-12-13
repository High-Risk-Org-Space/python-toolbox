"""This script extracts and sums all the numbers from text input.

The function finds all numeric sequences in a string and returns their sum,
which is useful for extracting totals from receipts, invoices, or other
text containing numbers.
"""
from core.patterns import RegexExtractionStrategy

def calculate_sum_of_numbers(input_string):
    """Extracts all the numbers from a given string and calculates their sum.

    Args:
        input_string (str): The string to extract numbers from.

    Returns:
        int: The sum of all the numbers in the string.
    """
    # ⚛️ Catalyst: Use the generalized Extraction Framework.
    # This replaces a hardcoded re.findall call with a strategy-based approach.
    # By using the unified framework, we ensure that extraction logic is
    # consistent and extensible across the entire codebase.
    extractor = RegexExtractionStrategy()

    # Use the strategy to extract all matching numeric sequences
    numbers = extractor.extract_list(input_string, r'\d+')

    # Convert to integers and sum
    return sum(map(int, numbers))


if __name__ == "__main__":
    # Example usage:
    input_string = "200熊猫+36easy pot+12767学费+120海底捞+144 medibank+12串串香+22 mychemist+10 mychemist+9racv+200熊猫+66乐屋+130海底捞+17天府小面+90乐屋+6911 master学费+13锅里锅外+12 chemistwarehouse+30 bonbon+35 united+54 米岘港+410 雅思+82 easypot+80海底捞+23一号亚超+814 natti+183 海底捞+15天府小面+200熊猫+137 乐屋+56penang flavours+34一号亚超+14 my chemist200 熊猫+199复议+50夸父+11 mychemist+155海底捞+15210 车子+65 鸿图+60亚超一号店+410雅思+47 racv+15天府小面+200熊猫+69 金茶王"
    result = calculate_sum_of_numbers(input_string)
    print(f"The sum of numbers in the input string is: {result}")
