"""TotalSegmentator label normalization and final-class mapping."""


def run_total_task(
    slicer, volume, task_name, subset_labels, update_progress, quality, cpu
):
    """Run one internal-tissue task and return its temporary segmentation node."""
    print(
        "TotalSegmentator task '%s' input/reference volume: %s (%s)."
        % (task_name, volume.GetName(), volume.GetID())
    )
    update_progress()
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

    ts_logic.setupPythonRequirements()
    ts_logic.useStandardSegmentNames = True
    ts_logic.robustCrop = False
    ts_logic.removeSmallBlobs = False
    ts_logic.higherOrderResampling = True
    ts_logic.bodyCrop = False

    temp_name = slicer.mrmlScene.GenerateUniqueName(
        "_TS_Temporary_" + task_name
    )
    temp_segmentation = slicer.mrmlScene.AddNewNodeByClass(
        "vtkMRMLSegmentationNode", temp_name
    )
    temp_segmentation.CreateDefaultDisplayNodes()
    temp_segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
    temp_segmentation.SetAttribute("SolidBody.TemporaryOwner", "TotalSegmentator")
    try:
        ts_logic.process(
            volume,
            temp_segmentation,
            quality=quality,
            cpu=cpu,
            task=task_name,
            subset=subset_labels,
            interactive=False,
        )
        return temp_segmentation
    except Exception:
        slicer.mrmlScene.RemoveNode(temp_segmentation)
        raise


def normalize_label_name(name):
    """Normalize TS names so display names and machine labels map consistently."""
    return "".join(character.lower() for character in name if character.isalnum())


def group_total_label(segment_id):
    """Map a TotalSegmentator machine label to one final class."""
    name = normalize_label_name(segment_id)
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
