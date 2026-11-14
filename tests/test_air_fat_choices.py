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
                                 {'Body', 'Bone', 'Brain', 'Air', 'Other'}, ['Brain'], confirm)
        self.assertEqual(asked, ['body', 'bone', 'tissues', 'air'])
        self.assertEqual(run, ['body', 'tissues', 'air', 'fat'])
        self.assertEqual(skipped, ['bone'])

    def test_partial_selection_requires_body(self):
        with self.assertRaisesRegex(ValueError, 'Body'):
            plan_tasks(['air'], set(), [], lambda *args: True)
        self.assertEqual(plan_tasks(['air'], {'Body'}, [], lambda *args: True), (['air'], []))
        self.assertEqual(plan_tasks(['bone', 'gtv'], set(), [], lambda *args: True), (['gtv', 'bone'], []))

    def test_new_outputs_do_not_prompt(self):
        self.assertEqual(plan_tasks(['body', 'fat'], set(), [], lambda *args: self.fail()), (['body', 'fat'], []))

    def test_declining_air_does_not_block_fat(self):
        self.assertEqual(plan_tasks(['air', 'fat'], {'Body', 'Air'}, [], lambda *args: False), (['fat'], ['air']))

    def test_pending_air_automatically_refills_selected_existing_fat(self):
        asked = []
        def confirm(task, names):
            asked.append(task)
            return False
        run, skipped = plan_tasks(['body', 'fat', 'air'], {'Body', 'Other'}, [], confirm)
        self.assertEqual(run, ['air', 'fat'])
        self.assertEqual(skipped, ['body'])
        self.assertEqual(asked, ['body'])

    def test_unselected_fat_is_not_scheduled_for_refill(self):
        self.assertEqual(plan_tasks(['air'], {'Body', 'Other'}, [], lambda *args: True), (['air'], []))

    def test_no_pending_earlier_stage_keeps_existing_fat_update_choice(self):
        self.assertEqual(plan_tasks(['body','fat'], {'Body','Other'}, [], lambda *args: False), ([], ['body','fat']))

    def test_actual_dispatch_only_changes_requested_groups(self):
        source = (Path(__file__).resolve().parents[1] / 'solidbody_pipeline/pipeline.py').read_text()
        block = source.split('        # Execute the confirmed task plan', 1)[1]
        block = block[block.index('\n'):].split('        # Prepare the finished scene', 1)[0]
        for selected, expected in ((['air'], ['Air']), (['fat'], ['Other']), (['bone'], ['Inference']),
                                   (['tissues'], ['Inference']), (['bone','tissues','air','fat'], ['Inference','Air','Other'])):
            with self.subTest(selected=selected):
                calls, removed, asked = [], [], []
                seg = SimpleNamespace(GetSegmentIdBySegmentName=lambda name: name, RemoveSegment=removed.append)
                namespace = dict(run_tasks=selected.copy(), planned_run_tasks=selected.copy(), skipped_tasks=[],
                    tissue_names=['Brain','Eyes'], rollback_node=None, stopped_before=None,
                    protected_names=set(), existing_names_for_plan=set(),
                    task_outputs={'body': {'Body', 'Support'}, 'gtv': {'GTV'}, 'bone': {'Bone'},
                                  'tissues': {'Brain', 'Eyes'}, 'air': {'Air'}, 'fat': {'Other'}},
                    partition_verified=False, without_body=False, updateProgress=lambda *args, **kwargs: None,
                    segmentation=SimpleNamespace(GetSegmentation=lambda: seg, SetAttribute=lambda *args: None,
                                                 CreateClosedSurfaceRepresentation=lambda: None),
                    extraction_state={'failed':False, 'air_skipped':False, 'fat_skipped':False},
                    json=__import__('json'),
                    add_totalsegmentator_labels=lambda: calls.append('Inference'),
                    create_internal_air=lambda: calls.append('Air'), fill_remaining_as_fat=lambda: calls.append('Other'),
                    enforce_voxel_ownership=lambda **kwargs: None,
                    confirm_checkpoint=lambda task, *args: asked.append(task) or True,
                    stop_remaining_tasks=lambda task, **kwargs: calls.append('Stopped ' + task))
                exec(compile(textwrap.dedent(block), '<actual dispatch>', 'exec'), namespace)
                self.assertEqual(calls, expected)
                self.assertEqual(asked, [task for task in ('air', 'fat') if task in selected])
                self.assertEqual('Bone' in removed, 'bone' in selected)
                self.assertEqual('Brain' in removed, 'tissues' in selected)

        selected = ['bone', 'air', 'fat']
        calls, asked = [], []
        run_tasks = selected.copy()
        seg = SimpleNamespace(GetSegmentIdBySegmentName=lambda name: name, RemoveSegment=lambda name: None)
        def stop_remaining(task, **kwargs):
            run_tasks[:] = run_tasks[:run_tasks.index(task)]
        namespace = dict(run_tasks=run_tasks, planned_run_tasks=selected.copy(), skipped_tasks=[],
            tissue_names=['Brain','Eyes'], rollback_node=None, stopped_before='air',
            protected_names=set(), existing_names_for_plan=set(),
            task_outputs={'body': {'Body', 'Support'}, 'gtv': {'GTV'}, 'bone': {'Bone'},
                          'tissues': {'Brain', 'Eyes'}, 'air': {'Air'}, 'fat': {'Other'}},
            partition_verified=False, without_body=False, updateProgress=lambda *args, **kwargs: None,
            segmentation=SimpleNamespace(GetSegmentation=lambda: seg, SetAttribute=lambda *args: None,
                                         CreateClosedSurfaceRepresentation=lambda: None),
            extraction_state={'failed':False, 'air_skipped':False, 'fat_skipped':False},
            json=__import__('json'), add_totalsegmentator_labels=lambda: calls.append('Inference'),
            create_internal_air=lambda: calls.append('Air'), fill_remaining_as_fat=lambda: calls.append('Other'),
            enforce_voxel_ownership=lambda **kwargs: None,
            confirm_checkpoint=lambda task, *args: asked.append(task) or False,
            stop_remaining_tasks=stop_remaining, restore_deferred_outputs=lambda remaining: None)
        exec(compile(textwrap.dedent(block), '<stop dispatch>', 'exec'), namespace)
        self.assertEqual(calls, ['Inference'])
        self.assertEqual(asked, ['air'])
        self.assertEqual(run_tasks, ['bone'])

    def test_invalid_selection(self):
        for selected in ([], ['unknown']):
            with self.assertRaises(ValueError):
                plan_tasks(selected, {'Body'}, [], lambda *args: True)
