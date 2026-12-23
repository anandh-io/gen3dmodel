"""Build the bed-cut body, apply the requested cleanup, then add TS labels.

The pipeline creates the outer body, extracts internal tissues, creates a Bone
segment from selected TotalSegmentator labels, and fills the
remaining solid body envelope with an Other segment.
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
    AI_TITLE,
    DISPLAY_NAME,
    AIR_LABEL_NAME,
    TRACHEA_LABEL_NAME,
    AIR_LENGTH_FROM_TOP_MM,
    AIR_MAX_HU,
    AIR_MIN_ISLAND_VOXELS,
    AIR_OPENING_CLOSE_MM,
    AIR_PADDING_MM,
    AIR_LATERAL_MARGIN_MM,
    AIR_MAX_LATERAL_DISTANCE_MM,
    MIN_ISLAND_VOXELS,
    AIR_PROFILE_VERSION,
    BODY_NAME,
    CLOSING_MM,
    HOLLOW_THICKNESS_MM,
    AUTO_V2_JOINT_SMOOTHING,
    AUTO_V2_DISPLAY_SMOOTHING,
    BONE_TOOL,
    FAT_LABEL_NAME,
    GAUSSIAN_SIGMA_MM,
    SKIN_LAYER_VOXELS,
    SKIN_OPENING_CLOSE_RADIUS_MM,
    HU_MIN,
    INTERNAL_LABEL_NAMES,
    INTERNAL_MAPPING_VERSION,
    MANUAL_LABELS,
    OPENING_MM,
    POSTERIOR_CUT_DEPTH_MM,
    REMOVED_NAME,
    SEGMENTATION_NAME,
    SEGMENT_COLORS,
    segment_color,
    TOTAL_INDIVIDUAL_LABELS,
    MOOSE_EXCLUSIVE_LABELS,
    TS_CPU_ONLY,
    TS_GROUP_NAMES,
    VOXEL_CLASS_PRIORITY,
)
from .air_fat import create_air_mask, create_fat_mask, trim_lateral_air
from .bone import create_bone_from_totalsegmentator
from .moose import assert_moose_available
from .body import (
    create_manual_outer_body,
    create_auto_v2_outer_body,
    largest_auto_v2_island,
    fill_auto_v2_body,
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
from .partition import partition_voxels, reconcile_support
from .config import tasks
from .task_selection import bone_outputs, plan_tasks
from .rtstruct import rtstruct_gtv_mask


def _brainstem_available():
    """Use TotalSegmentator's local license check without forwarding credentials."""
    try:
        from totalsegmentator.config import has_valid_license_offline
    except ImportError:
        return False
    return has_valid_license_offline()[0] == "yes"


def _brainstem_mask(slicer, volume, update_progress, higher_order_resampling):
    # brain_structures runs at normal resolution. Only import the brainstem ID.
    raw = run_total_task(
        slicer, volume, "brain_structures", ["brainstem"], update_progress,
        "normal", TS_CPU_ONLY, higher_order_resampling=higher_order_resampling,
        required_nonzero_labels=(),
    )
    try:
        return slicer.util.arrayFromSegmentBinaryLabelmap(raw, "brainstem", volume).astype(bool)
    finally:
        slicer.mrmlScene.RemoveNode(raw)


def _body_segment_id(segmentation):
    """Return the new Body segment or a legacy BodyShell for resume support."""
    return (segmentation.GetSegmentIdBySegmentName(BODY_NAME)
            or segmentation.GetSegmentIdBySegmentName("BodyShell"))


def _cleanup_orphan_segment_hierarchy_items(slicer):
    """Remove Subject Hierarchy items whose segment no longer exists.

    Segment replacement can leave transient hierarchy items behind in some
    Slicer builds, especially after rollback nodes are removed.  They are not
    segmentation data; they only cause repeated VTK tooltip/color warnings.
    """
    try:
        hierarchy = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(
            slicer.mrmlScene
        )
        if hierarchy is None:
            return
        segment_attribute = slicer.vtkMRMLSubjectHierarchyConstants.GetSegmentIDAttributeName()
        item_ids = vtk.vtkIdList()
        hierarchy.GetItemChildren(hierarchy.GetSceneItemID(), item_ids, True)
        stale = []
        for index in range(item_ids.GetNumberOfIds()):
            item_id = item_ids.GetId(index)
            data_node = hierarchy.GetItemDataNode(item_id)
            if data_node is None or not data_node.IsA("vtkMRMLSegmentationNode"):
                continue
            segment_id = hierarchy.GetItemAttribute(item_id, segment_attribute)
            if not segment_id:
                continue
            if data_node.GetSegmentation().GetSegment(segment_id) is None:
                stale.append(item_id)
        for item_id in stale:
            hierarchy.RemoveItem(item_id)
        if stale:
            print("Removed %d orphaned segment hierarchy item(s)." % len(stale), flush=True)
    except Exception as error:
        # Hierarchy cleanup is diagnostic/UI hygiene only; never fail a valid
        # segmentation because a Slicer build lacks this optional API.
        print("Subject Hierarchy cleanup skipped: %s" % error, flush=True)


def confirm_continue_stop(message):
    popup = qt.QMessageBox(slicer.util.mainWindow())
    popup.setWindowTitle(AI_TITLE)
    popup.setIcon(qt.QMessageBox.Question)
    popup.setText(message)
    popup.setWindowModality(qt.Qt.ApplicationModal)
    continue_button = popup.addButton("Continue", qt.QMessageBox.AcceptRole)
    popup.addButton("Stop", qt.QMessageBox.RejectRole)
    popup.setDefaultButton(continue_button)
    try:
        popup.exec_()
        return popup.clickedButton() == continue_button
    finally:
        popup.deleteLater()


def run_pipeline(outer_body=2, target="original", speed="normal", higher_order_resampling=False):
    """Show preparation before validation, GTV conversion or rollback copies."""
    if slicer.app.property("Gen3DModelProcessing"):
        raise RuntimeError("Gen3DModel is already processing a task.")
    slicer.app.setProperty("Gen3DModelProcessing", True)
    progress = None
    owns_progress = False
    try:
        for widget in slicer.app.topLevelWidgets():
            if widget.objectName == "Gen3DModelProcessingProgress":
                progress = widget
                break
        if progress is None:
            progress = qt.QProgressDialog("Preparing segmentation...", "", 0, 0, slicer.util.mainWindow())
            progress.setObjectName("Gen3DModelProcessingProgress")
            progress.setWindowTitle(AI_TITLE)
            progress.setCancelButton(None)
            progress.setMinimumDuration(0)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            progress.setWindowModality(qt.Qt.ApplicationModal)
            owns_progress = True
        progress.show()
        slicer.app.processEvents()
        return _run_pipeline(outer_body, target, speed, higher_order_resampling, progress)
    finally:
        if progress is not None:
            progress.close()
            if owns_progress:
                progress.deleteLater()
        slicer.app.setProperty("Gen3DModelProcessing", False)


def _run_pipeline(outer_body, target, speed, higher_order_resampling, startup_progress):
    preflight_started = time.monotonic()
    preflight_stage = ["initialization", preflight_started]
    def preparation(message):
        now = time.monotonic()
        print("Gen3DModel startup: %s took %.3f s" % (preflight_stage[0], now - preflight_stage[1]), flush=True)
        preflight_stage[:] = [message, now]
        startup_progress.setLabelText(message)
        slicer.app.processEvents()

    preparation("Validating selected CT...")
    if outer_body not in (0, 1, 2):
        raise ValueError("outer_body must be 0 (Auto-v1), 2 (Auto-v2), or 1 (Model-v1).")
    if speed not in ("normal", "fast", "fastest"):
        raise ValueError("speed must be 'normal', 'fast', or 'fastest'.")
    if not isinstance(higher_order_resampling, bool):
        raise ValueError("higher_order_resampling must be a boolean.")
    total_quality = {"normal": "normal", "fast": "fast", "fastest": "faster"}[speed]
    body_quality = "normal" if speed == "normal" else "fast"
    outer_body_mode = {0: "manual", 1: "totalsegmentator", 2: "auto-v2"}[outer_body]

    try:
        volume = get_pipeline_ct(slicer, target)
        original_input = target in ("original", "2.5")
        ct = (validate_original_ct(slicer, volume) if original_input
              else validate_interpolated_ct(slicer, volume))
    except (MemoryError, RuntimeError, ValueError) as exc:
        slicer.util.errorDisplay(str(exc))
        raise

    preparation("Matching existing results and checking selected tasks...")
    pipeline_version = "grouped11-original-external-envelope-v1" if original_input else "grouped11-interpolated-external-envelope-v1"
    matching_segmentations = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
        if node.GetAttribute("SolidBody.InputVolumeID") == volume.GetID()
        and node.GetAttribute("SolidBody.PipelineVersion")
        == pipeline_version
        and node.GetAttribute("SolidBody.ConfigurationIdentity") == CONFIGURATION_IDENTITY
        and node.GetAttribute("SolidBody.MouthCavityCarveVersion") == "v2"
        and node.GetAttribute("SolidBody.SkinLayerVoxels") == str(SKIN_LAYER_VOXELS)
        and node.GetAttribute("SolidBody.SkinCloseRadiusMm") == str(SKIN_OPENING_CLOSE_RADIUS_MM)
        and node.GetAttribute("SolidBody.OuterBodyMode") == outer_body_mode
        and (outer_body != 2 or (
            node.GetAttribute("SolidBody.SkinThicknessMm") == str(SKIN_LAYER_VOXELS)
            and node.GetAttribute("SolidBody.AutoV2JointSmoothing") == str(AUTO_V2_JOINT_SMOOTHING)
            and node.GetAttribute("SolidBody.AutoV2DisplaySmoothing") == str(AUTO_V2_DISPLAY_SMOOTHING)
        ))
        and (node.GetAttribute("SolidBody.PipelineSpeed") or "normal") == speed
        and (node.GetAttribute("SolidBody.HigherOrderResampling") or "false") == str(higher_order_resampling).lower()
        and node.GetAttribute("SolidBody.VoxelPriority") in (None, json.dumps(VOXEL_CLASS_PRIORITY))
        and (((node.GetSegmentation().GetSegmentIdBySegmentName(BODY_NAME)
              or node.GetSegmentation().GetSegmentIdBySegmentName("BodyShell"))
              and node.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME))
             or node.GetAttribute("SolidBody.PartialWithoutBody") == "true")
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
    existing_names_for_plan = set()
    if existing_segmentation is not None:
        current = existing_segmentation.GetSegmentation()
        existing_names_for_plan = {current.GetNthSegment(i).GetName() for i in range(current.GetNumberOfSegments())}
    tissue_names = [name for name in INTERNAL_LABEL_NAMES if name != "Bone"]
    if "tissues" in tasks and not _brainstem_available():
        # Exclude it before planning replacement so an existing mask stays protected.
        tissue_names.remove("Brainstem")
        print("Brainstem skipped. Activate a TotalSegmentator license in Slicer for brain_structures.", flush=True)
    run_tasks, skipped_tasks = plan_tasks(
        tasks, existing_names_for_plan, tissue_names,
        lambda task, names: slicer.util.confirmYesNoDisplay(
            "%s already exists (%s).\n\nUpdate this task? Yes replaces its segments; No skips it."
            % (task.title(), ", ".join(names)), DISPLAY_NAME))
    if not run_tasks:
        slicer.util.infoDisplay("All selected tasks already exist and were skipped. No changes were made.", DISPLAY_NAME)
        return
    if existing_segmentation is not None and existing_segmentation.GetAttribute(
        "SolidBody.PipelineStage"
    ) not in ("hollow_complete", "internal_complete", "air_complete", "fat_complete", "partial_complete"):
        raise RuntimeError(
            "A prior SolidBody result for %s exists but is not at a safe "
            "resume stage. It was left unchanged; inspect or remove it "
            "manually before starting a fresh run."
            % volume.GetName()
        )

    preparation("Preparing selected RTSTRUCT GTV...")
    gtv_input = rtstruct_gtv_mask(slicer, volume) if "gtv" in run_tasks else None
    task_outputs = {"body": {BODY_NAME, REMOVED_NAME}, "gtv": {"GTV"}, "bone": bone_outputs(tissue_names),
                    "tissues": set(tissue_names), "air": {AIR_LABEL_NAME, TRACHEA_LABEL_NAME}}
    editable_names = set().union(*(task_outputs[name] for name in run_tasks))
    protected_names = existing_names_for_plan - editable_names
    planned_run_tasks = list(run_tasks)
    stopped_before = None
    rollback_node = None
    rollback_display = None
    rollback_display_id = None
    transaction_success = False
    preparation("Preparing rollback protection for existing results...")
    if existing_segmentation is not None:
        original_hide = existing_segmentation.GetHideFromEditors()
        original_save = existing_segmentation.GetSaveWithScene()
        rollback_display_id = existing_segmentation.GetDisplayNodeID()
        rollback_node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "Gen3DModel rollback")
        rollback_node.Copy(existing_segmentation)
        rollback_node.SetHideFromEditors(True)
        rollback_node.SetSaveWithScene(False)
        rollback_node.SetAndObserveDisplayNodeID(None)
        rollback_node.CreateDefaultDisplayNodes()
        rollback_node.GetDisplayNode().SetVisibility(False)
        if existing_segmentation.GetDisplayNode() is not None:
            rollback_display = slicer.vtkMRMLSegmentationDisplayNode()
            rollback_display.Copy(existing_segmentation.GetDisplayNode())

    preparation("Starting segmentation stages...")
    print("Gen3DModel startup total: %.3f s" % (time.monotonic() - preflight_started), flush=True)
    progressDialog = startup_progress
    # Use a quiet determinate bar.  The bar advances through a few meaningful
    # milestones, while its value is intentionally not shown as a percentage.
    progressDialog.setRange(0, 100)
    progressDialog.setWindowTitle(AI_TITLE)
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
    try:
        progress_bar = progressDialog.findChild(qt.QProgressBar)
        if progress_bar is not None:
            progress_bar.setTextVisible(False)
    except Exception:
        pass
    cancellation = PipelineCancellation()
    progressDialog.connect("canceled()", cancellation.cancel)
    progressDialog.show()
    slicer.app.processEvents()

    progress_started = time.monotonic()
    progress_state = {"stage": 1, "title": "Preparing the CT", "detail": "Reading the selected CT volume...", "started": progress_started, "value": 0, "target": 5}
    # Internal stage callbacks remain compatible with the existing pipeline;
    # these are deliberately broad UI milestones rather than a misleading ETA.
    milestone_values = {1: 5, 2: 18, 3: 32, 4: 47, 5: 61, 6: 73, 7: 84, 8: 93, 9: 100}

    def updateProgress(message=None, stage=None, title=None):
        cancellation.check()
        if stage is not None and stage != progress_state["stage"]:
            progress_state["stage"] = stage
            progress_state["started"] = time.monotonic()
            progress_state["target"] = milestone_values.get(stage, progress_state["target"])
        if title is not None:
            progress_state["title"] = title
        if message is not None:
            progress_state["detail"] = message
        if progress_state["value"] < progress_state["target"]:
            # Move one small step per refresh instead of jumping between
            # checkpoint values.  Long inference/CPU stages therefore look
            # active without displaying a fabricated percentage estimate.
            progress_state["value"] = min(progress_state["target"], progress_state["value"] + 1)
        now = time.monotonic()
        progressDialog.setValue(progress_state["value"])
        progressLabel.setText(
            "Loading…\n\n%s\n\n"
            "Elapsed: %s | This stage: %s\n"
            "Please wait before interacting with Slicer."
            % (progress_state["detail"], elapsed_text(now - progress_started),
               elapsed_text(now - progress_state["started"]))
        )
        slicer.app.processEvents()
        cancellation.check()

    def confirm_checkpoint(task, message):
        progressTimer.stop()
        progressDialog.hide()
        slicer.app.processEvents()
        try:
            return confirm_continue_stop(message)
        finally:
            progressDialog.show()
            progressTimer.start()
            updateProgress("Checkpoint: %s" % task.title())

    def stop_remaining_tasks(task, include_task=False):
        nonlocal run_tasks, protected_names, stopped_before
        index = run_tasks.index(task)
        remaining = run_tasks[index + (1 if include_task else 0):]
        restore_deferred_outputs(remaining)
        run_tasks = run_tasks[:index + (1 if include_task else 0)]
        if remaining:
            stopped_before = remaining[0]
        editable = set().union(*(task_outputs[name] for name in run_tasks)) if run_tasks else set()
        protected_names = existing_names_for_plan - editable
        print("Stopped before %s; remaining selected tasks were not run: %s."
              % (stopped_before.title() if stopped_before else task.title(),
                 ", ".join(name.title() for name in remaining) if remaining else "none"))

    def restore_deferred_outputs(remaining):
        if not remaining:
            return
        names = set().union(*(task_outputs[name] for name in remaining))
        current_segments = segmentation.GetSegmentation()
        original_segments = rollback_node.GetSegmentation() if rollback_node is not None else None
        for name in names:
            current_id = current_segments.GetSegmentIdBySegmentName(name)
            original_id = (
                original_segments.GetSegmentIdBySegmentName(name)
                if original_segments is not None else None
            )
            if current_id:
                current_segments.RemoveSegment(current_id)
            if not original_id:
                continue
            original_segment = original_segments.GetSegment(original_id)
            restored_id = current_segments.AddEmptySegment(
                name, original_segment.GetName(), original_segment.GetColor()
            )
            original_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                rollback_node, original_id, volume
            )
            slicer.util.updateSegmentBinaryLabelmapFromArray(
                original_mask.astype(np.uint8), segmentation, restored_id, volume
            )
            display = segmentation.GetDisplayNode()
            original_display = rollback_node.GetDisplayNode()
            if display is not None and original_display is not None:
                display.SetSegmentVisibility(
                    restored_id, original_display.GetSegmentVisibility(original_id)
                )

    def start_task_progress(task_name):
        task_stages = {
            "total": (3, "General organs and tissues"),
            "craniofacial_structures": (4, "Skull, jaw and teeth"),
            "headneck_bones_vessels": (5, "Head/neck bones and vessels"),
            "head_glands_cavities": (6, "Head glands, eyes and cavities"),
            "brain_structures": (6, "Brainstem"),
        }
        stage, title = task_stages.get(task_name, (progress_state["stage"], progress_state["title"]))
        updateProgress("Preparing %s task: %s" % (AI_TITLE, task_name), stage=stage, title=title)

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
        body_id = _body_segment_id(segmentation.GetSegmentation()) if segmentation else None
        removed_id = (
            segmentation.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
            if segmentation
            else None
        )
        existing_body = (
            slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, body_id, volume
            ).astype(bool)
            if segmentation and body_id
            else None
        )
        inferred_hollow = False
        without_body = "body" not in run_tasks and not body_id
        resume_body = existing_segmentation is not None and "body" not in run_tasks and not without_body

        if without_body:
            # Bone and RTSTRUCT GTV can be generated directly on the CT grid.
            # No thresholded body, skin, or placeholder output segment is created.
            if segmentation is None:
                segmentation = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", slicer.mrmlScene.GenerateUniqueName(SEGMENTATION_NAME + "_" + volume.GetName()))
                segmentation.CreateDefaultDisplayNodes()
                segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
            for key, value in {
                "InputVolumeID": volume.GetID(), "PipelineVersion": pipeline_version,
                "SkinLayerVoxels": str(SKIN_LAYER_VOXELS), "SkinCloseRadiusMm": str(SKIN_OPENING_CLOSE_RADIUS_MM),
                "PipelineSpeed": speed, "HigherOrderResampling": str(higher_order_resampling).lower(),
                "PartialWithoutBody": "true", "PipelineStage": "partial_complete",
            }.items():
                segmentation.SetAttribute("SolidBody." + key, value)
            if CONFIGURATION_IDENTITY is not None:
                segmentation.SetAttribute("SolidBody.ConfigurationIdentity", CONFIGURATION_IDENTITY)
            final_body = np.zeros(ct.shape, dtype=bool)
            solid_body_mask = np.zeros(ct.shape, dtype=bool)
            removed_mask = np.zeros(ct.shape, dtype=bool)
            cut_plane_ras_y = float("nan")
        elif resume_body:
            updateProgress("Restoring the completed Body and skin shell...", stage=2, title="Outer body, smoothing and skin shell")
            print("Found an existing Body and removed-bed result; resuming after Hollow instead of rebuilding it.")
            final_body = unpack_body_envelope(
                segmentation.GetAttribute("SolidBody.SkinEnvelope"), ct.shape
            )
            if not np.array_equal(existing_body, final_body):
                raise RuntimeError("Protected Body differs from the saved shell. Resolve the shell edit explicitly before continuing.")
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
                builder = create_auto_v2_outer_body if outer_body == 2 else create_manual_outer_body
                largest_body, removed_mask, cut_plane_ras_y = builder(
                    ct, ijk_to_ras, HU_MIN, POSTERIOR_CUT_DEPTH_MM
                )

            segmentation_name = slicer.mrmlScene.GenerateUniqueName(
                SEGMENTATION_NAME + "_" + volume.GetName()
            )
            if existing_segmentation is None:
                segmentation = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", segmentation_name)
                segmentation.CreateDefaultDisplayNodes()
            else:
                segmentation = existing_segmentation
                segmentation.SetAttribute("SolidBody.PipelineStage", "body_update_in_progress")
                for name in (BODY_NAME, REMOVED_NAME):
                    old_id = segmentation.GetSegmentation().GetSegmentIdBySegmentName(name)
                    if old_id:
                        segmentation.GetSegmentation().RemoveSegment(old_id)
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
            if outer_body != 2:
                segmentation.CreateClosedSurfaceRepresentation()
            # Auto-v2 builds its display surface only after voxel cleanup/Hollow.
            # Joint smoothing generates its own mesh independently.

        if not resume_body and not without_body:
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            editor.setSegmentationNode(segmentation)
            editor.setSourceVolumeNode(volume)
            editor.setCurrentSegmentID(body_id)
            if outer_body == 2:
                parameters = editor.mrmlSegmentEditorNode()
                parameters.SetOverwriteMode(slicer.vtkMRMLSegmentEditorNode.OverwriteNone)
                parameters.SetMaskMode(slicer.vtkMRMLSegmentationNode.EditAllowedEverywhere)
                parameters.SetMasterVolumeIntensityMask(False)

            apply_segment_editor_effect(slicer, updateProgress, "Smoothing", {
                "SmoothingMethod": "MORPHOLOGICAL_OPENING",
                "KernelSizeMm": OPENING_MM,
            })
            if outer_body == 2:
                # Auto-v2 never uses the legacy Closing/Gaussian stages.
                prepared = fill_auto_v2_body(
                    slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, body_id, volume
                    ).astype(bool)
                )
                slicer.util.updateSegmentBinaryLabelmapFromArray(
                    prepared.astype(np.uint8), segmentation, body_id, volume
                )
                apply_segment_editor_effect(slicer, updateProgress, "Smoothing", {
                    "SmoothingMethod": "JOINT_TAUBIN",
                    "JointTaubinSmoothingFactor": AUTO_V2_JOINT_SMOOTHING,
                })
                solid_body_mask = fill_auto_v2_body(
                    slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, body_id, volume
                    ).astype(bool)
                )
            else:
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

            # The outer result is intentionally a completely closed shell.
            # Oral, nasal, sinus, airway and facial cavities are handled later
            # by the dedicated Air output and are not carved into Body.
            print("Closed outer shell: no mouth or internal cavity openings.", flush=True)
            segmentation.SetAttribute("SolidBody.MouthCavityCarveVersion", "v2")
            segmentation.SetAttribute("SolidBody.MouthCavityCarveVoxels", "0")

            updateProgress("Creating the %d-voxel external skin layer..." % SKIN_LAYER_VOXELS)
            segmentation.SetAttribute("SolidBody.EnvelopeShape", repr(tuple(ct.shape)))
            segmentation.SetAttribute("SolidBody.SolidEnvelope", pack_body_envelope(solid_body_mask))
            segmentation.SetAttribute("SolidBody.SkinDirection", "outward")
            segmentation.SetAttribute("SolidBody.SkinMode", "voxels")
            segmentation.SetAttribute("SolidBody.SkinLayerVoxels", str(SKIN_LAYER_VOXELS))
            segmentation.SetAttribute("SolidBody.SkinCloseRadiusMm", str(SKIN_OPENING_CLOSE_RADIUS_MM))
            if outer_body == 2:
                # A single true external voxel layer avoids internal cavity
                # surfaces and keeps the shell geometrically predictable.
                skin_shell = create_fixed_voxel_skin_shell(
                    solid_body_mask, SKIN_LAYER_VOXELS,
                )
                segmentation.SetAttribute("SolidBody.SkinMode", "voxels")
                segmentation.SetAttribute("SolidBody.SkinThicknessMm", str(SKIN_LAYER_VOXELS))
                segmentation.SetAttribute("SolidBody.AutoV2JointSmoothing", str(AUTO_V2_JOINT_SMOOTHING))
                segmentation.SetAttribute("SolidBody.AutoV2DisplaySmoothing", str(AUTO_V2_DISPLAY_SMOOTHING))
                segmentation.GetSegmentation().SetConversionParameter(
                    "Smoothing factor", str(AUTO_V2_DISPLAY_SMOOTHING)
                )
            else:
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

            if not np.array_equal(final_body, skin_shell):
                raise RuntimeError("Body shell verification failed before tissue extraction.")
            segmentation.SetAttribute("SolidBody.PartialWithoutBody", None)
            segmentation.SetAttribute(
                "SolidBody.PosteriorCutPlaneRAS_Y", str(cut_plane_ras_y)
            )

        # Support was derived before smoothing and outward skin growth. Repair
        # old checkpoints too, before a costly inference run can start.
        if not without_body:
            def read_support():
                return slicer.util.arrayFromSegmentBinaryLabelmap(segmentation, removed_id, volume)

            def write_support(mask):
                slicer.util.updateSegmentBinaryLabelmapFromArray(
                    mask.astype(np.uint8), segmentation, removed_id, volume
                )

            removed_mask, trimmed = reconcile_support(
                read_support(), solid_body_mask, final_body, write_support, read_support
            )
            if trimmed:
                print("Support cleanup: removed %d voxels inside the body or skin." % trimmed, flush=True)
            if not resume_body:
                segmentation.SetAttribute("SolidBody.PipelineStage", "hollow_complete")

        segmentation.SetAttribute("SolidBody.OuterBodyMode", outer_body_mode)

        def keepLargestIsland():
            """Re-run after any optional Scissors touch-up to keep Body's largest island."""
            current_seg = segmentation
            current_body_id = _body_segment_id(current_seg.GetSegmentation())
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
            % ({0: "Auto-v1", 1: "Model-v1 (TotalSegmentator)", 2: "Auto-v2"}[outer_body])
        )
        print("Body was not selected: generating only GTV/Bone on the CT grid." if without_body else "Body envelope and external shell are available.")
        print("CT: " + volume.GetName())
        if outer_body in (0, 2):
            print("POSTERIOR_CUT_DEPTH_MM = %.1f mm; RAS Y cut plane = %.2f mm" % (POSTERIOR_CUT_DEPTH_MM, cut_plane_ras_y))
        if outer_body == 2:
            print("Auto-v2: Opening %.1f mm; Joint smoothing %.2f; no Closing/Gaussian; external shell %d voxel; display smoothing %.2f" %
                  (OPENING_MM, AUTO_V2_JOINT_SMOOTHING, SKIN_LAYER_VOXELS, AUTO_V2_DISPLAY_SMOOTHING))
        else:
            print("Opening %.1f mm; Closing %.1f mm; Gaussian sigma %.1f mm; outer skin %d voxel layer(s)" %
                  (OPENING_MM, CLOSING_MM, GAUSSIAN_SIGMA_MM, SKIN_LAYER_VOXELS))
        print("Final Body volume: %.1f mL" % (final_body.sum() * voxel_ml))
        print("Support reference volume: %.1f mL" % (removed_mask.sum() * voxel_ml))
        print("Green = outward Body skin; Auto-v2 uses millimeters, legacy methods use voxel layers.")
        if outer_body in (0, 2):
            print("Existing HU_MIN and POSTERIOR_CUT_DEPTH_MM were preserved; new step sizes are adjustable at the top.")
        print("No Segment Editor effect is selected.")
        print("After optional edits, run: keepLargestIsland()")

        if "body" in run_tasks and not confirm_checkpoint(
                "body",
                "Body is ready for review.\n\nContinue to the remaining selected tasks, or Stop and keep this Body result?"):
            stop_remaining_tasks("body", include_task=True)

        # Run internal-tissue extraction after Hollow and group the requested classes.
        # Pass speed explicitly to the extension; its visible radio-button state
        # does not override this API argument.
        def _add_final_segment(segment_name, mask, color, visible=True):
            if segment_name == "Bone" and "bone" not in run_tasks:
                return segmentation.GetSegmentation().GetSegmentIdBySegmentName("Bone")
            if (segment_name not in ("Bone", AIR_LABEL_NAME)
                    and "tissues" not in run_tasks
                    and not ("bone" in run_tasks and segment_name in task_outputs["bone"])):
                return None
            if segment_name == AIR_LABEL_NAME and ("air" not in run_tasks or segmentation.GetSegmentation().GetSegmentIdBySegmentName(AIR_LABEL_NAME)):
                return None
            if mask.shape != ct.shape:
                raise RuntimeError(
                    "Mask for '%s' does not match the selected CT geometry." % segment_name
                )
            # Every internal class must stay inside the saved body envelope.
            if not without_body:
                mask = mask.astype(bool, copy=False) & solid_body_mask
            segments = segmentation.GetSegmentation()
            existing_id = segments.GetSegmentIdBySegmentName(segment_name)
            if existing_id:
                raise RuntimeError("Duplicate final output class: " + segment_name)
            else:
                segment_id = segments.AddEmptySegment(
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
        pending_trachea_mask = None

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
                minimum_island_voxels=MIN_ISLAND_VOXELS,
                locked_names=protected_names,
            )
            segmentation.SetAttribute("SolidBody.VoxelPartitionAudit", json.dumps(report, sort_keys=True))
            segmentation.SetAttribute("SolidBody.VoxelPriority", json.dumps(VOXEL_CLASS_PRIORITY))
            segmentation.SetAttribute("SolidBody.EffectiveVoxelPriority", json.dumps(report["effective_priority"]))
            segmentation.SetAttribute("SolidBody.VoxelPartitionComplete", "true" if fill_gaps else "false")
            partition_verified = fill_gaps
            if fill_gaps:
                air_report = report["classes"].get(AIR_LABEL_NAME, {})
                print("Combined airway island cleanup: minimum=%d voxels; removed %d islands (%d voxels)."
                      % (AIR_MIN_ISLAND_VOXELS, air_report.get("small_air_islands_removed", 0),
                         air_report.get("small_air_voxels_removed", 0)))
                segmentation.SetAttribute("SolidBody.AirMinIslandVoxels", str(AIR_MIN_ISLAND_VOXELS))
            print("Voxel ownership audit: overlap=%d; unassigned=%d; outside=%d; final=%s."
                  % (report["overlap_voxels"], report["unassigned_voxels"], report["outside_voxels"], fill_gaps))

        def add_totalsegmentator_labels():
            nonlocal pending_trachea_mask
            try:
                updateProgress()
                print("Starting internal-tissue extraction after body Hollow and largest-island steps...")
                total_segmentation = run_total_task(
                    # Keep the normal full-folder importer for the general task:
                    # it is the established path that preserves the NIfTI
                    # orientation/reference geometry exactly.
                    slicer, volume, "total", None, updateProgress,
                    total_quality, TS_CPU_ONLY,
                    higher_order_resampling=higher_order_resampling,
                )
                try:
                    total_seg = total_segmentation.GetSegmentation()
                    general_label_count = total_seg.GetNumberOfSegments()
                    if general_label_count == 0:
                        raise RuntimeError("General TotalSegmentator predictions are empty; no tissue outputs were committed.")
                    colors = SEGMENT_COLORS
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
                    if total_seg.GetNumberOfSegments() != general_label_count:
                        raise RuntimeError("General prediction labels changed during Bone extraction. Tissue assembly stopped to prevent empty results.")
                    # Merge one final class at a time to limit temporary memory use.
                    # Only explicitly supported TotalSegmentator classes are imported.
                    for group_name in TS_GROUP_NAMES:
                        if group_name == TRACHEA_LABEL_NAME and "air" not in run_tasks:
                            continue
                        if group_name != TRACHEA_LABEL_NAME and "tissues" not in run_tasks:
                            continue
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
                        if group_name == TRACHEA_LABEL_NAME:
                            # Trachea is held separately until the Air checkpoint is accepted.
                            pending_trachea_mask = group_mask
                        else:
                            _add_final_segment(group_name, group_mask, colors[group_name], visible=True)
                        del group_mask
                    # Preserve selected TotalSegmentator structures as their
                    # own final segments instead of merging/discarding them.
                    for segment_index in range(total_seg.GetNumberOfSegments()):
                        source_id = total_seg.GetNthSegmentID(segment_index)
                        individual_name = group_total_label(source_id)
                        if (individual_name not in TOTAL_INDIVIDUAL_LABELS
                                or individual_name in MOOSE_EXCLUSIVE_LABELS):
                            continue
                        source_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                            total_segmentation, source_id, volume
                        ).astype(bool)
                        if np.any(source_mask):
                            _add_final_segment(individual_name, source_mask,
                                               SEGMENT_COLORS.get(individual_name, segment_color(individual_name)),
                                               visible=True)
                        del source_mask
                finally:
                    if slicer.mrmlScene.GetNodeByID(total_segmentation.GetID()):
                        slicer.mrmlScene.RemoveNode(total_segmentation)
                    del total_segmentation
                    gc.collect()

                if "tissues" in run_tasks and "Brainstem" in tissue_names:
                    mask = _brainstem_mask(slicer, volume, updateProgress, higher_order_resampling)
                    if not np.any(mask):
                        print("brain_structures returned an empty Brainstem mask for this CT.", flush=True)
                    _add_final_segment("Brainstem", mask, SEGMENT_COLORS["Brainstem"])
                    del mask

                editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
                editor.setSegmentationNode(segmentation)
                editor.setSourceVolumeNode(volume)
                if bone_id:
                    editor.setCurrentSegmentID(bone_id)
                editor.setActiveEffectByName(None)
                # Defer the full-volume ownership pass to the single final
                # finalization step after all selected stages are complete.
                segmentation.SetAttribute("SolidBody.InternalMappingVersion", INTERNAL_MAPPING_VERSION)
                segmentation.SetAttribute("SolidBody.PipelineStage", "internal_complete")

                print("Selected inference outputs complete: %s." % ", ".join(task for task in ("bone", "tissues") if task in run_tasks))
                print("Unsupported non-bone TotalSegmentator labels were excluded from the final label set.")
                print("Bone uses selected TotalSegmentator labels and retains separate bone components.")
                print("Deep back muscle predictions are discarded; Spinal cord is retained as SpinalCord.")
            except Exception as extraction_error:
                message = "The outer body is complete, but internal-tissue and Bone extraction did not finish: %s" % extraction_error
                print(message)
                extraction_state["failed"] = True
                slicer.util.errorDisplay(message)

        def create_internal_air():
            """Use the same airway geometry for separate Air and Trachea segments."""
            nonlocal pending_trachea_mask
            try:
                updateProgress("Creating Air and Trachea...", stage=7, title="Air and Trachea")
                segmentation_object = segmentation.GetSegmentation()
                trachea_air_mask = pending_trachea_mask
                pending_trachea_mask = None
                if trachea_air_mask is None:
                    # Air may be selected independently of Bone/Tissues. In
                    # that case explicitly run the TotalSegmentator `total`
                    # task for its trachea label instead of silently falling
                    # back to HU thresholding alone.
                    updateProgress("Preparing TotalSegmentator trachea...", stage=7, title="Air and Trachea")
                    trachea_segmentation = run_total_task(
                        slicer, volume, "total", ["trachea"], updateProgress,
                        total_quality, TS_CPU_ONLY,
                        higher_order_resampling=higher_order_resampling,
                        required_nonzero_labels=["trachea"],
                    )
                    try:
                        trachea_seg = trachea_segmentation.GetSegmentation()
                        trachea_id = ("trachea" if trachea_seg.GetSegment("trachea") is not None
                                      else trachea_seg.GetSegmentIdBySegmentName("trachea"))
                        if not trachea_id:
                            raise RuntimeError("TotalSegmentator did not return a trachea segment.")
                        trachea_air_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                            trachea_segmentation, trachea_id, volume
                        ).astype(bool)
                    finally:
                        if slicer.mrmlScene.GetNodeByID(trachea_segmentation.GetID()):
                            slicer.mrmlScene.RemoveNode(trachea_segmentation)
                        del trachea_segmentation
                        gc.collect()
                occupied_before_air = np.zeros(ct.shape, dtype=bool)
                for segment_index in range(segmentation_object.GetNumberOfSegments()):
                    source_id = segmentation_object.GetNthSegmentID(segment_index)
                    source_name = segmentation_object.GetSegment(source_id).GetName()
                    if source_name in task_outputs["air"]:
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

                air_mask = trim_lateral_air(
                    air_mask, solid_body_mask, ijk_to_ras, AIR_LATERAL_MARGIN_MM,
                    seed_mask=trachea_air_mask,
                    max_seed_distance_mm=AIR_MAX_LATERAL_DISTANCE_MM,
                )
                # Preserve the existing height and lateral limits. Only voxels inside
                # the retained airway may be assigned to the predicted trachea.
                trachea = air_mask & trachea_air_mask
                for name in (TRACHEA_LABEL_NAME, AIR_LABEL_NAME):
                    previous = segmentation_object.GetSegmentIdBySegmentName(name)
                    if previous:
                        segmentation_object.RemoveSegment(previous)
                    segment_id = segmentation_object.AddEmptySegment(name, name, SEGMENT_COLORS[name])
                    candidate = trachea if name == TRACHEA_LABEL_NAME else air_mask & ~trachea
                    slicer.util.updateSegmentBinaryLabelmapFromArray(
                        candidate.astype(np.uint8), segmentation, segment_id, volume
                    )
                    segmentation.GetDisplayNode().SetSegmentVisibility(segment_id, True)
                print(
                    "Air and Trachea candidates (CT <= %.1f HU plus TotalSegmentator trachea); opening close %.1f mm; contour clearance %.1f mm; superior-to-cutoff extent %.1f mm; left/right clearance %.1f mm; found %d candidate components (%d voxels retained)."
                    % (AIR_MAX_HU, AIR_OPENING_CLOSE_MM, AIR_PADDING_MM,
                       AIR_LENGTH_FROM_TOP_MM, AIR_LATERAL_MARGIN_MM, air_island_count, int(air_mask.sum()))
                )

                # Ownership verification and surface generation are deferred
                # until the single finalization pass below.  Running them here
                # and again after Air used to duplicate the most expensive
                # full-volume CPU work without changing the resulting masks.
                segmentation.SetAttribute("SolidBody.PipelineStage", "air_complete")
                segmentation.SetAttribute("SolidBody.AirProfile", AIR_PROFILE_VERSION)
                segmentation.SetAttribute("SolidBody.AirMinIslandVoxels", str(AIR_MIN_ISLAND_VOXELS))
            except Exception as air_error:
                extraction_state["failed"] = True
                slicer.util.errorDisplay("Air and Trachea creation did not finish: %s" % air_error)

        def fill_remaining_as_fat():
            """Fill remaining space without rerunning or requiring Air creation."""
            try:
                segmentation_object = segmentation.GetSegmentation()
                previous_fat_id = segmentation_object.GetSegmentIdBySegmentName(FAT_LABEL_NAME)
                if previous_fat_id:
                    segmentation_object.RemoveSegment(previous_fat_id)
                updateProgress("Filling the remaining Body space as Other...", stage=8, title="Other filling")
                occupied = np.zeros(ct.shape, dtype=bool)
                for segment_index in range(segmentation_object.GetNumberOfSegments()):
                    source_id = segmentation_object.GetNthSegmentID(segment_index)
                    occupied |= slicer.util.arrayFromSegmentBinaryLabelmap(
                        segmentation, source_id, volume
                    ).astype(bool)
                fat_mask = create_fat_mask(solid_body_mask, occupied)
                fat_id = segmentation_object.AddEmptySegment(
                    FAT_LABEL_NAME, FAT_LABEL_NAME, SEGMENT_COLORS[FAT_LABEL_NAME]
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
                    "Other assigned all previously unassigned voxels inside "
                    "the solid body envelope."
                )
            except Exception as fat_error:
                message = "Internal tissues and Bone are complete, but Other filling did not finish: %s" % fat_error
                print(message)
                extraction_state["failed"] = True
                slicer.util.errorDisplay(message)

        # Execute the confirmed task plan in the fixed anatomical stage order.
        if "gtv" in run_tasks:
            updateProgress("Importing the RTSTRUCT tumor contour...", stage=3, title="GTV tumor contour")
            tumor_mask, source = gtv_input
            tumor_mask = tumor_mask & ~final_body
            if not np.any(tumor_mask):
                raise RuntimeError("No GTV voxels remain after reserving the preserved shell.")
            seg = segmentation.GetSegmentation()
            previous = seg.GetSegmentIdBySegmentName("GTV")
            if previous:
                seg.RemoveSegment(previous)
            tumor_id = seg.AddEmptySegment("GTV", "GTV", SEGMENT_COLORS["GTV"])
            slicer.util.updateSegmentBinaryLabelmapFromArray(tumor_mask.astype(np.uint8), segmentation, tumor_id, volume)
            segmentation.GetDisplayNode().SetSegmentVisibility(tumor_id, True)
            segmentation.SetAttribute("SolidBody.GTVSource", json.dumps(source))
        if "bone" in run_tasks or "tissues" in run_tasks:
            # Fail before starting inference only when the Skeleton library
            # is selected. Core library mode deliberately preserves the
            # TotalSegmentator fallback and does not require MOOSE.
            if BONE_TOOL == "skeleton":
                assert_moose_available()
            seg = segmentation.GetSegmentation()
            replace_names = ([] if "bone" not in run_tasks else sorted(task_outputs["bone"])) + ([] if "tissues" not in run_tasks else tissue_names)
            for name in replace_names:
                old_id = seg.GetSegmentIdBySegmentName(name)
                if old_id:
                    seg.RemoveSegment(old_id)
            add_totalsegmentator_labels()
        if not extraction_state["failed"] and "air" in run_tasks:
            if confirm_checkpoint(
                    "air",
                    "The selected TotalSegmentator tasks are complete.\n\nContinue with Air and Trachea creation, or Stop and keep the completed results?"):
                create_internal_air()
            else:
                stop_remaining_tasks("air")
        if not extraction_state["failed"]:
            _cleanup_orphan_segment_hierarchy_items(slicer)
            finalization_started = time.monotonic()
            body_only_checkpoint = (
                stopped_before is not None
                and not any(task in run_tasks for task in ("bone", "tissues", "air"))
            )
            if body_only_checkpoint:
                # The user stopped at the Hollow checkpoint. Do not run the
                # full ownership pass: it can clip preserved internal/manual
                # segments against the newly reviewed outer shell.
                partition_verified = True
                print("Body checkpoint kept unchanged; skipped internal voxel ownership.", flush=True)
            else:
                enforce_voxel_ownership(fill_gaps=False, air_cleanup="air" in run_tasks)
            # The final pass above is the authoritative ownership check.  Mark
            # it complete so the display-preparation block does not run the
            # same full-volume partition a second time.
            partition_verified = True
            print("Gen3DModel timing: final voxel ownership verification took %.3f s" % (time.monotonic() - finalization_started), flush=True)
            if rollback_node is not None and not body_only_checkpoint:
                for name in protected_names:
                    original_id = rollback_node.GetSegmentation().GetSegmentIdBySegmentName(name)
                    current_id = segmentation.GetSegmentation().GetSegmentIdBySegmentName(name)
                    expected = slicer.util.arrayFromSegmentBinaryLabelmap(
                        rollback_node, original_id, volume
                    ).astype(bool)
                    if not without_body and name == REMOVED_NAME:
                        # Only reference voxels inside the saved body may have changed.
                        expected &= ~(solid_body_mask | final_body)
                    elif not without_body and name not in (BODY_NAME, "BodyShell"):
                        expected &= solid_body_mask | final_body
                    if not current_id or not np.array_equal(
                        expected,
                        slicer.util.arrayFromSegmentBinaryLabelmap(segmentation, current_id, volume)):
                        raise RuntimeError("Protected manual segment changed: %s. Previous results will be restored." % name)
            # Add empty segments after ownership checks, without allocating full CT masks.
            if "tissues" in run_tasks:
                segments = segmentation.GetSegmentation()
                for name in MANUAL_LABELS:
                    if not segments.GetSegmentIdBySegmentName(name):
                        if not segments.AddEmptySegment(name, name, SEGMENT_COLORS[name]):
                            raise RuntimeError("Could not create manual segment " + name)
            surface_started = time.monotonic()
            segmentation.CreateClosedSurfaceRepresentation()
            print("Gen3DModel timing: final closed-surface generation took %.3f s" % (time.monotonic() - surface_started), flush=True)
        extraction_state["air_skipped"] = "air" not in run_tasks
        extraction_state["fat_skipped"] = False
        not_run_tasks = [task for task in planned_run_tasks if task not in run_tasks]
        segmentation.SetAttribute("SolidBody.LastRunTasks", json.dumps(run_tasks))
        segmentation.SetAttribute("SolidBody.LastSkippedTasks", json.dumps(skipped_tasks + not_run_tasks))
        segmentation.SetAttribute("SolidBody.LastStoppedBefore", stopped_before or "")

        # Prepare the finished scene for review: show all segments except the
        # removed bed/support mask, and make the 3D surface translucent.
        all_stages_finished = not any(extraction_state.values())
        if all_stages_finished and not partition_verified:
            try:
                enforce_voxel_ownership(fill_gaps=False, air_cleanup="air" in run_tasks)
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
            if segment.GetName() not in MANUAL_LABELS:
                segment.SetColor(*SEGMENT_COLORS.get(segment.GetName(), segment_color(segment.GetName())))
            if segment.GetName() not in protected_names:
                display_node.SetSegmentVisibility(segment_id, segment_id != removed_id)
        if existing_segmentation is None:
            display_node.SetOpacity3D(1.0 if outer_body == 2 else 0.30)
            display_node.SetOpacity2DFill(0.35 if outer_body == 2 else 0.30)
            display_node.SetOpacity2DOutline(0.30)
        support_id = segmentation.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
        if support_id:
            # Reference-only means excluded from training, not impossible to view.
            # The general visibility eye still defaults off for Support.
            display_node.SetSegmentVisibility3D(support_id, True)
            support_segment = segmentation.GetSegmentation().GetSegment(support_id)
            surface = support_segment.GetRepresentation("Closed surface")
            support_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                segmentation, support_id, volume
            ).astype(bool)
            if support_mask.any() and (surface is None or surface.GetNumberOfPoints() == 0):
                # Recover surfaces emptied by the previous reference-only policy.
                segmentation.RemoveClosedSurfaceRepresentation()
                segmentation.CreateClosedSurfaceRepresentation()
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
            completion_message = "Completed tasks: %s." % ", ".join(task.title() for task in run_tasks)
            if skipped_tasks:
                completion_message += "\nExisting tasks skipped: " + ", ".join(task.title() for task in skipped_tasks)
            if stopped_before:
                completion_message += "\nStopped before %s; remaining selected tasks were not run." % stopped_before.title()
            completion_message += ("\nExclusive voxel ownership verified; no Body was generated." if without_body
                                   else "\nThe preserved shell and exclusive voxel ownership were verified.")
            transaction_success = True
            slicer.util.infoDisplay(completion_message, "Segmentation Pipeline Complete")

    finally:
        if rollback_node is not None and not transaction_success:
            existing_segmentation.Copy(rollback_node)
            existing_segmentation.SetAndObserveDisplayNodeID(rollback_display_id)
            existing_segmentation.SetHideFromEditors(original_hide)
            existing_segmentation.SetSaveWithScene(original_save)
            if rollback_display is not None and existing_segmentation.GetDisplayNode() is not None:
                existing_segmentation.GetDisplayNode().Copy(rollback_display)
            print("Task update failed or was cancelled: previous segmentation and display settings restored.")
        if rollback_node is not None:
            backup_display = rollback_node.GetDisplayNode()
            slicer.mrmlScene.RemoveNode(rollback_node)
            if backup_display is not None:
                slicer.mrmlScene.RemoveNode(backup_display)
        _cleanup_orphan_segment_hierarchy_items(slicer)
        progressTimer.stop()
        progressDialog.close()
        slicer.app.processEvents()
