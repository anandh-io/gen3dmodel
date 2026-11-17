from pathlib import Path
import tempfile
import time
import numpy as np
import nibabel as nib
from api.dataset_export import verify_pair

def old_verify(image_path, label_path, labels):
    image, label = nib.load(str(image_path)), nib.load(str(label_path))
    allowed = set(labels.values())
    nonzero = False
    for z in range(image.shape[2]):
        ct_slice = np.asarray(image.dataobj[:, :, z])
        values = np.asarray(label.dataobj[:, :, z])
        assert np.isfinite(ct_slice).all() and np.isfinite(values).all()
        assert set(np.unique(values)).issubset(allowed)
        nonzero |= bool(np.any(values))
    assert nonzero

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    rng = np.random.default_rng(1)
    ct = rng.integers(-1000, 1500, size=(192, 192, 96), dtype=np.int16)
    labels = rng.integers(0, 12, size=ct.shape, dtype=np.uint16)
    image_path, label_path = root / "ct.nii.gz", root / "labels.nii.gz"
    nib.save(nib.Nifti1Image(ct, np.eye(4)), image_path)
    nib.save(nib.Nifti1Image(labels, np.eye(4)), label_path)
    mapping = {str(i): i for i in range(12)}
    for name, callback in (("previous", old_verify), ("persistent_gzip_stream", verify_pair)):
        started = time.perf_counter()
        callback(image_path, label_path, mapping)
        print("DATASET_VERIFY_PROFILE", name, round(time.perf_counter() - started, 3), "seconds", flush=True)
