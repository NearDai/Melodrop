"""แยกเสียงด้วยโมเดล MDX-Net (.onnx) โดยใช้แค่ numpy + onnxruntime (ไม่ต้องมี PyTorch)
ทำตามขั้นตอนเดียวกับ audio-separator (uvr_lib_v5 / MDXSeparator) ทุกอย่าง:
  STFT (hann, center, reflect) -> ตัดความถี่ต่ำ 3 ช่อง -> โมเดล -> iSTFT -> ต่อชิ้นแบบ overlap (หน้าต่าง hanning)
"""
import os
import sys

import numpy as np

# พารามิเตอร์ของ UVR-MDX-NET-Inst_HQ_3 (จาก mdx_model_data.json ของ audio-separator)
MODELS = {
    "UVR-MDX-NET-Inst_HQ_3.onnx": dict(compensate=1.022, dim_f=3072, dim_t=256, n_fft=6144, primary="instrumental"),
}
HOP = 1024


def _stft(x, n_fft, hop, window):
    """x: (k, n) -> (k, n_fft//2+1, frames) complex  เหมือน torch.stft(center=True, pad_mode='reflect')"""
    pad = n_fft // 2
    x = np.pad(x, ((0, 0), (pad, pad)), mode="reflect")
    frames = 1 + (x.shape[-1] - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(frames)[:, None]
    seg = x[:, idx] * window  # (k, frames, n_fft)
    return np.fft.rfft(seg, axis=-1).transpose(0, 2, 1)


def _istft(spec, n_fft, hop, window):
    """spec: (k, n_fft//2+1, frames) -> (k, hop*(frames-1))  เหมือน torch.istft(center=True)"""
    frames = spec.shape[-1]
    seg = np.fft.irfft(spec.transpose(0, 2, 1), n=n_fft, axis=-1) * window  # (k, frames, n_fft)
    length = n_fft + hop * (frames - 1)
    out = np.zeros((spec.shape[0], length))
    wsum = np.zeros(length)
    w2 = window ** 2
    for t in range(frames):
        out[:, t * hop:t * hop + n_fft] += seg[:, t]
        wsum[t * hop:t * hop + n_fft] += w2
    pad = n_fft // 2
    out, wsum = out[:, pad:length - pad], wsum[pad:length - pad]
    return out / np.where(wsum > 1e-11, wsum, 1.0)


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
        self.window = np.hanning(self.n_fft + 1)[:-1]  # hann แบบ periodic (เหมือน torch.hann_window)
        self.trim = self.n_fft // 2
        self.chunk = HOP * (self.dim_t - 1)

    def run_model(self, part):
        """part: (2, chunk) -> (2, chunk)"""
        spec = _stft(part, self.n_fft, HOP, self.window)[:, : self.dim_f]  # (2, dim_f, T)
        x = np.stack([spec[0].real, spec[0].imag, spec[1].real, spec[1].imag])[None].astype(np.float32)
        x[:, :, :3, :] = 0
        y = self.sess.run(None, {"input": x})[0][0]  # (4, dim_f, T)
        full = np.zeros((2, self.n_fft // 2 + 1, y.shape[-1]), dtype=np.complex128)
        full[0, : self.dim_f] = y[0] + 1j * y[1]
        full[1, : self.dim_f] = y[2] + 1j * y[3]
        return _istft(full, self.n_fft, HOP, self.window)

    def demix(self, mix, progress=None):
        chunk, trim = self.chunk, self.trim
        gen = chunk - 2 * trim
        pad = gen + trim - (mix.shape[-1] % gen)
        mixture = np.concatenate((np.zeros((2, trim), np.float32), mix, np.zeros((2, pad), np.float32)), 1)
        step = int((1 - self.overlap) * chunk)
        result = np.zeros((2, mixture.shape[-1]), np.float32)
        divider = np.zeros((2, mixture.shape[-1]), np.float32)
        starts = list(range(0, mixture.shape[-1], step))
        for n, i in enumerate(starts):
            end = min(i + chunk, mixture.shape[-1])
            actual = end - i
            win = np.tile(np.hanning(actual)[None], (2, 1)) if self.overlap else np.ones((2, actual))
            part = mixture[:, i:end]
            if actual < chunk:
                part = np.concatenate((part, np.zeros((2, chunk - actual), np.float32)), -1)
            out = self.run_model(part)
            out[:, :actual] *= win
            divider[:, i:end] += win
            result[:, i:end] += out[:, :actual]
            if progress:
                progress((n + 1) / len(starts))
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
