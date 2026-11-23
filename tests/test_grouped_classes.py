import json
import unittest
from solidbody_pipeline.config import INTERNAL_LABEL_NAMES, TS_GROUP_NAMES, REMOVED_NAME, FAT_LABEL_NAME
from solidbody_pipeline.totalsegmentator import group_total_label
from api.dataset_export import TRAINING_CLASS_ORDER, validate_mapping

class GroupedClassTests(unittest.TestCase):
    def test_unique_palette_and_requested_colors(self):
        from solidbody_pipeline.config import SEGMENT_COLORS
        self.assertEqual(len(SEGMENT_COLORS), len(set(SEGMENT_COLORS.values())))
        self.assertEqual(SEGMENT_COLORS["BodyShell"], tuple(v / 255 for v in (204, 124, 82)))
        self.assertEqual(SEGMENT_COLORS["OtherTissue"], tuple(v / 255 for v in (219, 175, 145)))
        self.assertEqual(len(set(SEGMENT_COLORS["Bone"])), 1)
        self.assertGreater(SEGMENT_COLORS["OtherOrgans"][0], SEGMENT_COLORS["OtherOrgans"][1])

    def test_source_mapping(self):
        self.assertEqual(group_total_label("brain"), "Brain")
        self.assertEqual(group_total_label("spinal_cord"), "SpinalCord")
        for source in ("liver", "heart", "kidney_left"):
            self.assertEqual(group_total_label(source), "OtherOrgans")
        self.assertEqual(group_total_label("thyroid_gland"), "Thyroid")
        self.assertEqual(group_total_label("autochthon_left"), "Discard")
        self.assertEqual(group_total_label("autochthon_right"), "Discard")
        self.assertEqual(REMOVED_NAME, "Support")
        self.assertEqual(FAT_LABEL_NAME, "OtherTissue")
        self.assertNotIn("Deep back muscle", INTERNAL_LABEL_NAMES)
        self.assertEqual(len(INTERNAL_LABEL_NAMES), len(set(INTERNAL_LABEL_NAMES)))

    def test_fixed_training_mapping_and_legacy_rejection(self):
        labels = {"background": 0, **{name: i + 1 for i, name in enumerate(TRAINING_CLASS_ORDER)}}
        metadata = {"labels": labels, "channel_names": {"0": "CT"}, "file_ending": ".nii.gz"}
        self.assertEqual(validate_mapping(metadata), labels)
        self.assertNotIn("Support", labels)
        self.assertEqual(labels, {"background": 0, "Air": 1, "BodyShell": 2, "Bone": 3,
                                  "Brain": 4, "SpinalCord": 5, "Eye_L": 6, "Eye_R": 7,
                                  "Lung": 8, "Thyroid": 9, "OtherOrgans": 10,
                                  "OtherTissue": 11, "Parotid_L": 12, "Parotid_R": 13,
                                  "JugularVein_L": 14, "JugularVein_R": 15})
        legacy = json.loads(json.dumps(metadata))
        legacy["labels"]["Fat"] = legacy["labels"].pop("OtherTissue")
        with self.assertRaisesRegex(ValueError, "different class schema"):
            validate_mapping(legacy)
