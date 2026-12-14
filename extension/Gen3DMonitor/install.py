"""Install Gen3DMonitor from the API into Slicer's additional module paths."""
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
import qt
import slicer

BASE_URL = "https://scripts-iitmed.vercel.app"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _download(path, content_type):
    with build_opener(NoRedirect()).open(BASE_URL + path, timeout=30) as response:
        if response.headers.get_content_type() != content_type:
            raise ValueError("Unexpected Gen3DMonitor installer response type")
        data = response.read(8 * 1024 * 1024 + 1)
        if not data or len(data) > 8 * 1024 * 1024:
            raise ValueError("Invalid Gen3DMonitor installer response")
        return data


def install(destination=None):
    module = _download("/monitor/module.py", "text/plain")
    compile(module, "Gen3DMonitor.py", "exec")
    icon = _download("/monitor/icon.png", "image/png")
    if not icon.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid Gen3DMonitor icon")
    svg_names = ("logout", "reload", "save", "remove", "play", "stop", "mouse", "paint", "erase", "undo", "redo")
    svg_icons = [("Resources/Icons/monitor_%s.svg" % name, _download("/monitor/icon/monitor_%s.svg" % name, "image/svg+xml")) for name in svg_names]
    directory = Path(destination) if destination else Path(qt.QStandardPaths.writableLocation(qt.QStandardPaths.AppDataLocation)) / "Gen3DMonitor"
    directory = directory.resolve()
    assets = [("Gen3DMonitor.py", module), ("Resources/Icons/Gen3DMonitor.png", icon)] + svg_icons
    for relative, data in assets:
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".download")
        temporary.write_bytes(data)
        temporary.replace(path)
    settings = slicer.app.settings()
    paths = settings.value("Modules/AdditionalPaths", []) or []
    if isinstance(paths, str):
        paths = [paths]
    paths = list(slicer.app.toSlicerHomeAbsolutePaths(paths))
    if str(directory) not in paths:
        paths.append(str(directory))
    settings.setValue("Modules/AdditionalPaths", slicer.app.toSlicerHomeRelativePaths(paths))
    settings.sync()
    print("Gen3DMonitor installed at " + str(directory))
    print("Restart Slicer or reload modules to open Gen3DMonitor.")
    return directory


if __name__ == "__main__":
    install()
