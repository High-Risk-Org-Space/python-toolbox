import unittest

from standalone.string_to_sum import calculate_sum_of_numbers


class TestStringToSum(unittest.TestCase):
    def test_empty_and_no_numbers(self):
        self.assertEqual(calculate_sum_of_numbers(""), 0)
        self.assertEqual(calculate_sum_of_numbers("abc def"), 0)

    def test_sums_multiple_numbers_in_mixed_text(self):
        self.assertEqual(calculate_sum_of_numbers("200item+36foo+100 bar"), 336)

    def test_handles_cjk_and_adjacent_tokens(self):
        self.assertEqual(calculate_sum_of_numbers("200熊猫+36easy pot+14 my chemist200"), 450)

    def test_handles_leading_zeros_and_single_number(self):
        self.assertEqual(calculate_sum_of_numbers("007 + 03"), 10)
        self.assertEqual(calculate_sum_of_numbers("42"), 42)


if __name__ == "__main__":
    unittest.main()
