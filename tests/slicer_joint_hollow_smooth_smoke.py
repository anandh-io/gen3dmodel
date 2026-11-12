from pathlib import Path
import traceback
from unittest.mock import patch
import numpy as np
import slicer
try:
    if slicer.util.mainWindow() is not None:
        slicer.util.mainWindow().hide()
    ct=slicer.mrmlScene.AddNewNodeByClass('vtkMRMLScalarVolumeNode','JointSmokeCT')
    values=np.full((24,32,32),-1000,dtype=np.int16)
    values[4:20,6:26,6:26]=0
    slicer.util.updateVolumeFromArray(ct,values)
    ct.SetSpacing(1.1,1.1,2.5)
    ns={}
    exec(compile((Path(__file__).parent/'joint_hollow_smooth_experiment.py').read_text(),'<joint hollow>','exec'),ns)
    tool=ns['fresh_hollow']; tool.ct.setCurrentNode(ct)
    errors=[]
    with patch.object(slicer.util,'errorDisplay',side_effect=lambda message,**kwargs:errors.append(message)), patch.object(slicer.util,'selectModule'):
        print("START_PREPARE",flush=True)
        tool.prepare()
        print("PREPARED",errors,flush=True)
        original_effect=tool.effect
        def traced(*args):
            print("EFFECT_START",args[2],args[3],flush=True)
            original_effect(*args)
            print("EFFECT_DONE",args[2],flush=True)
        tool.effect=traced
        tool.finish()
    assert not errors,errors
    assert hasattr(tool,'hollow_output')
    np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct),values)
    print('JOINT_HOLLOW_SMOOTH_DISPLAY_MASK_UNCHANGED_PASSED',flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
