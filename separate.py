"""แยกเสียงร้อง/ดนตรีด้วย audio-separator (เรียกจาก downloader.pyw เป็นโปรเซสแยก หยุดกลางคันได้)

python separate.py <ไฟล์เสียง wav> <โฟลเดอร์ปลายทาง> <ชื่อไฟล์ต้น> <ชื่อโมเดล> <โฟลเดอร์เก็บโมเดล> [gpu|npu|cpu] [ทำเพิ่ม]
  npu = โหมดเร็ว (.onnx) รันบน NPU ผ่าน OpenVINO (ส่วนเสริม ในโฟลเดอร์ MELODROP_NPU_DIR) โมเดลอื่นใช้การ์ดจอ/CPU ตามปกติ
  ทำเพิ่ม (คั่นด้วย ,):  ensemble  = แยกซ้ำด้วย BS-RoFormer แล้วเฉลี่ยผล (ดนตรีเนียนขึ้น)
                         dereverb  = ลบเสียงก้องในเสียงร้อง
                         denoise   = ลบเสียงซ่าในเสียงร้อง
                         karaoke   = แยกเสียงร้องหลักออกจากเสียงประสาน
พิมพ์ทีละบรรทัด:  STEP <ลำดับ> <ทั้งหมด> <ชื่อขั้น>  /  STAGE <ข้อความ>
                  DONE <json {"vocals": path, "music": path, "backing": path (ถ้าแยกเสียงประสาน)}>  /  FAIL <ข้อความ>
ไฟล์ผลลัพธ์เป็น WAV (ไม่เสียคุณภาพ) โปรแกรมหลักแปลงเป็น MP3/WAV/FLAC ตอนบันทึก
เปอร์เซ็นต์ระหว่างทางมาจาก tqdm ทาง stderr
"""
import json
import logging
import os
import re
import sys

ENSEMBLE = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
DEREVERB = "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt"
DENOISE = "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt"
KARAOKE = "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"

# ไฟล์โมเดลเดียวกับของ audio-separator แต่โหลดจาก Hugging Face (GitHub ช้ามาก ราว 100-170 KB/s)
_P = "https://huggingface.co/Politrees/UVR_resources/resolve/main/models/Roformer"
MIRRORS = {
    "vocals_mel_band_roformer.ckpt": "https://huggingface.co/KimberleyJSN/melbandroformer/resolve/main/MelBandRoformer.ckpt",
    ENSEMBLE: f"{_P}/BandSplit/{ENSEMBLE}",
    DEREVERB: f"https://huggingface.co/anvuew/dereverb_mel_band_roformer/resolve/main/{DEREVERB}",
    DENOISE: f"{_P}/MelBand/{DENOISE}",
    KARAOKE: f"{_P}/MelBand/{KARAOKE}",
}


# ไฟล์ตั้งค่าของโมเดล RoFormer แต่ละตัว (ใช้ตอนแปลงเป็น ONNX)
YAMLS = {
    "vocals_mel_band_roformer.ckpt": "vocals_mel_band_roformer.yaml",
    ENSEMBLE: "model_bs_roformer_ep_317_sdr_12.9755.yaml",
    DEREVERB: "dereverb_mel_band_roformer_anvuew.yaml",
    DENOISE: "denoise_mel_band_roformer_aufr33_sdr_27.9959_config.yaml",
    KARAOKE: "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956_config.yaml",
}


# ความละเอียดตัวเลขตอนรัน RoFormer ด้วย PyTorch บนการ์ด NVIDIA (ตัวเลือกของ audio-separator)
PRECISION = {"autocast": {"use_autocast": True}, "fp16": {"use_native_fp16": True}, "fp32": {}}


def cuda_torch() -> bool:
    """มี PyTorch รุ่นการ์ดจอ NVIDIA (CUDA) และมีการ์ด NVIDIA จริง: RoFormer ใช้ PyTorch (เร็วสุด)
    ไม่ต้อง import torch (ช้า) แค่ดูรุ่นที่ติดตั้ง"""
    import importlib.metadata as md
    import shutil

    try:
        return "+cu" in md.version("torch") and bool(shutil.which("nvidia-smi"))
    except Exception:
        return False


def say(kind: str, text: str):
    print(kind, text, flush=True)


def fetch_model(model: str, model_dir: str):
    """โหลดโมเดลจากที่เร็วกว่าไว้ก่อน พิมพ์เปอร์เซ็นต์แบบ tqdm ทาง stderr ให้โปรแกรมหลักอ่าน"""
    url = MIRRORS.get(model)
    path = os.path.join(model_dir, model)
    if not url or os.path.exists(path):
        return
    import urllib.request

    part = path + ".download"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "audio-separator"})
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got, last = 0, -1
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                pct = got * 100 // total if total else 0
                if pct != last:
                    last = pct
                    sys.stderr.write(f"\r{pct:3d}%|")
                    sys.stderr.flush()
        if total and os.path.getsize(part) != total:
            raise OSError("ไฟล์ไม่ครบ")
        os.replace(part, path)
    except Exception:  # ไม่สำเร็จก็ปล่อยให้ audio-separator โหลดจากที่เดิมเอง
        try:
            os.remove(part)
        except OSError:
            pass


def trust_fp16_models(Separator, model_dir: str):
    """ชุดพกพา: โมเดล Roformer ถูกแปลงเป็น 16 บิต (ไฟล์เล็กลงครึ่ง ผลต่างจากเดิมต่ำกว่าเสียงเพลง ~70 dB)
    รหัสไฟล์จึงไม่ตรงกับที่ audio-separator ตรวจ (ถ้าไม่ตรงมันจะลบทิ้งแล้วโหลดใหม่)
    ไฟล์ที่มีชื่อและรหัส SHA-256 ตรงกับใน models/fp16.json ให้ถือว่าถูกต้อง"""
    try:
        with open(os.path.join(model_dir, "fp16.json"), encoding="utf-8") as f:
            known = json.load(f)
    except (OSError, ValueError):
        return
    import hashlib

    original = Separator.verify_model_file_checksum
    cache: dict = {}

    def verify(self, path, filename=None):
        name = filename or os.path.basename(path)
        if name in known:
            if path not in cache:
                h = hashlib.sha256()
                with open(path, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 22), b""):
                        h.update(chunk)
                cache[path] = h.hexdigest()
            if cache[path] == known[name]:
                return True
        return original(self, path, filename)

    Separator.verify_model_file_checksum = verify


def to_fp16(path: str, model_dir: str):
    """โมเดล .ckpt ที่เพิ่งโหลดมา: แปลงเป็น 16 บิต (เล็กลงครึ่ง ผลแทบเท่าเดิม) แล้วจดรหัสไฟล์ไว้ใน fp16.json"""
    import hashlib

    import torch

    sd = torch.load(path, map_location="cpu", weights_only=True)
    tmp = path + ".fp16"
    torch.save({k: (v.half() if v.is_floating_point() else v) for k, v in sd.items()}, tmp)
    del sd
    os.replace(tmp, path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    reg = os.path.join(model_dir, "fp16.json")
    try:
        with open(reg, encoding="utf-8") as f:
            known = json.load(f)
    except (OSError, ValueError):
        known = {}
    known[os.path.basename(path)] = h.hexdigest()
    with open(reg, "w", encoding="utf-8") as f:
        json.dump(known, f, indent=1)


def progress(frac: float):
    """เปอร์เซ็นต์แบบ tqdm ทาง stderr ให้โปรแกรมหลักอ่าน"""
    sys.stderr.write(f"\r{int(frac * 100):3d}%|")
    sys.stderr.flush()


def main():
    src, out_dir, base, model, model_dir = sys.argv[1:6]
    device = sys.argv[6] if len(sys.argv) > 6 else "gpu"
    extras = [x for x in (sys.argv[7] if len(sys.argv) > 7 else "").split(",") if x]
    npu_dir = os.environ.get("MELODROP_NPU_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "npu")
    if device == "cpu":  # ซ่อนการ์ดจอก่อนโหลด torch: audio-separator จะเลือกใช้ CPU เอง
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    try:
        say("STAGE", "load")
        import numpy as np
        import soundfile as sf

        steps = ["separate"]
        if "ensemble" in extras and model != ENSEMBLE:
            steps.append("ensemble")
        steps += [x for x in ("dereverb", "denoise", "karaoke") if x in extras]
        n = len(steps)

        # โมเดล .onnx (โหมดเร็ว) รันด้วย onnxruntime ตรง ๆ ไม่ต้องมี PyTorch (เปิดเร็ว ตัวลงเล็ก)
        # ใช้การ์ดจอผ่าน DirectML (ได้ทุกยี่ห้อ) ถ้ามี onnxruntime-directml  ไม่มีก็ใช้ CPU
        import onnxruntime as ort

        has_dml = "DmlExecutionProvider" in ort.get_available_providers()
        dml = device == "gpu" and has_dml
        # RoFormer: การ์ด NVIDIA ใช้ PyTorch (CUDA)  การ์ดจอยี่ห้ออื่นใช้ ONNX ผ่าน DirectML (แปลงจาก .ckpt ครั้งแรกครั้งเดียว)
        rof_dml = (device in ("gpu", "npu") and has_dml and not cuda_torch()) or os.environ.get("MELODROP_ROF") == "onnx"
        step_models = {"separate": model, "ensemble": ENSEMBLE, "dereverb": DEREVERB, "denoise": DENOISE,
                       "karaoke": KARAOKE}
        import rof_onnx

        def uses_onnx_rof(mdl: str) -> bool:
            return rof_dml and mdl in YAMLS

        # ต้องมี PyTorch เมื่อ: มีขั้นที่ใช้ PyTorch / หรือต้องแปลงโมเดลเป็น ONNX (ครั้งแรก)
        need_torch = any(not m.endswith(".onnx") and (not uses_onnx_rof(m) or not rof_onnx.ready(os.path.join(model_dir, m)))
                         for m in (step_models[x] for x in steps))
        torch = Separator = None
        extra = {}
        if need_torch or (device == "gpu" and not dml):
            try:
                import torch
                from audio_separator.separator import Separator
            except ImportError:
                if need_torch:
                    raise RuntimeError("NEED_AI_PACK")
                torch = None
            if torch is not None:
                trust_fp16_models(Separator, model_dir)
                # โมเดล Roformer: ไม่ต้องสุ่มค่าเริ่มต้นให้ชั้น Linear เพราะโหลดค่าจริงจากไฟล์ทับทั้งหมด (load_state_dict แบบ strict)
                # ข้ามไปแล้วโหลดเร็วขึ้น และเลี่ยงอาการโปรแกรมดับ (access violation ใน kaiming_uniform_) ที่เกิดเป็นบางครั้ง
                torch.nn.Linear.reset_parameters = lambda self: None
                if torch.cuda.is_available():
                    # .onnx ผ่าน audio-separator: segment_size ไม่ตรงกับโมเดล จะถูกแปลงเป็น PyTorch แล้วรันบนการ์ดจอ
                    extra["mdx_params"] = {"hop_length": 1024, "segment_size": 512, "overlap": 0.25,
                                           "batch_size": 1, "enable_denoise": False}
                    # การ์ด NVIDIA: คำนวณแบบ 16 บิตผสม (autocast) แบบที่ไฟล์ตั้งค่าของโมเดลกำหนด (use_amp) เร็วขึ้นราวเท่าตัว
                    # ผลต่างจากแบบ 32 บิตต่ำกว่าเสียงเพลงราว 75 dB  ตั้ง MELODROP_PRECISION=fp32 เพื่อใช้แบบเดิม
                    extra.update(PRECISION.get(os.environ.get("MELODROP_PRECISION", "autocast"), {}))

        def write(dest: str, audio) -> str:
            m = float(np.abs(audio).max()) if audio.size else 0.0
            if m > 0.9:  # ลดความดังไม่ให้เกิน 0.9 แบบเดียวกับ audio-separator
                audio = audio * (0.9 / m)
            sf.write(dest, audio, 44100, subtype="PCM_16")
            return dest

        def run_onnx(step: str, mdl: str, path: str, tag: str) -> dict:
            from mdx_onnx import MDXOnnx

            say("STEP", f"{steps.index(step) + 1} {n} {step}")
            say("STAGE", "model")
            providers = ["DmlExecutionProvider", "CPUExecutionProvider"] if dml else ["CPUExecutionProvider"]
            m = None
            if device == "npu":
                say("STAGE", "npu")  # ครั้งแรกแปลงโมเดลให้ NPU ราว 30 วินาที (เก็บไว้ใช้ครั้งต่อไป)
                try:
                    m = MDXOnnx(os.path.join(model_dir, mdl), mdl, ov_dir=npu_dir)
                except Exception as e:  # NPU ใช้ไม่ได้: ไปใช้ CPU แทน (ยังแยกเสียงได้)
                    print(f"NPU unavailable: {e}", file=sys.stderr)
            if m is None:
                m = MDXOnnx(os.path.join(model_dir, mdl), mdl, providers=providers)
            say("STAGE", "separate")
            mix, sr = sf.read(path, dtype="float32", always_2d=True)
            if mix.shape[1] == 1:
                mix = np.repeat(mix, 2, axis=1)
            out = m.separate(mix[:, :2].T, progress=progress)
            return {k: write(os.path.join(out_dir, f"{tag}_{k}.wav"), v) for k, v in out.items()}

        def run_rof(step: str, mdl: str, path: str, tag: str) -> dict:
            """RoFormer แบบ ONNX บนการ์ดจอ (DirectML) ไม่มีไฟล์ ONNX ก็แปลงก่อน (ครั้งแรกครั้งเดียว ราว 1 นาที)"""
            say("STEP", f"{steps.index(step) + 1} {n} {step}")
            say("STAGE", "model")
            ckpt = os.path.join(model_dir, mdl)
            fresh = not os.path.exists(ckpt)
            fetch_model(mdl, model_dir)
            if fresh and os.path.exists(ckpt):
                to_fp16(ckpt, model_dir)
            if not rof_onnx.ready(ckpt):
                say("STAGE", "convert")
                rof_onnx.export(ckpt, os.path.join(model_dir, YAMLS[mdl]), log=lambda _s: None)
            r = rof_onnx.RoformerOnnx(ckpt, ["DmlExecutionProvider", "CPUExecutionProvider"])
            say("STAGE", "separate")
            mix, sr = sf.read(path, dtype="float32", always_2d=True)
            if mix.shape[1] == 1:
                mix = np.repeat(mix, 2, axis=1)
            out = r.separate(mix[:, :2].T, progress=progress)
            del r
            return {k.lower(): write(os.path.join(out_dir, f"{tag}_{k.lower()}.wav"), v) for k, v in out.items()}

        def run(step: str, mdl: str, path: str, tag: str) -> dict:
            """แยก 1 รอบด้วย audio-separator คืน {ชื่อส่วน (ตัวเล็ก): ไฟล์}"""
            if mdl.endswith(".onnx") and (dml or device == "npu" or torch is None or not torch.cuda.is_available()):
                return run_onnx(step, mdl, path, tag)
            if uses_onnx_rof(mdl):
                return run_rof(step, mdl, path, tag)
            say("STEP", f"{steps.index(step) + 1} {n} {step}")
            sep = Separator(log_level=logging.WARNING, output_dir=out_dir, output_format="WAV",
                            model_file_dir=model_dir, **extra)
            say("STAGE", "model")
            fresh = not os.path.exists(os.path.join(model_dir, mdl))
            fetch_model(mdl, model_dir)
            if fresh and mdl.endswith(".ckpt") and os.path.exists(os.path.join(model_dir, mdl)):
                to_fp16(os.path.join(model_dir, mdl), model_dir)
                trust_fp16_models(Separator, model_dir)
            sep.load_model(model_filename=mdl)
            say("STAGE", "separate")
            out = {}
            for f in sep.separate(path):
                f = f if os.path.isabs(f) else os.path.join(out_dir, f)
                found = re.findall(r"_\(([^()]+)\)", os.path.basename(f))
                stem = found[-1].lower() if found else f"part{len(out)}"
                dest = os.path.join(out_dir, f"{tag}_{stem}.wav")
                os.replace(f, dest)
                out[stem] = dest
            del sep
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            return out

        def pick(d: dict, *names) -> str:
            for k in names:
                if k in d:
                    return d[k]
            raise RuntimeError(f"ไม่พบส่วน {names[0]} ในผลลัพธ์ ({', '.join(d)})")

        def average(a: str, b: str, dest: str) -> str:
            """เฉลี่ยผลสองโมเดล (ความยาวไม่เท่ากันนิดหน่อยตัดให้เท่ากัน)"""
            x, sr = sf.read(a, dtype="float32", always_2d=True)
            y, _ = sf.read(b, dtype="float32", always_2d=True)
            k = min(len(x), len(y))
            sf.write(dest, (x[:k] + y[:k]) / 2, sr, subtype="FLOAT")
            return dest

        s = run("separate", model, src, "main")
        vocals = pick(s, "vocals")
        music = pick(s, "instrumental", "other", "no vocals")
        if "ensemble" in steps:
            e = run("ensemble", ENSEMBLE, src, "ens")
            vocals = average(vocals, pick(e, "vocals"), os.path.join(out_dir, "avg_vocals.wav"))
            music = average(music, pick(e, "instrumental", "other"), os.path.join(out_dir, "avg_music.wav"))
        if "dereverb" in steps:
            vocals = pick(run("dereverb", DEREVERB, vocals, "dry"), "noreverb", "dry", "no reverb")
        if "denoise" in steps:
            vocals = pick(run("denoise", DENOISE, vocals, "clean"), "dry", "no noise")
        res = {"vocals": vocals, "music": music}
        if "karaoke" in steps:
            k = run("karaoke", KARAOKE, vocals, "kara")
            res["vocals"] = pick(k, "vocals", "karaoke")
            res["backing"] = pick(k, "instrumental", "other")
        say("DONE", json.dumps(res, ensure_ascii=False))
    except Exception as e:  # ส่งข้อความกลับไปแสดงในโปรแกรม
        say("FAIL", f"{type(e).__name__}: {e}".replace("\n", " ")[:300])
        sys.exit(1)


def fetch_mode(model_dir: str, models: list):
    """โหลดโมเดลล่วงหน้า (ส่วนเสริมในโปรแกรม): พิมพ์ PCT <ลำดับ> <เปอร์เซ็นต์> <ได้แล้ว> <ทั้งหมด> / CONVERT <ลำดับ> / DONE / FAIL"""
    import urllib.request

    try:
        os.makedirs(model_dir, exist_ok=True)
        for i, m in enumerate(models, 1):
            path = os.path.join(model_dir, m)
            if os.path.exists(path):
                continue
            url = MIRRORS.get(m)
            if not url:
                raise RuntimeError(f"ไม่รู้ที่โหลดของ {m}")
            part = path + ".download"
            req = urllib.request.Request(url, headers={"User-Agent": "audio-separator"})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got, last = 0, -1
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    pct = got * 100 // total if total else 0
                    if pct != last:
                        last = pct
                        say("PCT", f"{i} {pct} {got} {total}")
            if total and os.path.getsize(part) != total:
                os.remove(part)
                raise RuntimeError("โหลดไม่ครบ ลองใหม่อีกครั้ง")
            os.replace(part, path)
            if m.endswith(".ckpt"):
                say("CONVERT", str(i))
                to_fp16(path, model_dir)
        # การ์ดจอที่ไม่ใช่ NVIDIA: เตรียมโมเดลแบบ ONNX ไว้ใช้กับ DirectML
        try:
            import onnxruntime as ort

            dml = "DmlExecutionProvider" in ort.get_available_providers() and not cuda_torch()
        except ImportError:
            dml = False
        dml = dml or os.environ.get("MELODROP_ROF") == "onnx"  # ทดสอบ/บังคับใช้แบบ ONNX
        if dml:
            import rof_onnx

            for i, m in enumerate(models, 1):
                path = os.path.join(model_dir, m)
                if m in YAMLS and os.path.exists(path) and not rof_onnx.ready(path):
                    say("ONNX", str(i))
                    rof_onnx.export(path, os.path.join(model_dir, YAMLS[m]), log=lambda _s: None)
        say("DONE", "{}")
    except Exception as e:
        say("FAIL", f"{type(e).__name__}: {e}".replace("\n", " ")[:300])
        sys.exit(1)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 2 and sys.argv[1] == "--fetch":
        fetch_mode(sys.argv[2], sys.argv[3:])
    else:
        main()
