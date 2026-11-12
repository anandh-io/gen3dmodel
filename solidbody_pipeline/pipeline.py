"""Build the bed-cut body, apply the requested cleanup, then add TS labels.

The pipeline creates the outer body, extracts internal tissues, creates a Bone
segment from selected TotalSegmentator labels, and fills the
remaining solid body envelope with a Fat segment.
"""

import slicer
import qt
import vtk
import numpy as np
import gc
import time
import json

from .config import (
    CONFIGURATION_IDENTITY,
    AIR_LABEL_NAME,
    AIR_LENGTH_FROM_TOP_MM,
    AIR_MAX_HU,
    AIR_MIN_ISLAND_VOXELS,
    AIR_OPENING_CLOSE_MM,
    AIR_PADDING_MM,
    AIR_LATERAL_MARGIN_MM,
    AIR_PROFILE_VERSION,
    BODY_NAME,
    CLOSING_MM,
    FAT_LABEL_NAME,
    GAUSSIAN_SIGMA_MM,
    SKIN_LAYER_VOXELS,
    SKIN_OPENING_CLOSE_RADIUS_MM,
    HU_MIN,
    INTERNAL_LABEL_NAMES,
    INTERNAL_MAPPING_VERSION,
    OPENING_MM,
    POSTERIOR_CUT_DEPTH_MM,
    REMOVED_NAME,
    SEGMENTATION_NAME,
    SEGMENT_COLORS,
    TS_CPU_ONLY,
    TS_GROUP_NAMES,
    VOXEL_CLASS_PRIORITY,
)
from .air_fat import create_air_mask, create_fat_mask, trim_lateral_air
from .bone import create_bone_from_totalsegmentator
from .body import (
    create_manual_outer_body,
    create_totalsegmentator_outer_body,
    create_fixed_voxel_skin_shell,
    build_external_body_envelope,
    pack_body_envelope,
    unpack_body_envelope,
    fill_axial_holes,
    largest_island,
)
from .slicer_support import (
    apply_segment_editor_effect,
    get_pipeline_ct,
    validate_interpolated_ct,
    validate_original_ct,
)
from .totalsegmentator import group_total_label, run_total_task
from .progress import elapsed_text, PipelineCancellation
from .partition import partition_voxels

def run_pipeline(outer_body=0, target="original", speed="normal", higher_order_resampling=False):
    if outer_body not in (0, 1):
        raise ValueError("outer_body must be 0 (manual) or 1 (TotalSegmentator).")
    if speed not in ("normal", "fast", "fastest"):
        raise ValueError("speed must be 'normal', 'fast', or 'fastest'.")
    if not isinstance(higher_order_resampling, bool):
        raise ValueError("higher_order_resampling must be a boolean.")
    total_quality = {"normal": "normal", "fast": "fast", "fastest": "faster"}[speed]
    body_quality = "normal" if speed == "normal" else "fast"
    outer_body_mode = "totalsegmentator" if outer_body == 1 else "manual"

    try:
        volume = get_pipeline_ct(slicer, target)
        original_input = target in ("original", "2.5")
        ct = (validate_original_ct(slicer, volume) if original_input
              else validate_interpolated_ct(slicer, volume))
    except (MemoryError, RuntimeError, ValueError) as exc:
        slicer.util.errorDisplay(str(exc))
        raise

    pipeline_version = "validated-original-external-envelope-v5" if original_input else "validated-interpolated-external-envelope-v6"
    matching_segmentations = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
        if node.GetAttribute("SolidBody.InputVolumeID") == volume.GetID()
        and node.GetAttribute("SolidBody.PipelineVersion")
        == pipeline_version
        and node.GetAttribute("SolidBody.ConfigurationIdentity") == CONFIGURATION_IDENTITY
        and node.GetAttribute("SolidBody.SkinLayerVoxels") == str(SKIN_LAYER_VOXELS)
        and node.GetAttribute("SolidBody.SkinCloseRadiusMm") == str(SKIN_OPENING_CLOSE_RADIUS_MM)
        and node.GetAttribute("SolidBody.OuterBodyMode") == outer_body_mode
        and (node.GetAttribute("SolidBody.PipelineSpeed") or "normal") == speed
        and (node.GetAttribute("SolidBody.HigherOrderResampling") or "false") == str(higher_order_resampling).lower()
        and node.GetAttribute("SolidBody.VoxelPriority") in (None, json.dumps(VOXEL_CLASS_PRIORITY))
        and node.GetSegmentation().GetSegmentIdBySegmentName(BODY_NAME)
        and node.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
    ]
    if len(matching_segmentations) > 1:
        raise RuntimeError(
            "Multiple SolidBody segmentations reference %s. Resolve the "
            "duplicate results before resuming the pipeline."
            % volume.GetName()
        )
    existing_segmentation = (
        matching_segmentations[0] if matching_segmentations else None
    )
    if existing_segmentation is not None and existing_segmentation.GetAttribute(
        "SolidBody.PipelineStage"
    ) not in ("hollow_complete", "internal_complete", "air_complete", "fat_complete"):
        raise RuntimeError(
            "A prior SolidBody result for %s exists but is not at a safe "
            "resume stage. It was left unchanged; inspect or remove it "
            "manually before starting a fresh run."
            % volume.GetName()
        )

    progressDialog = qt.QProgressDialog(
        "Preparing segmentation...",
        "", 0, 9, slicer.util.mainWindow()
    )
    progressDialog.setWindowTitle("Gen3DModel")
    progressDialog.setCancelButton(None)
    progressDialog.setMinimumDuration(0)
    progressDialog.setAutoClose(False)
    progressDialog.setAutoReset(False)
    progressLabel = qt.QLabel("Preparing segmentation...")
    progressLabel.setTextFormat(qt.Qt.PlainText)
    progressLabel.setWordWrap(True)
    progressLabel.setAlignment(qt.Qt.AlignCenter)
    progressLabel.setMinimumHeight(160)
    progressDialog.setLabel(progressLabel)
    progressDialog.setFixedSize(650, 270)
    progressDialog.setWindowModality(qt.Qt.ApplicationModal)
    cancellation = PipelineCancellation()
    progressDialog.connect("canceled()", cancellation.cancel)
    progressDialog.show()
    slicer.app.processEvents()

    progress_started = time.monotonic()
    progress_state = {"stage": 1, "title": "Preparing the CT", "detail": "Reading the selected CT volume...", "started": progress_started}

    def updateProgress(message=None, stage=None, title=None):
        cancellation.check()
        if stage is not None and stage != progress_state["stage"]:
            progress_state["stage"] = stage
            progress_state["started"] = time.monotonic()
        if title is not None:
            progress_state["title"] = title
        if message is not None:
            progress_state["detail"] = message
        completed = progress_state["stage"] - 1
        now = time.monotonic()
        progressDialog.setValue(completed)
        progressLabel.setText(
            "Stage %d of 9: %s\n\n%s\n\n"
            "Elapsed: %s | This stage: %s | Speed: %s\n"
            "Workflow milestones: %d/9 (%d%%); not a time estimate.\n"
            "Please wait before interacting with Slicer."
            % (progress_state["stage"], progress_state["title"], progress_state["detail"],
               elapsed_text(now - progress_started), elapsed_text(now - progress_state["started"]), speed,
               completed, completed * 100 // 9)
        )
        slicer.app.processEvents()
        cancellation.check()

    def start_task_progress(task_name):
        task_stages = {
            "total": (3, "General organs and tissues"),
            "craniofacial_structures": (4, "Skull, jaw and teeth"),
            "headneck_bones_vessels": (5, "Head/neck bones and vessels"),
            "head_glands_cavities": (6, "Head glands, eyes and cavities"),
        }
        stage, title = task_stages.get(task_name, (progress_state["stage"], progress_state["title"]))
        updateProgress("Preparing TotalSegmentator task: %s" % task_name, stage=stage, title=title)

    updateProgress.start_task = start_task_progress
    updateProgress.check_cancelled = cancellation.check
    progressTimer = qt.QTimer(progressDialog)
    progressTimer.setInterval(1000)
    def refresh_progress():
        # Qt callbacks record cancellation; never throw across Qt's event loop.
        if cancellation.cancelled:
            progressTimer.stop()
        else:
            # updateProgress can process a close event. Check outside Qt callbacks.
            try:
                updateProgress()
            except BaseException as error:
                if not getattr(error, "pipeline_cancelled", False):
                    raise
                progressTimer.stop()
    progressTimer.connect("timeout()", refresh_progress)
    progressTimer.start()

    try:
        updateProgress("Reading the selected CT volume...")
        print("Pipeline target=%s; speed=%s; total quality=%s; body quality=%s; specialist head/neck tasks=normal."
              % (target, speed, total_quality, body_quality))
        if existing_segmentation is None:
            print(
                "Starting a new SolidBody result from validated input %s (%s); "
                "existing segmentations will be preserved."
                % (volume.GetName(), volume.GetID())
            )
        else:
            print(
                "Resuming existing SolidBody segmentation %s (%s) from "
                "validated input %s."
                % (
                    existing_segmentation.GetName(),
                    existing_segmentation.GetID(),
                    volume.GetName(),
                )
            )
        segmentation = existing_segmentation
        segmentation_object = None
        body_id = (
            segmentation.GetSegmentation().GetSegmentIdBySegmentName(BODY_NAME)
            if segmentation
            else None
        )
        removed_id = (
            segmentation.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
            if segmentation
            else None
        )
        existing_body = (
            slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, body_id, volume
            ).astype(bool)
            if segmentation
            else None
        )
        inferred_hollow = False
        resume_body = existing_segmentation is not None

        if resume_body:
            updateProgress("Restoring the completed Body and skin shell...", stage=2, title="Outer body, smoothing and skin shell")
            print("Found an existing Body and removed-bed result; resuming after Hollow instead of rebuilding it.")
            final_body = unpack_body_envelope(
                segmentation.GetAttribute("SolidBody.SkinEnvelope"), ct.shape
            )
            removed_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, removed_id, volume
            ).astype(bool)
            # An outward shell cannot reliably reconstruct its interior when
            # clipped by image edges. Restore the exact pre-shell envelope.
            if segmentation.GetAttribute("SolidBody.EnvelopeShape") != repr(tuple(ct.shape)):
                raise RuntimeError("The saved body envelope does not match the CT dimensions.")
            solid_body_mask = unpack_body_envelope(
                segmentation.GetAttribute("SolidBody.SolidEnvelope"), ct.shape
            )
            saved_cut_plane = segmentation.GetAttribute(
                "SolidBody.PosteriorCutPlaneRAS_Y"
            )
            cut_plane_ras_y = (
                float(saved_cut_plane) if saved_cut_plane else float("nan")
            )
            segmentation.CreateClosedSurfaceRepresentation()
        else:
            updateProgress("Building the outer body mask...", stage=2, title="Outer body, smoothing and skin shell")
            ijk_to_ras = vtk.vtkMatrix4x4()
            volume.GetIJKToRASMatrix(ijk_to_ras)
            if outer_body == 1:
                largest_body = create_totalsegmentator_outer_body(
                    slicer, volume, ct.shape, updateProgress, body_quality,
                    higher_order_resampling=higher_order_resampling,
                )
                removed_mask = np.zeros(ct.shape, dtype=bool)
                cut_plane_ras_y = float("nan")
            else:
                updateProgress("Finding the posterior bed-cut boundary...")
                largest_body, removed_mask, cut_plane_ras_y = create_manual_outer_body(
                    ct, ijk_to_ras, HU_MIN, POSTERIOR_CUT_DEPTH_MM
                )

            segmentation_name = slicer.mrmlScene.GenerateUniqueName(
                SEGMENTATION_NAME + "_" + volume.GetName()
            )
            segmentation = slicer.mrmlScene.AddNewNodeByClass(
                "vtkMRMLSegmentationNode", segmentation_name
            )
            segmentation.CreateDefaultDisplayNodes()
            segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
            print(
                "Created new segmentation %s (%s); reference geometry: %s (%s)."
                % (
                    segmentation.GetName(),
                    segmentation.GetID(),
                    volume.GetName(),
                    volume.GetID(),
                )
            )
            segmentation.SetAttribute("SolidBody.InputVolumeID", volume.GetID())
            if CONFIGURATION_IDENTITY is not None:
                segmentation.SetAttribute("SolidBody.ConfigurationIdentity", CONFIGURATION_IDENTITY)
            segmentation.SetAttribute(
                "SolidBody.InputVolumeName", volume.GetName()
            )
            segmentation.SetAttribute(
                "SolidBody.PipelineVersion", pipeline_version
            )
            segmentation.SetAttribute("SolidBody.InputTarget", "original" if original_input else target)
            segmentation.SetAttribute("SolidBody.PipelineSpeed", speed)
            segmentation.SetAttribute("SolidBody.HigherOrderResampling", str(higher_order_resampling).lower())
            seg = segmentation.GetSegmentation()
            body_id = seg.AddEmptySegment(BODY_NAME, BODY_NAME)
            removed_id = seg.AddEmptySegment(REMOVED_NAME, REMOVED_NAME)
            seg.GetSegment(body_id).SetColor(*SEGMENT_COLORS[BODY_NAME])
            seg.GetSegment(removed_id).SetColor(*SEGMENT_COLORS[REMOVED_NAME])
            slicer.util.updateSegmentBinaryLabelmapFromArray(largest_body.astype(np.uint8), segmentation, body_id, volume)
            slicer.util.updateSegmentBinaryLabelmapFromArray(removed_mask.astype(np.uint8), segmentation, removed_id, volume)
            segmentation.GetDisplayNode().SetSegmentVisibility(body_id, True)
            segmentation.GetDisplayNode().SetSegmentVisibility(removed_id, False)
            segmentation.CreateClosedSurfaceRepresentation()

        if not resume_body:
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            editor.setSegmentationNode(segmentation)
            editor.setSourceVolumeNode(volume)
            editor.setCurrentSegmentID(body_id)

            apply_segment_editor_effect(slicer, updateProgress, "Smoothing", {
                "SmoothingMethod": "MORPHOLOGICAL_OPENING",
                "KernelSizeMm": OPENING_MM,
            })
            apply_segment_editor_effect(slicer, updateProgress, "Smoothing", {
                "SmoothingMethod": "MORPHOLOGICAL_CLOSING",
                "KernelSizeMm": CLOSING_MM,
            })
            apply_segment_editor_effect(slicer, updateProgress, "Smoothing", {
                "SmoothingMethod": "GAUSSIAN",
                "GaussianStandardDeviationMm": GAUSSIAN_SIGMA_MM,
            })

            solid_body_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, body_id, volume
            ).astype(bool)
            solid_body_mask, _ = largest_island(solid_body_mask)
            solid_body_mask = build_external_body_envelope(
                solid_body_mask, volume.GetSpacing(), SKIN_OPENING_CLOSE_RADIUS_MM,
                update=updateProgress,
            )

            updateProgress("Creating the %d-voxel external skin layer..." % SKIN_LAYER_VOXELS)
            segmentation.SetAttribute("SolidBody.EnvelopeShape", repr(tuple(ct.shape)))
            segmentation.SetAttribute("SolidBody.SolidEnvelope", pack_body_envelope(solid_body_mask))
            segmentation.SetAttribute("SolidBody.SkinDirection", "outward")
            segmentation.SetAttribute("SolidBody.SkinMode", "voxels")
            segmentation.SetAttribute("SolidBody.SkinLayerVoxels", str(SKIN_LAYER_VOXELS))
            segmentation.SetAttribute("SolidBody.SkinCloseRadiusMm", str(SKIN_OPENING_CLOSE_RADIUS_MM))
            skin_shell = create_fixed_voxel_skin_shell(
                solid_body_mask, SKIN_LAYER_VOXELS,
            )
            segmentation.SetAttribute("SolidBody.SkinEnvelope", pack_body_envelope(skin_shell))
            if any(np.any(solid_body_mask.take(index, axis=axis))
                   for axis in range(3) for index in (0, -1)):
                print("The body reaches the CT boundary; outward skin is clipped to the available image field of view.")
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                skin_shell.astype(np.uint8), segmentation, body_id, volume
            )
            # Preserve every external boundary component: one-voxel faces may
            # connect only diagonally, so largest-island filtering can drop them.

            editor.setActiveEffectByName(None)
            segmentation.CreateClosedSurfaceRepresentation()
            final_body = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, body_id, volume
            ).astype(bool)

            segmentation.SetAttribute("SolidBody.PipelineStage", "hollow_complete")
            segmentation.SetAttribute(
                "SolidBody.PosteriorCutPlaneRAS_Y", str(cut_plane_ras_y)
            )

        if resume_body:
            saved_cut_plane = segmentation.GetAttribute("SolidBody.PosteriorCutPlaneRAS_Y")
            cut_plane_ras_y = float(saved_cut_plane) if saved_cut_plane else float("nan")

        segmentation.SetAttribute("SolidBody.OuterBodyMode", outer_body_mode)

        def keepLargestIsland():
            """Re-run after any optional Scissors touch-up to keep Body's largest island."""
            current_seg = segmentation
            current_body_id = current_seg.GetSegmentation().GetSegmentIdBySegmentName(BODY_NAME)
            current_removed_id = current_seg.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
            current_body = slicer.util.arrayFromSegmentBinaryLabelmap(current_seg, current_body_id, volume).astype(bool)
            largest_now, count_now = largest_island(current_body)
            if count_now == 0:
                raise RuntimeError("Body is empty. Undo the cut or rerun with a smaller posterior cut depth.")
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
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            editor.setSegmentationNode(segmentation)
            editor.setSourceVolumeNode(volume)
            editor.setCurrentSegmentID(body_id)
            editor.setActiveEffectByName(None)
        except Exception as exc:
            print("Could not clear the active Segment Editor effect: " + str(exc))

        spacing = volume.GetSpacing()
        voxel_ml = abs(spacing[0] * spacing[1] * spacing[2]) / 1000.0
        print(
            "Outer Body source: %s."
            % ("TotalSegmentator" if outer_body == 1 else "manual HU threshold")
        )
        print("Completed Opening, Closing, Gaussian, and fixed-voxel external skin generation.")
        print("CT: " + volume.GetName())
        if outer_body == 0:
            print("POSTERIOR_CUT_DEPTH_MM = %.1f mm; RAS Y cut plane = %.2f mm" % (POSTERIOR_CUT_DEPTH_MM, cut_plane_ras_y))
        print("Opening %.1f mm; Closing %.1f mm; Gaussian sigma %.1f mm; outer skin %d voxel layer(s)" %
              (OPENING_MM, CLOSING_MM, GAUSSIAN_SIGMA_MM, SKIN_LAYER_VOXELS))
        print("Final Body volume: %.1f mL" % (final_body.sum() * voxel_ml))
        print("RemovedBed_support volume: %.1f mL" % (removed_mask.sum() * voxel_ml))
        print("Green = %d-voxel closed external Body skin, including the retained body's posterior boundary; enclosed cavity walls are excluded." % SKIN_LAYER_VOXELS)
        if outer_body == 0:
            print("Existing HU_MIN and POSTERIOR_CUT_DEPTH_MM were preserved; new step sizes are adjustable at the top.")
        print("No Segment Editor effect is selected.")
        print("After optional edits, run: keepLargestIsland()")


        # Run internal-tissue extraction after Hollow and group the requested classes.
        # Pass speed explicitly to the extension; its visible radio-button state
        # does not override this API argument.
        def _add_final_segment(segment_name, mask, color, visible=True):
            if mask.shape != ct.shape:
                raise RuntimeError(
                    "Mask for '%s' does not match the selected CT geometry." % segment_name
                )
            # Preserve the selected task voxels in Bone, including outside the envelope.
            if segment_name != "Bone":
                mask = mask.astype(bool, copy=False) & solid_body_mask
            segment_id = segmentation.GetSegmentation().AddEmptySegment(
                segment_name, segment_name, SEGMENT_COLORS.get(segment_name, color)
            )
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                mask.astype(np.uint8), segmentation, segment_id, volume
            )
            segmentation.GetDisplayNode().SetSegmentVisibility(segment_id, visible)
            return segment_id


        extraction_state = {
            "failed": False,
            "internal_skipped": False,
            "fat_skipped": False,
            "air_skipped": False,
        }
        partition_verified = False

        def enforce_voxel_ownership(fill_gaps, air_cleanup=False):
            nonlocal partition_verified
            seg = segmentation.GetSegmentation()
            names = [seg.GetNthSegment(i).GetName() for i in range(seg.GetNumberOfSegments())]

            def read_mask(name):
                segment_id = seg.GetSegmentIdBySegmentName(name)
                return slicer.util.arrayFromSegmentBinaryLabelmap(segmentation, segment_id, volume)

            def write_mask(name, mask):
                segment_id = seg.GetSegmentIdBySegmentName(name)
                slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), segmentation, segment_id, volume)

            report = partition_voxels(
                read_mask, write_mask, names, VOXEL_CLASS_PRIORITY, solid_body_mask, final_body,
                fill_gaps=fill_gaps, diagnostic_name=REMOVED_NAME, update=updateProgress,
                air_minimum_size_voxels=AIR_MIN_ISLAND_VOXELS if fill_gaps or air_cleanup else 0,
            )
            segmentation.SetAttribute("SolidBody.VoxelPartitionAudit", json.dumps(report, sort_keys=True))
            segmentation.SetAttribute("SolidBody.VoxelPriority", json.dumps(VOXEL_CLASS_PRIORITY))
            segmentation.SetAttribute("SolidBody.VoxelPartitionComplete", "true" if fill_gaps else "false")
            partition_verified = fill_gaps
            if fill_gaps:
                air_report = report["classes"].get(AIR_LABEL_NAME, {})
                print("Air-only island cleanup: minimum=%d voxels; removed %d islands (%d voxels)."
                      % (AIR_MIN_ISLAND_VOXELS, air_report.get("small_air_islands_removed", 0),
                         air_report.get("small_air_voxels_removed", 0)))
                segmentation.SetAttribute("SolidBody.AirMinIslandVoxels", str(AIR_MIN_ISLAND_VOXELS))
            print("Voxel ownership audit: overlap=%d; unassigned=%d; outside=%d; final=%s."
                  % (report["overlap_voxels"], report["unassigned_voxels"], report["outside_voxels"], fill_gaps))

        def add_totalsegmentator_labels():
            try:
                updateProgress()
                print("Starting internal-tissue extraction after body Hollow and largest-island steps...")
                total_segmentation = run_total_task(
                    slicer, volume, "total", None, updateProgress,
                    total_quality, TS_CPU_ONLY,
                    higher_order_resampling=higher_order_resampling,
                )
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
                        updateProgress("Combining general tissue labels: %s..." % group_name)
                        group_mask = np.zeros(ct.shape, dtype=bool)
                        for segment_index in range(total_seg.GetNumberOfSegments()):
                            source_id = total_seg.GetNthSegmentID(segment_index)
                            if group_total_label(source_id) != group_name:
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
                    bone_id = create_bone_from_totalsegmentator(
                        slicer,
                        volume,
                        ct,
                        total_segmentation,
                        updateProgress,
                        progressLabel,
                        _add_final_segment,
                        higher_order_resampling=higher_order_resampling,
                    )
                finally:
                    if slicer.mrmlScene.GetNodeByID(total_segmentation.GetID()):
                        slicer.mrmlScene.RemoveNode(total_segmentation)
                    del total_segmentation
                    gc.collect()

                editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
                editor.setSegmentationNode(segmentation)
                editor.setSourceVolumeNode(volume)
                editor.setCurrentSegmentID(bone_id)
                editor.setActiveEffectByName(None)
                enforce_voxel_ownership(fill_gaps=False)
                segmentation.SetAttribute("SolidBody.InternalMappingVersion", INTERNAL_MAPPING_VERSION)
                segmentation.SetAttribute("SolidBody.PipelineStage", "internal_complete")

                print("Internal tissues, Bone, Eyes, Parotid, and Internal jugular vein extraction complete.")
                print("Unassigned non-bone labels were grouped into OtherOrg.")
                print("Bone uses selected TotalSegmentator labels and retains separate bone components.")
                print("The left/right autochthon labels were combined into Deep back muscle.")
            except Exception as extraction_error:
                message = "The outer body is complete, but internal-tissue and Bone extraction did not finish: %s" % extraction_error
                print(message)
                extraction_state["failed"] = True
                slicer.util.errorDisplay(message)

        def create_internal_air():
            """Create and verify cavity Air independently of residual Fat."""
            try:
                updateProgress("Creating the internal Air cavity...", stage=7, title="Internal air cavities")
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

                ijk_to_ras = vtk.vtkMatrix4x4()
                volume.GetIJKToRASMatrix(ijk_to_ras)
                air_mask, air_island_count = create_air_mask(
                    ct=ct,
                    solid_body_mask=solid_body_mask,
                    occupied_mask=occupied_before_air,
                    trachea_air_mask=trachea_air_mask,
                    ijk_to_ras=ijk_to_ras,
                    spacing_xyz=volume.GetSpacing(),
                    max_hu=AIR_MAX_HU,
                    padding_mm=AIR_PADDING_MM,
                    opening_close_mm=AIR_OPENING_CLOSE_MM,
                    length_from_top_mm=AIR_LENGTH_FROM_TOP_MM,
                )
                air_mask &= solid_body_mask

                other_org_id = segmentation_object.GetSegmentIdBySegmentName("OtherOrg")
                if other_org_id and np.any(air_mask):
                    other_org_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, other_org_id, volume
                    ).astype(bool)
                    other_org_mask &= ~air_mask
                    slicer.util.updateSegmentBinaryLabelmapFromArray(
                        other_org_mask.astype(np.uint8), segmentation, other_org_id, volume
                    )

                # Clear OtherOrg using the original candidates above so
                # trimmed Air stays available for the Fat fill.
                air_mask = trim_lateral_air(
                    air_mask, solid_body_mask, ijk_to_ras, AIR_LATERAL_MARGIN_MM
                )
                air_id = segmentation_object.AddEmptySegment(
                    AIR_LABEL_NAME, AIR_LABEL_NAME, SEGMENT_COLORS[AIR_LABEL_NAME]
                )
                slicer.util.updateSegmentBinaryLabelmapFromArray(
                    air_mask.astype(np.uint8), segmentation, air_id, volume
                )
                segmentation.GetDisplayNode().SetSegmentVisibility(air_id, True)
                print(
                    "Air combines all CT cavity components (<= %.1f HU) and TotalSegmentator trachea; opening close %.1f mm; contour clearance %.1f mm; superior-to-cutoff extent %.1f mm; left/right clearance %.1f mm; found %d candidate components (%d voxels retained)."
                    % (AIR_MAX_HU, AIR_OPENING_CLOSE_MM, AIR_PADDING_MM,
                       AIR_LENGTH_FROM_TOP_MM, AIR_LATERAL_MARGIN_MM, air_island_count, int(air_mask.sum()))
                )

                enforce_voxel_ownership(fill_gaps=False, air_cleanup=True)
                segmentation.CreateClosedSurfaceRepresentation()
                segmentation.SetAttribute("SolidBody.PipelineStage", "air_complete")
                segmentation.SetAttribute("SolidBody.AirProfile", AIR_PROFILE_VERSION)
                segmentation.SetAttribute("SolidBody.AirMinIslandVoxels", str(AIR_MIN_ISLAND_VOXELS))
            except Exception as air_error:
                extraction_state["failed"] = True
                slicer.util.errorDisplay("Air creation did not finish: %s" % air_error)

        def fill_remaining_as_fat():
            """Fill remaining space without rerunning or requiring Air creation."""
            try:
                segmentation_object = segmentation.GetSegmentation()
                previous_fat_id = segmentation_object.GetSegmentIdBySegmentName(FAT_LABEL_NAME)
                if previous_fat_id:
                    segmentation_object.RemoveSegment(previous_fat_id)
                updateProgress("Filling the remaining Body space as Fat...", stage=8, title="Fat filling")
                occupied = np.zeros(ct.shape, dtype=bool)
                for segment_index in range(segmentation_object.GetNumberOfSegments()):
                    source_id = segmentation_object.GetNthSegmentID(segment_index)
                    occupied |= slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, source_id, volume
                    ).astype(bool)
                fat_mask = create_fat_mask(solid_body_mask, occupied)
                fat_id = segmentation_object.AddEmptySegment(
                    "Fat", "Fat", SEGMENT_COLORS[FAT_LABEL_NAME]
                )
                slicer.util.updateSegmentBinaryLabelmapFromArray(
                    fat_mask.astype(np.uint8), segmentation, fat_id, volume
                )
                segmentation.GetDisplayNode().SetSegmentVisibility(fat_id, True)
                enforce_voxel_ownership(fill_gaps=True)
                segmentation.CreateClosedSurfaceRepresentation()
                editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
                editor.setSegmentationNode(segmentation)
                editor.setSourceVolumeNode(volume)
                editor.setActiveEffectByName(None)
                segmentation.SetAttribute("SolidBody.PipelineStage", "fat_complete")
                print(
                    "Fat assigned all previously unassigned voxels inside "
                    "the solid body envelope."
                )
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
        if not missing_internal and segmentation.GetAttribute("SolidBody.InternalMappingVersion") != INTERNAL_MAPPING_VERSION:
            missing_internal = ["Eyes (updated mapping includes both optic nerves)"]
        if missing_internal:
            print("Missing internal labels %s; the complete internal group will be rebuilt if you continue." % missing_internal)
        else:
            print("Verified all internal and Bone segment names are present; skipping that completed stage.")

        if missing_internal:
            updateProgress("Body and Hollow are complete. Waiting for your choice to continue...", stage=3, title="General organs and tissues")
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
            updateProgress("Reusing completed internal tissues and Bone.", stage=7, title="Internal air cavities")

        if not extraction_state["failed"] and not extraction_state["internal_skipped"]:
            segmentation_object = segmentation.GetSegmentation()
            names_after_internal = set(
                segmentation_object.GetNthSegment(i).GetName()
                for i in range(segmentation_object.GetNumberOfSegments())
            )
            internals_complete = all(name in names_after_internal for name in INTERNAL_LABEL_NAMES)
            fat_id = segmentation_object.GetSegmentIdBySegmentName(FAT_LABEL_NAME)
            air_id = segmentation_object.GetSegmentIdBySegmentName(AIR_LABEL_NAME)
            air_is_present = bool(
                air_id
                and segmentation.GetAttribute("SolidBody.AirProfile") == AIR_PROFILE_VERSION
                and segmentation.GetAttribute("SolidBody.AirMinIslandVoxels") == str(AIR_MIN_ISLAND_VOXELS)
                and segmentation.GetAttribute("SolidBody.PipelineStage") in ("air_complete", "fat_complete")
            )
            fat_is_present = bool(fat_id and segmentation.GetAttribute("SolidBody.PipelineStage") == "fat_complete")
            if internals_complete:
                if not air_is_present:
                    updateProgress("Waiting for your choice to create Air...", stage=7, title="Internal air cavities")
                    cancellation.check()
                    proceed_with_air = slicer.util.confirmYesNoDisplay(
                        "Internal tissues and Bone are complete.\n\nCreate internal Air cavities now?\n\n"
                        "Fat filling is a separate choice in the next popup.",
                        "Gen3DModel")
                    cancellation.check()
                    if proceed_with_air:
                        create_internal_air()
                    else:
                        extraction_state["air_skipped"] = True
                if not extraction_state["failed"] and not fat_is_present:
                    updateProgress("Waiting for your choice to fill Fat...", stage=8, title="Fat filling")
                    cancellation.check()
                    proceed_with_fat = slicer.util.confirmYesNoDisplay(
                        "Fill the remaining unassigned Body space as Fat?\n\n"
                        "Choose No to keep the current segments without residual Fat filling.\n"
                        "Any completed Air segment will be preserved.",
                        "Gen3DModel")
                    cancellation.check()
                    if proceed_with_fat:
                        fill_remaining_as_fat()
                    else:
                        extraction_state["fat_skipped"] = True
            elif not extraction_state["failed"]:
                extraction_state["failed"] = True
                slicer.util.errorDisplay(
                    "Internal extraction finished without all expected labels. Rerun the script to rebuild the complete internal group."
                )

        # Prepare the finished scene for review: show all segments except the
        # removed bed/support mask, and make the 3D surface translucent.
        all_stages_finished = not any(extraction_state.values())
        if all_stages_finished and not partition_verified:
            try:
                enforce_voxel_ownership(fill_gaps=True)
                segmentation.CreateClosedSurfaceRepresentation()
            except Exception as partition_error:
                extraction_state["failed"] = True
                all_stages_finished = False
                slicer.util.errorDisplay("Final voxel ownership verification failed: %s" % partition_error)
        updateProgress(
            "Preparing segment visibility and the final scene...",
            stage=9 if all_stages_finished else None,
            title="Final display" if all_stages_finished else None,
        )
        display_node = segmentation.GetDisplayNode()
        for segment_index in range(segmentation.GetSegmentation().GetNumberOfSegments()):
            segment_id = segmentation.GetSegmentation().GetNthSegmentID(segment_index)
            segment = segmentation.GetSegmentation().GetSegment(segment_id)
            if segment.GetName() in SEGMENT_COLORS:
                segment.SetColor(*SEGMENT_COLORS[segment.GetName()])
            display_node.SetSegmentVisibility(segment_id, segment_id != removed_id)
        display_node.SetOpacity3D(0.30)
        display_node.SetOpacity2DFill(0.30)
        display_node.SetOpacity2DOutline(0.30)
        slicer.app.processEvents()
        cancellation.check()

        if not extraction_state["failed"]:
            progressTimer.stop()
            if all_stages_finished:
                progressDialog.setValue(9)
            cancellation.check()
            progressDialog.disconnect("canceled()", cancellation.cancel)
            progressDialog.close()
            slicer.app.processEvents()
            if extraction_state["internal_skipped"]:
                completion_message = "The outer Body and Hollow are complete. The remaining steps were skipped. Processing has stopped; you may now use Slicer. Thank you."
            elif extraction_state["fat_skipped"]:
                completion_message = ("Internal tissues and Bone are complete. "
                                      + ("Air creation was skipped. " if extraction_state["air_skipped"] else "Air is complete and preserved. ")
                                      + "Fat filling was skipped. You may now use Slicer.")
            elif extraction_state["air_skipped"]:
                completion_message = "Internal tissues, Bone and Fat are complete. Additional Air cavity creation was skipped. You may now use Slicer."
            else:
                completion_message = "The full segmentation pipeline is complete: Body, internal tissues, Bone, Air, and Fat. Processing has finished; you may now use Slicer. Thank you."
            slicer.util.infoDisplay(completion_message, "Segmentation Pipeline Complete")

    finally:
        progressTimer.stop()
        progressDialog.close()
        slicer.app.processEvents()
