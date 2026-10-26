"""Build the bed-cut body, apply the requested cleanup, then add TS labels.

The pipeline creates the outer body, extracts internal tissues, creates a Bone
segment from a CT intensity threshold, closes small holes in Bone, and fills the
remaining solid body envelope with a Fat segment.
"""

import slicer
import qt
import vtk
import numpy as np
from scipy import ndimage as ndi


# -------------------------- Adjust these values ---------------------------
HU_MIN = -240
POSTERIOR_CUT_DEPTH_MM = 145.0  # Existing value retained; increase to cut farther toward the patient.
OPENING_MM = 3.0                # Morphology-kernel diameter.
CLOSING_MM = 5.0                # Morphology-kernel diameter.
GAUSSIAN_SIGMA_MM = 3.0         # Gaussian standard deviation.
HOLLOW_THICKNESS_MM = 3.0       # Hollow Body itself to this inward wall thickness.
BONE_MIN_HU = 150.0             # Lower bound for bone-like CT values.
BONE_MIN_COMPONENT_MM3 = 125.0  # Remove only tiny disconnected Bone noise; preserve all larger bones.
BONE_HOLE_CLOSING_MM = 10.0     # Morphological closing applied to Bone at the end.
AIR_PADDING_MM = 2.5            # About one voxel of clearance at 2.5-mm CT spacing.
AIR_LENGTH_FROM_TOP_MM = 300.0  # Air spans from the superior end down this far (adjust to neck end).
AIR_MAX_HU = -300.0             # Includes partial-volume air at cavity boundaries.
AIR_OPENING_CLOSE_MM = 15.0     # Closes nasal/oral openings before filling air cavities.
AIR_PROFILE_VERSION = "internal-cavity-v6-trachea-largest-island"
# ---------------------------------------------------------------------------

SEGMENTATION_NAME = "SolidBody"
BODY_NAME = "Body"
REMOVED_NAME = "RemovedBed_support"
INTERNAL_LABEL_NAMES = [
    "Brain", "Spinal cord", "Lungs", "Thyroid gland", "Deep back muscle",
    "Liver", "Heart", "OtherOrg", "Bone",
]
FAT_LABEL_NAME = "Fat"
AIR_LABEL_NAME = "Air"


def _run_pipeline():
    progressDialog = qt.QProgressDialog(
        "Running the segmentation pipeline.\n"
        "Internal-tissue extraction and body filling may take several minutes. Please be patient and do not interact with Slicer until the completion message appears.",
        "", 0, 0, slicer.util.mainWindow()
    )
    progressDialog.setWindowTitle("Segmentation Pipeline Running...")
    progressDialog.setCancelButton(None)
    progressDialog.setMinimumDuration(0)
    progressDialog.setAutoClose(False)
    progressLabel = qt.QLabel(
        "Running the segmentation pipeline.\n"
        "Internal-tissue extraction and body filling may take several minutes. Please be patient and do not interact with Slicer until the completion message appears."
    )
    progressLabel.setWordWrap(True)
    progressLabel.setAlignment(qt.Qt.AlignCenter)
    progressLabel.setMinimumHeight(72)
    progressDialog.setLabel(progressLabel)
    progressDialog.setFixedSize(520, 165)
    progressDialog.setWindowModality(qt.Qt.ApplicationModal)
    progressDialog.show()
    slicer.app.processEvents()

    def updateProgress(message=None):
        # Keep the loading message simple and consistent; do not expose model/task names.
        progressDialog.setLabelText(
            "Running the segmentation pipeline.\n"
            "Internal-tissue extraction and body filling may take several minutes. Please be patient and do not interact with Slicer until the completion message appears."
        )
        slicer.app.processEvents()

    try:
        def get_active_ct():
            """Use the Red slice background volume, or the only loaded scalar volume."""
            try:
                node = slicer.app.layoutManager().sliceWidget("Red").sliceLogic().GetBackgroundLayer().GetVolumeNode()
                if node is not None:
                    return node
            except Exception:
                pass

            volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
            if len(volumes) == 1:
                return volumes[0]
            if not volumes:
                raise RuntimeError("Load the CT first, then run this script.")
            raise RuntimeError("Several volumes are loaded. Set the CT as the Red slice background and rerun.")


        def ras_y_for_slice(matrix, k, j_indices, i_indices):
            """Return RAS Y coordinates for selected voxels in one K slice."""
            return (matrix.GetElement(1, 0) * i_indices
                    + matrix.GetElement(1, 1) * j_indices
                    + matrix.GetElement(1, 2) * k
                    + matrix.GetElement(1, 3))


        updateProgress("Reading the selected CT volume...")
        volume = get_active_ct()
        ct = slicer.util.arrayFromVolume(volume)

        def apply_segment_editor_effect(effect_name, parameters):
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            updateProgress("Applying %s..." % effect_name)
            editor.setActiveEffectByName(effect_name)
            effect = editor.activeEffect()
            if effect is None:
                raise RuntimeError("Could not activate Segment Editor effect: " + effect_name)
            for parameter_name, parameter_value in parameters.items():
                effect.setParameter(parameter_name, parameter_value)
            slicer.app.processEvents()
            effect.self().onApply()
            slicer.app.processEvents()

        # Resume after Hollow when this segmentation already has the completed
        # Body and removed-bed labels. New runs record this stage marker.
        segmentation = None
        for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
            if node.GetName() == SEGMENTATION_NAME:
                segmentation = node
                break
        segmentation_object = segmentation.GetSegmentation() if segmentation else None
        body_id = segmentation_object.GetSegmentIdBySegmentName(BODY_NAME) if segmentation_object else None
        removed_id = segmentation_object.GetSegmentIdBySegmentName(REMOVED_NAME) if segmentation_object else None
        existing_body = None
        if body_id and removed_id:
            existing_body = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, body_id, volume
            ).astype(bool)
        existing_names = set()
        if segmentation_object:
            existing_names = set(
                segmentation_object.GetNthSegment(i).GetName()
                for i in range(segmentation_object.GetNumberOfSegments())
            )
        saved_stage = segmentation.GetAttribute("SolidBody.PipelineStage") if segmentation else None
        inferred_hollow = False
        if existing_body is not None and np.any(existing_body):
            filled_slices = np.stack(
                [ndi.binary_fill_holes(slice_mask) for slice_mask in existing_body], axis=0
            )
            inferred_hollow = filled_slices.sum() > max(existing_body.sum() * 1.25, existing_body.sum() + 1000)
        resume_body = bool(
            existing_body is not None
            and np.any(existing_body)
            and (saved_stage in ("hollow_complete", "internal_complete", "fat_complete")
                 or any(name in existing_names for name in INTERNAL_LABEL_NAMES + [FAT_LABEL_NAME])
                 or inferred_hollow)
        )

        if resume_body:
            print("Found an existing Body and removed-bed result; resuming after Hollow instead of rebuilding it.")
            final_body = existing_body
            removed_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, removed_id, volume
            ).astype(bool)
            # The original solid envelope is not stored by earlier script versions.
            # Reconstruct each filled cross-section from the saved Hollow shell for Fat.
            solid_body_mask = filled_slices
            segmentation.CreateClosedSurfaceRepresentation()
        else:
            candidate = ct > HU_MIN
            if not np.any(candidate):
                raise RuntimeError("No voxels exceed the threshold. Check that the selected volume is the CT.")

            updateProgress("Finding the posterior bed-cut boundary...")
            # Determine the most posterior (lowest RAS Y) foreground voxel. Work one slice
            # at a time to avoid allocating a second full-volume coordinate array.
            ijk_to_ras = vtk.vtkMatrix4x4()
            volume.GetIJKToRASMatrix(ijk_to_ras)
            posterior_y_min = np.inf
            for k in range(candidate.shape[0]):
                j_idx, i_idx = np.nonzero(candidate[k])
                if i_idx.size:
                    y_values = ras_y_for_slice(ijk_to_ras, k, j_idx, i_idx)
                    posterior_y_min = min(posterior_y_min, float(y_values.min()))

            # RAS Y increases toward the front (anterior), so this plane cuts a posterior
            # slab while preserving everything in front of the adjustable boundary.
            cut_plane_ras_y = posterior_y_min + float(POSTERIOR_CUT_DEPTH_MM)
            body_mask = candidate.copy()
            cut_mask = np.zeros(candidate.shape, dtype=bool)
            i_grid = np.arange(candidate.shape[2], dtype=np.float32)[None, :]
            j_grid = np.arange(candidate.shape[1], dtype=np.float32)[:, None]
            for k in range(candidate.shape[0]):
                y_grid = (ijk_to_ras.GetElement(1, 0) * i_grid
                          + ijk_to_ras.GetElement(1, 1) * j_grid
                          + ijk_to_ras.GetElement(1, 2) * k
                          + ijk_to_ras.GetElement(1, 3))
                posterior_region = y_grid < cut_plane_ras_y
                cut_mask[k] = body_mask[k] & posterior_region
                body_mask[k] &= ~posterior_region

            if not np.any(body_mask):
                raise RuntimeError(
                    "The posterior cut removed the whole threshold mask. Lower "
                    "POSTERIOR_CUT_DEPTH_MM and rerun."
                )

            updateProgress("Keeping the largest body region and creating the initial segments...")
            # Keep the largest remaining connected region. This original step is unchanged.
            labels, component_count = ndi.label(body_mask)
            component_sizes = np.bincount(labels.ravel())
            component_sizes[0] = 0
            largest_label = int(np.argmax(component_sizes))
            largest_body = labels == largest_label
            removed_mask = candidate & ~largest_body

            # Replace output from an earlier run of this script.
            for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
                if node.GetName() == SEGMENTATION_NAME:
                    slicer.mrmlScene.RemoveNode(node)

            segmentation = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", SEGMENTATION_NAME)
            segmentation.CreateDefaultDisplayNodes()
            segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
            seg = segmentation.GetSegmentation()
            body_id = seg.AddEmptySegment(BODY_NAME, BODY_NAME)
            removed_id = seg.AddEmptySegment(REMOVED_NAME, REMOVED_NAME)
            seg.GetSegment(body_id).SetColor(0.35, 0.72, 0.42)
            seg.GetSegment(removed_id).SetColor(0.95, 0.38, 0.12)
            slicer.util.updateSegmentBinaryLabelmapFromArray(largest_body.astype(np.uint8), segmentation, body_id, volume)
            slicer.util.updateSegmentBinaryLabelmapFromArray(removed_mask.astype(np.uint8), segmentation, removed_id, volume)
            segmentation.GetDisplayNode().SetSegmentVisibility(body_id, True)
            segmentation.GetDisplayNode().SetSegmentVisibility(removed_id, False)
            segmentation.CreateClosedSurfaceRepresentation()

            # ---------------------- Newly appended cleanup steps ----------------------
            # Run the same Segment Editor effects and parameter values as the manual UI.
            slicer.util.selectModule("SegmentEditor")
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            editor.setSegmentationNode(segmentation)
            editor.setSourceVolumeNode(volume)
            editor.setCurrentSegmentID(body_id)


            # 1. Smoothing: Morphological opening, 3 mm.
            apply_segment_editor_effect("Smoothing", {
                "SmoothingMethod": "MORPHOLOGICAL_OPENING",
                "KernelSizeMm": OPENING_MM,
            })

            # 2. Smoothing: Morphological closing, 5 mm.
            apply_segment_editor_effect("Smoothing", {
                "SmoothingMethod": "MORPHOLOGICAL_CLOSING",
                "KernelSizeMm": CLOSING_MM,
            })

            # 3. Smoothing: Gaussian, 3 mm standard deviation.
            apply_segment_editor_effect("Smoothing", {
                "SmoothingMethod": "GAUSSIAN",
                "GaussianStandardDeviationMm": GAUSSIAN_SIGMA_MM,
            })

            # Preserve a solid filled body envelope before the visible Body segment is hollowed.
            solid_body_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, body_id, volume
            ).astype(bool)
            solid_labels, solid_island_count = ndi.label(solid_body_mask)
            if solid_island_count > 0:
                solid_sizes = np.bincount(solid_labels.ravel())
                solid_sizes[0] = 0
                solid_body_mask = solid_labels == int(np.argmax(solid_sizes))
            del solid_labels
            # Fill each axial body outline so the saved envelope includes the
            # internal cavity, while excluding air/noise outside the silhouette.
            solid_body_mask = np.stack(
                [ndi.binary_fill_holes(slice_mask) for slice_mask in solid_body_mask], axis=0
            )

            # 4. Hollow: same as the attached UI reference (inside surface, 3 mm).
            apply_segment_editor_effect("Hollow", {
                "ShellMode": "INSIDE_SURFACE",
                "ShellThicknessMm": HOLLOW_THICKNESS_MM,
            })

            # 5. Islands: Keep largest island.
            apply_segment_editor_effect("Islands", {
                "Operation": "KEEP_LARGEST_ISLAND",
            })

            editor.setActiveEffectByName(None)  # Do not leave Scissors or another tool active.
            segmentation.CreateClosedSurfaceRepresentation()
            final_body = slicer.util.arrayFromSegmentBinaryLabelmap(segmentation, body_id, volume).astype(bool)

            segmentation.SetAttribute("SolidBody.PipelineStage", "hollow_complete")
            segmentation.SetAttribute("SolidBody.PosteriorCutPlaneRAS_Y", str(cut_plane_ras_y))

        if resume_body:
            saved_cut_plane = segmentation.GetAttribute("SolidBody.PosteriorCutPlaneRAS_Y")
            cut_plane_ras_y = float(saved_cut_plane) if saved_cut_plane else float("nan")


        def keepLargestIsland():
            """Re-run after any optional Scissors touch-up to keep Body's largest island."""
            current_seg = slicer.util.getNode(SEGMENTATION_NAME)
            current_body_id = current_seg.GetSegmentation().GetSegmentIdBySegmentName(BODY_NAME)
            current_removed_id = current_seg.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
            current_body = slicer.util.arrayFromSegmentBinaryLabelmap(current_seg, current_body_id, volume).astype(bool)
            labels_now, count_now = ndi.label(current_body)
            if count_now == 0:
                raise RuntimeError("Body is empty. Undo the cut or rerun with a smaller posterior cut depth.")
            sizes_now = np.bincount(labels_now.ravel())
            sizes_now[0] = 0
            largest_now = labels_now == int(np.argmax(sizes_now))
            moved_to_removed = current_body & ~largest_now
            previous_removed = slicer.util.arrayFromSegmentBinaryLabelmap(
                current_seg, current_removed_id, volume
            ).astype(bool)
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                largest_now.astype(np.uint8), current_seg, current_body_id, volume
            )
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                (previous_removed | moved_to_removed).astype(np.uint8), current_seg, current_removed_id, volume
            )
            current_seg.CreateClosedSurfaceRepresentation()
            print("Kept Body's largest connected island.")


        try:
            slicer.util.selectModule("SegmentEditor")
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            editor.setSegmentationNode(segmentation)
            editor.setSourceVolumeNode(volume)
            editor.setCurrentSegmentID(body_id)
            editor.setActiveEffectByName(None)
        except Exception as exc:
            print("Could not clear the active Segment Editor effect: " + str(exc))

        spacing = volume.GetSpacing()
        voxel_ml = abs(spacing[0] * spacing[1] * spacing[2]) / 1000.0
        print("Completed original flow, then Opening, Closing, Gaussian, 3-mm Hollow on Body, and final Keep Largest Island.")
        print("CT: " + volume.GetName())
        print("POSTERIOR_CUT_DEPTH_MM = %.1f mm; RAS Y cut plane = %.2f mm" % (POSTERIOR_CUT_DEPTH_MM, cut_plane_ras_y))
        print("Opening %.1f mm; Closing %.1f mm; Gaussian sigma %.1f mm; Hollow shell %.1f mm" %
              (OPENING_MM, CLOSING_MM, GAUSSIAN_SIGMA_MM, HOLLOW_THICKNESS_MM))
        print("Final Body volume: %.1f mL" % (final_body.sum() * voxel_ml))
        print("RemovedBed_support volume: %.1f mL" % (removed_mask.sum() * voxel_ml))
        print("Green = Body itself, hollowed to a 3-mm wall; orange = removed bed/support candidates.")
        print("Existing HU_MIN and POSTERIOR_CUT_DEPTH_MM were preserved; new step sizes are adjustable at the top.")
        print("No Segment Editor effect is selected.")
        print("After optional edits, run: keepLargestIsland()")


        # Run internal-tissue extraction after Hollow, group the requested classes,
        # then derive Bone from the adjustable CT intensity threshold.
        # Pass speed explicitly to the extension; its visible radio-button state
        # does not override this API argument.
        TS_QUALITY = "fast"
        TS_CPU_ONLY = False         # False uses the GPU when available.
        TS_GROUP_NAMES = ["Brain", "Spinal cord", "Lungs", "Thyroid gland", "Deep back muscle", "Liver", "Heart", "Air", "OtherOrg"]


        def _normalize_ts_name(name):
            return "".join(character.lower() for character in name if character.isalnum())


        def _run_ts_task_node(task_name, subset_labels=None):
            """Run one internal-tissue task and return its temporary segmentation node."""
            updateProgress()
            slicer.util.selectModule("TotalSegmentator")
            slicer.app.processEvents()
            try:
                ts_widget = slicer.modules.totalsegmentator.widgetRepresentation().self()
            except Exception as exc:
                raise RuntimeError(
                    "Could not open the TotalSegmentator module. Confirm that the "
                    "TotalSegmentator extension is installed and enabled. Details: %s" % exc
                )
            ts_logic = ts_widget.logic
            if ts_logic is None:
                raise RuntimeError("TotalSegmentator module did not initialize its logic.")
            if task_name not in ts_logic.tasks:
                raise RuntimeError(
                    "Installed TotalSegmentator extension does not provide task '%s'."
                    % task_name
                )
            if ts_logic.isLicenseRequiredForTask(task_name):
                print("TotalSegmentator task '%s' is license-required." % task_name)

            # Dependencies are normally already installed when the extension has been
            # used before. This call follows the extension's normal Apply-button setup.
            ts_logic.setupPythonRequirements()
            ts_logic.useStandardSegmentNames = True
            ts_logic.robustCrop = False
            ts_logic.removeSmallBlobs = False
            ts_logic.higherOrderResampling = False
            ts_logic.bodyCrop = False

            temp_name = "_TS_Temporary_" + task_name
            for old_node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
                if old_node.GetName() == temp_name:
                    slicer.mrmlScene.RemoveNode(old_node)
            temp_segmentation = slicer.mrmlScene.AddNewNodeByClass(
                "vtkMRMLSegmentationNode", temp_name
            )
            temp_segmentation.CreateDefaultDisplayNodes()
            temp_segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
            try:
                ts_logic.process(
                    volume,
                    temp_segmentation,
                    quality=TS_QUALITY,
                    cpu=TS_CPU_ONLY,
                    task=task_name,
                    subset=subset_labels,
                    interactive=False,
                )
                return temp_segmentation
            except Exception:
                slicer.mrmlScene.RemoveNode(temp_segmentation)
                raise


        def _group_total_label(segment_id):
            """Map a TotalSegmentator machine label to one final class."""
            name = _normalize_ts_name(segment_id)
            if name == "trachea":
                return "Air"
            if name == "spinalcord":
                return "Spinal cord"
            if name == "brain":
                return "Brain"
            if name.startswith("lung"):
                return "Lungs"
            if name == "thyroidgland":
                return "Thyroid gland"
            if name.startswith("autochthon"):
                return "Deep back muscle"
            if name == "liver":
                return "Liver"
            if name == "heart":
                return "Heart"
            bone_exact = {"skull", "sacrum", "sternum", "costalcartilages"}
            bone_prefixes = (
                "vertebrae", "rib", "hip", "humerus", "scapula", "clavicula", "femur"
            )
            if name in bone_exact or name.startswith(bone_prefixes):
                return "Discard"
            return "OtherOrg"


        def _add_final_segment(segment_name, mask, color, visible=True):
            if mask.shape != ct.shape:
                raise RuntimeError(
                    "Mask for '%s' does not match the selected CT geometry." % segment_name
                )
            segment_id = segmentation.GetSegmentation().AddEmptySegment(
                segment_name, segment_name, color
            )
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                mask.astype(np.uint8), segmentation, segment_id, volume
            )
            segmentation.GetDisplayNode().SetSegmentVisibility(segment_id, visible)
            return segment_id


        def _add_bone_from_threshold():
            """Create Bone from CT threshold, apply the bed cut, and remove only tiny islands."""
            updateProgress()
            # Build Bone directly from CT values. No Volume Rendering node,
            # preset, or Shift setting is needed for this threshold method.
            candidates = ct.astype(np.float32, copy=False) >= BONE_MIN_HU
            # Limit bone to the body and use the same posterior bed/support cut
            # as the Body. This preserves multiple separate anatomical bones.
            if solid_body_mask.shape == candidates.shape:
                candidates &= solid_body_mask
            # Exclude voxels already identified by the posterior bed/support cut.
            if removed_mask.shape == candidates.shape:
                candidates &= ~removed_mask
            if not np.any(candidates):
                raise RuntimeError(
                    "No Bone candidates remain. Adjust BONE_MIN_HU."
                )

            island_labels, island_count = ndi.label(candidates)
            island_sizes = np.bincount(island_labels.ravel())
            island_sizes[0] = 0
            voxel_volume_mm3 = float(np.prod(volume.GetSpacing()))
            min_component_voxels = max(
                1, int(np.ceil(float(BONE_MIN_COMPONENT_MM3) / voxel_volume_mm3))
            )
            retained_labels = np.flatnonzero(island_sizes >= min_component_voxels)
            retained_labels = retained_labels[retained_labels != 0]
            removed_noise_count = island_count - int(retained_labels.size)
            bone_mask = np.isin(island_labels, retained_labels)
            del island_labels, island_sizes
            if not np.any(bone_mask):
                raise RuntimeError(
                    "All Bone components were smaller than BONE_MIN_COMPONENT_MM3. "
                    "Lower that value or adjust BONE_MIN_HU."
                )

            segmentation_object = segmentation.GetSegmentation()
            existing_bone_id = segmentation_object.GetSegmentIdBySegmentName("Bone")
            if existing_bone_id:
                segmentation_object.RemoveSegment(existing_bone_id)
            bone_id = segmentation_object.AddEmptySegment(
                "Bone", "Bone", (0.95, 0.82, 0.35)
            )
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                bone_mask.astype(np.uint8), segmentation, bone_id, volume
            )
            segmentation.GetDisplayNode().SetSegmentVisibility(bone_id, True)
            print(
                "Bone created from CT values >= %.1f HU; posterior bed cut applied; retained %d of %d connected components and removed %d noise components below %.1f mm^3."
                % (BONE_MIN_HU, int(retained_labels.size), island_count,
                   removed_noise_count, BONE_MIN_COMPONENT_MM3)
            )
            return bone_id


        extraction_state = {
            "failed": False,
            "internal_skipped": False,
            "fat_skipped": False,
        }

        def add_totalsegmentator_labels():
            try:
                updateProgress()
                print("Starting internal-tissue extraction after body Hollow and largest-island steps...")
                total_segmentation = _run_ts_task_node("total")
                try:
                    total_seg = total_segmentation.GetSegmentation()
                    colors = {
                        "Brain": (0.72, 0.45, 0.82),
                        "Spinal cord": (0.68, 0.48, 0.30),
                        "Lungs": (0.35, 0.67, 0.90),
                        "Thyroid gland": (0.90, 0.32, 0.72),
                        "Deep back muscle": (0.84, 0.72, 0.28),
                        "Liver": (0.70, 0.38, 0.22),
                        "Heart": (0.90, 0.18, 0.20),
                        "Air": (0.20, 0.72, 0.92),
                        "OtherOrg": (0.78, 0.52, 0.34),
                    }
                    # Merge one final class at a time to limit temporary memory use.
                    # All non-bone labels not assigned to a named class go to OtherOrg.
                    for group_name in TS_GROUP_NAMES:
                        group_mask = np.zeros(ct.shape, dtype=bool)
                        for segment_index in range(total_seg.GetNumberOfSegments()):
                            source_id = total_seg.GetNthSegmentID(segment_index)
                            if _group_total_label(source_id) != group_name:
                                continue
                            source_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                                total_segmentation, source_id, volume
                            ).astype(bool)
                            group_mask |= source_mask
                            del source_mask
                        _add_final_segment(
                            group_name, group_mask, colors[group_name], visible=True
                        )
                        del group_mask
                finally:
                    slicer.mrmlScene.RemoveNode(total_segmentation)

                bone_id = _add_bone_from_threshold()
                slicer.util.selectModule("SegmentEditor")
                editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
                editor.setSegmentationNode(segmentation)
                editor.setSourceVolumeNode(volume)
                editor.setCurrentSegmentID(bone_id)
                apply_segment_editor_effect("Smoothing", {
                    "SmoothingMethod": "MORPHOLOGICAL_CLOSING",
                    "KernelSizeMm": BONE_HOLE_CLOSING_MM,
                })
                apply_segment_editor_effect("Islands", {
                    "Operation": "KEEP_LARGEST_ISLAND",
                })
                editor.setActiveEffectByName(None)
                segmentation.SetAttribute("SolidBody.PipelineStage", "internal_complete")

                print("Internal tissues and Bone extraction complete. Classes: Brain, Spinal cord, Lungs, Thyroid gland, Deep back muscle, Liver, Heart, OtherOrg, and Bone.")
                print("Unassigned non-bone labels were grouped into OtherOrg; Bone was built from the CT threshold.")
                print("The left/right autochthon labels were combined into Deep back muscle.")
            except Exception as extraction_error:
                message = "The outer body is complete, but internal-tissue and Bone extraction did not finish: %s" % extraction_error
                print(message)
                extraction_state["failed"] = True
                slicer.util.errorDisplay(message)

        def fill_remaining_as_fat():
            """Label internal cavity air, then fill remaining body voxels as Fat."""
            try:
                updateProgress("Creating the internal Air cavity before filling Fat...")
                segmentation_object = segmentation.GetSegmentation()
                # Preserve the TotalSegmentator trachea mask already grouped as Air.
                # The new CT-derived cavity mask is combined with it below.
                previous_air_id = segmentation_object.GetSegmentIdBySegmentName(AIR_LABEL_NAME)
                trachea_air_mask = np.zeros(ct.shape, dtype=bool)
                if previous_air_id:
                    trachea_air_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, previous_air_id, volume
                    ).astype(bool)
                    segmentation_object.RemoveSegment(previous_air_id)
                previous_fat_id = segmentation_object.GetSegmentIdBySegmentName("Fat")
                if previous_fat_id:
                    segmentation_object.RemoveSegment(previous_fat_id)

                # Make a physical, adjustable clearance kernel in K,J,I order.
                radius_mm = max(0.0, float(AIR_PADDING_MM))
                spacing_xyz = volume.GetSpacing()
                spacing_kji = (spacing_xyz[2], spacing_xyz[1], spacing_xyz[0])
                extent = tuple(int(np.ceil(radius_mm / axis_spacing)) for axis_spacing in spacing_kji)
                kk, jj, ii = np.ogrid[-extent[0]:extent[0] + 1,
                                      -extent[1]:extent[1] + 1,
                                      -extent[2]:extent[2] + 1]
                air_kernel = (
                    (kk * spacing_kji[0]) ** 2
                    + (jj * spacing_kji[1]) ** 2
                    + (ii * spacing_kji[2]) ** 2
                    <= radius_mm ** 2
                )
                # Close narrow openings on each axial slice, then fill the
                # resulting silhouette so nasal/oral air cavities connected to
                # the exterior are inside the cavity search area.
                close_radius = max(0.0, float(AIR_OPENING_CLOSE_MM))
                extent_j = int(np.ceil(close_radius / spacing_xyz[1]))
                extent_i = int(np.ceil(close_radius / spacing_xyz[0]))
                close_j, close_i = np.ogrid[-extent_j:extent_j + 1,
                                            -extent_i:extent_i + 1]
                air_closing_kernel = (
                    (close_j * spacing_xyz[1]) ** 2
                    + (close_i * spacing_xyz[0]) ** 2
                    <= close_radius ** 2
                )
                air_envelope = np.stack([
                    ndi.binary_fill_holes(
                        ndi.binary_closing(slice_mask, structure=air_closing_kernel)
                    )
                    for slice_mask in solid_body_mask
                ], axis=0)
                safe_body_interior = ndi.binary_erosion(air_envelope, structure=air_kernel)
                low_hu_air = ct.astype(np.float32, copy=False) <= AIR_MAX_HU
                occupied_before_air = np.zeros(ct.shape, dtype=bool)
                for segment_index in range(segmentation_object.GetNumberOfSegments()):
                    source_id = segmentation_object.GetNthSegmentID(segment_index)
                    source_name = segmentation_object.GetSegment(source_id).GetName()
                    if source_name in (AIR_LABEL_NAME, FAT_LABEL_NAME):
                        continue
                    # Reassign low-HU airway voxels out of the catch-all group
                    # into the dedicated Air segment below.
                    if source_name == "OtherOrg":
                        continue
                    occupied_before_air |= slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, source_id, volume
                    ).astype(bool)

                # Air is limited to low-HU unassigned voxels inside the body
                # silhouette. Erosion leaves a clean margin at the outer contour,
                # preventing the exterior background and scanner noise from joining it.
                air_mask = safe_body_interior & ~occupied_before_air & low_hu_air

                # Limit the cavity label from the superior end down to the
                # adjustable neck cutoff; do not create a lower back slab.
                ijk_to_ras = vtk.vtkMatrix4x4()
                volume.GetIJKToRASMatrix(ijk_to_ras)
                i_grid = np.arange(ct.shape[2], dtype=np.float32)[None, :]
                j_grid = np.arange(ct.shape[1], dtype=np.float32)[:, None]
                body_superior_z = -np.inf
                for slice_index in range(solid_body_mask.shape[0]):
                    body_j, body_i = np.nonzero(solid_body_mask[slice_index])
                    if body_i.size:
                        body_z = (
                            ijk_to_ras.GetElement(2, 0) * body_i
                            + ijk_to_ras.GetElement(2, 1) * body_j
                            + ijk_to_ras.GetElement(2, 2) * slice_index
                            + ijk_to_ras.GetElement(2, 3)
                        )
                        body_superior_z = max(body_superior_z, float(body_z.max()))
                air_inferior_cutoff_z = body_superior_z - float(AIR_LENGTH_FROM_TOP_MM)
                for slice_index in range(ct.shape[0]):
                    slice_z = (
                        ijk_to_ras.GetElement(2, 0) * i_grid
                        + ijk_to_ras.GetElement(2, 1) * j_grid
                        + ijk_to_ras.GetElement(2, 2) * slice_index
                        + ijk_to_ras.GetElement(2, 3)
                    )
                    air_mask[slice_index] &= slice_z >= air_inferior_cutoff_z

                # Include the TotalSegmentator trachea voxels in Air, then remove
                # small disconnected noise from the combined Air result.
                air_mask |= trachea_air_mask
                air_labels, air_island_count = ndi.label(air_mask)
                if air_island_count > 0:
                    air_sizes = np.bincount(air_labels.ravel())
                    air_sizes[0] = 0
                    air_mask = air_labels == int(np.argmax(air_sizes))
                del air_labels

                other_org_id = segmentation_object.GetSegmentIdBySegmentName("OtherOrg")
                if other_org_id and np.any(air_mask):
                    other_org_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, other_org_id, volume
                    ).astype(bool)
                    other_org_mask &= ~air_mask
                    slicer.util.updateSegmentBinaryLabelmapFromArray(
                        other_org_mask.astype(np.uint8), segmentation, other_org_id, volume
                    )

                air_id = segmentation_object.AddEmptySegment(
                    AIR_LABEL_NAME, AIR_LABEL_NAME, (0.20, 0.72, 0.92)
                )
                slicer.util.updateSegmentBinaryLabelmapFromArray(
                    air_mask.astype(np.uint8), segmentation, air_id, volume
                )
                segmentation.GetDisplayNode().SetSegmentVisibility(air_id, True)
                print(
                    "Air combines CT cavity voxels (<= %.1f HU) and TotalSegmentator trachea; opening close %.1f mm; contour clearance %.1f mm; superior-to-cutoff extent %.1f mm; retained largest of %d Air islands (%d voxels)."
                    % (AIR_MAX_HU, AIR_OPENING_CLOSE_MM, AIR_PADDING_MM,
                       AIR_LENGTH_FROM_TOP_MM, air_island_count, int(air_mask.sum()))
                )

                updateProgress("Filling the remaining Body space as Fat...")
                occupied = np.zeros(ct.shape, dtype=bool)
                for segment_index in range(segmentation_object.GetNumberOfSegments()):
                    source_id = segmentation_object.GetNthSegmentID(segment_index)
                    occupied |= slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, source_id, volume
                    ).astype(bool)
                fat_mask = solid_body_mask & ~occupied
                if not np.any(fat_mask):
                    raise RuntimeError(
                        "No unassigned voxels remain inside the solid body envelope for the Fat segment."
                    )
                fat_id = segmentation_object.AddEmptySegment(
                    "Fat", "Fat", (0.92, 0.72, 0.48)
                )
                slicer.util.updateSegmentBinaryLabelmapFromArray(
                    fat_mask.astype(np.uint8), segmentation, fat_id, volume
                )
                segmentation.GetDisplayNode().SetSegmentVisibility(fat_id, True)
                segmentation.CreateClosedSurfaceRepresentation()
                slicer.util.selectModule("SegmentEditor")
                editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
                editor.setSegmentationNode(segmentation)
                editor.setSourceVolumeNode(volume)
                editor.setActiveEffectByName(None)
                segmentation.SetAttribute("SolidBody.PipelineStage", "fat_complete")
                segmentation.SetAttribute("SolidBody.AirProfile", AIR_PROFILE_VERSION)
                print("Fat filled the remaining unassigned Body voxels after the Air segment was created.")
            except Exception as fat_error:
                message = "Internal tissues and Bone are complete, but Fat filling did not finish: %s" % fat_error
                print(message)
                extraction_state["failed"] = True
                slicer.util.errorDisplay(message)

        segmentation_object = segmentation.GetSegmentation()
        existing_names = set(
            segmentation_object.GetNthSegment(i).GetName()
            for i in range(segmentation_object.GetNumberOfSegments())
        )
        missing_internal = [name for name in INTERNAL_LABEL_NAMES if name not in existing_names]
        if missing_internal:
            print("Missing internal labels %s; the complete internal group will be rebuilt if you continue." % missing_internal)
        else:
            print("Verified all internal and Bone segment names are present; skipping that completed stage.")

        if missing_internal:
            updateProgress("Body and Hollow are complete. Waiting to resume internal extraction...")
            proceed_with_internal_extraction = slicer.util.confirmYesNoDisplay(
                "The outer Body and Hollow steps are complete.\n\n"
                "Some internal labels were missing, so the full internal and Bone group will be rebuilt. "
                "This extraction may take several minutes. After continuing, do not use any Slicer options until the next completion message appears.",
                "Body Complete — Resume Internal Extraction")
            if proceed_with_internal_extraction:
                # Remove partial/old members only after the user chooses to rerun
                # the entire batch, so declining leaves the current scene intact.
                segmentation_object = segmentation.GetSegmentation()
                for label_name in INTERNAL_LABEL_NAMES + [AIR_LABEL_NAME, FAT_LABEL_NAME]:
                    old_id = segmentation_object.GetSegmentIdBySegmentName(label_name)
                    if old_id:
                        segmentation_object.RemoveSegment(old_id)
                add_totalsegmentator_labels()
            else:
                extraction_state["internal_skipped"] = True
                extraction_state["fat_skipped"] = True
        else:
            print("Internal extraction is already complete; continuing from the next unfinished stage.")

        if not extraction_state["failed"] and not extraction_state["internal_skipped"]:
            segmentation_object = segmentation.GetSegmentation()
            names_after_internal = set(
                segmentation_object.GetNthSegment(i).GetName()
                for i in range(segmentation_object.GetNumberOfSegments())
            )
            internals_complete = all(name in names_after_internal for name in INTERNAL_LABEL_NAMES)
            fat_id = segmentation_object.GetSegmentIdBySegmentName(FAT_LABEL_NAME)
            air_id = segmentation_object.GetSegmentIdBySegmentName(AIR_LABEL_NAME)
            fat_is_present = bool(
                fat_id
                and air_id
                and segmentation.GetAttribute("SolidBody.PipelineStage") != "internal_complete"
                and segmentation.GetAttribute("SolidBody.AirProfile") == AIR_PROFILE_VERSION
            )
            if internals_complete and not fat_is_present:
                slicer.app.processEvents()
                proceed_with_fat = slicer.util.confirmYesNoDisplay(
                    "Internal tissues and Bone are complete.\n\n"
                    "Continue by filling the remaining unassigned space inside the Body as Fat?\n\n"
                    "Please do not use any Slicer options while Fat is being created. Wait for the final completion message.",
                    "Internal Segmentation Complete — Continue to Fat"
                )
                if proceed_with_fat:
                    fill_remaining_as_fat()
                else:
                    extraction_state["fat_skipped"] = True
            elif internals_complete and fat_is_present:
                print("Verified Body, internal classes, Bone, and Fat; no processing stages need to be repeated.")
            elif not extraction_state["failed"]:
                extraction_state["failed"] = True
                slicer.util.errorDisplay(
                    "Internal extraction finished without all expected labels. Rerun the script to rebuild the complete internal group."
                )

        # Prepare the finished scene for review: show all segments except the
        # removed bed/support mask, and make the 3D surface translucent.
        display_node = segmentation.GetDisplayNode()
        for segment_index in range(segmentation.GetSegmentation().GetNumberOfSegments()):
            segment_id = segmentation.GetSegmentation().GetNthSegmentID(segment_index)
            display_node.SetSegmentVisibility(segment_id, segment_id != removed_id)
        display_node.SetOpacity3D(0.30)
        display_node.SetOpacity2DFill(0.30)
        display_node.SetOpacity2DOutline(0.30)
        slicer.util.selectModule("Segmentations")
        slicer.app.processEvents()

        if not extraction_state["failed"]:
            progressDialog.close()
            slicer.app.processEvents()
            if extraction_state["internal_skipped"]:
                completion_message = "The outer Body and Hollow are complete. The remaining steps were skipped. Processing has stopped; you may now use Slicer. Thank you."
            elif extraction_state["fat_skipped"]:
                completion_message = "Internal tissues and Bone are complete. Fat filling was skipped. Processing has stopped; you may now use Slicer. Thank you."
            else:
                completion_message = "The full segmentation pipeline is complete: Body, internal tissues, Bone, Air, and Fat. Processing has finished; you may now use Slicer. Thank you."
            slicer.util.infoDisplay(completion_message, "Segmentation Pipeline Complete")

    finally:
        progressDialog.close()
        slicer.app.processEvents()


_run_pipeline()
