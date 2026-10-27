"""Slicer-specific helpers shared by pipeline stages."""


def get_active_ct(slicer):
    """Use the Red slice background volume, or the only loaded scalar volume."""
    try:
        node = (
            slicer.app.layoutManager()
            .sliceWidget("Red")
            .sliceLogic()
            .GetBackgroundLayer()
            .GetVolumeNode()
        )
        if node is not None:
            return node
    except Exception:
        pass

    volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    if len(volumes) == 1:
        return volumes[0]
    if not volumes:
        raise RuntimeError("Load the CT first, then run this script.")
    raise RuntimeError(
        "Several volumes are loaded. Set the CT as the Red slice background and rerun."
    )


def apply_segment_editor_effect(slicer, update_progress, effect_name, parameters):
    """Apply one configured Segment Editor effect to the active editor."""
    editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
    update_progress("Applying %s..." % effect_name)
    editor.setActiveEffectByName(effect_name)
    effect = editor.activeEffect()
    if effect is None:
        raise RuntimeError("Could not activate Segment Editor effect: " + effect_name)
    for parameter_name, parameter_value in parameters.items():
        effect.setParameter(parameter_name, parameter_value)
    slicer.app.processEvents()
    effect.self().onApply()
    slicer.app.processEvents()
