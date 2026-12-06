"""โมเดล RoFormer (MelBand / BS) แบบ ONNX: แปลงจาก .ckpt ครั้งเดียว แล้วรันด้วย onnxruntime (DirectML = การ์ดจอทุกยี่ห้อ)
ไม่ต้องมี PyTorch ตอนรัน (ต้องมีแค่ตอนแปลง)

แบ่งงานเหมือนตัวโมเดลเดิมทุกอย่าง:
  STFT (numpy) -> [ส่วนโครงข่าย: band split > transformer > mask  = ไฟล์ .onnx] -> คูณ mask -> iSTFT (numpy)
ตัดเพลงเป็นช่วงและต่อกลับแบบเดียวกับ audio-separator (หน้าต่าง hamming ซ้อนกัน)

ไฟล์ที่ได้จากการแปลง (ข้างไฟล์ .ckpt):  <ชื่อ>.onnx  <ชื่อ>.onnx.data  <ชื่อ>.onnx.json (ค่าที่ต้องใช้ตอนรัน)
"""
import json
import os

import numpy as np

from mdx_onnx import _istft, _stft, pipeline

VERSION = 1  # เปลี่ยนเมื่อวิธีแปลงเปลี่ยน (ไฟล์เก่าจะถูกแปลงใหม่)


def onnx_path(ckpt: str) -> str:
    return os.path.splitext(ckpt)[0] + ".onnx"


def ready(ckpt: str) -> bool:
    """แปลงไว้แล้ว (และเป็นวิธีแปลงรุ่นปัจจุบัน)"""
    p = onnx_path(ckpt)
    try:
        with open(p + ".json", encoding="utf-8") as f:
            return json.load(f).get("version") == VERSION and os.path.exists(p) and os.path.exists(p + ".data")
    except (OSError, ValueError):
        return False


# ======================= แปลง (ต้องมี PyTorch + audio-separator + onnxscript) =======================
def export(ckpt: str, yaml_path: str, log=print) -> str:
    import torch
    import yaml
    from torch import nn

    cfg = yaml.load(open(yaml_path, encoding="utf-8"), Loader=yaml.UnsafeLoader)
    mc = cfg["model"]
    bs = "freqs_per_bands" in mc
    if bs:
        from audio_separator.separator.uvr_lib_v5.roformer.bs_roformer import BSRoformer as Model
    else:
        from audio_separator.separator.uvr_lib_v5.roformer.mel_band_roformer import MelBandRoformer as Model
    import inspect

    keys = inspect.signature(Model.__init__).parameters
    m = Model(**{k: v for k, v in mc.items() if k in keys})
    sd = torch.load(ckpt, map_location="cpu", weights_only=True)
    if isinstance(sd, dict) and "state_dict" in sd:
        sd = sd["state_dict"]
    elif isinstance(sd, dict) and "model" in sd:
        sd = sd["model"]
    m.load_state_dict({k: v.float() for k, v in sd.items()})
    m.eval()

    class SliceGLU(nn.Module):
        """GLU แบบตัดครึ่งด้วย slice (DirectML คำนวณ GLU แบบ Split ผิด) ผลเท่าเดิมทุกอย่าง"""

        def forward(self, x):
            h = x.shape[-1] // 2
            return x[..., :h] * torch.sigmoid(x[..., h:])

    def swap(mod):
        for name, child in mod.named_children():
            if isinstance(child, nn.GLU):
                setattr(mod, name, SliceGLU())
            else:
                swap(child)

    swap(m)

    class Core(nn.Module):
        """ส่วนโครงข่ายของโมเดล (เหมือน forward ของต้นฉบับ ตั้งแต่ band split ถึง mask)"""

        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):  # (1, T, F*2) -> (1, n, T, F*2)
            m = self.m
            x = m.band_split(x)
            for block in m.layers:
                if len(block) == 3:
                    lin, tt, ft = block
                    b, t, f, d = x.shape
                    x = lin(x.reshape(b, t * f, d)).reshape(b, t, f, d)
                else:
                    tt, ft = block
                b, t, f, d = x.shape
                x = x.permute(0, 2, 1, 3).reshape(b * f, t, d)
                x = tt(x)
                x = x.reshape(b, f, t, d).permute(0, 2, 1, 3).reshape(b * t, f, d)
                x = ft(x)
                x = x.reshape(b, t, f, d)
            if hasattr(m, "final_norm"):
                x = m.final_norm(x)
            return torch.stack([fn(x) for fn in m.mask_estimators], dim=1)

    n_fft, hop = mc.get("stft_n_fft", 2048), mc.get("stft_hop_length", 512)
    win = mc.get("stft_win_length", n_fft)
    frames = int(cfg.get("inference", {}).get("dim_t") or cfg["audio"]["dim_t"])
    freqs = n_fft // 2 + 1
    if bs:
        fi = np.arange(freqs * 2)  # BS: ใช้ทุกความถี่เรียงตามลำดับ
        nb = None
    else:
        fi = m.freq_indices.numpy()
        nb = m.num_bands_per_freq.numpy()
    x = torch.zeros(1, frames, len(fi) * 2, dtype=torch.float16)
    core = Core(m).eval().to(torch.float16)
    out = onnx_path(ckpt)
    log("export")
    import contextlib
    import sys

    with contextlib.redirect_stdout(sys.stderr):  # ข้อความของตัวแปลงไม่ปนกับข้อความที่ส่งให้โปรแกรมหลัก
        torch.onnx.export(core, (x,), out, input_names=["x"], output_names=["mask"], opset_version=18, dynamo=True,
                          external_data=True)
    import onnx  # ค่าคงที่ตัวเล็กเก็บในไฟล์หลัก น้ำหนักใหญ่ไว้ใน .data (onnxruntime ต้องการแบบนี้)

    model = onnx.load(out, load_external_data=True)
    os.remove(out)
    os.remove(out + ".data")
    onnx.save_model(model, out, save_as_external_data=True, all_tensors_to_one_file=True,
                    location=os.path.basename(out) + ".data", size_threshold=4096)
    tr = cfg["training"]
    target = tr.get("target_instrument") or tr["instruments"][0]
    other = next((s for s in tr["instruments"] if s != target), "other")
    meta = {"version": VERSION, "kind": "bs" if bs else "mel", "n_fft": n_fft, "hop": hop, "win": win,
            "frames": frames, "num_stems": int(mc.get("num_stems", 1)), "target": target, "other": other,
            "overlap": int(cfg.get("inference", {}).get("num_overlap") or 2),
            "freq_indices": fi.tolist(), "num_bands_per_freq": None if nb is None else nb.tolist()}
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return out


# ======================= รัน (ต้องมีแค่ numpy + onnxruntime) =======================
class RoformerOnnx:
    def __init__(self, ckpt: str, providers=None, overlap=None):
        import onnxruntime as ort

        p = onnx_path(ckpt)
        with open(p + ".json", encoding="utf-8") as f:
            self.meta = meta = json.load(f)
        so = ort.SessionOptions()
        so.log_severity_level = 3
        so.enable_mem_pattern = False  # DirectML ต้องปิด
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.sess = ort.InferenceSession(p, so, providers=providers or ["CPUExecutionProvider"])
        self.providers = self.sess.get_providers()
        self.n_fft, self.hop = meta["n_fft"], meta["hop"]
        self.window = np.hanning(meta["win"] + 1)[:-1].astype(np.float32)  # hann แบบ periodic (เหมือน torch.hann_window)
        self.fi = np.asarray(meta["freq_indices"])
        self.inv_nb = None  # BS: mask ตรงกับทุกความถี่
        if meta["num_bands_per_freq"] is not None:  # MelBand: แถบซ้อนกัน ต้องเฉลี่ย mask ของความถี่ที่อยู่หลายแถบ
            nb = np.repeat(np.asarray(meta["num_bands_per_freq"]), 2)
            self.inv_nb = (1.0 / np.maximum(nb, 1e-8)).astype(np.float32)
            # รวม mask ของช่องที่ชี้ความถี่เดียวกัน: เรียงตามความถี่ แล้วบวกเป็นกลุ่ม (เร็วกว่า np.add.at มาก)
            self.order = np.argsort(self.fi, kind="stable")
            self.uniq, self.group = np.unique(self.fi[self.order], return_index=True)
        self.chunk = self.hop * (meta["frames"] - 1)
        self.overlap = overlap or meta["overlap"]
        self.dtype = np.float16 if self.sess.get_inputs()[0].type == "tensor(float16)" else np.float32

    def pack(self, part):
        """part: (2, chunk) -> (สเปกตรัม (t, f*2), อินพุตของโมเดล (1, t, F*2))"""
        S = _stft(part, self.n_fft, self.hop, self.window)  # (2, t, f)
        X = S.transpose(1, 2, 0).reshape(S.shape[1], -1)  # t (f s)
        x = X[:, self.fi]
        return X, np.stack([x.real, x.imag], -1).reshape(1, x.shape[0], -1).astype(self.dtype)

    def unpack(self, X, m):
        """สเปกตรัม + mask จากโมเดล (t, F*2) -> (2, chunk) ส่วนที่เป็นเป้าหมาย (เช่น เสียงร้อง / เสียงไม่มีก้อง)"""
        m = m.astype(np.float32).reshape(m.shape[0], -1, 2)
        mask = m[..., 0] + 1j * m[..., 1]  # (t, F)
        if self.inv_nb is None:
            Y = X * mask
        else:
            acc = np.zeros(X.shape, np.complex64)
            acc[:, self.uniq] = np.add.reduceat(mask[:, self.order], self.group, axis=1)
            Y = X * acc * self.inv_nb
        Y = Y.reshape(Y.shape[0], -1, 2).transpose(2, 0, 1)  # (2, t, f)
        return _istft(Y, self.n_fft, self.hop, self.window)

    def run_chunk(self, part):
        """part: (2, chunk) -> (2, chunk)"""
        X, feat = self.pack(part)
        return self.unpack(X, self.sess.run(None, {"x": feat})[0][0, 0])[:, : part.shape[-1]]

    def separate(self, mix, progress=None):
        """mix: (2, n) float32  ->  {target: (n, 2), other: (n, 2)}  (other = เสียงเดิม - target)"""
        mix = mix.astype(np.float32)
        peak = float(np.abs(mix).max()) if mix.size else 0.0
        if peak > 0.9:  # เหมือน audio-separator: ลดความดังก่อนแยก
            mix = mix * (0.9 / peak)
        n, C = mix.shape[1], self.chunk
        step = max(C // self.overlap, 1)
        starts = []
        for off in range(0, n, step):
            if off + C >= n:
                tail = max(n - C, 0)
                if not starts or starts[-1] != tail:
                    starts.append(tail)
                break
            starts.append(off)
        win = np.hamming(C).astype(np.float32)  # = scipy hamming (sym) ที่ audio-separator ใช้
        res = np.zeros_like(mix)
        cnt = np.zeros(n, np.float32)

        def pre(i):
            part = mix[:, starts[i]:starts[i] + C]
            if part.shape[-1] < C:  # เพลงสั้นกว่าหนึ่งช่วง: เติมเงียบ
                part = np.pad(part, ((0, 0), (0, C - part.shape[-1])))
            return self.pack(part)

        def run(_i, packed):
            X, feat = packed
            return X, self.sess.run(None, {"x": feat})[0][0, 0]  # stem แรก: (t, F*2)

        def post(i, out):
            s = starts[i]
            L = min(C, n - s)
            res[:, s:s + L] += self.unpack(*out)[:, :L] * win[:L]
            cnt[s:s + L] += win[:L]
            if progress:
                progress((i + 1) / len(starts))

        pipeline(len(starts), pre, run, post)
        res /= np.maximum(cnt, 1e-10)
        return {self.meta["target"]: res.T, self.meta["other"]: (mix - res).T}
