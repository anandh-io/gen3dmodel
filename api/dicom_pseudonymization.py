"""Local classic CT/MR metadata cleanup and encrypted identity recovery."""
import argparse
import base64
import csv
import hmac
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid
from collections import defaultdict

MAX_PATIENTS = 50
MAX_BYTES = 7_400_000_000
IDENTITY_CREATOR = "GEN3D_ENCRYPTED_IDENTITY"
IDENTITY_FIELDS = ("PatientName", "PatientID", "StudyID", "ClinicalTrialSubjectID")
RECOVERY_FIELDS = (*IDENTITY_FIELDS, "StudyDescription", "SeriesDescription", "StudyDate")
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


def load_image(path, header_only=False, skip_non_image=False):
    import pydicom
    from pydicom.errors import InvalidDicomError
    try:
        image = pydicom.dcmread(path, stop_before_pixels=header_only)
    except InvalidDicomError:
        image = pydicom.dcmread(path, force=True, stop_before_pixels=header_only)
    if skip_non_image and str(image.get("Modality", "")).upper() in (
        "RTSTRUCT", "REG", "RTPLAN", "RTDOSE", "SEG", "SR", "PR"
    ):
        return None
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
    from pydicom import dcmread
    from pydicom.misc import is_dicom
    cases = defaultdict(list)
    names = {}
    studies = {}
    instances = {}
    duplicates = 0
    companions = []
    for path in sorted(source.rglob("*")):
        if stopped():
            raise InterruptedError()
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower() not in (".dcm", ".dicom", ".ima") and not is_dicom(path):
            continue
        n = len(instances) + 1
        if n == 1 or n % 10 == 0:
            progress(f"Reading DICOM metadata · {n:,} images")
        image = load_image(path, header_only=True, skip_non_image=True)
        if image is None:
            stat = path.stat()
            header = dcmread(path, force=True, stop_before_pixels=True,
                             specific_tags=["PatientID", "IssuerOfPatientID", "StudyInstanceUID"])
            patient = (str(header.get("IssuerOfPatientID", "")).strip(),
                       str(header.get("PatientID", "")).strip())
            study = str(header.get("StudyInstanceUID", ""))
            companions.append((path, stat.st_size, stat.st_mtime_ns, patient, study))
            continue
        study = str(image.StudyInstanceUID)
        instance = str(image.SOPInstanceUID)
        patient = (str(image.get("IssuerOfPatientID", "")).strip(), str(image.PatientID).strip())
        name = str(image.get("PatientName", "")).strip()
        if name and names.setdefault(patient, name) != name:
            raise ValueError("A patient ID has conflicting names. Process the source institutions separately.")
        if studies.setdefault(study, patient) != patient:
            raise ValueError("A DICOM study is assigned to more than one patient.")
        if instance in instances:
            first = load_image(instances[instance])
            copy = load_image(path)
            fields = (*KEEP, *UID_FIELDS, *IDENTITY_FIELDS, "IssuerOfPatientID")
            if (first.file_meta.get("TransferSyntaxUID") != copy.file_meta.get("TransferSyntaxUID")
                    or first.original_encoding != copy.original_encoding
                    or any(first.get(field) != copy.get(field) for field in fields)):
                raise ValueError("Two files reuse a DICOM image UID with different pixel data or image metadata.")
            duplicates += 1
            continue
        instances[instance] = path
        stat = path.stat()
        cases[patient].append((path, stat.st_size, stat.st_mtime_ns))
    if not cases:
        raise ValueError("No supported CT/MR DICOM files were found in the source folder.")
    for _, _, _, patient, study in companions:
        if patient not in cases or (study in studies and studies[study] != patient):
            raise ValueError("A companion file could not be matched to one patient safely.")
    progress(f"Scan complete · {len(instances):,} images · {len(companions):,} original companion files · {duplicates:,} duplicates skipped")
    return cases, companions


def derive_key(passphrase, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(passphrase.encode("utf-8"))


def seal_image_identity(clean, original, key, salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    identity = {field: str(original[field].value) for field in RECOVERY_FIELDS
                if field in original and not original[field].is_empty}
    aad = IMAGE_AAD + str(clean.SOPInstanceUID).encode("ascii")
    payload = AESGCM(key).encrypt(nonce, json.dumps(identity).encode("utf-8"), aad)
    block = clean.private_block(0x0011, IDENTITY_CREATOR, create=True)
    block.add_new(1, "OB", base64.b64encode(salt + nonce + payload))
    patient_scope = (str(original.get("IssuerOfPatientID", "")).strip(),
                     str(original.get("PatientID", "")).strip())
    study_scope = str(original.get("StudyInstanceUID", ""))
    tokens = {}
    for field in IDENTITY_FIELDS:
        if field == "ClinicalTrialSubjectID" and field not in identity:
            continue
        scope = study_scope if field == "StudyID" else patient_scope
        message = json.dumps(["Gen3D protected field", field, scope]).encode("utf-8")
        tokens[field] = "ENC_" + hmac.digest(key, message, "sha256").hex()[:12].upper()
    series_scope = str(original.get("SeriesInstanceUID", ""))
    series_code = hmac.digest(key, ("Gen3D series " + series_scope).encode("utf-8"),
                              "sha256").hex()[:10].upper()
    tokens["StudyDescription"] = f"Protected study {tokens['StudyID']}"
    tokens["SeriesDescription"] = f"{clean.Modality} series {series_code}"
    clean.StudyDate = ""
    for field, token in tokens.items():
        setattr(clean, field, token)
    return block.get_tag(1), tokens, identity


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
    identity_tag, tokens, identity = seal_image_identity(clean, image, key, salt)
    clean.save_as(path, enforce_file_format=True)
    check = pydicom.dcmread(path)
    if check.PixelData != image.PixelData or any(
        image.get(field) != check.get(field) for field in
        ("ImageOrientationPatient", "ImagePositionPatient", "PixelSpacing",
         "SliceThickness", "RescaleSlope", "RescaleIntercept")
    ) or check[identity_tag].value.rstrip(b"\0") != clean[identity_tag].value.rstrip(b"\0") or any(
        str(check.get(field, "")) != token for field, token in tokens.items()
    ):
        raise ValueError("An output failed verification.")
    return {field: (tokens.get(field, ""), original) for field, original in identity.items()}


def export_companion(source, destination, key, salt, uids):
    import pydicom
    from pydicom.uid import ImplicitVRLittleEndian, ExplicitVRLittleEndian, generate_uid

    document = pydicom.dcmread(source, force=True)
    if not document.get("SOPInstanceUID") or not document.get("SOPClassUID"):
        raise ValueError("A companion file lacks its required DICOM instance or class UID.")
    if not document.file_meta.get("TransferSyntaxUID"):
        syntax = {(True, True): ImplicitVRLittleEndian, (False, True): ExplicitVRLittleEndian}
        if document.original_encoding not in syntax:
            raise ValueError("Cannot determine the companion file's DICOM transfer syntax.")
        document.file_meta.TransferSyntaxUID = syntax[document.original_encoding]
    # Capture the original scope and identity before remapping the references.
    from copy import deepcopy
    original_identity = pydicom.dataset.Dataset()
    for field in (*RECOVERY_FIELDS, "IssuerOfPatientID", "StudyInstanceUID", "SeriesInstanceUID"):
        if field in document:
            original_identity.add(deepcopy(document[field]))
    for field in UID_FIELDS:
        original = str(document.get(field, ""))
        if original and original not in uids:
            uids[original] = generate_uid()
    for element in document.iterall():
        if element.VR != "UI" or element.keyword.endswith("SOPClassUID"):
            continue
        if element.VM == 1:
            element.value = uids.get(str(element.value), element.value)
        elif element.VM > 1:
            element.value = [uids.get(str(value), value) for value in element.value]
    document.file_meta.MediaStorageSOPClassUID = document.SOPClassUID
    document.file_meta.MediaStorageSOPInstanceUID = document.SOPInstanceUID
    identity_tag, tokens, identity = seal_image_identity(document, original_identity, key, salt)
    for field in ("PatientBirthDate", "PatientSex", "StudyDate", "StudyTime",
                  "IssuerOfPatientID", "IssuerOfPatientIDQualifiersSequence"):
        if field in document:
            del document[field]
    document.save_as(destination, enforce_file_format=True)
    check = pydicom.dcmread(destination, stop_before_pixels=True)
    if any(str(check.get(field, "")) != token for field, token in tokens.items()) or (
        check[identity_tag].value.rstrip(b"\0") != document[identity_tag].value.rstrip(b"\0")
    ):
        raise ValueError("An encrypted companion file failed verification.")
    return {field: (tokens.get(field, ""), original) for field, original in identity.items()}


def run_batch(source, output, passphrase, cases, companions, progress, confirm, stopped):
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Choose separate source and output folders that do not contain one another.")
    file_count = sum(len(records) for records in cases.values())
    total_bytes = sum(size for records in cases.values() for _, size, _ in records)
    total_bytes += sum(size for _, size, _, _, _ in companions)
    if len(cases) > MAX_PATIENTS or total_bytes > MAX_BYTES:
        raise ValueError(
            f"The source contains {len(cases):,} patients and {total_bytes / 1e9:.2f} GB. "
            "Choose a source with at most 50 patients and 7.4 GB."
        )
    if not confirm(len(cases), file_count, total_bytes, len(companions)):
        return None
    if shutil.disk_usage(output).free < total_bytes:
        raise ValueError("The output drive lacks enough free space for this export.")
    salt = os.urandom(16)
    key = derive_key(passphrase, salt)
    uids = {}
    patient_folders = {}
    mapping_rows = set()
    # A separate run directory prevents collisions with earlier exports.
    with tempfile.TemporaryDirectory(prefix=".gen3d-stage-", dir=output) as directory:
        stage = Path(directory)
        for index, (patient, records) in enumerate(cases.items(), 1):
            if stopped():
                raise InterruptedError()
            code = f"HN_{index:05d}"
            patient_folders[patient] = stage / code
            for file_index, (path, original_size, stamp) in enumerate(records, 1):
                stat = path.stat()
                if (stat.st_size, stat.st_mtime_ns) != (original_size, stamp):
                    raise ValueError("A source image changed after the folder scan.")
                image = load_image(path)
                relative = Path(code) / f"image_{file_index:06d}.dcm"
                mapping = export_image(image, stage / relative, uids, key, salt)
                mapping_rows.update((code, field, protected, original)
                                    for field, (protected, original) in mapping.items())
                if file_index == 1 or file_index % 20 == 0 or file_index == len(records):
                    progress(f"Patient {index} of {len(cases)} · image {file_index:,} of {len(records):,}")
        if stopped():
            raise InterruptedError()
        for index, (path, size, stamp, patient, study) in enumerate(companions, 1):
            if stopped():
                raise InterruptedError()
            stat = path.stat()
            if (stat.st_size, stat.st_mtime_ns) != (size, stamp):
                raise ValueError("A companion file changed after the folder scan.")
            progress(f"Encrypting companion file {index:,} of {len(companions):,}")
            folder = patient_folders[patient]
            destination = folder / path.name
            suffix = 1
            while destination.exists():
                destination = folder / f"{path.stem}_{suffix}{path.suffix}"
                suffix += 1
            mapping = export_companion(path, destination, key, salt, uids)
            mapping_rows.update((folder.name, field, protected, original)
                                for field, (protected, original) in mapping.items())
        if stopped():
            raise InterruptedError()
        with (stage / "identity_mapping.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(("Patient folder", "Field", "Protected value", "Original value"))
            for folder, field, protected, original in sorted(mapping_rows):
                # Prevent spreadsheet software from evaluating source text as a formula.
                if original.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
                    original = "'" + original
                writer.writerow((folder, field, protected, original))
        target = output / f"Gen3D_{uuid.uuid4().hex[:12]}"
        stage.rename(target)
    return target


def worker_main():
    import sys

    def send(kind, value):
        print(json.dumps([kind, value]), flush=True)

    request = json.loads(sys.stdin.readline())
    source = Path(request["source"])
    output = Path(request["output"])
    stopped = Path(request["cancel"]).exists

    def confirm(*preview):
        send("preview", preview)
        return sys.stdin.readline().strip() == "yes"

    try:
        progress = lambda message: send("status", message)
        cases, companions = scan_folders(source, progress, stopped)
        target = run_batch(source, output, request["passphrase"], cases, companions,
                           progress, confirm, stopped)
        send("result", str(target) if target else None)
    except InterruptedError:
        send("cancelled", None)
    except ValueError as error:
        send("error", str(error))
    except OSError as error:
        send("error", f"File operation failed ({getattr(error, 'winerror', None) or error.errno}) · {error.strerror}")
    except Exception as error:
        send("error", f"DICOM operation failed · {type(error).__name__}")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--worker"]:
        worker_main()
        raise SystemExit(0)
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
    except ImportError:
        slicer.util.errorDisplay("This Slicer Python needs pydicom and cryptography.")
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
    repeated = qt.QLineEdit(dialog)
    repeated.setEchoMode(qt.QLineEdit.Password)
    form.addRow("Confirm passphrase", repeated)
    info = qt.QLabel(
        "Up to 50 patients and 7.4 GB per run. Keep the passphrase to recover identity from an exported DICOM.", dialog)
    info.setWordWrap(True)
    form.addRow(info)
    buttons = qt.QDialogButtonBox(qt.QDialogButtonBox.Cancel, dialog)
    apply = buttons.addButton("Scan and continue", qt.QDialogButtonBox.AcceptRole)
    buttons.connect("rejected()", dialog.reject)
    def validate_passphrase():
        if secret.text != repeated.text:
            slicer.util.errorDisplay("The recovery passphrases differ.", parent=dialog)
            return
        dialog.accept()

    apply.connect("clicked()", validate_passphrase)
    form.addRow(buttons)
    if not dialog.exec_():
        return

    if any(not field.text.strip() for field in folders):
        slicer.util.errorDisplay("Select the source and output folders.")
        return
    source, output = (Path(field.text.strip()).resolve() for field in folders)
    passphrase = secret.text
    secret.clear()
    repeated.clear()
    if not all(folder.is_dir() for folder in (source, output)) or len(passphrase) < 12:
        slicer.util.errorDisplay("Select existing folders and enter a passphrase of at least 12 characters.")
        return
    stop = Event()
    events = Queue()
    response = Queue()
    popup = qt.QProgressDialog("Scanning source folder…", "Cancel export", 0, 0, parent)
    popup.setWindowTitle("Gen3DModel · DICOM progress")
    popup.setMinimumWidth(440)
    popup.setMinimumDuration(0)
    popup.setAutoClose(False)
    popup.setAutoReset(False)
    popup.setWindowModality(qt.Qt.ApplicationModal)
    popup.connect("canceled()", stop.set)

    worker_dir = tempfile.TemporaryDirectory(prefix="gen3d-dicom-worker-")
    worker_path = Path(worker_dir.name) / "worker.py"
    worker_source = globals().get("DICOM_WORKER_SOURCE")
    if worker_source is None:
        worker_source = Path(__file__).read_text(encoding="utf-8")
    worker_path.write_text(worker_source, encoding="utf-8")
    cancel_path = Path(worker_dir.name) / "cancel"
    popup.connect("canceled()", lambda: cancel_path.touch())

    def work():
        import subprocess

        executable = Path(slicer_home) / "bin" / ("PythonSlicer.exe" if os.name == "nt" else "PythonSlicer")
        try:
            with subprocess.Popen(
                [str(executable), "-u", str(worker_path), "--worker"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                request = {"source": str(source), "output": str(output),
                           "passphrase": passphrase, "cancel": str(cancel_path)}
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
                for line in process.stdout:
                    kind, payload = json.loads(line)
                    if kind == "preview":
                        events.put((kind, payload))
                        process.stdin.write("yes\n" if response.get() and not stop.is_set() else "no\n")
                        process.stdin.flush()
                    elif kind == "result":
                        return payload
                    elif kind == "error":
                        raise ValueError(payload)
                    elif kind == "cancelled":
                        raise InterruptedError()
                    else:
                        events.put((kind, payload))
                raise ValueError(f"The DICOM worker exited before reporting a result (code {process.wait()}).")
        finally:
            worker_dir.cleanup()

    slicer_home = slicer.app.slicerHome
    popup.show()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(work)
    timer = qt.QTimer(popup)
    last_phase = "Scanning source folder…"

    def poll():
        nonlocal last_phase
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "status":
                    last_phase = value
                    popup.setLabelText(value)
                elif kind == "preview":
                    patients, files, size, companion_count = value
                    timer.stop()
                    try:
                        popup.setLabelText("Scan finished. Waiting for batch confirmation…")
                        accepted = not stop.is_set() and slicer.util.confirmYesNoDisplay(
                            f"Process {patients:,} patients "
                            f"({files:,} images, {companion_count:,} companion files, {size / 1e9:.2f} GB)?\n\n"
                            + ("Companion files are saved alongside the images. Other companion metadata may include patient identifiers. "
                             "References to exported CT images are updated.\n\n" if companion_count else "")
                            + "The export includes identity_mapping.csv with readable patient information. Keep it private.\n\n"
                            + "Review the exported images for identifying text and facial features before sharing.",
                            windowTitle="Confirm DICOM batch", parent=popup)
                        if accepted:
                            popup.setLabelText("Preparing encrypted export…")
                        response.put(accepted)
                    except Exception as error:
                        response.put(False)
                        slicer.util.errorDisplay(
                            f"Could not show the batch confirmation ({type(error).__name__}).",
                            windowTitle="DICOM export stopped", parent=popup)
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
            slicer.util.errorDisplay(f"{last_phase}\n\n{error}",
                                     windowTitle="DICOM export stopped", parent=parent)
        except OSError as error:
            reason = error.strerror or type(error).__name__
            code = getattr(error, "winerror", None) or error.errno
            slicer.util.errorDisplay(f"{last_phase}\n\nFile operation failed ({code}) · {reason}",
                                     windowTitle="DICOM export stopped", parent=parent)
        except Exception as error:
            slicer.util.errorDisplay(f"{last_phase}\n\nUnexpected error · {type(error).__name__}",
                                     windowTitle="DICOM export stopped", parent=parent)
        finally:
            popup.deleteLater()

    timer.connect("timeout()", poll)
    timer.start(80)
    popup.show()


def recover_field(path, token, passphrase):
    import pydicom

    original = recover_image_identity(path, passphrase)
    header = pydicom.dcmread(path, stop_before_pixels=True)
    matches = [(field, value) for field, value in original.items()
               if str(header.get(field, "")).strip() == token.strip()]
    if not matches:
        raise ValueError("That value does not match a recoverable field in this DICOM.")
    return matches


def show_decryption(parent):
    import qt

    dialog = qt.QDialog(parent)
    dialog.setWindowTitle("Gen3DModel · Decrypt DICOM field")
    dialog.setMinimumWidth(500)
    form = qt.QFormLayout(dialog)
    file_row = qt.QWidget(dialog)
    file_layout = qt.QHBoxLayout(file_row)
    file_layout.setContentsMargins(0, 0, 0, 0)
    path = qt.QLineEdit(file_row)
    browse = qt.QPushButton("Browse…", file_row)

    def choose():
        selected = qt.QFileDialog.getOpenFileName(dialog, "Select exported DICOM", "", "All files (*)")
        if selected:
            path.text = selected

    browse.connect("clicked()", choose)
    file_layout.addWidget(path)
    file_layout.addWidget(browse)
    form.addRow("Exported DICOM", file_row)
    token = qt.QLineEdit(dialog)
    token.setPlaceholderText("Copy the displayed field value, e.g. ENC_…")
    form.addRow("Protected value", token)
    secret = qt.QLineEdit(dialog)
    secret.setEchoMode(qt.QLineEdit.Password)
    form.addRow("Recovery passphrase", secret)
    result = qt.QPlainTextEdit(dialog)
    result.setReadOnly(True)
    result.setMaximumHeight(110)
    form.addRow("Result", result)
    buttons = qt.QDialogButtonBox(qt.QDialogButtonBox.Close, dialog)
    action = buttons.addButton("Decrypt", qt.QDialogButtonBox.ActionRole)
    buttons.connect("rejected()", dialog.reject)
    form.addRow(buttons)

    def reveal():
        result.clear()
        if not path.text.strip() or not token.text.strip() or not secret.text:
            result.setPlainText("Select a DICOM and enter the protected value and passphrase.")
            return
        try:
            matches = recover_field(Path(path.text.strip()), token.text, secret.text)
            result.setPlainText("\n".join(f"{field}: {value}" for field, value in matches))
        except ValueError as error:
            result.setPlainText(str(error))
        except (OSError, ImportError):
            result.setPlainText("Could not read the DICOM or load the recovery dependencies.")
        finally:
            secret.clear()

    action.connect("clicked()", reveal)
    dialog.exec_()
    result.clear()
    secret.clear()
