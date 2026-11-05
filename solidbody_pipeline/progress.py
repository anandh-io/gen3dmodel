"""Small, bounded parser for live TotalSegmentator CLI progress."""

import re


_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_WINDOW = re.compile(r"(\d{1,3})%\|[^\r\n]*?\|\s*(\d+)\s*/\s*(\d+)")
_PART = re.compile(r"Predicting part (\d+) of (\d+)", re.IGNORECASE)


def elapsed_text(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return "%dh %02dm %02ds" % (hours, minutes, seconds) if hours else "%dm %02ds" % (minutes, seconds)


class TaskLogProgress:
    """Consume newline/CR-delimited updates, including split UTF-8 read chunks.

    Percentages describe the current inference pass only, never the whole task.
    Only known status messages are displayed, rather than raw paths/log output.
    """

    def __init__(self):
        self.pending = ""
        self.phase = "Starting model and preparing input"
        self.part = ""
        self.localizer = False
        self.predicted = False

    def feed(self, chunk):
        text = self.pending + _ANSI.sub("", chunk)
        lines = re.split(r"[\r\n]", text)
        self.pending = lines.pop()[-4096:]
        for line in lines:
            self._line(line.strip())
        return self.phase

    def _line(self, line):
        part = _PART.search(line)
        window = _WINDOW.search(line)
        if "Generating rough segmentation" in line:
            self.localizer = True
            self.part = ""
            self.phase = "Locating the anatomy with the rough segmentation model"
        elif "cropping from" in line.lower():
            self.localizer = False
            self.part = ""
            self.predicted = False
            self.phase = "Cropping the input to the target anatomy"
        elif part:
            self.part = "Model %s/%s; " % part.groups()
            self.phase = self.part + "starting inference"
        elif window:
            percent, completed, total = map(int, window.groups())
            if 0 <= percent <= 100 and 0 <= completed <= total and total > 0:
                prefix = "Anatomy localization; " if self.localizer else self.part
                self.phase = prefix + "inference windows %d/%d (%d%% of this pass)" % (completed, total, percent)
        elif "Predicting..." in line:
            self.phase = ("Anatomy localization; " if self.localizer else "") + "running inference"
        elif "Predicted in" in line:
            self.predicted = True
            self.phase = "Reconstructing segmentation predictions"
        elif line == "Resampling...":
            self.phase = "Restoring input resolution" if self.predicted else "Resampling input to model spacing"
        elif "Saving segmentations" in line:
            self.phase = "Saving segmentation files"
        elif "Splitting into subparts" in line:
            self.phase = "Splitting the volume for inference"
        elif "Removing small blobs" in line or "Applying postprocessing" in line:
            self.phase = "Post-processing segmentation"
        elif "running on cpu" in line.lower():
            self.phase = "GPU unavailable; running on CPU (this can take longer)"


class PipelineCancelled(BaseException):
    """Control flow that must bypass stage error handlers and success popups."""
    pipeline_cancelled = True


class PipelineCancellation:
    def __init__(self):
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def check(self):
        if self.cancelled:
            raise PipelineCancelled("Processing cancelled")


def stop_process_tree(process):
    """Stop only this pipeline's active CLI and its worker processes."""
    import os
    import subprocess
    if process is None or process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
    else:
        import signal
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.wait(timeout=5)
