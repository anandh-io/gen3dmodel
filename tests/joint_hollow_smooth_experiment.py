import slicer, qt
import numpy as np
from scipy import ndimage as ndi

HU_MIN = -500
OPENING_MM = 3.0
JOINT_SMOOTHING = 0.50
SHELL_THICKNESS_MM = 3.0
FINAL_SURFACE_SMOOTHING = 0.50
HIDE_OTHER_SEGMENTATIONS = True

class NewCTHollow:
    def __init__(self):
        self.body = None
        self.volume = None
        self.body_id = None
        self.worker_editor = slicer.qMRMLSegmentEditorWidget()
        self.worker_editor.setMRMLScene(slicer.mrmlScene)
        self.worker_parameters = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentEditorNode")
        self.worker_parameters.SetHideFromEditors(True)
        self.worker_parameters.SetSaveWithScene(False)
        self.worker_editor.setMRMLSegmentEditorNode(self.worker_parameters)
        self.window = qt.QDialog(slicer.util.mainWindow())
        self.window.setWindowTitle('Gen3DModel — Body Hollow')
        self.window.setMinimumWidth(420)
        layout = qt.QVBoxLayout(self.window)
        self.ct = slicer.qMRMLNodeComboBox()
        self.ct.nodeTypes = ['vtkMRMLScalarVolumeNode']
        self.ct.noneEnabled = False
        self.ct.addEnabled = False
        self.ct.removeEnabled = False
        self.ct.setMRMLScene(slicer.mrmlScene)
        if self.ct.currentNode() is None and self.ct.nodeCount:
            self.ct.setCurrentNode(self.ct.nodeFromIndex(0))
        layout.addWidget(qt.QLabel('Select the newly uploaded CT:'))
        layout.addWidget(self.ct)
        self.prepare_button = qt.QPushButton('1. Threshold -500 / Cut support')
        self.prepare_button.connect('clicked()', self.prepare)
        layout.addWidget(self.prepare_button)
        self.finish_button = qt.QPushButton('2. Opening 3 mm / Joint 0.50 / Hollow')
        self.finish_button.enabled = False
        self.finish_button.connect('clicked()', self.finish)
        layout.addWidget(self.finish_button)
        self.status = qt.QLabel('Prepare Body, cut posterior support with Scissors, then click step 2.')
        self.status.wordWrap = True
        self.status.setTextFormat(qt.Qt.PlainText)
        layout.addWidget(self.status)
        self.window.show()

    def editor(self, node, segment_id):
        editor = self.worker_editor
        editor.setSegmentationNode(node)
        editor.setSourceVolumeNode(self.volume)
        editor.setCurrentSegmentID(segment_id)
        parameters = editor.mrmlSegmentEditorNode()
        parameters.SetOverwriteMode(slicer.vtkMRMLSegmentEditorNode.OverwriteNone)
        parameters.SetMaskMode(slicer.vtkMRMLSegmentationNode.EditAllowedEverywhere)
        parameters.SetMasterVolumeIntensityMask(False)
        return editor

    def effect(self, node, segment_id, name, parameters):
        editor = self.editor(node, segment_id)
        editor.setActiveEffectByName(name)
        effect = editor.activeEffect()
        if effect is None:
            raise RuntimeError('Effect unavailable: ' + name)
        for key, value in parameters.items():
            effect.setParameter(key, value)
        effect.self().onApply()
        editor.setActiveEffectByName(None)

    def node(self, name, mask):
        node = slicer.mrmlScene.AddNewNodeByClass('vtkMRMLSegmentationNode', slicer.mrmlScene.GenerateUniqueName(name))
        node.CreateDefaultDisplayNodes()
        node.SetReferenceImageGeometryParameterFromVolumeNode(self.volume)
        ident = node.GetSegmentation().AddEmptySegment(name, name, (0.60, 0.84, 0.65))
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), node, ident, self.volume)
        return node, ident

    def prepare(self):
        try:
            self.volume = self.ct.currentNode()
            if self.volume is None or self.volume.GetImageData() is None or self.volume.IsA('vtkMRMLLabelMapVolumeNode'):
                raise RuntimeError('Select a scalar CT.')
            if self.volume.GetParentTransformNode() is not None:
                raise RuntimeError('Harden the CT transform first.')
            mask = slicer.util.arrayFromVolume(self.volume) > HU_MIN
            if not mask.any():
                raise RuntimeError('Threshold produced no body voxels.')
            self.body, self.body_id = self.node('Body_Cut_Working', mask)
            self.body.CreateClosedSurfaceRepresentation()
            slicer.util.selectModule('SegmentEditor')
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            editor.setSegmentationNode(self.body)
            editor.setSourceVolumeNode(self.volume)
            editor.setCurrentSegmentID(self.body_id)
            editor.setActiveEffectByName('Scissors')
            slicer.util.setSliceViewerLayers(background=self.volume)
            if slicer.app.layoutManager() is not None:
                slicer.util.resetThreeDViews()
            self.prepare_button.enabled = False
            self.ct.enabled = False
            self.finish_button.enabled = True
            self.status.text = 'Cut away posterior bed/support with Scissors. Then click step 2. No Closing will be applied.'
        except Exception as error:
            self.status.text = str(error)
            slicer.util.errorDisplay(str(error), windowTitle='Gen3DModel')

    def finish(self):
        progress = None
        generated = []
        self.finish_button.enabled = False
        try:
            if self.body is None or self.body.GetScene() is None or self.volume.GetScene() is None:
                raise RuntimeError('Prepare the Body first.')
            progress = qt.QProgressDialog('Preparing your cut Body...', '', 0, 4, self.window)
            progress.setWindowTitle('Gen3DModel')
            progress.setCancelButton(None)
            progress.setMinimumDuration(0)
            progress.setAutoClose(False)
            progress.show()
            slicer.app.processEvents()
            cut = slicer.util.arrayFromSegmentBinaryLabelmap(self.body, self.body_id, self.volume).astype(bool)
            if not cut.any():
                raise RuntimeError('The cut Body is empty.')
            solid, solid_id = self.node('Body_Prepared', cut)
            generated.append(solid)
            progress.setLabelText('Opening: 3 mm')
            self.effect(solid, solid_id, 'Smoothing', {
                'SmoothingMethod': 'MORPHOLOGICAL_OPENING',
                'KernelSizeMm': OPENING_MM,
                'ApplyToAllVisibleSegments': 0})
            progress.setValue(1)
            progress.setLabelText('Joint smoothing: 0.50')
            slicer.app.processEvents()
            self.effect(solid, solid_id, 'Smoothing', {
                'SmoothingMethod': 'JOINT_TAUBIN',
                'JointTaubinSmoothingFactor': JOINT_SMOOTHING})
            prepared = slicer.util.arrayFromSegmentBinaryLabelmap(solid, solid_id, self.volume).astype(bool)
            if not prepared.any():
                raise RuntimeError('Body is empty after Opening/Joint smoothing.')
            # Fill enclosed cavities only. NO morphological Closing.
            prepared = ndi.binary_fill_holes(prepared)
            slicer.util.updateSegmentBinaryLabelmapFromArray(prepared.astype(np.uint8), solid, solid_id, self.volume)
            progress.setValue(2)
            progress.setLabelText('Hollow: Inside surface (shell grows outward)')
            slicer.app.processEvents()
            hollow, hollow_id = self.node('Body_Outer_Hollow', prepared)
            generated.append(hollow)
            solid.GetDisplayNode().SetVisibility(False)
            self.body.GetDisplayNode().SetVisibility(False)
            self.effect(hollow, hollow_id, 'Hollow', {
                'ShellMode': 'INSIDE_SURFACE',
                'ShellThicknessMm': SHELL_THICKNESS_MM,
                'ApplyToAllVisibleSegments': 0})
            progress.setValue(3)
            shell = slicer.util.arrayFromSegmentBinaryLabelmap(hollow, hollow_id, self.volume).astype(bool)
            if not shell.any():
                raise RuntimeError('Hollow is empty. Increase the shell thickness.')
            if np.any(shell & prepared):
                raise RuntimeError('The outward-shell check failed: original body voxels remain.')
            hollow.GetSegmentation().SetConversionParameter('Smoothing factor', str(FINAL_SURFACE_SMOOTHING))
            hollow.RemoveClosedSurfaceRepresentation()
            if not hollow.CreateClosedSurfaceRepresentation():
                raise RuntimeError('Could not create the 3D hollow surface.')
            if HIDE_OTHER_SEGMENTATIONS:
                for other in slicer.util.getNodesByClass('vtkMRMLSegmentationNode'):
                    if other != hollow and other.GetDisplayNode() is not None:
                        other.GetDisplayNode().SetVisibility(False)
            display = hollow.GetDisplayNode()
            display.SetVisibility(True)
            display.SetVisibility3D(True)
            display.SetOpacity3D(1.0)
            display.SetOpacity2DFill(0.35)
            after_surface = slicer.util.arrayFromSegmentBinaryLabelmap(hollow, hollow_id, self.volume).astype(bool)
            if not np.array_equal(after_surface, shell):
                raise RuntimeError('Surface display generation changed the shell mask.')
            self.editor(hollow, hollow_id)
            progress.setValue(4)
            self.status.text = ('Done: ' + hollow.GetName() + '\nActual Opening 3 mm + Joint smoothing 0.50 + Hollow Inside surface.\nNo Closing. Hollow checked against the prepared solid mask.\nInspect the shell in 2D slices; a closed shell still looks solid from outside.')
            print(self.status.text)
            self.solid_output, self.hollow_output = solid, hollow
        except Exception as error:
            for node in reversed(generated):
                display = node.GetDisplayNode()
                slicer.mrmlScene.RemoveNode(node)
                if display is not None:
                    slicer.mrmlScene.RemoveNode(display)
            if self.body is not None and self.body.GetScene() is not None:
                self.body.GetDisplayNode().SetVisibility(True)
            self.status.text = str(error)
            slicer.util.errorDisplay(str(error), windowTitle='Gen3DModel')
        finally:
            if progress is not None:
                progress.close()
                progress.deleteLater()
            self.finish_button.enabled = True

fresh_hollow = NewCTHollow()
