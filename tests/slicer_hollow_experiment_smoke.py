from pathlib import Path
import traceback
import numpy as np
import slicer
try:
    node=slicer.mrmlScene.AddNewNodeByClass('vtkMRMLScalarVolumeNode','HollowSmokeCT')
    data=np.full((24,32,32),-1000,dtype=np.int16)
    data[3:21,5:27,5:27]=0
    slicer.util.updateVolumeFromArray(node,data)
    node.SetSpacing(1.1,1.1,2.5)
    namespace={}
    exec(compile((Path(__file__).parent/'hollow_experiment.py').read_text(),'<hollow experiment>','exec'),namespace)
    assert len(slicer.util.getNodesByClass('vtkMRMLSegmentationNode'))==2
    np.testing.assert_array_equal(slicer.util.arrayFromVolume(node),data)
    namespace['SHELL_DIRECTION']='outward'
    namespace['CT_NAME']='HollowSmokeCT'
    namespace['POSTERIOR_CUT_DEPTH_MM']=2
    namespace['make_outer_body_hollow']()
    assert len(slicer.util.getNodesByClass('vtkMRMLSegmentationNode'))==4
    print('FRESH_HOLLOW_SCRIPT_BOTH_DIRECTIONS_PASSED',flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
