import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from api.dataset_export import (DATASET_CLASSES, commit_dataset_files, dataset_paths,
                                export_dataset, inspect_dataset, normalize_patient_id,
                                suggest_patient_id, suggest_patient_number)


class DatasetExportTests(unittest.TestCase):
    def setUp(self):
        try:
            import nibabel as nib
            import numpy as np
        except ImportError:
            self.skipTest("Run with PythonSlicer for nibabel and NumPy")
        self.nib, self.np = nib, np
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "HeadNeck_Research"
        self.volume = SimpleNamespace(GetImageData=lambda: object(), GetParentTransformNode=lambda: None, GetID=lambda: "ct")
        self.names = list(DATASET_CLASSES)
        segments = SimpleNamespace(GetNumberOfSegments=lambda: len(self.names),
            GetNthSegment=lambda i: SimpleNamespace(GetName=lambda: self.names[i]),
            GetSegmentIdBySegmentName=lambda name: name if name in self.names else "")
        self.segmentation = SimpleNamespace(GetSegmentation=lambda: segments,
            GetParentTransformNode=lambda: None, GetAttribute=lambda name: "ct" if name == "SolidBody.InputVolumeID" else None)
        self.hidden = set()
        self.segmentation.GetDisplayNode = lambda: SimpleNamespace(GetSegmentVisibility=lambda name: name not in self.hidden)
        def save_ct(node, path):
            nib.save(nib.Nifti1Image(np.arange(64, dtype=np.int16).reshape(4, 4, 4), np.diag([1., 2., 3., 1.])), path)
            return True
        def save_scene(path):
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("scene/scene.mrml", "<MRML/>")
            return True
        def mask(node, name, volume):
            result = np.zeros((4, 4, 4), dtype=np.uint8)
            result.flat[self.names.index(name)] = 1
            return result
        self.slicer = SimpleNamespace(util=SimpleNamespace(saveNode=save_ct, saveScene=save_scene,
            arrayFromSegmentBinaryLabelmap=mask))
        self.mock_slicer = patch.dict("sys.modules", {"slicer": self.slicer})
        self.mock_slicer.start()
        self.addCleanup(self.mock_slicer.stop)

    def test_source_patient_id_preserves_mixed_and_numeric_values(self):
        self.assertEqual(normalize_patient_id("2603826", preserve_numeric=True), "HN_2603826")
        self.assertEqual(normalize_patient_id("A16E693", preserve_numeric=True), "HN_A16E693")
        self.assertEqual(normalize_patient_id("HN_001", preserve_numeric=True), "HN_001")
        self.assertEqual(normalize_patient_id("001"), "HN_001")

    def test_source_patient_id_is_suggested_from_metadata_before_filename(self):
        class Node:
            def GetAttribute(self, name):
                return "2603826" if name == "DICOM.PatientID" else None
            def GetStorageNode(self):
                return None
        self.assertEqual(suggest_patient_id(Node()), "2603826")

    def export(self, patient="HN_001", **kwargs):
        return export_dataset(self.root, patient, self.volume, self.segmentation, **kwargs)

    def test_neck_structures_have_distinct_training_ids(self):
        result = self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        ids = json.loads((dataset / "dataset.json").read_text())["labels"]
        image = self.nib.load(paths[1]).get_fdata().transpose(2, 1, 0)
        for name, expected in (("Thyroid", 14), ("CricoidCartilage", 17),
                               ("ThyroidCartilage", 22), ("Hyoid", 23),
                               ("Air", 1), ("Trachea", 24), ("Oesophagus", 25),
                               ("InternalCarotid_L", 26), ("InternalCarotid_R", 27), ("Brainstem", 28)):
            self.assertEqual(ids[name], expected)
            self.assertIn(name, result["included_segments"])
            self.assertEqual(image.flat[self.names.index(name)], expected)

    def test_manual_segments_empty_then_painted(self):
        from api.dataset_export import MANUAL_CLASSES
        from solidbody_pipeline.config import MANUAL_LABELS
        self.assertEqual(MANUAL_CLASSES, MANUAL_LABELS)
        self.names.extend(MANUAL_CLASSES)
        original = self.slicer.util.arrayFromSegmentBinaryLabelmap
        def empty_manual(node, name, volume):
            mask = original(node, name, volume)
            if name in MANUAL_CLASSES:
                mask.fill(0)
            return mask

        with patch.object(self.slicer.util, "arrayFromSegmentBinaryLabelmap", empty_manual):
            result = self.export()
            self.assertFalse(set(MANUAL_CLASSES).intersection(result["included_segments"]))
        _, dataset, _ = dataset_paths(self.root, "HN_001")
        metadata = dataset / "dataset.json"
        before = metadata.read_bytes()
        self.assertNotIn("Cochlea_L", json.loads(before)["labels"])
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_002")
        self.assertEqual(metadata.read_bytes(), before)

        self.root = self.root.parent / "Manual"
        self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        ids = json.loads((dataset / "dataset.json").read_text())["labels"]
        image = self.nib.load(paths[1]).get_fdata().transpose(2, 1, 0)
        for value, name in enumerate(MANUAL_CLASSES, 29):
            self.assertEqual(ids[name], value)
            self.assertEqual(image.flat[self.names.index(name)], value)
        self.names.remove("Brainstem")
        self.export("HN_002")
        self.root = self.root.parent / "ManualWithoutBrainstem"
        self.export()
        self.export("HN_002")

    def test_brainstem_preserves_prior_dataset(self):
        self.names.remove("Brainstem")
        self.export()
        self.export("HN_002")
        _, dataset, _ = dataset_paths(self.root, "HN_001")
        metadata = dataset / "dataset.json"
        before = metadata.read_bytes()
        labels = json.loads(before)["labels"]
        self.assertEqual(labels["Brain"], 6)
        self.assertEqual(labels["InternalCarotid_R"], 27)
        self.assertNotIn("Brainstem", labels)
        self.names.append("Brainstem")
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_003")
        self.assertEqual(metadata.read_bytes(), before)

    def test_carotid_export_preserves_prior_dataset(self):
        self.names.remove("Brainstem")
        self.names.remove("InternalCarotid_L")
        with self.assertRaisesRegex(ValueError, "Both internal carotid"):
            self.export()
        self.names.remove("InternalCarotid_R")
        self.export()
        self.export("HN_002")
        _, dataset, _ = dataset_paths(self.root, "HN_001")
        metadata = dataset / "dataset.json"
        before = metadata.read_bytes()
        labels = json.loads(before)["labels"]
        self.assertEqual(labels["Oesophagus"], 25)
        self.assertNotIn("InternalCarotid_L", labels)
        self.names.extend(["InternalCarotid_L", "InternalCarotid_R"])
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_003")
        self.assertEqual(metadata.read_bytes(), before)

    def test_oesophagus_requires_split_air_mapping(self):
        self.names.remove("Trachea")
        with self.assertRaisesRegex(ValueError, "Air [+] Trachea"):
            self.export()

    def test_oesophagus_keeps_the_existing_24_ids(self):
        self.names.remove("Brainstem")
        self.names.remove("InternalCarotid_L")
        self.names.remove("InternalCarotid_R")
        self.names.remove("Oesophagus")
        self.export()
        self.export("HN_002")
        _, dataset, _ = dataset_paths(self.root, "HN_001")
        metadata = dataset / "dataset.json"
        before = metadata.read_bytes()
        labels = json.loads(before)["labels"]
        self.assertEqual(labels["Trachea"], 24)
        self.assertNotIn("Oesophagus", labels)
        self.names.append("Oesophagus")
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_003")
        self.assertEqual(metadata.read_bytes(), before)
        self.root = self.root.parent / "WithOesophagus"
        self.export()
        self.names.remove("Oesophagus")
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_002")

    def test_combined_air_and_split_datasets_cannot_mix(self):
        self.names.remove("Brainstem")
        self.names.remove("InternalCarotid_L")
        self.names.remove("InternalCarotid_R")
        self.names.remove("Oesophagus")
        self.names.remove("Trachea")
        self.export()
        self.export("HN_002")
        _, dataset, _ = dataset_paths(self.root, "HN_001")
        self.assertNotIn("Trachea", json.loads((dataset / "dataset.json").read_text())["labels"])
        self.names.append("Trachea")
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_003")
        self.root = self.root.parent / "Split"
        self.export()
        self.names.remove("Trachea")
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_002")

    def test_preserve_prior_dataset_without_dropping_new_labels(self):
        self.names.remove("Brainstem")
        self.names.remove("InternalCarotid_L")
        self.names.remove("InternalCarotid_R")
        self.names.remove("Oesophagus")
        self.names.remove("ThyroidCartilage")
        self.names.remove("Hyoid")
        self.names.remove("Trachea")
        self.export()
        _, dataset, _ = dataset_paths(self.root, "HN_001")
        path = dataset / "dataset.json"
        metadata = json.loads(path.read_text())
        for name in ("ThyroidCartilage", "Hyoid"):
            del metadata["labels"][name]
        path.write_text(json.dumps(metadata))
        self.export("HN_002")
        self.assertEqual(json.loads(path.read_text())["labels"], metadata["labels"])
        before = path.read_bytes()
        self.names.append("Hyoid")
        with self.assertRaisesRegex(ValueError, "new dataset folder"):
            self.export("HN_003")
        self.assertEqual(path.read_bytes(), before)

    def test_new_add_update_reuses_mapping_and_preserves_other_patient(self):
        self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        before = {path: path.read_bytes() for path in paths}
        metadata_path = dataset / "dataset.json"
        metadata = json.loads(metadata_path.read_text())
        a, b = DATASET_CLASSES[:2]
        metadata["labels"][a], metadata["labels"][b] = metadata["labels"][b], metadata["labels"][a]
        metadata["description"] = "preserve me"
        metadata_path.write_text(json.dumps(metadata))
        self.export("HN_002")
        self.export("HN_002", update=True)
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
        after = json.loads(metadata_path.read_text())
        self.assertEqual(after["labels"], metadata["labels"])
        self.assertEqual(after["description"], "preserve me")
        self.assertEqual(after["numTraining"], 2)
        _, _, second = dataset_paths(self.root, "HN_002")
        labels = self.nib.load(str(second[1])).get_fdata().transpose(2, 1, 0)
        self.assertEqual(labels.flat[0], metadata["labels"][a])
        self.assertEqual(sorted(p.name for p in (dataset / "cts").iterdir()), ["HN_001_0000.nii.gz", "HN_002_0000.nii.gz"])

    def test_custom_suffix_metadata_and_updates(self):
        self.export("PATIENT_A12")
        _, dataset, paths = dataset_paths(self.root, "HN_PATIENT_A12")
        self.assertTrue(all(path.exists() for path in paths))
        record = json.loads((dataset / "dataset.json").read_text())["gen3dmodel"]["patients"]["HN_PATIENT_A12"]
        self.assertEqual(record["patientId"], "HN_PATIENT_A12")
        self.assertEqual(record["files"]["ct"], "dataset/cts/HN_PATIENT_A12_0000.nii.gz")
        self.export("PATIENT_A12", update=True)
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.export("HN_PATIENT_A12")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.export("MISSING", update=True)
        self.assertEqual(json.loads((dataset / "dataset.json").read_text())["numTraining"], 1)
        with self.assertRaisesRegex(ValueError, "ignoring case"):
            self.export("patient_a12")

    def test_source_patient_id_prevents_renamed_duplicate_or_wrong_update(self):
        source = {"patient": "DICOM123"}
        self.volume.GetAttribute = lambda key: source["patient"] if key == "DICOM.PatientID" else None
        self.export("FIRST")
        with self.assertRaisesRegex(ValueError, "already exported as HN_FIRST"):
            self.export("SECOND")
        source["patient"] = "DIFFERENT"
        with self.assertRaisesRegex(ValueError, "different DICOM PatientID"):
            self.export("FIRST", update=True)
        source["patient"] = "DICOM123"
        self.export("FIRST", update=True)
        _, dataset, _ = dataset_paths(self.root, "FIRST")
        record = json.loads((dataset / "dataset.json").read_text())["gen3dmodel"]["patients"]["HN_FIRST"]
        self.assertEqual(record["sourcePatientId"], "DICOM123")

    def test_preflight_does_not_deep_scan_and_unchanged_pairs_use_cache(self):
        self.export()
        from api import dataset_export as writer
        with patch.object(writer, "verify_pair", side_effect=AssertionError("Unexpected deep scan")):
            self.assertFalse(inspect_dataset(self.root, "HN_002", verify_existing=False)["exists"])
        state = inspect_dataset(self.root, "HN_002")
        metadata_path = state["dataset"] / "dataset.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["gen3dmodel"]["verifiedPairs"] = state["verified_pairs"]
        metadata_path.write_text(json.dumps(metadata))
        with patch.object(writer, "verify_pair", wraps=writer.verify_pair) as verify:
            self.export("HN_002")
        calls = [call.args[0].name for call in verify.call_args_list]
        self.assertNotIn("HN_001_0000.nii.gz", calls)
        self.assertIn("HN_002_0000.nii.gz", calls)
        with patch.object(writer, "verify_pair", wraps=writer.verify_pair) as verify:
            inspect_dataset(self.root, "HN_003", force_verify=True)
        self.assertEqual(verify.call_count, 2)

    def test_changed_cached_files_are_revalidated(self):
        self.export()
        state = inspect_dataset(self.root, "HN_002")
        metadata_path = state["dataset"] / "dataset.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["gen3dmodel"]["verifiedPairs"] = state["verified_pairs"]
        metadata_path.write_text(json.dumps(metadata))
        _, _, paths = dataset_paths(self.root, "HN_001")
        self.nib.save(self.nib.Nifti1Image(self.np.full((4, 4, 4), 99, dtype=self.np.uint16), self.np.diag([1., 2., 3., 1.])), str(paths[1]))
        with self.assertRaisesRegex(ValueError, "Unknown class IDs"):
            self.export("HN_002")

    def test_support_is_reference_only_even_if_visible(self):
        self.names.append("Support")
        result = self.export()
        self.assertNotIn("Support", result["included_segments"])
        self.assertIn("Support", result["excluded_segments"])
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        labels = self.nib.load(str(paths[1])).get_fdata().transpose(2, 1, 0)
        self.assertEqual(labels.flat[len(DATASET_CLASSES)], 0)
        self.assertNotIn("Support", json.loads((dataset / "dataset.json").read_text())["labels"])

    def test_existing_requires_explicit_update(self):
        self.export()
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.export()
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.export("HN_003", update=True)

    def test_number_suggestion_fills_gaps_and_reserves_incomplete_cases(self):
        self.assertEqual(suggest_patient_number(self.root), 1)
        self.export("1")
        self.assertEqual(suggest_patient_number(self.root), 2)
        self.export("3")
        self.assertEqual(suggest_patient_number(self.root), 2)
        (self.root / "Scenes" / "HN_002.mrb").write_bytes(b"incomplete")
        self.assertEqual(suggest_patient_number(self.root), 4)

    def test_only_visible_segments_have_label_voxels_and_ids_stay_fixed(self):
        self.hidden = {"Skull", "Brain", "Oesophagus"}
        self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        image = self.nib.load(str(paths[1])).get_fdata().transpose(2, 1, 0)
        metadata = json.loads((dataset / "dataset.json").read_text())
        for index, name in enumerate(DATASET_CLASSES):
            self.assertEqual(image.flat[index], 0 if name in self.hidden else metadata["labels"][name])
        self.assertEqual(metadata["labels"]["Skull"], 3)
        self.assertEqual(metadata["labels"]["Oesophagus"], 25)

    def test_first_export_creates_folders_at_custom_root_and_formats_number(self):
        self.root = Path(self.temp.name) / "DATASET_R"
        original_save = self.slicer.util.saveNode
        def save_with_folders_ready(node, path):
            for relative in ("Scenes", "dataset/cts",
                             "dataset/labels"):
                self.assertTrue((self.root / relative).is_dir())
            return original_save(node, path)
        self.slicer.util.saveNode = save_with_folders_ready
        result = self.export("1")
        self.assertEqual(result["patient"], "HN_001")
        self.assertTrue(inspect_dataset(self.root, "001")["exists"])
        self.assertTrue(all(path.exists() for path in dataset_paths(self.root, "1")[2]))
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.export("1")

    def test_unknown_label_value_and_invalid_mapping_are_not_silently_rewritten(self):
        self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        image = self.nib.load(str(paths[1]))
        values = self.np.asarray(image.dataobj).copy()
        values[0, 0, 0] = 99
        self.nib.save(self.nib.Nifti1Image(values, image.affine), str(paths[1]))
        with self.assertRaisesRegex(ValueError, "Unknown class IDs"):
            self.export("HN_002")
        metadata_path = dataset / "dataset.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["labels"]["Body"] = 0
        metadata_path.write_text(json.dumps(metadata))
        before = metadata_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "unique and consecutive"):
            self.export(update=True)
        self.assertEqual(metadata_path.read_bytes(), before)

    def test_concurrent_export_is_blocked(self):
        self.root.mkdir()
        lock = self.root / ".dataset-export.lock"
        lock.write_text("active")
        with self.assertRaisesRegex(ValueError, "Another export"):
            self.export()
        self.assertEqual(lock.read_text(), "active")

    def test_broken_other_patient_blocks_export(self):
        self.export()
        _, _, paths = dataset_paths(self.root, "HN_001")
        paths[1].unlink()
        with self.assertRaisesRegex(ValueError, "missing CT or labelmap"):
            self.export("HN_002")
        # Explicitly repair the selected entry without renumbering it.
        self.export(update=True)

    def test_bad_geometry_unknown_labels_and_subfolders_block_export(self):
        self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        self.nib.save(self.nib.Nifti1Image(self.np.ones((2, 2, 2), dtype=self.np.uint8), self.np.eye(4)), str(paths[1]))
        with self.assertRaisesRegex(ValueError, "geometry mismatch"):
            self.export("HN_002")
        self.export(update=True)
        (dataset / "cts" / "HN_002").mkdir()
        with self.assertRaisesRegex(ValueError, "patient subfolder"):
            inspect_dataset(self.root, "HN_002")

    def test_failed_scene_export_leaves_patient_unchanged(self):
        self.export()
        _, dataset, paths = dataset_paths(self.root, "HN_001")
        tracked = list(paths) + [dataset / "dataset.json"]
        before = {path: path.read_bytes() for path in tracked}
        self.slicer.util.saveScene = lambda path: False
        with self.assertRaisesRegex(RuntimeError, "Scene bundle"):
            self.export(update=True)
        self.assertEqual(before, {path: path.read_bytes() for path in tracked})
        self.assertFalse((self.root / ".dataset-export.lock").exists())

    def test_commit_failure_rolls_back(self):
        self.root.mkdir()
        old, new = self.root / "old", self.root / "new"
        old.write_text("original")
        new.write_text("replacement")
        with self.assertRaises(FileNotFoundError):
            commit_dataset_files([new, self.root / "missing"], [old, self.root / "other"])
        self.assertEqual(old.read_text(), "original")

    def test_path_traversal_and_overlapping_segments_are_rejected(self):
        with self.assertRaises(ValueError):
            self.export("../HN_001")
        self.slicer.util.arrayFromSegmentBinaryLabelmap = lambda *args: self.np.ones((4, 4, 4), dtype=bool)
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.export()
        self.assertFalse(dataset_paths(self.root, "HN_001")[2][0].exists())
