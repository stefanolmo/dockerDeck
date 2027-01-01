"""Runs command lines without blocking the UI. One `Executor` per backend: the real one here, the fake one in sim.py."""
from __future__ import annotations

import codecs
from typing import Callable

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment

Output = Callable[[str, str], None]           # (text, "out" | "err")
Done = Callable[[int, str, str], None]        # (exit code, whole stdout, whole stderr)


class ProcessExecutor(QObject):
    def run(self, argv: list[str], on_done: Done, on_output: Output | None = None) -> None:
        proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C.UTF-8")
        proc.setProcessEnvironment(env)
        chunks: dict[str, list[str]] = {"out": [], "err": []}
        decoders = {k: codecs.getincrementaldecoder("utf-8")("replace") for k in chunks}
        finished = []

        def read(kind: str) -> None:
            data = proc.readAllStandardOutput() if kind == "out" else proc.readAllStandardError()
            text = decoders[kind].decode(bytes(data))
            if text:
                chunks[kind].append(text)
                if on_output:
                    on_output(text, kind)

        def end(code: int) -> None:
            if finished:
                return
            finished.append(True)
            read("out"); read("err")
            proc.deleteLater()
            on_done(code, "".join(chunks["out"]), "".join(chunks["err"]))

        def failed(error) -> None:
            if error == QProcess.FailedToStart:       # `finished` is never emitted in this case
                message = f"{argv[0]}: command not found or not executable"
                chunks["err"].append(message)
                if on_output:
                    on_output(message, "err")
                end(127)

        proc.readyReadStandardOutput.connect(lambda: read("out"))
        proc.readyReadStandardError.connect(lambda: read("err"))
        proc.finished.connect(lambda code, status: end(code if status == QProcess.NormalExit else -1))
        proc.errorOccurred.connect(failed)
        proc.start(argv[0], argv[1:])
        proc.closeWriteChannel()
