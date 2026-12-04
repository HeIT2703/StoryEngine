"""Generate resumable Stable Audio 3 Medium assets in the local CUDA environment."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

SETTINGS = {"steps": 8, "cfg": 1, "sampler": "lcm", "scheduler": "simple"}


def load(runtime: Path):
    sys.path.insert(0, str(runtime / "ComfyUI"))
    import folder_paths
    import nodes
    import torch
    from comfy_extras.nodes_audio import EmptyLatentAudio, VAEDecodeAudio

    folder_paths.add_model_folder_path(
        "checkpoints", str(runtime / "medium-models/checkpoints")
    )
    folder_paths.add_model_folder_path(
        "text_encoders", str(runtime / "medium-models/text_encoders")
    )
    model, _, vae = nodes.CheckpointLoaderSimple().load_checkpoint(
        "stable_audio_3_medium.safetensors"
    )
    (encoder,) = nodes.CLIPLoader().load_clip("t5gemma_b_b_ul2.safetensors", "stable_audio")
    conditioning = nodes.CLIPTextEncode()
    (negative,) = conditioning.encode(encoder, "")
    if (not torch.cuda.is_available()
            or model.load_device.type != "cuda" or vae.device.type != "cuda"):
        raise RuntimeError("Stable Audio 3 Medium requires the validated CUDA runtime")

    @torch.inference_mode()
    def generate(asset):
        (positive,) = conditioning.encode(encoder, asset["prompt"])
        (latent,) = EmptyLatentAudio.execute(asset["seconds"], 1)
        (sampled,) = nodes.common_ksampler(
            model, asset["seed"], *SETTINGS.values(), positive, negative, latent
        )
        (decoded,) = VAEDecodeAudio.execute(vae, sampled)
        return decoded["waveform"][0].detach().float().cpu().numpy().T, decoded["sample_rate"]

    return generate


def select_candidates(asset, target, generate, save, load_saved):
    from .music_loop import analyze

    variants = target.parent / "candidates" / asset["id"]
    variants.mkdir(parents=True, exist_ok=True)
    results = []
    for index in range(asset["seed_trials"]):
        seed = (asset["seed"] + index * 2654435761) % (2**32)
        recipe = {**asset, "seed": seed}
        folder = variants / str(seed)
        if folder.is_dir():
            receipt = load_saved(folder, recipe)
        else:
            started = time.monotonic()
            wave, rate = generate(recipe)
            metrics = analyze(wave, rate, asset["target_bpm"])
            receipt = save(folder, recipe, wave, rate, started, metrics=metrics)
        results.append((folder, receipt))
    folder, winner = max(results, key=lambda item: item[1]["metrics"]["score"])
    return folder, winner, [receipt for _, receipt in results]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sys.argv[1:] = ["--disable-dynamic-vram"]
    sys.path.append(str(args.runtime / "medium-deps"))

    import numpy as np
    import soundfile as sf
    from filelock import FileLock

    from .assets import atomic_json, sha256

    def load_saved(target, asset):
        receipt = json.loads((target / "receipt.json").read_text(encoding="utf-8"))
        if receipt["asset"] != asset or receipt["sha256"] != sha256(target / "music.wav"):
            raise ValueError(f"{asset['id']}: cached music does not match the recipe")
        return receipt

    def save(target, asset, wave, rate, started, **extra):
        with tempfile.TemporaryDirectory(prefix=".medium-", dir=target.parent) as scratch:
            stage = Path(scratch) / "result"
            stage.mkdir()
            sf.write(stage / "music.wav", wave, rate, subtype="FLOAT")
            receipt = {
                "asset": asset, "backend": "stable-audio-3-medium/comfyui-cuda",
                "sample_rate": rate, "frames": len(wave), "settings": SETTINGS,
                "sha256": sha256(stage / "music.wav"),
                "wall_seconds": round(time.monotonic() - started, 3), **extra,
            }
            atomic_json(stage / "receipt.json", receipt)
            stage.rename(target)
        return receipt

    def generate_checked(asset):
        wave, rate = generate(asset)
        if (len(wave) < round(asset["seconds"] * rate) - 4096
                or not np.isfinite(wave).all() or not np.any(wave)):
            raise RuntimeError(f"{asset['id']}: incomplete, silent or invalid generated music")
        return wave, rate

    generate = None
    args.output.mkdir(parents=True, exist_ok=True)
    assets = json.loads(args.plan.read_text(encoding="utf-8"))["assets"]
    with FileLock(args.runtime / "storyengine-medium.lock", timeout=0):
        for asset in assets:
            target = args.output / asset["id"]
            if target.exists():
                load_saved(target, asset)
                continue
            if generate is None:
                started = time.monotonic()
                generate = load(args.runtime)
                print(f"Medium loaded in {time.monotonic() - started:.2f}s", flush=True)
            begin = time.monotonic()
            if asset.get("seed_trials"):
                folder, winner, trials = select_candidates(asset, target, generate_checked, save, load_saved)
                with tempfile.TemporaryDirectory(prefix=".medium-", dir=args.output) as scratch:
                    stage = Path(scratch) / "result"
                    stage.mkdir()
                    shutil.copyfile(folder / "music.wav", stage / "music.wav")
                    atomic_json(stage / "receipt.json", {
                        **winner, "asset": asset, "selected_seed": winner["asset"]["seed"],
                        "candidates": [{"seed": trial["asset"]["seed"], "sha256": trial["sha256"],
                                        "metrics": trial["metrics"]} for trial in trials],
                        "wall_seconds": round(time.monotonic() - begin, 3),
                    })
                    stage.rename(target)
            else:
                wave, rate = generate_checked(asset)
                save(target, asset, wave, rate, begin)
            print(f"Medium published {asset['id']} ({asset['seconds']:.2f}s)", flush=True)


if __name__ == "__main__":
    main()
