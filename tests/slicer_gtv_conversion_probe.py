import slicer
import vtk
import traceback
try:
    slicer.util.mainWindow().hide()
    segmentation = slicer.vtkSegmentation()
    print("SEGMENTATION_API", [name for name in dir(segmentation) if any(key in name for key in ("Conversion", "CopySegment", "Representation"))], flush=True)
    for name in ("CopySegmentFromSegmentation", "CreateRepresentation", "CopyConversionParameters"):
        print(name, getattr(segmentation, name, None).__doc__, flush=True)
    print("CONVERTER_API", [name for name in dir(slicer.vtkSegmentationConverter) if any(key in name for key in ("Serial", "Param", "Convert"))], flush=True)
    print("SINGLE_API", [name for name in dir(slicer.modules.segmentations.logic()) if any(key in name for key in ("Representation", "ExportSegments"))], flush=True)
    print("ONE_SEGMENT_DOC", slicer.modules.segmentations.logic().CreateRepresentationForOneSegment.__doc__, flush=True)
    print("GET_MASK_DOC", slicer.modules.segmentations.logic().GetSegmentBinaryLabelmapRepresentation.__doc__, flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
