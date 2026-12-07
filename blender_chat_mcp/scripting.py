"""A single local review slot for full-access Python scripts."""
import io
import time
import traceback
from contextlib import redirect_stderr, redirect_stdout

import bpy

from .ipc import write_json


class LimitedOutput(io.StringIO):
    def write(self, text):
        remaining = 32000 - self.tell()
        if remaining > 0:
            super().write(text[:remaining])
        return len(text)


class ScriptReview:
    def __init__(self):
        self.text = None
        self.directory = None
        self.job = None
        self.expires = 0
        self.editor_area = None

    def submit(self, directory, job, source):
        if self.job:
            raise ValueError("Another script is awaiting review in Blender.")
        text = bpy.data.texts.new("Chat Review " + job[:8] + ".py")
        text.write(source)
        text.cursor_set(0)
        self.text, self.directory, self.job = text, directory, job
        self.expires = time.monotonic() + 600
        (directory / f"review_{job}").touch()

    def finish(self, result):
        directory, job, block = self.directory, self.job, self.text
        self.text = self.directory = self.job = self.editor_area = None
        if job:
            if directory.is_dir():
                write_json(directory / f"jobres_{job}.json", result)
                (directory / f"review_{job}").unlink(missing_ok=True)
            try:
                bpy.data.texts.remove(block)
            except (ReferenceError, RuntimeError):
                pass

    def cancel(self):
        if self.job:
            self.finish({"error": "Python review was cancelled or expired in Blender."})

    def run(self):
        out, err = LimitedOutput(), LimitedOutput()
        active = self.directory / f"work_{self.job}.json"
        active.touch()
        try:
            source = self.text.as_string()
            with redirect_stdout(out), redirect_stderr(err):
                namespace = {"bpy": bpy, "__name__": "__main__"}
                exec(compile(source, "<Blender Chat MCP>", "exec"), namespace)
            result = {"data": {"status": "completed", "stdout": out.getvalue(), "stderr": err.getvalue()}}
        except BaseException:
            details = {"status": "error", "stdout": out.getvalue(), "stderr": err.getvalue(),
                       "traceback": traceback.format_exc(limit=12)[-16000:]}
            result = {"script_error": details}
        finally:
            active.unlink(missing_ok=True)
        self.finish(result)


review = ScriptReview()
