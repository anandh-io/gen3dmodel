"""Standalone outer-body shell experiment. Paste into Slicer's Python console."""
import slicer
import qt
import vtk
import numpy as np
from scipy import ndimage as ndi

# ---------------- EDIT THESE SETTINGS ----------------
CT_NAME = ""                      # Empty: use the only CT or slice background CT.
HU_MIN = -500
OPENING_MM = 3.0                  # Opening kernel diameter.
POSTERIOR_CUT_DEPTH_MM = 0.0      # 0 disables cutting; enter YOUR tested depth.
SHELL_THICKNESS_MM = 3.0
SHELL_DIRECTION = "inward"       # inward preserves the outer outline; outward grows it.
SURFACE_SMOOTHING = 0.50          # Display smoothing, NOT a 50-mm kernel.
# ----------------------------------------------------


def make_outer_body_hollow():
    volumes = [n for n in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
               if not n.IsA("vtkMRMLLabelMapVolumeNode")
               and n.GetImageData() is not None
               and n.GetImageData().GetNumberOfPoints() > 0]
    volume = None
    if CT_NAME:
        matches = [n for n in volumes if n.GetName() == CT_NAME]
        if len(matches) == 1:
            volume = matches[0]
    elif len(volumes) == 1:
        volume = volumes[0]
    else:
        manager = slicer.app.layoutManager()
        backgrounds = set()
        if manager is not None:
            for name in manager.sliceViewNames():
                widget = manager.sliceWidget(name)
                ident = widget.sliceLogic().GetSliceCompositeNode().GetBackgroundVolumeID()
                if ident:
                    backgrounds.add(ident)
        matches = [n for n in volumes if n.GetID() in backgrounds]
        if len(matches) == 1:
            volume = matches[0]
    if volume is None:
        raise RuntimeError("Set CT_NAME to the exact CT name. Available: "
                           + ", ".join(n.GetName() for n in volumes))
    if volume.GetParentTransformNode() is not None:
        raise RuntimeError("Harden the CT transform first.")
    if SHELL_DIRECTION not in ("inward", "outward") or SHELL_THICKNESS_MM <= 0:
        raise ValueError("Use inward/outward and a positive shell thickness.")
    if OPENING_MM < 0 or POSTERIOR_CUT_DEPTH_MM < 0:
        raise ValueError("Opening and posterior-cut depth cannot be negative.")
    spacing = np.asarray(volume.GetSpacing(), dtype=float)[::-1]
    if not np.all(np.isfinite(spacing)) or np.any(spacing <= 0):
        raise ValueError("Invalid CT spacing.")
    progress = qt.QProgressDialog("Preparing body...", "", 0, 5, slicer.util.mainWindow())
    progress.setWindowTitle("Gen3DModel")
    progress.setCancelButton(None)
    progress.setMinimumDuration(0)
    progress.setAutoClose(False)
    progress.show()
    created = []
    def update(step, text):
        progress.setValue(step)
        progress.setLabelText(text)
        slicer.app.processEvents()
    try:
        update(0, "Thresholding CT...")
        ct = slicer.util.arrayFromVolume(volume)
        body = ct > HU_MIN
        if not body.any():
            raise RuntimeError("Threshold produced no body voxels.")
        if POSTERIOR_CUT_DEPTH_MM > 0:
            matrix = vtk.vtkMatrix4x4()
            volume.GetIJKToRASMatrix(matrix)
            minimum_y = np.inf
            for k in range(body.shape[0]):
                jj, ii = np.nonzero(body[k])
                if ii.size:
                    y = (matrix.GetElement(1, 0)*ii + matrix.GetElement(1, 1)*jj
                         + matrix.GetElement(1, 2)*k + matrix.GetElement(1, 3))
                    minimum_y = min(minimum_y, float(y.min()))
            plane = minimum_y + POSTERIOR_CUT_DEPTH_MM
            jj, ii = np.ogrid[:body.shape[1], :body.shape[2]]
            for k in range(body.shape[0]):
                y = (matrix.GetElement(1, 0)*ii + matrix.GetElement(1, 1)*jj
                     + matrix.GetElement(1, 2)*k + matrix.GetElement(1, 3))
                body[k] &= y >= plane
            print("Posterior cut RAS-Y:", plane)
        update(1, "Opening and main-body selection...")
        if OPENING_MM > 0:
            radius = OPENING_MM / 2.0
            extent = np.ceil(radius / spacing).astype(int)
            kk, jj, ii = np.ogrid[-extent[0]:extent[0]+1,
                                  -extent[1]:extent[1]+1,
                                  -extent[2]:extent[2]+1]
            kernel = ((kk*spacing[0])**2 + (jj*spacing[1])**2
                      + (ii*spacing[2])**2) <= radius**2
            body = ndi.binary_opening(body, structure=kernel)
        components, count = ndi.label(body)
        if count == 0:
            raise RuntimeError("No body remains after cutting/opening.")
        sizes = np.bincount(components.ravel())
        sizes[0] = 0
        body = components == sizes.argmax()
        del components, sizes
        update(2, "Filling enclosed cavities; no Closing applied...")
        body = ndi.binary_fill_holes(body)
        update(3, "Generating the shell...")
        padded = np.pad(body, 1, mode="constant", constant_values=False)
        distance = ndi.distance_transform_edt(
            padded if SHELL_DIRECTION == "inward" else ~padded,
            sampling=spacing)[1:-1, 1:-1, 1:-1]
        shell = (body if SHELL_DIRECTION == "inward" else ~body) & (distance <= SHELL_THICKNESS_MM)
        del padded, distance
        if not shell.any():
            raise RuntimeError("Empty shell: increase thickness relative to voxel spacing.")
        update(4, "Creating verified Slicer outputs...")
        def output(name, mask, visible):
            node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode",
                       slicer.mrmlScene.GenerateUniqueName(name))
            created.append(node)
            node.CreateDefaultDisplayNodes()
            node.SetReferenceImageGeometryParameterFromVolumeNode(volume)
            ident = node.GetSegmentation().AddEmptySegment(name, name, (0.60, 0.84, 0.65))
            slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), node, ident, volume)
            stored = slicer.util.arrayFromSegmentBinaryLabelmap(node, ident, volume).astype(bool)
            if not np.array_equal(stored, mask):
                raise RuntimeError("Stored mask verification failed: " + name)
            node.GetDisplayNode().SetVisibility(visible)
            return node
        solid_node = output("Body_Solid_Experiment", body, False)
        hollow_node = output("Body_Hollow_Experiment", shell, True)
        hollow_node.GetSegmentation().SetConversionParameter("Smoothing factor", str(SURFACE_SMOOTHING))
        if not hollow_node.CreateClosedSurfaceRepresentation():
            raise RuntimeError("3D surface generation failed.")
        display = hollow_node.GetDisplayNode()
        display.SetVisibility3D(True)
        display.SetOpacity3D(1.0)
        display.SetOpacity2DFill(0.25)
        slicer.util.setSliceViewerLayers(background=volume)
        if slicer.app.layoutManager() is not None:
            slicer.util.resetThreeDViews()
        update(5, "Hollow created. Inspect it in the slice views.")
        print("CT:", volume.GetName())
        print("Solid:", solid_node.GetName(), "| Hollow:", hollow_node.GetName())
        print("Shell:", SHELL_DIRECTION, SHELL_THICKNESS_MM, "mm | Voxels:", int(shell.sum()))
        print("No Closing applied. Original CT and existing segmentations unchanged.")
        print("Open mouth/nose passages can still produce internal walls.")
        return solid_node, hollow_node
    except Exception:
        for node in reversed(created):
            display = node.GetDisplayNode()
            slicer.mrmlScene.RemoveNode(node)
            if display is not None:
                slicer.mrmlScene.RemoveNode(display)
        raise
    finally:
        progress.close()
        progress.deleteLater()


make_outer_body_hollow()
