"""Selected task planning and actual dispatch without running inference."""
from pathlib import Path
from types import SimpleNamespace
import textwrap
import unittest
from solidbody_pipeline.task_selection import plan_tasks


class TaskSelectionTests(unittest.TestCase):
    def test_fixed_order_and_individual_confirmations(self):
        asked = []
        def confirm(task, names):
            asked.append(task)
            return task != 'bone'
        run, skipped = plan_tasks(['fat', 'air', 'tissues', 'bone', 'body'],
                                 {'Body', 'Bone', 'Brain', 'Air', 'Fat'}, ['Brain'], confirm)
        self.assertEqual(asked, ['body', 'bone', 'tissues', 'air', 'fat'])
        self.assertEqual(run, ['body', 'tissues', 'air', 'fat'])
        self.assertEqual(skipped, ['bone'])

    def test_partial_selection_requires_body(self):
        with self.assertRaisesRegex(ValueError, 'Body'):
            plan_tasks(['air'], set(), [], lambda *args: True)
        self.assertEqual(plan_tasks(['air'], {'Body'}, [], lambda *args: True), (['air'], []))

    def test_new_outputs_do_not_prompt(self):
        self.assertEqual(plan_tasks(['body', 'fat'], set(), [], lambda *args: self.fail()), (['body', 'fat'], []))

    def test_declining_air_does_not_block_fat(self):
        self.assertEqual(plan_tasks(['air', 'fat'], {'Body', 'Air'}, [], lambda *args: False), (['fat'], ['air']))

    def test_actual_dispatch_only_changes_requested_groups(self):
        source = (Path(__file__).resolve().parents[1] / 'solidbody_pipeline/pipeline.py').read_text()
        block = source.split('        # Execute the confirmed task plan', 1)[1]
        block = block[block.index('\n'):].split('        # Prepare the finished scene', 1)[0]
        for selected, expected in ((['air'], ['Air']), (['fat'], ['Fat']), (['bone'], ['Inference']),
                                   (['tissues'], ['Inference']), (['bone','tissues','air','fat'], ['Inference','Air','Fat'])):
            with self.subTest(selected=selected):
                calls, removed = [], []
                seg = SimpleNamespace(GetSegmentIdBySegmentName=lambda name: name, RemoveSegment=removed.append)
                namespace = dict(run_tasks=selected, skipped_tasks=[], tissue_names=['Brain','Eyes'], rollback_node=None,
                    segmentation=SimpleNamespace(GetSegmentation=lambda: seg, SetAttribute=lambda *args: None,
                                                 CreateClosedSurfaceRepresentation=lambda: None),
                    extraction_state={'failed':False}, json=__import__('json'),
                    add_totalsegmentator_labels=lambda: calls.append('Inference'),
                    create_internal_air=lambda: calls.append('Air'), fill_remaining_as_fat=lambda: calls.append('Fat'),
                    enforce_voxel_ownership=lambda **kwargs: None)
                exec(compile(textwrap.dedent(block), '<actual dispatch>', 'exec'), namespace)
                self.assertEqual(calls, expected)
                self.assertEqual('Bone' in removed, 'bone' in selected)
                self.assertEqual('Brain' in removed, 'tissues' in selected)

    def test_invalid_selection(self):
        for selected in ([], ['unknown']):
            with self.assertRaises(ValueError):
                plan_tasks(selected, {'Body'}, [], lambda *args: True)
