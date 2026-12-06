"""แยกเสียงด้วยโมเดล MDX-Net (.onnx) โดยใช้แค่ numpy + onnxruntime (ไม่ต้องมี PyTorch)
ทำตามขั้นตอนเดียวกับ audio-separator (uvr_lib_v5 / MDXSeparator) ทุกอย่าง:
  STFT (hann, center, reflect) -> ตัดความถี่ต่ำ 3 ช่อง -> โมเดล -> iSTFT -> ต่อชิ้นแบบ overlap (หน้าต่าง hanning)
"""
import os
import sys

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

# พารามิเตอร์ของ UVR-MDX-NET-Inst_HQ_3 (จาก mdx_model_data.json ของ audio-separator)
MODELS = {
    "UVR-MDX-NET-Inst_HQ_3.onnx": dict(compensate=1.022, dim_f=3072, dim_t=256, n_fft=6144, primary="instrumental"),
}
HOP = 1024


def _stft(x, n_fft, hop, window):
    """x: (k, n) -> (k, frames, n_fft//2+1) complex  เหมือน torch.stft(center=True, pad_mode='reflect')
    คำนวณด้วยชนิดเดียวกับ x (float32 เหมือนโมเดลต้นฉบับ เร็วกว่า float64 ราวเท่าตัว)"""
    pad = n_fft // 2
    x = np.pad(x, ((0, 0), (pad, pad)), mode="reflect")
    seg = sliding_window_view(x, n_fft, axis=-1)[:, ::hop] * window.astype(x.dtype, copy=False)
    return np.fft.rfft(seg, axis=-1)


_WSUM: dict = {}  # 1 / ผลรวมหน้าต่างยกกำลังสอง ของแต่ละ (hop, จำนวนเฟรม, หน้าต่าง) คำนวณครั้งเดียว


def _istft(spec, n_fft, hop, window):
    """spec: (k, frames, n_fft//2+1) -> (k, hop*(frames-1))  เหมือน torch.istft(center=True)"""
    k, frames = spec.shape[0], spec.shape[1]
    window = window.astype(np.float32 if spec.dtype == np.complex64 else np.float64, copy=False)
    seg = np.fft.irfft(spec, n=n_fft, axis=-1) * window  # (k, frames, n_fft)
    # ซ้อนเฟรมทีละท่อนยาว hop (วน n_fft/hop รอบ แทนการวนทุกเฟรม)
    r = -(-n_fft // hop)
    if r * hop != n_fft:
        seg = np.pad(seg, ((0, 0), (0, 0), (0, r * hop - n_fft)))
    out = np.zeros((k, frames + r - 1, hop), seg.dtype)
    for j in range(r):
        out[:, j:j + frames] += seg[:, :, j * hop:(j + 1) * hop]
    pad, length = n_fft // 2, n_fft + hop * (frames - 1)
    key = (hop, frames, window.tobytes())
    inv = _WSUM.get(key)
    if inv is None:
        w2 = np.zeros(r * hop)
        w2[:n_fft] = window.astype(np.float64) ** 2
        wsum = np.zeros((frames + r - 1, hop))
        for j in range(r):
            wsum[j:j + frames] += w2[j * hop:(j + 1) * hop]
        wsum = wsum.reshape(-1)[pad:length - pad]
        inv = _WSUM[key] = (1.0 / np.where(wsum > 1e-11, wsum, 1.0)).astype(window.dtype)
    return out.reshape(k, -1)[:, pad:length - pad] * inv


def pipeline(n, pre, run, post, ahead=2):
    """ทำงาน n ชิ้นแบบสายพาน: pre(i) เตรียมล่วงหน้าในเธรด > run(i, x) โมเดล ทีละชิ้นในเธรดนี้ > post(i, y) เก็บผลเรียงลำดับในอีกเธรด
    numpy (FFT) กับตัวรันโมเดลปล่อย GIL ระหว่างคำนวณ ขั้นเตรียม/เก็บผลจึงเดินไปพร้อมกับโมเดลได้ (ไม่ต้องรอกัน)"""
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as pre_pool, ThreadPoolExecutor(1) as post_pool:
        pres = deque(pre_pool.submit(pre, i) for i in range(min(ahead, n)))
        posts: deque = deque()
        for i in range(n):
            x = pres.popleft().result()
            if i + ahead < n:
                pres.append(pre_pool.submit(pre, i + ahead))
            posts.append(post_pool.submit(post, i, run(i, x)))
            while len(posts) > ahead:  # เก็บผลไม่ทัน: รอ ไม่ให้ผลค้างกองในหน่วยความจำ
                posts.popleft().result()
        for f in posts:
            f.result()


class OVSession:
    """รันโมเดลด้วย OpenVINO (เช่น NPU ของ Intel) เรียกใช้แบบเดียวกับ onnxruntime (.run)
    ov_dir = โฟลเดอร์ส่วนเสริม NPU (มี openvino/ ข้างใน)  shape = ขนาดอินพุตคงที่ (NPU ต้องรู้ขนาดแน่นอน)"""

    def __init__(self, model_path, ov_dir, device="NPU", shape=None):
        libs = os.path.join(ov_dir, "openvino", "libs")
        if ov_dir not in sys.path:
            sys.path.insert(0, ov_dir)
        os.add_dll_directory(libs)
        os.environ["PATH"] = libs + os.pathsep + os.environ.get("PATH", "")
        import openvino as ov

        core = ov.Core()
        core.set_property({"CACHE_DIR": os.path.join(ov_dir, "cache")})  # ครั้งแรกแปลงโมเดลนาน ครั้งต่อไปใช้ของเดิม
        model = core.read_model(model_path)
        if shape:
            model.reshape(list(shape))
        self.cm = core.compile_model(model, device, {"PERFORMANCE_HINT": "LATENCY"})
        self.req = self.cm.create_infer_request()
        self.out = self.cm.output(0)
        self.device = device

    def run(self, _names, feeds):
        return [self.req.infer({0: next(iter(feeds.values()))})[self.out]]

    def get_providers(self):
        return [f"OpenVINO-{self.device}"]


class MDXOnnx:
    def __init__(self, model_path, name, providers=None, overlap=0.25, ov_dir=None):
        """ov_dir: ใช้ NPU ผ่าน OpenVINO แทน onnxruntime"""
        p = MODELS[name]
        self.compensate, self.dim_f, self.dim_t, self.n_fft = p["compensate"], p["dim_f"], p["dim_t"], p["n_fft"]
        self.primary = p["primary"]
        self.overlap = overlap
        if ov_dir:
            self.sess = OVSession(model_path, ov_dir, "NPU", shape=(1, 4, self.dim_f, self.dim_t))
        else:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            self.sess = ort.InferenceSession(model_path, sess_options=opts,
                                             providers=providers or ["CPUExecutionProvider"])
        self.providers = self.sess.get_providers()
        self.window = np.hanning(self.n_fft + 1)[:-1].astype(np.float32)  # hann แบบ periodic (เหมือน torch.hann_window)
        self.trim = self.n_fft // 2
        self.chunk = HOP * (self.dim_t - 1)

    def pack(self, part):
        """part: (2, chunk) -> อินพุตของโมเดล (1, 4, dim_f, T)"""
        spec = _stft(part, self.n_fft, HOP, self.window)[:, :, : self.dim_f]  # (2, T, dim_f)
        x = np.empty((1, 4, self.dim_f, spec.shape[1]), np.float32)
        x[0, 0], x[0, 1], x[0, 2], x[0, 3] = spec[0].real.T, spec[0].imag.T, spec[1].real.T, spec[1].imag.T
        x[:, :, :3, :] = 0
        return x

    def unpack(self, y):
        """ผลของโมเดล (4, dim_f, T) -> (2, chunk)"""
        full = np.zeros((2, y.shape[-1], self.n_fft // 2 + 1), np.complex64)
        full.real[0, :, : self.dim_f], full.imag[0, :, : self.dim_f] = y[0].T, y[1].T
        full.real[1, :, : self.dim_f], full.imag[1, :, : self.dim_f] = y[2].T, y[3].T
        return _istft(full, self.n_fft, HOP, self.window)

    def run_model(self, part):
        """part: (2, chunk) -> (2, chunk)"""
        return self.unpack(self.sess.run(None, {"input": self.pack(part)})[0][0])

    def demix(self, mix, progress=None):
        chunk, trim = self.chunk, self.trim
        gen = chunk - 2 * trim
        pad = gen + trim - (mix.shape[-1] % gen)
        mixture = np.concatenate((np.zeros((2, trim), np.float32), mix, np.zeros((2, pad), np.float32)), 1)
        step = int((1 - self.overlap) * chunk)
        result = np.zeros((2, mixture.shape[-1]), np.float32)
        divider = np.zeros((2, mixture.shape[-1]), np.float32)
        starts = list(range(0, mixture.shape[-1], step))

        def pre(n):
            part = mixture[:, starts[n]:starts[n] + chunk]
            if part.shape[-1] < chunk:
                part = np.concatenate((part, np.zeros((2, chunk - part.shape[-1]), np.float32)), -1)
            return self.pack(part)

        def post(n, y):
            i = starts[n]
            end = min(i + chunk, mixture.shape[-1])
            actual = end - i
            win = np.hanning(actual).astype(np.float32) if self.overlap else np.ones(actual, np.float32)
            result[:, i:end] += self.unpack(y)[:, :actual] * win
            divider[:, i:end] += win
            if progress:
                progress((n + 1) / len(starts))

        pipeline(len(starts), pre, lambda _n, x: self.sess.run(None, {"input": x})[0][0], post)
        out = np.divide(result, divider, out=np.zeros_like(result), where=divider > 0)
        return out[:, trim:-trim][:, : mix.shape[-1]]

    def separate(self, mix, progress=None):
        """mix: (2, n) float32 ช่วง -1..1  ->  {"instrumental": (n, 2), "vocals": (n, 2)} ยังไม่ปรับความดัง"""
        mix = mix.astype(np.float32)
        peak = np.abs(mix).max()
        if peak > 0.9:  # normalize แบบเดียวกับ audio-separator
            mix = mix * (0.9 / peak)
        primary = (self.demix(mix, progress) * peak).T
        secondary = -primary * self.compensate + mix.T
        other = "vocals" if self.primary == "instrumental" else "instrumental"
        return {self.primary: primary, other: secondary}


def normalize_out(x, max_peak=0.9):
    """ตอนเขียนไฟล์ audio-separator ลดความดังให้ไม่เกิน 0.9 แยกแต่ละไฟล์"""
    m = np.abs(x).max()
    return x * (max_peak / m) if m > max_peak else x
