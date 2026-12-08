"""Bounded helper processes for the downloader and its dependency checks."""

import ctypes as C
from ctypes import wintypes as W
import os
import signal
import subprocess
import tempfile

WINDOWS = os.name == 'nt'
CREATE_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class Job:
    # Closing the job kills yt-dlp and its descendants if the terminal closes.
    class Limits(C.Structure):
        _fields_ = [('user_process', C.c_longlong), ('user_job', C.c_longlong),
                    ('flags', W.DWORD), ('min_working', C.c_size_t), ('max_working', C.c_size_t),
                    ('active_limit', W.DWORD), ('affinity', C.c_size_t),
                    ('priority', W.DWORD), ('scheduling', W.DWORD)]

    class IO(C.Structure):
        _fields_ = [(name, C.c_ulonglong) for name in
                    ('operations_read', 'operations_write', 'operations_other',
                     'transfer_read', 'transfer_write', 'transfer_other')]

    if WINDOWS:
        api = C.WinDLL('kernel32', use_last_error=True)
        api.CreateJobObjectW.argtypes = [C.c_void_p, W.LPCWSTR]
        api.CreateJobObjectW.restype = W.HANDLE
        api.SetInformationJobObject.argtypes = [W.HANDLE, C.c_int, C.c_void_p, W.DWORD]
        api.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
        api.CloseHandle.argtypes = [W.HANDLE]

    def __init__(self, process):
        class Extended(C.Structure):
            _fields_ = [('basic', Job.Limits), ('io', Job.IO),
                        ('process_memory', C.c_size_t), ('job_memory', C.c_size_t),
                        ('peak_process', C.c_size_t), ('peak_job', C.c_size_t)]
        self.handle = self.api.CreateJobObjectW(None, None)
        if self.handle:
            limits = Extended()
            limits.basic.flags = 0x2000
            if not (self.api.SetInformationJobObject(self.handle, 9, C.byref(limits), C.sizeof(limits))
                    and self.api.AssignProcessToJobObject(self.handle, int(process._handle))):
                self.close()

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def stop_process_tree(process, job):
    if job:
        if process.poll() is None and not job.handle:
            try:
                subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=CREATE_FLAGS, timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        job.close()
    elif not WINDOWS:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
        process.wait(timeout=5)


def capture_process(args, *, cwd, env, timeout):
    """Collect short diagnostics without a descendant holding a pipe open."""
    arguments = [str(value) for value in args]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(arguments, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                   stdout=stdout, stderr=stderr, creationflags=CREATE_FLAGS,
                                   start_new_session=not WINDOWS)
        job = Job(process) if WINDOWS else None
        try:
            code = process.wait(timeout=timeout)
        except BaseException:
            stop_process_tree(process, job)
            raise
        finally:
            if job:
                job.close()
        stdout.seek(0)
        stderr.seek(0)
        limit = 1024 * 1024
        return subprocess.CompletedProcess(arguments, code, stdout.read(limit).decode('utf-8', errors='replace'),
                                           stderr.read(limit).decode('utf-8', errors='replace'))
