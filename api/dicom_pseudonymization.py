"""Local classic CT/MR metadata cleanup and encrypted identity recovery."""
import argparse
import base64
import json
import os
from pathlib import Path
import tempfile
import uuid
from collections import defaultdict

MAX_PATIENTS = 50
MAX_BYTES = 7_400_000_000
IDENTITY_CREATOR = "GEN3D_ENCRYPTED_IDENTITY"
IDENTITY_FIELDS = ("PatientName", "PatientID", "StudyID")
IMAGE_AAD = b"GEN3D-DICOM-IDENTITY-1\n"
CLASSIC_IMAGES = {"1.2.840.10008.5.1.4.1.1.2", "1.2.840.10008.5.1.4.1.1.4"}
# Export only these technical fields. Exclude free text, private tags and
# sequences by construction. Encrypted recovery retains the identifiers below.
KEEP = """
SpecificCharacterSet SOPClassUID Modality ImageType
SeriesNumber AcquisitionNumber InstanceNumber ImagePositionPatient
ImageOrientationPatient PixelSpacing SliceThickness SpacingBetweenSlices
SliceLocation PatientPosition SamplesPerPixel PhotometricInterpretation Rows
Columns BitsAllocated BitsStored HighBit PixelRepresentation PixelPaddingValue
PixelPaddingRangeLimit WindowCenter WindowWidth RescaleIntercept RescaleSlope
RescaleType PixelData ExtendedOffsetTable ExtendedOffsetTableLengths
LossyImageCompression LossyImageCompressionRatio LossyImageCompressionMethod
KVP ExposureTime Exposure XRayTubeCurrent GantryDetectorTilt ReconstructionDiameter
DataCollectionDiameter DistanceSourceToDetector DistanceSourceToPatient
ScanningSequence SequenceVariant ScanOptions MRAcquisitionType RepetitionTime
EchoTime InversionTime NumberOfAverages ImagingFrequency ImagedNucleus EchoNumbers
MagneticFieldStrength NumberOfPhaseEncodingSteps EchoTrainLength PercentSampling
PercentPhaseFieldOfView PixelBandwidth AcquisitionMatrix InPlanePhaseEncodingDirection
FlipAngle VariableFlipAngleFlag SAR dBdt
""".split()
UID_FIELDS = ("StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID",
              "FrameOfReferenceUID", "IrradiationEventUID")


def load_image(path, header_only=False):
    import pydicom
    from pydicom.errors import InvalidDicomError
    try:
        image = pydicom.dcmread(path, stop_before_pixels=header_only)
    except InvalidDicomError:
        image = pydicom.dcmread(path, force=True, stop_before_pixels=header_only)
    if (str(image.get("SOPClassUID", "")) not in CLASSIC_IMAGES
            or int(image.get("NumberOfFrames", 1)) != 1
            or str(image.get("Modality", "")) not in ("CT", "MR")):
        raise ValueError("An input file is outside the supported single-frame CT/MR formats.")
    if not all(str(image.get(key, "")).strip() for key in
               ("PatientID", "StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID")):
        raise ValueError("An image is missing a patient, study, series or instance identifier.")
    if str(image.get("BurnedInAnnotation", "")).upper() == "YES":
        raise ValueError("An image declares burned-in text. Review its pixels before using this workflow.")
    return image


def scan_folders(source, progress=lambda message: None, stopped=lambda: False):
    from pydicom.misc import is_dicom
    cases = defaultdict(list)
    names = {}
    studies = {}
    instances = set()
    for path in sorted(source.rglob("*")):
        if stopped():
            raise InterruptedError()
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower() not in (".dcm", ".dicom", ".ima") and not is_dicom(path):
            continue
        n = len(instances) + 1
        if n == 1 or n % 100 == 0:
            progress(f"Reading DICOM metadata · {n:,} files")
        image = load_image(path, header_only=True)
        study = str(image.StudyInstanceUID)
        instance = str(image.SOPInstanceUID)
        patient = (str(image.get("IssuerOfPatientID", "")).strip(), str(image.PatientID).strip())
        name = str(image.get("PatientName", "")).strip()
        if name and names.setdefault(patient, name) != name:
            raise ValueError("A patient ID has conflicting names. Process the source institutions separately.")
        if studies.setdefault(study, patient) != patient or instance in instances:
            raise ValueError("Conflicting study ownership or duplicate SOP instances in the source.")
        instances.add(instance)
        stat = path.stat()
        cases[patient].append((path, stat.st_size, stat.st_mtime_ns))
    if not cases:
        raise ValueError("No supported CT/MR DICOM files were found in the source folder.")
    return cases


def derive_key(passphrase, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(passphrase.encode("utf-8"))


def seal_image_identity(clean, original, key, salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    identity = {field: str(original.get(field, "")) for field in IDENTITY_FIELDS}
    aad = IMAGE_AAD + str(clean.SOPInstanceUID).encode("ascii")
    payload = AESGCM(key).encrypt(nonce, json.dumps(identity).encode("utf-8"), aad)
    block = clean.private_block(0x0011, IDENTITY_CREATOR, create=True)
    block.add_new(1, "OB", base64.b64encode(salt + nonce + payload))
    return block.get_tag(1)


def recover_image_identity(path, passphrase):
    import pydicom
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    image = pydicom.dcmread(path, stop_before_pixels=True)
    try:
        block = image.private_block(0x0011, IDENTITY_CREATOR)
        data = base64.b64decode(block[1].value.rstrip(b"\0 "), validate=True)
    except (KeyError, ValueError) as error:
        raise ValueError("The DICOM does not contain a valid Gen3D encrypted identity.") from error
    if len(data) < 44:
        raise ValueError("The encrypted identity is incomplete.")
    aad = IMAGE_AAD + str(image.SOPInstanceUID).encode("ascii")
    key = derive_key(passphrase, data[:16])
    try:
        return json.loads(AESGCM(key).decrypt(data[16:28], data[28:], aad))
    except InvalidTag as error:
        raise ValueError("Incorrect passphrase or altered encrypted identity.") from error


def export_image(image, path, uids, key, salt):
    import pydicom
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ImplicitVRLittleEndian, generate_uid
    syntax = image.file_meta.get("TransferSyntaxUID")
    if not syntax:
        if image.original_encoding != (True, True):
            raise ValueError("Cannot determine the transfer syntax of an image without DICOM file metadata.")
        syntax = ImplicitVRLittleEndian
    if "PixelData" not in image:
        raise ValueError("An image has no pixel data.")
    if not syntax.is_compressed:
        expected = int(image.Rows) * int(image.Columns) * int(image.SamplesPerPixel) * int(image.BitsAllocated) // 8
        if len(image.PixelData) not in (expected, expected + expected % 2):
            raise ValueError("An image has an unexpected pixel data length.")
    clean = Dataset()
    for keyword in KEEP:
        if keyword in image:
            clean.add(image.data_element(keyword))
    for keyword in UID_FIELDS:
        original = str(image.get(keyword, ""))
        if original:
            if original not in uids:
                uids[original] = generate_uid()
            setattr(clean, keyword, uids[original])
    for keyword in ("PatientName", "PatientID", "StudyID", "StudyDate", "StudyTime",
                    "AccessionNumber", "PatientBirthDate",
                    "PatientSex", "ReferringPhysicianName", "Manufacturer",
                    "PositionReferenceIndicator"):
        setattr(clean, keyword, "")
    clean.PatientIdentityRemoved = "YES"
    clean.DeidentificationMethod = "Gen3D metadata removal and encrypted recovery"
    clean.file_meta = FileMetaDataset()
    clean.file_meta.TransferSyntaxUID = syntax
    clean.file_meta.MediaStorageSOPClassUID = clean.SOPClassUID
    clean.file_meta.MediaStorageSOPInstanceUID = clean.SOPInstanceUID
    path.parent.mkdir(parents=True, exist_ok=True)
    identity_tag = seal_image_identity(clean, image, key, salt)
    clean.save_as(path, enforce_file_format=True)
    check = pydicom.dcmread(path)
    if check.PixelData != image.PixelData or any(
        image.get(field) != check.get(field) for field in
        ("ImageOrientationPatient", "ImagePositionPatient", "PixelSpacing",
         "SliceThickness", "RescaleSlope", "RescaleIntercept")
    ) or check[identity_tag].value.rstrip(b"\0") != clean[identity_tag].value.rstrip(b"\0") or any(
        check.get(field) for field in ("PatientName", "PatientID", "StudyID")
    ):
        raise ValueError("An output failed verification.")


def run_batch(source, output, passphrase, cases, progress, confirm, stopped):
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Choose separate source and output folders that do not contain one another.")
    file_count = sum(len(records) for records in cases.values())
    total_bytes = sum(size for records in cases.values() for _, size, _ in records)
    if len(cases) > MAX_PATIENTS or total_bytes > MAX_BYTES:
        raise ValueError(
            f"The source contains {len(cases):,} patients and {total_bytes / 1e9:.2f} GB. "
            "Choose a source with at most 50 patients and 7.4 GB."
        )
    if not confirm(len(cases), file_count, total_bytes):
        return None
    salt = os.urandom(16)
    key = derive_key(passphrase, salt)
    uids = {}
    # A separate run directory prevents collisions with earlier exports.
    with tempfile.TemporaryDirectory(prefix=".gen3d-stage-", dir=output) as directory:
        stage = Path(directory)
        for index, records in enumerate(cases.values(), 1):
            if stopped():
                raise InterruptedError()
            code = f"HN_{index:05d}"
            studies = {}
            for file_index, (path, original_size, stamp) in enumerate(records, 1):
                stat = path.stat()
                if (stat.st_size, stat.st_mtime_ns) != (original_size, stamp):
                    raise ValueError("A source image changed after the folder scan.")
                image = load_image(path)
                study = studies.setdefault(str(image.StudyInstanceUID), f"STUDY_{len(studies) + 1:03d}")
                relative = Path(code) / study / f"image_{file_index:06d}.dcm"
                export_image(image, stage / relative, uids, key, salt)
                if file_index == 1 or file_index % 20 == 0 or file_index == len(records):
                    progress(f"Patient {index} of {len(cases)} · image {file_index:,} of {len(records):,}")
        if stopped():
            raise InterruptedError()
        target = output / f"Gen3D_{uuid.uuid4().hex[:12]}"
        stage.rename(target)
    return target


if __name__ == "__main__":
    from getpass import getpass
    parser = argparse.ArgumentParser(description="Recover one authorized Gen3D identity mapping.")
    parser.add_argument("dicom", type=Path)
    args = parser.parse_args()
    passphrase = getpass("Recovery passphrase: ")
    print(json.dumps(recover_image_identity(args.dicom, passphrase), indent=2))



def show_pseudonymization(parent):
    """Run the folder workflow in Slicer without sending images to the server."""
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue, Empty
    from threading import Event
    import qt
    import slicer

    try:
        import pydicom
        import cryptography
        import filelock
    except ImportError:
        slicer.util.errorDisplay("This Slicer Python needs pydicom, cryptography and filelock.")
        return

    dialog = qt.QDialog(parent)
    dialog.setWindowTitle("Gen3DModel · DICOM metadata encryption")
    dialog.setMinimumWidth(520)
    form = qt.QFormLayout(dialog)
    folders = []
    for label in ("Source folder", "Output folder"):
        row = qt.QWidget(dialog)
        layout = qt.QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        field = qt.QLineEdit(row)
        browse = qt.QPushButton("Browse…", row)

        def choose(field=field, label=label):
            selected = qt.QFileDialog.getExistingDirectory(dialog, label, field.text)
            if selected:
                field.text = selected

        browse.connect("clicked()", choose)
        layout.addWidget(field)
        layout.addWidget(browse)
        form.addRow(label, row)
        folders.append(field)
    secret = qt.QLineEdit(dialog)
    secret.setEchoMode(qt.QLineEdit.Password)
    secret.setPlaceholderText("At least 12 characters")
    form.addRow("Recovery passphrase", secret)
    info = qt.QLabel(
        "Up to 50 patients and 7.4 GB per run. Keep the passphrase to recover identity from an exported DICOM.", dialog)
    info.setWordWrap(True)
    form.addRow(info)
    buttons = qt.QDialogButtonBox(qt.QDialogButtonBox.Cancel, dialog)
    apply = buttons.addButton("Scan and continue", qt.QDialogButtonBox.AcceptRole)
    buttons.connect("rejected()", dialog.reject)
    apply.connect("clicked()", dialog.accept)
    form.addRow(buttons)
    if not dialog.exec_():
        return

    if any(not field.text.strip() for field in folders):
        slicer.util.errorDisplay("Select the source and output folders.")
        return
    source, output = (Path(field.text.strip()).resolve() for field in folders)
    passphrase = secret.text
    secret.clear()
    if not all(folder.is_dir() for folder in (source, output)) or len(passphrase) < 12:
        slicer.util.errorDisplay("Select existing folders and enter a passphrase of at least 12 characters.")
        return
    repeated, accepted = qt.QInputDialog.getText(
        parent, "Confirm passphrase", "Re-enter the recovery passphrase", qt.QLineEdit.Password)
    if not accepted:
        return
    if repeated != passphrase:
        slicer.util.errorDisplay("The recovery passphrases differ.")
        return
    stop = Event()
    events = Queue()
    response = Queue()
    class ProgressDialog(qt.QDialog):
        def reject(self):
            stop.set()

    popup = ProgressDialog(parent)
    popup.setWindowTitle("Gen3DModel · DICOM progress")
    popup.setWindowFlags(popup.windowFlags() & ~qt.Qt.WindowCloseButtonHint)
    popup.setWindowModality(qt.Qt.ApplicationModal)
    progress_layout = qt.QVBoxLayout(popup)
    status = qt.QLabel("Scanning source folder…", popup)
    status.setMinimumWidth(405)
    status.setWordWrap(True)
    bar = qt.QProgressBar(popup)
    bar.setRange(0, 0)
    cancel = qt.QPushButton("Cancel export", popup)
    cancel.connect("clicked()", stop.set)
    for widget in (status, bar, cancel):
        progress_layout.addWidget(widget)
    progress = lambda message: events.put(("status", message))

    def confirm(*preview):
        events.put(("preview", preview))
        return response.get() and not stop.is_set()

    def work():
        cases = scan_folders(source, progress, stop.is_set)
        return run_batch(source, output, passphrase, cases, progress, confirm, stop.is_set)

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(work)
    timer = qt.QTimer(popup)

    def poll():
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "status":
                    status.text = value
                elif kind == "preview":
                    patients, files, size = value
                    timer.stop()
                    try:
                        accepted = not stop.is_set() and slicer.util.confirmYesNoDisplay(
                            f"Process {patients:,} patients "
                            f"({files:,} images, {size / 1e9:.2f} GB)?\n\n"
                            "This workflow changes metadata. Review the images for identifying text and facial features before sharing.",
                            windowTitle="Confirm DICOM batch", parent=popup)
                        response.put(accepted)
                    except Exception:
                        response.put(False)
                    finally:
                        timer.start(80)
        except Empty:
            pass
        if not future.done():
            return
        timer.stop()
        executor.shutdown(wait=False)
        popup.hide()
        try:
            target = future.result()
            if target is not None:
                slicer.util.infoDisplay(f"Exported DICOM files to {target}",
                                        windowTitle="DICOM export complete", parent=parent)
        except InterruptedError:
            slicer.util.infoDisplay("Export cancelled.", parent=parent)
        except ValueError as error:
            slicer.util.errorDisplay(str(error), windowTitle="DICOM export stopped", parent=parent)
        except Exception:
            slicer.util.errorDisplay("The export stopped. Check available disk space and input files.",
                                     windowTitle="DICOM export stopped", parent=parent)
        finally:
            popup.deleteLater()

    timer.connect("timeout()", poll)
    timer.start(80)
    popup.show()

