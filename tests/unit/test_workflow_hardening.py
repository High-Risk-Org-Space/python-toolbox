import unittest
import json
import os
import tempfile
from core.workflow import Workflow, WorkflowError

class TestWorkflowHardening(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()

    def tearDown(self):
        for f in os.listdir(self.test_dir):
            os.remove(os.path.join(self.test_dir, f))
        os.rmdir(self.test_dir)

    def test_load_missing_file(self):
        path = os.path.join(self.test_dir, "missing.json")
        with self.assertRaises(WorkflowError) as cm:
            Workflow.load(path)
        self.assertIn("Workflow file not found", str(cm.exception))

    def test_load_invalid_json(self):
        path = os.path.join(self.test_dir, "invalid.json")
        with open(path, 'w') as f:
            f.write("{ invalid json }")

        with self.assertRaises(WorkflowError) as cm:
            Workflow.load(path)
        self.assertIn("Invalid JSON format", str(cm.exception))

    def test_load_invalid_structure_not_dict(self):
        path = os.path.join(self.test_dir, "list.json")
        with open(path, 'w') as f:
            json.dump([1, 2, 3], f)

        with self.assertRaises(WorkflowError) as cm:
            Workflow.load(path)
        self.assertIn("expected a dictionary", str(cm.exception))

    def test_load_missing_keys(self):
        path = os.path.join(self.test_dir, "missing_keys.json")
        with open(path, 'w') as f:
            json.dump({"name": "Test"}, f) # Missing 'steps'

        with self.assertRaises(WorkflowError) as cm:
            Workflow.load(path)
        self.assertIn("missing 'name' or 'steps' keys", str(cm.exception))

    def test_load_invalid_steps_type(self):
        path = os.path.join(self.test_dir, "invalid_steps.json")
        with open(path, 'w') as f:
            json.dump({"name": "Test", "steps": "not a list"}, f)

        with self.assertRaises(WorkflowError) as cm:
            Workflow.load(path)
        self.assertIn("'steps' must be a list", str(cm.exception))

    def test_save_error(self):
        # We can simulate an IOError by trying to save to a directory that doesn't exist
        path = os.path.join(self.test_dir, "non_existent_subdir", "workflow.json")
        workflow = Workflow("Test")
        with self.assertRaises(WorkflowError) as cm:
            workflow.save(path)
        self.assertIn("Failed to save workflow", str(cm.exception))

    def test_save_and_load_output_dir(self):
        path = os.path.join(self.test_dir, "workflow_with_output.json")
        workflow = Workflow("ExportTest", output_dir="/tmp/out")
        workflow.save(path)

        loaded = Workflow.load(path)
        self.assertEqual(loaded.name, "ExportTest")
        self.assertEqual(loaded.output_dir, "/tmp/out")

    def test_load_invalid_output_dir_type(self):
        path = os.path.join(self.test_dir, "invalid_output_dir.json")
        with open(path, 'w') as f:
            json.dump({"name": "Test", "steps": [], "output_dir": 123}, f)

        with self.assertRaises(WorkflowError) as cm:
            Workflow.load(path)
        self.assertIn("'output_dir' must be a string", str(cm.exception))

if __name__ == '__main__':
    unittest.main()
