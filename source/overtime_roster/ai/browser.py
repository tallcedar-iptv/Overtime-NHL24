"""Our own JavaScript run by Edge (or Chrome) without a window, bytes in and bytes out. For what has to be the same picture as the page
makes (web/js/tabs/jersey-view.js, the jersey painter): the page's own files run here, not a copy of them.

`run(modules, script, inputs, seconds)` puts everything into one file: the browser refuses ES modules from file://, so each module goes in
as a data: address under a name of an import map, and the `from '...'` lines are pointed at those names. Bytes go in and come out as base64
text (out through --dump-dom), so nothing is re-coded on the way: no canvas, no screenshot, no premultiplied colours.

- The page may load nothing (Content-Security-Policy) and the browser has no way to the internet (a proxy that leads nowhere).
- Its own profile folder, removed afterwards. Every process it starts is in one Windows job, which is closed when the run is over or too
  long: nothing stays behind.
- One at a time.
- WebGL is drawn by the processor (SwiftShader), so no graphics card is needed.
"""
import base64
import ctypes
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse

from ..app import procs
from . import actions
from .makers import find_edge

SECONDS = 60
NAME = re.compile(r'[A-Za-z0-9_.-]{1,60}')
FLAGS = ('--headless=new', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist',
         '--hide-scrollbars', '--force-device-scale-factor=1', '--no-first-run', '--no-default-browser-check', '--disable-extensions',
         '--disable-sync', '--disable-background-networking', '--disable-component-update', '--disable-breakpad', '--mute-audio',
         '--proxy-server=127.0.0.1:9', '--proxy-bypass-list=<-loopback>')
FROM = re.compile(r'''((?:^|[;\n])\s*(?:import|export)\b[^'";]*?\bfrom\s*|(?:^|[;\n])\s*import\s*)(['"])(\.{1,2}/[^'"\n]+)\2''')
EXPORTS = re.compile(r'(?:^|[;\n}])\s*export\b')
MSG_NO_BROWSER = 'Neither Edge nor Chrome was found on this PC, so the pictures cannot be drawn.'
MSG_SLOW = 'Drawing took longer than {} seconds and was stopped.'
MSG_FAILED = 'The browser could not draw the picture.'
_ONE = threading.Lock()

PAGE_START = '''const enc = (b) => b.toBase64 ? b.toBase64() : (() => { let s = ''; for (let i = 0; i < b.length; i += 32768)
  s += String.fromCharCode.apply(null, b.subarray(i, i + 32768)); return btoa(s); })();
const dec = (s) => { if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s); const t = atob(s), b = new Uint8Array(t.length);
  for (let i = 0; i < t.length; i++) b[i] = t.charCodeAt(i); return b; };
const put = (id, text) => { const e = document.createElement('pre'); e.id = id; e.textContent = text; document.body.appendChild(e); };
window.inputs = {};
for (const e of document.querySelectorAll('script[data-input]')) { inputs[e.dataset.input] = dec(e.textContent); e.remove(); }
window.output = (name, bytes) => put('ot-out-' + name, enc(bytes instanceof Uint8Array ? bytes
  : new Uint8Array(bytes.buffer || bytes, bytes.byteOffset || 0, bytes.byteLength)));
// The page is read when the browser's virtual clock has nothing left to do, and decoding a picture or a canvas does not count. So a
// load (of nothing) is always under way until the script has ended: the clock waits, and so does the reading.
let working = true;
const load = window.fetch.bind(window);                 // kept: a script may put its own fetch in place
(async () => { while (working) await load('data:,'); })();
const fail = (why) => { working = false; put('ot-error', why); };
window.otDone = () => { working = false; put('ot-done', ''); };
window.addEventListener('error', (e) => {                // (a page may say this one while it lays itself out: nothing failed)
  if (!String(e.message).startsWith('ResizeObserver loop')) fail(String(e.message || 'error'));
}, true);
window.addEventListener('unhandledrejection', (e) => fail(String((e.reason && e.reason.message) || e.reason)));
for (const s of document.querySelectorAll('script')) if (!s.type) s.remove();
'''


# --- the page ---------------------------------------------------------------------------------------------------------------------
def _data_url(text):
    return 'data:text/javascript;base64,' + base64.b64encode(text.encode('utf-8')).decode('ascii')


def build_page(modules, script, inputs):
    """The one HTML file. A module file with no `export` (React) is a plain script; the others, and what they import from the files
    beside them, can be imported by the script by their file name."""
    plain, names, todo, imports = [], {}, [], {}
    for path in modules:
        path = os.path.abspath(path)
        with open(path, encoding='utf-8') as f:
            text = f.read()
        if EXPORTS.search(text):
            names[path] = os.path.basename(path)
            todo.append(path)
        else:
            plain.append(text.replace('</script', '<\\/script'))
    done = set()
    while todo:
        path = todo.pop()
        if path in done:
            continue
        done.add(path)
        with open(path, encoding='utf-8') as f:
            text = f.read()

        def point(m, here=os.path.dirname(path)):
            other = os.path.normpath(os.path.join(here, m.group(3)))
            names.setdefault(other, f'ot-module-{len(names)}')
            todo.append(other)
            return f'{m.group(1)}"{names[other]}"'
        imports[names[path]] = _data_url(FROM.sub(point, text))
    nonce = secrets.token_hex(16)
    tag = f'<script nonce="{nonce}"'
    parts = ['<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
             f'script-src \'nonce-{nonce}\' data:; connect-src data:; base-uri \'none\'; form-action \'none\'">',
             f'{tag} type="importmap">{json.dumps({"imports": imports})}</script><body>']
    for name, data in inputs.items():
        if not NAME.fullmatch(name):
            raise ValueError(f'not an input name: {name!r}')
        parts.append(f'<script type="application/octet-stream" data-input="{name}">{base64.b64encode(data).decode("ascii")}</script>')
    parts += [f'{tag}>{text}</script>' for text in plain]
    parts.append(f'{tag}>{PAGE_START}</script>')
    body = script.replace('</script', '<\\/script')
    parts.append(f'{tag} type="module">{body}\n;otDone();</script>')
    return ''.join(parts)


# --- the processes ----------------------------------------------------------------------------------------------------------------
class _Job:
    """A Windows job that ends every process in it, and everything those started, when it is closed."""

    def __init__(self, proc):
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [('Basic', Basic), ('IoInfo', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t),
                        ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                        ('PeakJobMemoryUsed', ctypes.c_size_t)]
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._k32, self._job, self._seen = k32, k32.CreateJobObjectW(None, None), {}
        limits = Extended()
        limits.Basic.LimitFlags = 0x2000            # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not (self._job and k32.SetInformationJobObject(self._job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
                and k32.AssignProcessToJobObject(self._job, int(proc._handle))):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error
        resume = ctypes.WinDLL('ntdll').NtResumeProcess
        resume.argtypes = (wintypes.HANDLE,)
        resume(int(proc._handle))                   # started suspended, so that no child is born outside the job

    def watch(self):
        """Keep a handle to wait on for every process seen in the job. The browser ends some of its own itself; those leave the
        job's list while they are still closing, so they are noted while they run."""
        from ctypes import wintypes

        class Ids(ctypes.Structure):
            _fields_ = [('assigned', wintypes.DWORD), ('listed', wintypes.DWORD), ('pid', ctypes.c_size_t * 256)]
        ids, k32 = Ids(), self._k32
        k32.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        if self._job and k32.QueryInformationJobObject(self._job, 3, ctypes.byref(ids), ctypes.sizeof(ids), None):
            for pid in ids.pid[:ids.listed]:
                if pid not in self._seen and (handle := k32.OpenProcess(0x100000, False, pid)):    # SYNCHRONIZE
                    self._seen[pid] = handle

    def close(self):
        """End everything in the job and wait until it is gone."""
        if not self._job:
            return
        from ctypes import wintypes
        k32 = self._k32
        self.watch()
        k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k32.TerminateJobObject(self._job, 1)
        k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        for handle in self._seen.values():
            k32.WaitForSingleObject(handle, 10000)
            k32.CloseHandle(handle)
        self._seen = {}
        k32.CloseHandle(self._job)
        self._job = None


def _start(argv, out, seconds):
    """Run it to its end or to the time limit; either way nothing of it is left. False when it was too slow."""
    windows = os.name == 'nt'
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | (0x4 if windows else 0)         # CREATE_SUSPENDED
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL, creationflags=flags,
                            env=procs.clean_environment())
    job, over = None, time.monotonic() + seconds
    try:
        job = _Job(proc) if windows else None
        while proc.poll() is None:
            if time.monotonic() > over:
                return False
            if job:
                job.watch()
            time.sleep(0.05)
        return True
    finally:
        if job:
            job.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait()


def _remove(folder):
    for _ in range(50):                         # a process that just ended can hold a file for a moment
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        time.sleep(0.1)


def run(modules, script, inputs, seconds=SECONDS):
    """{name: bytes} of everything the script gave to output(name, bytes).

    modules: paths of our own .js files. script: module code; it imports what it needs by file name, reads the Uint8Array
    `inputs[name]` and calls `output(name, bytes)`. inputs: {name: bytes}. ActionError when there is no browser, when it is too
    slow or when the script fails."""
    browser = find_edge()
    if not browser:
        raise actions.ActionError(MSG_NO_BROWSER)
    page = build_page(modules, script, inputs)
    with _ONE:
        folder = tempfile.mkdtemp(prefix='ot24-web-')
        try:
            path, dom = os.path.join(folder, 'page.html'), os.path.join(folder, 'dom.html')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(page)
            argv = [browser, *FLAGS, f'--user-data-dir={os.path.join(folder, "user")}', '--dump-dom',
                    f'--virtual-time-budget={int(seconds * 1000) + 1000}',        # a script may wait: the page is read after it
                    'file:///' + urllib.parse.quote(path.replace('\\', '/'), safe='/:')]
            with open(dom, 'wb') as out:
                if not _start(argv, out, seconds):
                    raise actions.ActionError(MSG_SLOW.format(seconds))
            with open(dom, 'rb') as f:
                said = f.read()
        finally:
            _remove(folder)
    error = re.search(rb'<pre id="ot-error">([^<]*)</pre>', said)
    if error or b'<pre id="ot-done">' not in said:
        why = html.unescape(error.group(1).decode('utf-8', 'replace'))[:200] if error else ''
        raise actions.ActionError(MSG_FAILED + (f' ({why})' if why else ''))
    return {m.group(1).decode(): base64.b64decode(m.group(2))
            for m in re.finditer(rb'<pre id="ot-out-([A-Za-z0-9_.-]+)">([^<]*)</pre>', said)}
