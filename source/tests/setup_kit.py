"""What the Setup tests share: made-up builds with copies of real settings files, and a stand-in nhl24.exe."""
import ctypes
import os
import pathlib
import shutil
import subprocess

from fake_builds import make_build
from overtime_roster.app import builds as B

DATA = pathlib.Path(__file__).parent / 'setup_data'
CSC = pathlib.Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
STANDIN = r'''
using System; using System.Collections; using System.IO; using System.Threading;
class P { static int Main(string[] a) {
  string o = Environment.GetEnvironmentVariable("OT24_STANDIN_OUT");
  using (var w = new StreamWriter(o + ".tmp")) {
    w.WriteLine("args=" + a.Length); w.WriteLine("cwd=" + Environment.CurrentDirectory);
    foreach (DictionaryEntry e in Environment.GetEnvironmentVariables()) w.WriteLine("env:" + e.Key + "=" + e.Value); }
  File.Move(o + ".tmp", o);
  var end = DateTime.Now.AddSeconds(30);
  while (!File.Exists(o + ".stop") && DateTime.Now < end) Thread.Sleep(20);
  for (int i = 0; i < 100; i++) {
    try {
      using (var f = new FileStream(o + ".stop", FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
      using (var r = new StreamReader(f)) { int code; if (int.TryParse(r.ReadToEnd().Trim(), out code)) return code; }
    } catch (IOException) { }
    Thread.Sleep(20); }
  return 9; } }
'''


def install(root, ident):
    """A made-up install with a copy of a real build's settings."""
    root = make_build(root, 'hilals' if ident in ('hilals', B.VRAM) else 'hajdeo', game=ident != B.VRAM)
    for name in B.RUNTIME + ((B.DLSS_FILE,) if ident in ('hilals', B.VRAM) else ()):
        (root / name).write_bytes(b'MZ')
    shutil.copy(DATA / ('hilals.json' if ident in ('hilals', B.VRAM) else 'hajdeo.json'), root / 'user' / 'config.json')
    (root / 'user' / 'input_config').mkdir()
    for name in ('default.ini', 'global.ini'):
        shutil.copy(DATA / name, root / 'user' / 'input_config' / name)
    if ident == B.VRAM:
        (root / B.TALL_NATIVE).write_text('Tallcedar-native build', encoding='utf-8')
        shutil.rmtree(root / 'user' / 'home')
    if ident in ('hilals', B.VRAM):
        tex = root / 'user' / 'texture_override'
        tex.mkdir(exist_ok=True)
        (tex / 'placeholder.dds').write_bytes(b'dds')     # so the auto Utah download does not run in tests
    return root


def compile_standin(folder):
    """A small program called nhl24.exe that writes down how it was started and ends when it is told to."""
    folder = pathlib.Path(folder)
    (folder / 's.cs').write_text(STANDIN, encoding='utf-8')
    subprocess.run([str(CSC), '/nologo', '/target:winexe', f"/out:{folder / 'nhl24.exe'}", str(folder / 's.cs')], check=True,
                   capture_output=True)
    return folder / 'nhl24.exe'


def image_of(pid):
    k = ctypes.WinDLL('kernel32')
    k.OpenProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = (ctypes.c_void_p,)
    k.QueryFullProcessImageNameW.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_void_p)
    handle = k.OpenProcess(0x1000, False, pid)
    if not handle:
        return ''
    text, size = ctypes.create_unicode_buffer(1024), ctypes.c_uint32(1024)
    k.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size))
    k.CloseHandle(handle)
    return text.value


def tree(*roots):
    """{path: its bytes, or None for a folder} of everything under the roots."""
    return {str(p): p.read_bytes() if p.is_file() else None for r in roots for p in sorted(pathlib.Path(r).rglob('*'))}
