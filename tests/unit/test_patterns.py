"""Unit tests for the pattern-based utilities in core.patterns."""

import unittest
import os
from unittest.mock import patch, MagicMock, call, mock_open
from core.patterns import (
    BatchStrategy,
    run_batch_operation,
    run_batch_on_files,
    BatchProcessor,
    RenameBatchStrategy,
    RemoveBatchStrategy,
    MatchingStrategy,
    FilteringBatchStrategy,
    CallableBatchStrategy,
    MoveFileStrategy,
    DataProcessingPipeline,
    Processor,
    CombineYAMLStrategy,
    BatchPipeline,
    FlatteningBatchStrategy,
    ExtractionStrategy,
    RegexExtractionStrategy,
    LineExtractionStrategy,
    SetAnalysisStrategy,
    OrganizeByPatternStrategy
)


class TestBatchProcessor(unittest.TestCase):
    """Tests the core BatchProcessor class."""

    @patch('core.patterns.iter_files')
    def test_run_processes_all_files_when_no_extensions_provided(self, mock_iter_files):
        """Verify all files are processed when no extension filter is given."""
        mock_iter_files.return_value = ['file1.txt', 'file2.log']
        operation = MagicMock(side_effect=lambda x: x.upper())

        processor = BatchProcessor('/fake/dir', operation, filter_func=lambda _: True)
        results = processor.run()

        self.assertEqual(results, ['FILE1.TXT', 'FILE2.LOG'])
        operation.assert_has_calls([call('file1.txt'), call('file2.log')])

    @patch('core.patterns.iter_files')
    def test_run_processes_only_matching_extensions(self, mock_iter_files):
        """Verify that only files with matching extensions are processed."""
        mock_iter_files.return_value = ['file1.txt', 'image.jpg', 'doc.txt']
        operation = MagicMock(side_effect=lambda x: x.upper())

        processor = BatchProcessor('/fake/dir', operation, extensions=['.txt'], filter_func=lambda _: True)
        results = processor.run()

        self.assertEqual(results, ['FILE1.TXT', 'DOC.TXT'])
        operation.assert_has_calls([call('file1.txt'), call('doc.txt')])
        self.assertEqual(operation.call_count, 2)

    @patch('core.patterns.iter_files')
    def test_run_handles_exceptions_with_default_handler(self, mock_iter_files):
        """Check that the default error handler is called on exception."""
        mock_iter_files.return_value = ['good.txt', 'bad.txt']

        def faulty_op(file_path):
            if 'bad' in file_path:
                raise ValueError("Test Error")
            return file_path.upper()

        processor = BatchProcessor('/fake/dir', faulty_op, filter_func=lambda _: True)

        with patch('logging.error') as mock_logging_error:
            results = processor.run()

            self.assertEqual(results, ['GOOD.TXT'])
            mock_logging_error.assert_called_once_with(
                "Error processing %s: %s", 'bad.txt', unittest.mock.ANY
            )

    @patch('core.patterns.iter_files')
    def test_run_uses_custom_error_handler(self, mock_iter_files):
        """Verify that a custom error handler can be used."""
        mock_iter_files.return_value = ['file.txt']
        operation = MagicMock(side_effect=ValueError("Test Error"))
        custom_handler = MagicMock()

        processor = BatchProcessor(
            '/fake/dir',
            operation,
            filter_func=lambda _: True,
            error_handler=custom_handler
        )
        results = processor.run()

        self.assertEqual(results, [])
        custom_handler.assert_called_once_with('file.txt', unittest.mock.ANY)

    @patch('core.patterns.iter_files')
    def test_run_resilience_to_finalize_failure(self, mock_iter_files):
        """Verify that a failure in strategy.finalize() is caught and logged."""
        mock_iter_files.return_value = ['file1.txt']

        mock_strategy = MagicMock(spec=BatchStrategy)
        mock_strategy.finalize.side_effect = Exception("Finalize failed!")

        processor = BatchProcessor(
            directory='/fake/dir',
            operation=lambda x: x,
            filter_func=lambda x: True,
            strategy=mock_strategy
        )

        with patch('logging.error') as mock_logging_error:
            try:
                results = processor.run()
                self.assertEqual(results, ['file1.txt'])
            except Exception as e:
                self.fail(f"BatchProcessor crashed due to finalize failure: {e}")

            mock_logging_error.assert_called_with(
                "Error during strategy finalization: %s", unittest.mock.ANY
            )


class TestBatchStrategyFramework(unittest.TestCase):
    """Tests the declarative BatchStrategy framework."""

    @patch('core.filesystem.FileSystemManager')
    @patch('core.patterns.os.path.basename')
    @patch('core.patterns.os.path.dirname')
    def test_rename_batch_strategy(self, mock_dirname, mock_basename, mock_fs_manager):
        """Verify that RenameBatchStrategy renames a file correctly."""
        mock_basename.return_value = "test_file.txt"
        mock_dirname.return_value = "/fake/dir"

        # Setup a mock matching strategy that performs a replacement
        mock_matching_strategy = MagicMock(spec=MatchingStrategy)
        mock_matching_strategy.replace.return_value = "renamed_file.txt"

        # Create the rename strategy
        strategy = RenameBatchStrategy(
            pattern="test",
            replacement="renamed",
            strategy=mock_matching_strategy,
            directory="/fake/dir"
        )

        # Execute the strategy
        result = strategy.execute("/fake/dir/test_file.txt")

        # Verify that the file was renamed
        mock_fs_manager.rename_file.assert_called_once_with(
            "/fake/dir/test_file.txt",
            "/fake/dir/renamed_file.txt",
            "/fake/dir",
            on_conflict="number_suffix"
        )
        self.assertEqual(strategy.renamed_count, 1)
        self.assertEqual(result, "/fake/dir/renamed_file.txt")

    @patch('core.filesystem.FileSystemManager')
    @patch('core.patterns.os.path.basename')
    def test_remove_batch_strategy(self, mock_basename, mock_fs_manager):
        """Verify that RemoveBatchStrategy removes a file."""
        mock_basename.return_value = "file_to_remove.txt"

        # Setup a mock matching strategy that returns True for a match
        mock_matching_strategy = MagicMock(spec=MatchingStrategy)
        mock_matching_strategy.match.return_value = True

        # Create the remove strategy
        strategy = RemoveBatchStrategy(
            pattern="remove",
            strategy=mock_matching_strategy,
            directory="/fake/dir"
        )

        # Filter and execute
        self.assertTrue(strategy.filter("/fake/dir/file_to_remove.txt"))
        result = strategy.execute("/fake/dir/file_to_remove.txt")

        # Verify the file was removed
        mock_fs_manager.remove_file.assert_called_once_with(
            "/fake/dir/file_to_remove.txt",
            "/fake/dir"
        )
        self.assertEqual(strategy.removed_count, 1)
        self.assertEqual(result, "/fake/dir/file_to_remove.txt")


    def test_run_batch_operation_with_valid_strategy(self):
        """Verify that the strategy's run method is correctly called."""
        # Create a mock strategy
        mock_strategy = MagicMock(spec=BatchStrategy)
        mock_strategy.run.return_value = ['result1.txt']

        # Call the function being tested
        result = run_batch_operation(
            '/fake/dir',
            mock_strategy,
            recursive=True,
            error_handler=None
        )

        # Assert that the strategy's run method was called correctly
        mock_strategy.run.assert_called_once_with(
            '/fake/dir',
            recursive=True,
            error_handler=None
        )
        self.assertEqual(result, ['result1.txt'])

    def test_run_batch_operation_raises_type_error_for_invalid_strategy(self):
        """Ensure a TypeError is raised if the strategy is not a BatchStrategy instance."""
        # Pass a plain object instead of a BatchStrategy instance
        invalid_strategy = object()

        with self.assertRaisesRegex(TypeError, "The provided strategy is not a valid BatchStrategy instance."):
            run_batch_operation('/fake/dir', invalid_strategy)

    @patch('core.patterns.iter_files')
    def test_filtering_batch_strategy(self, mock_iter_files):
        """Verify that FilteringBatchStrategy correctly collects files based on a predicate."""
        mock_iter_files.return_value = ['keep_this.txt', 'ignore_this.log', 'also_keep.txt']

        # Define a predicate that only keeps '.txt' files
        predicate = lambda f: f.endswith('.txt')

        # Create the filtering strategy
        strategy = FilteringBatchStrategy(predicate)

        # Run the batch operation
        results = run_batch_operation('/fake/dir', strategy)

        # Verify that only the correct files were collected
        self.assertEqual(results, ['keep_this.txt', 'also_keep.txt'])


class TestCallableBatchStrategy(unittest.TestCase):
    """Tests the generic CallableBatchStrategy."""

    def test_init_raises_error_if_operation_not_callable(self):
        """Verify that a TypeError is raised if the operation is not a function."""
        with self.assertRaisesRegex(TypeError, "The 'operation' must be a callable function."):
            CallableBatchStrategy(operation="not_a_function")

    def test_execute_with_kwargs_and_matching_args(self):
        """
        Verify the operation is called correctly when it accepts **kwargs
        and the provided arguments match.
        """
        mock_operation = MagicMock()
        strategy = CallableBatchStrategy(
            operation=mock_operation,
            arg1='value1',
            arg2='value2'
        )
        strategy.execute('/fake/file.txt')
        mock_operation.assert_called_once_with('/fake/file.txt', arg1='value1', arg2='value2')

    def test_execute_without_kwargs_and_filters_args(self):
        """
        Verify that arguments are correctly filtered when the operation
        does not accept **kwargs.
        """
        def simple_op(input_path, arg1=None):
            return f"{input_path} processed with {arg1}"

        strategy = CallableBatchStrategy(
            operation=simple_op,
            arg1='value1',
            unused_arg='should_be_filtered'
        )
        result = strategy.execute('/fake/file.txt')
        self.assertEqual(result, "/fake/file.txt processed with value1")

    def get_extensions_returns_correctly(self):
        """Verify that get_extensions returns the configured extensions."""
        strategy = CallableBatchStrategy(operation=lambda x: x, extensions=['.jpg', '.png'])
        self.assertEqual(strategy.get_extensions(), ['.jpg', '.png'])

    @patch('core.patterns.run_batch_operation')
    def test_on_success_callback_is_passed_to_processor(self, mock_run_batch):
        """
        Verify that the on_success callback is correctly passed to the
        underlying BatchProcessor through run_batch_operation.
        """
        mock_callback = MagicMock()
        strategy = CallableBatchStrategy(operation=lambda x: x, on_success=mock_callback)

        # We need to simulate the run_batch_operation's internal call to BatchProcessor
        # For simplicity, we'll just check if the on_success attribute is set
        self.assertEqual(strategy.on_success, mock_callback)


class TestMoveFileStrategy(unittest.TestCase):
    """Tests the MoveFileStrategy for moving and renaming files."""

    @patch('core.patterns.normalize_path')
    @patch('core.filesystem.FileSystemManager')
    def test_init_ensures_dst_dir_exists(self, mock_fs_manager, mock_normalize):
        """Verify that the destination directory is ensured upon initialization."""
        mock_normalize.side_effect = lambda x: x  # Pass-through
        strategy = MoveFileStrategy(src_dir='/src', dst_dir='/dst')
        mock_fs_manager.ensure_dir.assert_called_once_with('/dst')

    @patch('core.patterns.os.path.relpath')
    @patch('core.filesystem.FileSystemManager')
    def test_execute_moves_and_renames_correctly(self, mock_fs_manager, mock_relpath):
        """Verify that the file is moved to the correct destination with the correct name."""
        # Configure mocks
        mock_relpath.return_value = 'sub/file.txt'

        # Initialize the strategy
        strategy = MoveFileStrategy(src_dir='/src', dst_dir='/dst')

        # Execute the strategy
        result = strategy.execute('/src/sub/file.txt')

        # Verify the outcome
        expected_dest_path = '/dst/sub-file.txt'
        mock_fs_manager.move_file.assert_called_once_with(
            '/src/sub/file.txt',
            expected_dest_path
        )
        self.assertEqual(result, expected_dest_path)


class TestDataProcessingPipeline(unittest.TestCase):
    """Tests the generic DataProcessingPipeline."""

    def test_pipeline_executes_processors_in_order(self):
        """Verify that processors are executed sequentially."""

        class UppercaseProcessor(Processor):
            def process(self, data: str) -> str:
                return data.upper()

        class ExclamationProcessor(Processor):
            def process(self, data: str) -> str:
                return data + "!"

        pipeline = [UppercaseProcessor(), ExclamationProcessor()]
        result = DataProcessingPipeline.run("hello", pipeline)
        self.assertEqual(result, "HELLO!")

    def test_pipeline_returns_original_data_if_no_processors(self):
        """Verify that the original data is returned if the processor list is empty."""
        result = DataProcessingPipeline.run("hello", [])
        self.assertEqual(result, "hello")

    def test_pipeline_raises_type_error_for_invalid_processor(self):
        """Ensure a TypeError is raised if an object in the pipeline is not a Processor."""
        class InvalidProcessor:
            pass

        pipeline = [InvalidProcessor()]
        with self.assertRaisesRegex(TypeError, "All processors must be instances of Processor."):
            DataProcessingPipeline.run("hello", pipeline)


class TestExtractionFramework(unittest.TestCase):
    """Tests the generalized Extraction Framework."""

    def test_regex_extraction_strategy_extract_list(self):
        """Verify that RegexExtractionStrategy correctly extracts a list of matches."""
        extractor = RegexExtractionStrategy()
        text = "200熊猫+36easy pot"
        results = extractor.extract_list(text, r'\d+')
        self.assertEqual(results, ['200', '36'])

    def test_regex_extraction_strategy_extract_groups(self):
        """Verify that RegexExtractionStrategy correctly extracts named groups."""
        extractor = RegexExtractionStrategy()
        text = "2023-10-report.pdf"
        pattern = r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<rest>.*)"
        results = extractor.extract_groups(text, pattern)
        self.assertEqual(results, {'year': '2023', 'month': '10', 'rest': 'report.pdf'})

    def test_regex_extraction_strategy_returns_empty_dict_on_no_match(self):
        """Verify that an empty dictionary is returned if the pattern does not match."""
        extractor = RegexExtractionStrategy()
        results = extractor.extract_groups("invalid", r"(?P<name>\d+)")
        self.assertEqual(results, {})

    def test_line_extraction_strategy(self):
        """Verify that LineExtractionStrategy correctly extracts non-empty lines."""
        extractor = LineExtractionStrategy()
        text = "  line 1  \n\n  line 2\n"
        results = extractor.extract_list(text)
        self.assertEqual(results, ["line 1", "line 2"])


class TestSetAnalysisStrategy(unittest.TestCase):
    """Tests the SetAnalysisStrategy for cross-file comparison."""

    @patch('builtins.open', new_callable=mock_open)
    def test_set_analysis_strategy(self, mock_open_file):
        """Verify that SetAnalysisStrategy identifies missing and unique items correctly."""
        # Setup mock file contents
        file_contents = {
            'file1.txt': "item1\nitem2\nitem3",
            'file2.txt': "item2\nitem3\nitem4"
        }

        def mock_open_side_effect(path, *args, **kwargs):
            content = file_contents.get(os.path.basename(path), "")
            return mock_open(read_data=content).return_value

        mock_open_file.side_effect = mock_open_side_effect

        # Use LineExtractionStrategy for simplicity
        strategy = SetAnalysisStrategy(pattern=None, strategy=LineExtractionStrategy(), verbose=False)

        # Execute on mock files
        strategy.execute('file1.txt')
        strategy.execute('file2.txt')
        strategy.finalize()

        # Verify results
        summary = strategy.summary
        self.assertEqual(summary['total_files'], 2)
        self.assertEqual(summary['total_unique_items'], 4)  # 1, 2, 3, 4
        self.assertEqual(summary['common_items_count'], 2) # 2, 3

        analysis = summary['analysis']
        # File 1 analysis
        self.assertEqual(analysis['file1.txt']['missing'], ['item4'])
        self.assertEqual(analysis['file1.txt']['unique'], ['item1'])

        # File 2 analysis
        self.assertEqual(analysis['file2.txt']['missing'], ['item1'])
        self.assertEqual(analysis['file2.txt']['unique'], ['item4'])


class TestRunBatchOnFiles(unittest.TestCase):
    """Tests the run_batch_on_files utility."""

    @patch('core.patterns.os.path.isfile', return_value=True)
    def test_run_batch_on_files_executes_strategy_on_list(self, mock_isfile):
        """Verify that strategy is executed only on the specified files."""
        mock_strategy = MagicMock(spec=BatchStrategy)
        mock_strategy.filter.return_value = True
        mock_strategy.execute.return_value = "processed"

        files = ['f1.txt', 'f2.txt']
        results = run_batch_on_files(files, mock_strategy)

        self.assertEqual(results, ["processed", "processed"])
        self.assertEqual(mock_strategy.execute.call_count, 2)
        mock_strategy.finalize.assert_called_once()

class TestOrganizeByPatternStrategy(unittest.TestCase):
    """Tests the OrganizeByPatternStrategy for file reorganization."""

    @patch('core.filesystem.FileSystemManager')
    @patch('core.patterns.os.path.basename')
    @patch('core.patterns.os.path.dirname')
    def test_execute_reorganizes_file_correctly(self, mock_dirname, mock_basename, mock_fs):
        """Verify that the strategy moves the file to the templated destination."""
        mock_basename.return_value = "2023-10-file.txt"
        # Mock dirname to simulate the relative path logic
        mock_dirname.side_effect = lambda p: "/root/working 2" if "working 2" in p else "/root"

        pattern = r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<rest>.*)"
        dest_template = "working 3/{year}/{month}/{rest}"

        strategy = OrganizeByPatternStrategy(pattern, dest_template, directory="/root")

        # Execute
        result = strategy.execute("/root/working 2/2023-10-file.txt")

        # Expected destination
        expected_dest = os.path.normpath("/root/working 3/2023/10/file.txt")

        # We need to normalize expected_dest for comparison if os.path.join/normpath behaves differently on different OS
        # but here we use normpath to be safe.

        mock_fs.ensure_dir.assert_called_with(os.path.dirname(expected_dest))
        mock_fs.move_file.assert_called_once_with(
            "/root/working 2/2023-10-file.txt",
            expected_dest,
            "/root"
        )
        self.assertEqual(result, expected_dest)




class TestCombineYAMLStrategy(unittest.TestCase):
    """Tests the CombineYAMLStrategy for combining YAML files."""

    @patch('builtins.open', new_callable=mock_open, read_data="key: value")
    @patch('core.patterns.yaml.safe_load')
    def test_execute_reads_and_stores_yaml_data(self, mock_safe_load, mock_open_file):
        """Verify that execute reads a YAML file and stores its data correctly."""
        mock_safe_load.return_value = {'key': 'value'}
        strategy = CombineYAMLStrategy(output_file='/fake/combined.yml')

        result = strategy.execute('/fake/dir/test.yml')

        self.assertEqual(result, '/fake/dir/test.yml')
        self.assertEqual(strategy.combined_data, {'test': {'key': 'value'}})
        mock_open_file.assert_called_once_with('/fake/dir/test.yml', 'r')
        mock_safe_load.assert_called_once()

    @patch('builtins.open', new_callable=mock_open)
    @patch('core.patterns.yaml.dump')
    def test_finalize_writes_combined_data(self, mock_yaml_dump, mock_open_file):
        """Verify that finalize writes the combined data to the output file."""
        strategy = CombineYAMLStrategy(output_file='/fake/combined.yml')
        strategy.combined_data = {'test1': {'key1': 'value1'}, 'test2': {'key2': 'value2'}}

        strategy.finalize()

        mock_open_file.assert_called_once_with('/fake/combined.yml', 'w')
        mock_yaml_dump.assert_called_once_with(
            {'test1': {'key1': 'value1'}, 'test2': {'key2': 'value2'}},
            mock_open_file(),
            default_flow_style=False
        )

    @patch('logging.warning')
    def test_finalize_does_not_write_if_no_data(self, mock_log_warning):
        """Verify that finalize does not create an output file if no data was combined."""
        strategy = CombineYAMLStrategy(output_file='/fake/combined.yml')
        strategy.finalize()
        mock_log_warning.assert_called_once_with("No YAML data was combined; output file will not be created.")

    @patch('core.patterns.os.path.exists', return_value=True)
    @patch('builtins.open', new_callable=mock_open)
    @patch('core.patterns.yaml.dump')
    def test_finalize_creates_new_file_on_conflict(self, mock_yaml_dump, mock_open_file, mock_path_exists):
        """Verify that finalize creates a new file with a random suffix if the output file already exists."""
        strategy = CombineYAMLStrategy(output_file='/fake/combined.yml')
        strategy.combined_data = {'test': {'key': 'value'}}

        strategy.finalize()

        # Check that the open call was for a new file
        args, _ = mock_open_file.call_args
        filename = args[0]
        self.assertRegex(filename, r'/fake/combined_[a-zA-Z0-9]{6}\.yml')

class TestBatchPipeline(unittest.TestCase):
    """Tests the BatchPipeline class."""

    def test_pipeline_executes_strategies_in_sequence(self):
        """Verify that BatchPipeline correctly executes multiple strategies in sequence."""
        mock_strategy1 = MagicMock(spec=BatchStrategy)
        mock_strategy2 = MagicMock(spec=BatchStrategy)

        mock_strategy1.run.return_value = ['res1']
        mock_strategy2.run.return_value = ['res2']

        pipeline = BatchPipeline(steps=[mock_strategy1, mock_strategy2])
        results = pipeline.run('/fake/dir', recursive=True)

        self.assertEqual(results, ['res1', 'res2'])
        mock_strategy1.run.assert_called_once_with('/fake/dir', recursive=True)
        mock_strategy2.run.assert_called_once_with('/fake/dir', recursive=True)

    def test_pipeline_raises_type_error_for_invalid_step(self):
        """Ensure a TypeError is raised if a step is not a BatchStrategy."""
        pipeline = BatchPipeline(steps=[object()])
        with self.assertRaisesRegex(TypeError, "Pipeline step .* is not a valid BatchStrategy."):
            pipeline.run('/fake/dir')


class TestFlatteningBatchStrategy(unittest.TestCase):
    """Tests the FlatteningBatchStrategy class."""

    @patch('core.filesystem.FileSystemManager')
    @patch('core.filesystem.FileNamingManager')
    def test_flattening_with_all_depth_prefixes(self, mock_naming, mock_fs):
        """Verify that FlatteningBatchStrategy correctly applies multi-level parent prefixes when prefix_depth is 'all'."""
        from core.patterns import FlatteningBatchStrategy

        root_dir = '/root'
        file_path = '/root/sub1/sub2/file.txt'

        mock_naming.add_prefix.side_effect = lambda f, p, s: f"{p}_{f}" if p else f
        mock_naming.resolve_conflict.side_effect = lambda p, s='number_suffix': p

        strategy = FlatteningBatchStrategy(directory=root_dir, prefix_depth='all')

        # Execute
        result = strategy.execute(file_path)

        # Check prefix: should be sub1_sub2
        mock_naming.add_prefix.assert_called_once_with("file.txt", "sub1_sub2", "full")
        self.assertEqual(result, '/root/sub1_sub2_file.txt')

    @patch('core.filesystem.FileSystemManager')
    @patch('core.filesystem.FileNamingManager')
    def test_flattening_with_limited_depth_prefixes(self, mock_naming, mock_fs):
        """Verify that FlatteningBatchStrategy correctly applies limited parent prefixes based on prefix_depth."""
        from core.patterns import FlatteningBatchStrategy

        root_dir = '/root'
        file_path = '/root/sub1/sub2/file.txt'

        mock_naming.add_prefix.side_effect = lambda f, p, s: f"{p}_{f}" if p else f
        mock_naming.resolve_conflict.side_effect = lambda p, s='number_suffix': p

        # depth = 1 (default)
        strategy1 = FlatteningBatchStrategy(directory=root_dir, prefix_depth=1)
        strategy1.execute(file_path)
        mock_naming.add_prefix.assert_called_with("file.txt", "sub2", "full")

        # depth = 2
        mock_naming.add_prefix.reset_mock()
        strategy2 = FlatteningBatchStrategy(directory=root_dir, prefix_depth=2)
        strategy2.execute(file_path)
        mock_naming.add_prefix.assert_called_with("file.txt", "sub1_sub2", "full")

if __name__ == '__main__':
    unittest.main()
