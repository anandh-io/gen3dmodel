"""Run this public installer in Slicer's Python console, then restart Slicer."""
from pathlib import Path
from urllib.request import build_opener, HTTPRedirectHandler
import qt
import slicer

BASE_URL = "https://scripts-iitmed.vercel.app"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(path, content_type):
    with build_opener(NoRedirect()).open(BASE_URL + path, timeout=30) as response:
        if response.headers.get_content_type() != content_type:
            raise ValueError("Unexpected installer asset type")
        data = response.read(8 * 1024 * 1024 + 1)
        if not data or len(data) > 8 * 1024 * 1024:
            raise ValueError("Invalid installer asset size")
        return data


def install(destination=None):
    # Download and validate both assets before changing installed files/settings.
    bundled = Path(__file__).resolve().parent / "Gen3DModel" if "__file__" in globals() else None
    module = (bundled / "Gen3DModel.py").read_bytes() if bundled and bundled.is_dir() else download("/module.py", "text/plain")
    compile(module, "Gen3DModel.py", "exec")
    icon = (bundled / "Resources/Icons/Gen3DModel.png").read_bytes() if bundled and bundled.is_dir() else download("/icon.png", "image/png")
    if not icon.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid icon PNG")
    directory = Path(destination) if destination else Path(qt.QStandardPaths.writableLocation(qt.QStandardPaths.AppDataLocation)) / "Gen3DModel"
    directory = directory.resolve()
    for relative, data in [("Gen3DModel.py", module), ("Resources/Icons/Gen3DModel.png", icon)]:
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".download")
        temporary.write_bytes(data)
        temporary.replace(path)
    settings = slicer.app.settings()
    paths = settings.value("Modules/AdditionalPaths", []) or []
    if isinstance(paths, str):
        paths = [paths]
    # Slicer settings can store paths relative to its installation directory.
    paths = list(slicer.app.toSlicerHomeAbsolutePaths(paths))
    if str(directory) not in paths:
        paths.append(str(directory))
    settings.setValue("Modules/AdditionalPaths", slicer.app.toSlicerHomeRelativePaths(paths))
    settings.sync()
    print("Gen3DModel installed at " + str(directory))
    print("Restart Slicer. If upgrading a manual install, remove its old Gen3DModel module path to avoid duplicates.")
    return directory


if __name__ == "__main__":
    install()
