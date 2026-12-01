"""Tie the browser's life to this Python process.

The browser and every process it starts go into a Windows job object that only
this process holds. When Python ends for any reason (script done, error,
Ctrl+C, window closed, killed from Task Manager) Windows closes the handle and
ends the whole job, so no browser is ever left running.
"""
import ctypes
import subprocess
from ctypes import wintypes

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_nt = ctypes.WinDLL("ntdll")

_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
_k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
_k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
_k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_nt.NtResumeProcess.argtypes = (wintypes.HANDLE,)

CREATE_SUSPENDED = 0x00000004
_KILL_ON_JOB_CLOSE = 0x00002000
_EXTENDED_LIMITS = 9


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class _Extended(ctypes.Structure):
    _fields_ = [("Basic", _Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _check(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    return ok


_u32 = ctypes.WinDLL("user32", use_last_error=True)
_u32.CreateDesktopW.restype = wintypes.HANDLE
_u32.CreateDesktopW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD,
                                wintypes.DWORD, ctypes.c_void_p)
_DESKTOPS = {}             # name -> handle, held for the life of this process so the desktop stays


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _ProcInfo(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


_k32.CreateProcessW.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                ctypes.POINTER(_StartupInfo), ctypes.POINTER(_ProcInfo))
_k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
_k32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)


class _Proc:
    """The parts of Popen that Browser uses, for a process made with CreateProcessW."""

    def __init__(self, pi):
        self._handle, self.pid, self.returncode = pi.hProcess, pi.dwProcessId, None
        _k32.CloseHandle(pi.hThread)

    def poll(self):
        if self.returncode is None:
            code = wintypes.DWORD()
            if _k32.GetExitCodeProcess(self._handle, ctypes.byref(code)) and code.value != 259:  # STILL_ACTIVE
                self.returncode = code.value
        return self.returncode

    def wait(self, timeout=None):
        if _k32.WaitForSingleObject(self._handle, 0xFFFFFFFF if timeout is None else int(timeout * 1000)) != 0:
            raise subprocess.TimeoutExpired("browser", timeout)
        return self.poll()

    def kill(self):
        _k32.TerminateProcess(self._handle, 1)


def _start_on_desktop(cmd, name):
    if name not in _DESKTOPS:
        _DESKTOPS[name] = _check(_u32.CreateDesktopW(name, None, None, 0, 0x10000000, None))  # GENERIC_ALL
    si = _StartupInfo()
    si.cb = ctypes.sizeof(si)
    si.lpDesktop = f"WinSta0\\{name}"
    pi = _ProcInfo()
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
    _check(_k32.CreateProcessW(None, line, None, None, False, CREATE_SUSPENDED, None, None,
                               ctypes.byref(si), ctypes.byref(pi)))
    return _Proc(pi)


class Job:
    def __init__(self):
        self.handle = _check(_k32.CreateJobObjectW(None, None))
        info = _Extended()
        info.Basic.LimitFlags = _KILL_ON_JOB_CLOSE
        _check(_k32.SetInformationJobObject(self.handle, _EXTENDED_LIMITS, ctypes.byref(info), ctypes.sizeof(info)))

    def start(self, cmd, desktop=None):
        """Popen(cmd) inside the job. Started paused and resumed only once it is in,
        so not even its first child can escape.

        desktop: a name, to start the process on that Windows desktop (made if missing)
        instead of the user's. Its windows, and its children's, can then never come in
        front of the program in use: Windows only gives the foreground on the desktop
        that has the input. Measured 2026-11-26: on the user's desktop the first window
        took the foreground 1.8 s after launch even with a game in front and
        SW_SHOWNOACTIVATE set (Firefox's launcher process hands off to a second process)."""
        if desktop:
            proc = _start_on_desktop(cmd, desktop)
        else:
            proc = subprocess.Popen(cmd, creationflags=CREATE_SUSPENDED)
        try:
            _check(_k32.AssignProcessToJobObject(self.handle, int(proc._handle)))
        except OSError:
            proc.kill()
            raise
        _nt.NtResumeProcess(int(proc._handle))
        return proc

    def kill(self):
        if self.handle:
            _k32.TerminateJobObject(self.handle, 1)

    def close(self):
        if self.handle:
            _k32.CloseHandle(self.handle)   # last handle: Windows ends anything still in it
            self.handle = None
