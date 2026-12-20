"""A small program in place of NHL 24 for the overlay's live tests: a window that draws, the emulator's log files in their
real form, and, when asked, memory on the graphics card. It writes down what its window was sent, so a test can tell whether
a key or a click got through and whether it lost the focus.

    python tests/perf/standin.py --user-dir DIR [--rect x,y,w,h] [--borderless] [--front] [--vram MB] [--staging MB]
                                 [--fps 60] [--seconds N] [--events FILE]

A line on its input moves it: `move x y w h`, `min`, `restore`, `crash`, `quit`.
"""
import argparse
import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes as wt

P = ctypes.c_void_p

# src/common/diag_log.cpp, FramesHeader, the same text in both forks
HEADER = (
    'frame,t_s,dt_ms,gpu_frame,gfx_submits,asc_submits,draws,dispatches,skip_nopipe,skip_bind,'
    'pipes,pipe_ms,shaders,shader_ms,gpu_waits,stall_ms,readbacks,rb_kb,rb_wait_ms,rb_cpu_w,'
    'rb_cpu_r,vk_submits,gpu_lat_ms,gpu_lat_max_ms,gpu_busy_ms,img_new,img_freed,img_live,'
    'tc_expand,tc_depth_rec,tc_overlap,tc_incompat,cpu_inval,cp_inval,gpu_inval,refresh,'
    'refresh_kb,streamed,snapshots,scene_w,scene_h,rt_sizes,render_passes,vo_w,vo_h,win_w,win_h,'
    'flip_pending,file_reads,file_kb,audio_out,audio_wait_ms,cpu_ms,gpu_thr_ms,present_ms,sim_ms,'
    'render_ms,jobs_ms,page_faults,cs_meta_clear,cs_image_copy,cs_image_clear,cs_hle,flags')


def row(n, t, ms, flags=''):
    """One frame the way OnFramePresented prints it, with counts of the size a game in play has."""
    return (f'{n},{t:.3f},{ms:.2f},{n + 12},9,4,2410,312,0,0,0,0.00,0,0.00,3,0.41,1,64,0.22,1,0,11,6.12,8.40,11.85,2,2,4183,0,0,1,0,'
            f'14,6,38,9,1024,2,1,1920,1080,17,61,1920,1080,1600,900,1,2,128,2,3.10,38.20,9.80,0.70,7.90,8.80,10.90,12,7,0,0,0,{flags}')


def memory_line(t, used_mb, budget_mb, cache_mb):
    """The `memory:` line of nhl24_diag.log (MemoryLine)."""
    return (f'[{t:9.3f}] summary: memory: working set 5120 MB, private 9216 MB, page faults +1200 (120/s) | vram {used_mb} / '
            f'{budget_mb} MB | guest direct 4096 / 5248 MB, flexible 300 / 448 MB | texture cache {cache_mb} MB in 4183 images')


class Logs(threading.Thread):
    """Both log files, flushed once a second like the emulator's sampler thread does."""

    def __init__(self, user_dir, fps):
        super().__init__(daemon=True)
        self.dir, self.fps = os.path.join(user_dir, 'log'), fps
        os.makedirs(self.dir, exist_ok=True)

    def run(self):
        with open(os.path.join(self.dir, 'nhl24_frames.csv'), 'w', newline='\n') as frames, \
                open(os.path.join(self.dir, 'nhl24_diag.log'), 'w', newline='\n') as diag:
            frames.write(HEADER + '\n')
            diag.write('# NHL24 PC diagnostic log\n')
            frames.flush()
            t0, n, t = time.monotonic(), 0, 0.0
            while True:
                time.sleep(1)
                now = time.monotonic() - t0
                while t < now:
                    n += 1
                    ms = 1000 / self.fps * (3 if n % 200 == 0 else 1)
                    t += ms / 1000
                    frames.write(row(n, t, ms, 'S' if n % 200 == 0 else '') + '\n')
                frames.flush()
                if int(now) % 10 == 1:
                    diag.write(memory_line(now, 6200, 7195, 2900) + '\n')
                    diag.flush()


class CardMemory:
    """Buffers on the NVIDIA card (or the first one) through Direct3D 11: `vram` on the card, `staging` where the processor
    can write, which Windows keeps in the PC's RAM."""

    def __init__(self, vram, staging):
        import uuid
        dxgi, d3d = ctypes.WinDLL('dxgi'), ctypes.WinDLL('d3d11')
        factory, self.keep = P(), []
        iid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le)
        dxgi.CreateDXGIFactory1(iid, ctypes.byref(factory))

        def method(obj, i, res, *types):
            table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(P))[0], ctypes.POINTER(P))
            return ctypes.WINFUNCTYPE(res, P, *types)(table[i])
        picked = None
        for i in range(8):
            adapter, desc = P(), ctypes.create_string_buffer(512)
            if method(factory, 12, ctypes.c_long, wt.UINT, P)(factory, i, ctypes.byref(adapter)):
                break
            method(adapter, 10, ctypes.c_long, P)(adapter, desc)
            if picked is None or int.from_bytes(desc.raw[256:260], 'little') == 0x10DE:
                picked = adapter
        device, context = P(), P()
        d3d.D3D11CreateDevice.argtypes = [P, ctypes.c_int, P, wt.UINT, P, wt.UINT, wt.UINT, P, P, P]
        failed = d3d.D3D11CreateDevice(picked, 0, None, 0, None, 0, 7, ctypes.byref(device), None, ctypes.byref(context))
        if failed:
            raise OSError(f'no Direct3D device: {failed & 0xFFFFFFFF:#x}')

        def buffer(mb, usage, bind, access):
            desc, out = (wt.UINT * 6)(mb << 20, usage, bind, access, 0, 0), P()
            failed = method(device, 3, ctypes.c_long, P, P, P)(device, desc, None, ctypes.byref(out))
            if failed:
                raise OSError(f'no buffer: {failed & 0xFFFFFFFF:#x}')
            self.keep.append(out)
            return out
        on_card = [buffer(64, 0, 1, 0) for _ in range(vram // 64)]
        near = [buffer(64, 3, 0, 0x10000 | 0x20000) for _ in range(staging // 64)]
        copy = near[0] if near else buffer(64, 3, 0, 0x10000 | 0x20000)
        for target in on_card + near[1:]:                       # used once, so that it is really there
            method(context, 47, None, P, P)(context, target, copy)
        method(context, 111, None)(context)                     # Flush
        self.device, self.context = device, context


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--user-dir', required=True)
    ap.add_argument('--rect', default='200,200,960,540')
    ap.add_argument('--borderless', action='store_true')
    ap.add_argument('--front', action='store_true')
    ap.add_argument('--vram', type=int, default=0)
    ap.add_argument('--staging', type=int, default=0)
    ap.add_argument('--fps', type=float, default=60)
    ap.add_argument('--seconds', type=float, default=600)
    ap.add_argument('--events')
    a = ap.parse_args()
    user32, gdi32 = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
    user32.SetProcessDpiAwarenessContext.argtypes = [P]
    user32.SetProcessDpiAwarenessContext(-4)
    for name, res, args in (
            ('DefWindowProcW', ctypes.c_ssize_t, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]),
            ('CreateWindowExW', wt.HWND, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ctypes.c_int] * 4 + [P] * 4),
            ('SetWindowPos', wt.BOOL, [wt.HWND, wt.HWND] + [ctypes.c_int] * 4 + [wt.UINT]),
            ('ShowWindow', wt.BOOL, [wt.HWND, ctypes.c_int]), ('SetForegroundWindow', wt.BOOL, [wt.HWND]),
            ('GetDC', wt.HDC, [wt.HWND]), ('ReleaseDC', ctypes.c_int, [wt.HWND, wt.HDC]),
            ('FillRect', ctypes.c_int, [wt.HDC, P, wt.HANDLE]), ('GetClientRect', wt.BOOL, [wt.HWND, P]),
            ('PostMessageW', wt.BOOL, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM])):
        fn = getattr(user32, name)
        fn.restype, fn.argtypes = res, args
    gdi32.CreateSolidBrush.restype = wt.HANDLE
    events = open(a.events, 'a', buffering=1) if a.events else None
    names = {0x100: 'keydown', 0x101: 'keyup', 0x201: 'click', 0x8: 'killfocus', 0x7: 'setfocus'}

    @ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    def proc(hwnd, msg, w, l):
        if msg in names and events:
            events.write(json.dumps([names[msg], int(w), int(l)]) + '\n')
        if msg == 0x2:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, w, l)

    class WndClass(ctypes.Structure):
        _fields_ = [('style', wt.UINT), ('proc', P), ('a', ctypes.c_int), ('b', ctypes.c_int), ('inst', P), ('icon', P),
                    ('cursor', P), ('brush', P), ('menu', wt.LPCWSTR), ('name', wt.LPCWSTR)]
    wc = WndClass()
    wc.proc, wc.name = ctypes.cast(proc, P).value, 'PerfStandIn'
    user32.RegisterClassW(ctypes.byref(wc))
    x, y, w, h = map(int, a.rect.split(','))
    hwnd = user32.CreateWindowExW(0 if a.front else 0x08000000, 'PerfStandIn', 'Stand-in for NHL 24',
                                  0x80000000 if a.borderless else 0x00CF0000, x, y, w, h, None, None, None, None)
    user32.ShowWindow(hwnd, 5 if a.front else 4)
    if a.front:
        user32.SetForegroundWindow(hwnd)
    Logs(a.user_dir, a.fps).start()
    memory = CardMemory(a.vram, a.staging) if a.vram or a.staging else None

    def commands():
        for line in sys.stdin:
            word, *rest = line.split() or ['']
            if word == 'move':
                user32.SetWindowPos(hwnd, None, *map(int, rest), 0x14)          # NOZORDER | NOACTIVATE
            elif word == 'min':
                user32.ShowWindow(hwnd, 7)
            elif word == 'restore':
                user32.ShowWindow(hwnd, 4)
            elif word == 'crash':
                ctypes.WinDLL('kernel32').RaiseFailFastException(None, None, 0)     # ends like a crash, at once
            elif word == 'quit':
                user32.PostMessageW(hwnd, 0x10, 0, 0)
    threading.Thread(target=commands, daemon=True).start()
    print(json.dumps({'hwnd': hwnd, 'pid': os.getpid(), 'memory': bool(memory)}), flush=True)

    brushes = [gdi32.CreateSolidBrush(c) for c in (0x5A4030, 0xE8E2DC)]
    msg, end, n = wt.MSG(), time.monotonic() + a.seconds, 0
    while time.monotonic() < end:
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            if msg.message == 0x12:
                return
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        r = wt.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(r))
        dc = user32.GetDC(hwnd)
        at = n * 6 % max(1, r.right)
        for left, right, brush in ((0, at, 0), (at + 40, r.right, 0), (at, at + 40, 1)):
            part = wt.RECT(left, 0, right, r.bottom)
            user32.FillRect(dc, ctypes.byref(part), brushes[brush])
        user32.ReleaseDC(hwnd, dc)
        n += 1
        time.sleep(1 / 30)


if __name__ == '__main__':
    main()
