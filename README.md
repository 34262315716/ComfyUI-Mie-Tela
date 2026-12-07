# ComfyUI-Mie-Tela

<img align="right" src="assets/icon.png" alt="ComfyUI-Mie-Tela icon" width="96">

[English](README.md) | [简体中文](README_CN.md)

ComfyUI-Mie-Tela brings the [Sfumato Tela](https://github.com/sfumato-ai/tela) sampler into ComfyUI for MiniMax H3. Select your model and connect prompts and media in the graph, then use the sampler’s separate video latent, frame, and audio outputs.

## Attention in two-stage workflows

The advanced **Attention** control is available on both Tela samplers, for generation and latent refinement. `default` leaves the choice to Tela. With an explicit checkpoint, Tela v0.5.1 uses dense attention by default. `dense` explicitly disables Spark-H3, and `spark` enables it where the runtime can use it. Short sequences can still run with dense attention. [Tela CLI reference](https://github.com/sfumato-ai/tela/blob/v0.5.1/docs/cli.md#L714-L715)

**Two-stage speed test.** Windows V9, RTX 5080, Tela v0.5.1 and an 8 GB Tela budget. The same Ref2VA workflow generated 107 frames at 24 fps, then upscaled the 864 × 480 latent to 1152 × 640. Stage 1 used Pika Ref2VA with `pika_6`. Stage 2 used TaoMate with Euler, 3 steps and 0.2 denoise. Both stages used the attention mode shown. The table averages two seed pairs, with the run order reversed for the second pair.

| Attention | Stage 1 DiT | Stage 2 DiT | Full workflow |
| --- | ---: | ---: | ---: |
| `dense` | 29.3 s | 28.0 s | 118.0 s |
| `spark` | 28.4 s | 23.1 s | 102.3 s |

Spark saved **15.7 seconds on average, about 13% end to end**. Stage 2 showed the larger DiT improvement. Stage 1 timings varied across the two pairs.

## Sampling settings

FL2VA and Ref2VA let you choose the sampler and scheduler independently for generation and latent refinement. Existing workflows keep their saved settings when the new controls are left at their defaults.

| Sampler | Good starting point | Trade-off |
| --- | --- | --- |
| `euler` | Base H3 generation or partial refinement. The TaoMate example uses 3 steps and 0.2 denoise in the second pass. | Most flexible starting point. Base generation generally takes more steps than a matching acceleration adapter. |
| `lcm` | An adapter that calls for LCM. | Use the step count and sigmas recommended for the adapter. |
| `pika_6` | The matching Pika FL2VA or Ref2VA LoRA. | Fixed LCM preset with 6 steps and 1.0 denoise. |
| `piflow` | Supported for pi-H3 adapters. | [Tela pi-H3 example](https://github.com/sfumato-ai/tela/blob/v0.5.1/docs/cli.md#L450-L465) |

### Custom scheduler and connections

- **Scheduler** is in the sampler’s advanced controls. Start with `default` for a matching acceleration adapter. Choose a ComfyUI scheduler such as `simple`, `karras`, or `exponential` to try another schedule without loading a second model.
- **Sigmas** accepts **Manual Sigmas** or any compatible ComfyUI `SIGMAS` output. The input overrides **Scheduler**, **Steps**, and **Denoise**. Use a strictly decreasing sequence in `[0, 1]` that ends at `0`.
- **Sampler Override** accepts **KSamplerSelect** set to `euler` or `lcm`. Select `piflow` directly in the Tela node for pi-H3.

## What you can do

- **Generate with FL2VA or Ref2VA.** Use FL2VA for text-to-video, with an optional first frame, last frame, or both. Use Ref2VA with reference images or a guide video, plus optional reference audio.
- **Use acceleration LoRAs.** Pair a compatible LoRA with its sampling preset, such as the matching Pika FL2VA or Ref2VA adapter with `pika_6`. Chain **Tela Add LoRA 🐑** nodes to combine LoRAs with individual strengths.
- **Upscale and refine in two stages.** Generate a video latent, upscale it in ComfyUI, then refine it with either Tela sampler. The two-stage example combines the refined frames with the first-stage audio.

**Platform support**. Windows x64 and Linux x86_64 with a CUDA-capable NVIDIA GPU and a compatible driver.

## Install on Windows

1. In the **Mie V9 launcher** or **ComfyUI Manager**, install from the Git URL [MieMieeeee/ComfyUI-Mie-Tela](https://github.com/MieMieeeee/ComfyUI-Mie-Tela.git). The manager runs the plugin’s install script. Depending on your Manager settings, it may run during the next ComfyUI startup.
2. The installer downloads and verifies the newest official Windows x64 package approved by the plugin, currently **v0.5.1**. Installed runtimes are stored by version under `.runtime/`.
3. Start ComfyUI, add **Tela Check Runtime 🐑**, and click **Check Runtime**. The node checks the installed files and launches Tela to verify CUDA on the current ComfyUI server. If the runtime is missing, follow the download and setup instructions. When it reports **Runtime ready**, import an example workflow and select your models and references.

For a manual Git installation, clone the plugin into `ComfyUI/custom_nodes` and run `python install.py` from the plugin folder using ComfyUI’s Python. For a standard Windows portable layout, use the following command from the plugin folder.

```powershell
..\..\..\python_embeded\python.exe install.py
```

### If the automatic download is slow or fails

1. End the current installation attempt and download `tela-windows-x86_64.zip` from the [Tela v0.5.1 release](https://github.com/sfumato-ai/tela/releases/tag/v0.5.1). The [Quark Drive mirror](https://pan.quark.cn/s/bdd6b7526ce2) provides the older v0.4.8 package for offline recovery.
2. Place the intact ZIP in the **plugin root**, next to `install.py`. Leave files from the failed attempt alone.
3. Restart ComfyUI. The plugin checks the SHA-256 of the ZIP in the plugin root and extracts it on startup. Use **Tela Check Runtime 🐑** after installation to verify that Tela starts.

## Install on Linux

1. Install the plugin with **ComfyUI Manager** or clone it into `ComfyUI/custom_nodes`. For a manual installation, activate ComfyUI’s Python environment and run `python install.py` from the plugin directory.
2. The installer downloads and verifies the newest official Linux x86_64 package approved by the plugin, currently **v0.5.1**. For offline installation, download `tela-linux-x86_64.tar.gz` from the [Tela v0.5.1 release](https://github.com/sfumato-ai/tela/releases/tag/v0.5.1), place the intact archive next to `install.py`, and restart ComfyUI. Use the same offline steps if your Python environment reports a TLS certificate error.
3. Add **Tela Check Runtime 🐑** and click **Check Runtime** to verify CUDA before running a workflow.

The installer deletes the archive it used after successful extraction and verification. If archive cleanup fails, the installer logs its path and the installed runtime remains usable.

## Update Tela

Click **Update Tela** in **Tela Check Runtime 🐑**, or run `python install.py --update` from the plugin directory, to install the newest release approved for your platform in the plugin manifest. New Tela versions become available once the plugin's manifest includes them. Routine ComfyUI Manager updates keep the selected runtime while it remains approved. Switching runtime versions causes workflows to rerun and can change the result for a fixed seed.

Click **Restore Previous Version** if a workflow stops working after an update. The selection persists after restart, and **Update Tela** can activate the newest compatible version again. ComfyUI continues an update if you close the browser. Reopen the page and click **Check Runtime** to see the progress or active version.

If you already have the newest approved archive, place it next to `install.py` and click **Update Tela**. The installer reuses the file when its SHA-256 matches the manifest. Archives outside the manifest stay in place. To manage Tela manually, extract an approved official package and set `TELA_EXECUTABLE` to its executable before starting ComfyUI.

Tela v0.5.1 has passed GPU tests for FL2VA and two-stage Ref2VA on Windows V9 and Linux x86_64. Rollback and reactivation of the installed versions have been tested on both platforms.

**Check Runtime** reports the active executable, library, ABI, and CUDA status. Saved workflows keep their connections and values. On ABI 4, workflows with `vae_tileshare` enabled use standard INT8 decode.

The legacy **Tela Render 🐑** node needs `ffmpeg` and `ffprobe` on ComfyUI’s PATH.

## Nodes

| Node | Use |
| --- | --- |
| **Tela Check Runtime 🐑** | Click **Check Runtime** to check the installed files, launch Tela, and verify CUDA. |
| **Tela FL2VA Sampler 🐑** | Text-to-video and keyframe generation. Connect an optional `First Frame` or `Last Frame`. |
| **Tela Ref2VA Sampler 🐑** | Multimodal reference-to-video. Connect ordered reference images, a guide video, and reference audio. |
| **Tela Add LoRA 🐑** | Adds one LoRA with its own weight and application mode. Connect the last node's output to either sampler. |

Both samplers support `empty latent` for generation and `input latent` for refinement. Connect the decoded `IMAGE` frames and `AUDIO` to **Create Video** at 24 fps, then connect it to **Save Video**. With VideoHelperSuite, set **Video Combine** to 24 fps and enable `save_output` to save to ComfyUI’s output folder. Use `video_latent` for upscaling or another sampling stage.

Select a model, a **Text Encoder**, a **Video VAE**, and an **Audio VAE**. For `input latent`, select a Video VAE that ComfyUI can load, such as the H3 FP16 Video VAE in the two-stage example. The default VRAM budget is `auto`.

**INT8 TileShare** is an advanced option for Tela's video VAE decoder in `empty latent` mode. It defaults to off. Enabling it changes how Tela processes neighboring tiles and may make tile boundaries visible.

**Force Single Pass** defaults to off. Enable it in `empty latent` mode to sample the entire clip in one window at the selected VRAM budget. If the render runs out of VRAM, raise the budget, reduce the resolution or frame count, or turn this option off to allow automatic windowing. The console logs report when Tela switches to windows and whether it used separate prompts.

## Connect references and LoRAs

- **LoRA**. Leave `lora_stack` empty for zero LoRAs. For several LoRAs, connect each **Tela Add LoRA 🐑** output to the next `stack` input and the last output to the sampler (`branch`, `fold`, or `ref` mode). For `pika_6`, connect the matching Pika FL2VA or Ref2VA adapter. This preset fixes the step count at 6 and denoise at 1.0.
- **Images**. FL2VA uses **First Frame** and **Last Frame** for the opening and closing frames. In Ref2VA, connect **Add Reference Picture** to reveal the next socket, up to **nine** images. Connected images are numbered from `<Picture 1>` onward.
- **Video and audio**. **Reference Video (Ref2VA)** takes one guide, referenced as `<Video 1>`. The sampler reads the frame rate from a `VIDEO` input and converts the guide to 24 fps. For VideoHelperSuite `IMAGE` batches, set **force_rate** to 24 when loading footage at another frame rate. **Reference Audio (Ref2VA)** takes one audio clip, referenced as `<Audio 1>`, and requires a picture or guide video.
- **Keep Audio**. In `empty latent` mode, both FL2VA and Ref2VA use this socket for a fixed soundtrack. Leave it unconnected for automatic audio handling. In `input latent` mode, both samplers ignore this socket.

The [MiniMax H3 model card](https://huggingface.co/MiniMaxAI/MiniMax-H3) lists up to three reference videos, three independent audio clips and twelve files in total. The plugin’s current Ref2VA node accepts one guide video and one independent audio clip per render.

## Model files

The nodes use ComfyUI’s model folders and any extra folders defined in `extra_model_paths.yaml`.

Both samplers let you select registered weights under **Text Encoder**, **Video VAE**, and **Audio VAE** using the recommended filenames below. The INT8 Video VAE works for `empty latent` generation. In `input latent` mode, ComfyUI encodes references and decodes output frames, and the example uses the FP16 Video VAE for this stage. A separate **VAE Decode** node uses the VAE connected to it.

| ComfyUI folder | File |
| --- | --- |
| `diffusion_models` | A Tela-compatible H3 FL2VA or Ref2VA video checkpoint. The examples use Pruned INT8. |
| `text_encoders` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` |
| `vae` | `minimax_h3_video_vae_int8_convrot.safetensors`, `minimax_h3_audio_vae_fp32.safetensors`, and `minimax_h3_video_vae_fp16.safetensors` for example decoding. |
| `loras` | A compatible H3 LoRA for your sampler preset. The two-stage workflow uses Pika Ref2VA and TaoMate 3-step. |
| `latent_upscale_models` | `minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors` for the two-stage workflow. |

## Example workflows

- [Tela FL2VA Sampler 🐑](example_workflows/Tela%20FL2VA%20Sampler%20%F0%9F%90%91.json) generates and saves a video. Connect a first or last frame if needed. Select a matching model and LoRA, dimensions divisible by 32 and a frame count of `17 × n + 5`.
- [Tela H3 Two Stage](example_workflows/Tela%20H3%20Two%20Stage.json) runs Pika Ref2VA at 480 × 864, upsamples the latent to 704 × 1280 and refines it with FL2VA, TaoMate (strength 0.75), Euler, 3 steps and 0.2 denoise. Replace the two input images with your own. This workflow also uses the H3 3D latent upscaler and the FP16 video VAE. The final video keeps the first-stage audio.

- [Tela Ref2VA Sampler 🐑](example_workflows/Tela%20Ref2VA%20Sampler%20%F0%9F%90%91.json) shows a two-LoRA stack, two images, a guide video and a standalone soundtrack connected through **Keep Audio**. Replace the example input files after importing it.

### Two-stage wiring

1. **Stage 1.** Connect **Empty MiniMax H3 AV Latent** to **Tela Ref2VA Sampler 🐑** and select `empty latent`. The example uses `pika_6`, denoise 1.0, and an external Pika LoRA.
2. **Stage 2.** Upscale the first video `LATENT` and connect it to **Tela FL2VA Sampler 🐑** with `input latent`. The example uses Euler with 3 steps, denoise 0.2, and an external TaoMate LoRA. In **Create Video**, connect the Stage 2 images and the Stage 1 audio.

## Development checks

Run `python -m unittest discover -s tests -v` from the plugin root. The reference environment is V9 ComfyUI 0.47.0 on Windows x64 with Tela 0.4.8 and an RTX 5080.
