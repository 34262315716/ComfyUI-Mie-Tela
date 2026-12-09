# ComfyUI-Mie-Tela

<img align="right" src="assets/icon.png" alt="ComfyUI-Mie-Tela icon" width="96">

[English](README.md) | [简体中文](README_CN.md)

## Generate MiniMax H3 video with audio in ComfyUI

This plugin wraps the official Tela runtime for ComfyUI. The latest approved runtimes are **Tela v0.5.18 on Windows** (cu128 or cu134) and **v0.5.8 (cu128) on Linux**. Earlier approved versions remain available for rollback.

- **FL2VA text-to-video and first/last-frame animation, plus multimodal Ref2VA.** Use up to three standalone audio references with an ABI 5 runtime.
- **Acceleration LoRAs.** Supports the six-step Pika preset and LoRA stacks with individual strengths.
- **Two-stage upscaling with AV Latent on Windows and Linux.** Upscale the first-pass video latent while carrying its audio into refinement.
- **Flexible VRAM budgets.** Select `24gb` or `32gb`, or enter a custom Tela budget in MiB or GiB, such as `7230mb`.
- **Spark-H3 attention and live generation previews.**
- **Sampler, scheduler, and custom `SIGMAS` controls.** Use `res_multistep` with an ABI 5 runtime.

[Windows install](#install-on-windows) · [Linux install](#install-on-linux) · [Example workflows](#example-workflows)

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
| `res_multistep` | A matching adapter such as LightX2V Ref2V 4-step. | Select it through **KSamplerSelect** on a Tela ABI 5 runtime. |

### Custom scheduler and connections

- **Scheduler** is in the sampler’s advanced controls. Start with `default` for a matching acceleration adapter. Choose a ComfyUI scheduler such as `simple`, `karras`, or `exponential` to try another schedule without loading a second model.
- **Sigmas** accepts **Manual Sigmas** or any compatible ComfyUI `SIGMAS` output. The input overrides **Scheduler**, **Steps**, and **Denoise**. Use a strictly decreasing sequence in `[0, 1]` that ends at `0`.
- **Sampler Override** accepts **KSamplerSelect** set to `euler`, `lcm`, or `res_multistep`. Use `res_multistep` with a Tela ABI 5 runtime and a LoRA trained with that sampler. It supports single-pass and `pin` windowing. A long guided render may select `average` automatically. Use a shorter clip, a single pass that fits in VRAM, or a supported sampler such as Euler. Select `piflow` directly in the Tela node for pi-H3. [Tela sampler and windowing reference](https://github.com/sfumato-ai/tela/blob/v0.5.8/docs/cli.md#long-videos--context-windows)
- **Audio Shift** applies to generation and latent refinement. Its default is `3.0`, including when a saved workflow has no Audio Shift input.

### Live preview and VRAM

- **Live Preview** is off by default. Enable it in `empty latent` mode on Tela ABI 4 or 5 to show **Preview Refresh Interval** (default 1 s), **Preview Long Edge** (256 px), **Preview Frames** (1), and **Preview Decoder**. Set **Preview Frames** above 1 to play a silent animated preview and reveal **Preview Playback FPS** (12). Each update previews the current sampling window.
- **Latent2RGB** is the default preview decoder. For a short CPU-decoded preview with the Tiny VAE, place `taeh3.safetensors` in `models/vae_approx` and select it under **Preview Decoder**. The decoder falls back to Latent2RGB when the Tiny VAE is unavailable.
- **VRAM Budget** defaults to `auto` and offers `24gb` and `32gb`. **Custom VRAM Budget** accepts values such as `7230mb` and overrides the menu when filled in. Selected Windows jobs passed at `3gb` or `4gb`. Lower VRAM budgets can increase system RAM use. The `3gb` test on an RTX 3060 Linux instance with 24 GiB of system RAM ran out of system memory. ComfyUI's reference encoding and VAE decoding have their own memory use.

**System requirements.** Windows x64 or Linux x86_64 with a CUDA-capable NVIDIA GPU and compatible driver. [Sfumato Tela project](https://github.com/sfumato-ai/tela)

## Install on Windows

1. In the **Mie V9 launcher** or **ComfyUI Manager**, install from the Git URL [MieMieeeee/ComfyUI-Mie-Tela](https://github.com/MieMieeeee/ComfyUI-Mie-Tela.git). The manager runs the plugin’s install script. Depending on your Manager settings, it may run during the next ComfyUI startup.
2. The installer downloads and verifies the approved official Windows x64 package, currently **v0.5.18 (cu128)**. Installed runtimes are stored by version under `.runtime/`.
3. Start ComfyUI, add **Tela Check Runtime 🐑**, and click **Check Runtime**. The node checks the installed files and launches Tela to verify CUDA on the current ComfyUI server. If the runtime is missing, follow the download and setup instructions. When it reports **Runtime ready**, import an example workflow and select your models and references.

For a manual Git installation, clone the plugin into `ComfyUI/custom_nodes` and run `python install.py` from the plugin folder using ComfyUI’s Python. For a standard Windows portable layout, use the following command from the plugin folder.

```powershell
..\..\..\python_embeded\python.exe install.py
```

### If the automatic download is slow or fails

1. If Python reports a TLS error or the download stalls, end the current attempt and download `tela-windows-x86_64.zip` for a version supported by your installed plugin. The unsuffixed archive is the cu128 build. The Quark Drive mirror is updated with new Windows and Linux packages. [Tela v0.5.18 release](https://github.com/sfumato-ai/tela/releases/tag/v0.5.18) · [Quark Drive offline packages](https://pan.quark.cn/s/bdd6b7526ce2)
2. Place the intact ZIP in the **plugin root**, next to `install.py`. Leave files from the failed attempt alone.
3. Restart ComfyUI. The plugin checks the SHA-256 of the ZIP in the plugin root and extracts it on startup. Use **Tela Check Runtime 🐑** after installation to verify that Tela starts.

## Install on Linux

1. Install the plugin with **ComfyUI Manager** or clone it into `ComfyUI/custom_nodes`. For a manual installation, activate ComfyUI’s Python environment and run `python install.py` from the plugin directory.
2. The installer downloads and verifies the newest official Linux x86_64 package approved by the plugin, currently **v0.5.8 (cu128)**. For offline installation, download a supported `tela-linux-x86_64.tar.gz`, place it intact next to `install.py`, and restart ComfyUI. Use the same offline steps if your Python environment reports a TLS certificate error. [Tela v0.5.8 official release](https://github.com/sfumato-ai/tela/releases/tag/v0.5.8) · [Quark Drive offline packages](https://pan.quark.cn/s/bdd6b7526ce2)
3. Add **Tela Check Runtime 🐑** and click **Check Runtime** to verify CUDA before running a workflow.

The installer deletes the archive it used after successful extraction and verification. If archive cleanup fails, the installer logs its path and the installed runtime remains usable.

## Update Tela

The upstream runtime changed its license in Tela v0.5.2. See the terms for the version you run. [Tela v0.5.1 license](https://github.com/sfumato-ai/tela/blob/v0.5.1/LICENSE) · [Tela v0.5.8 BSL 1.1 license](https://github.com/sfumato-ai/tela/blob/v0.5.8/LICENSE)

On Windows, **Update Tela** lets you select an approved CUDA build and defaults to the active one. New installations start with cu128. To select cu134, the NVIDIA driver must report CUDA 13.0 or later (R580+). The plugin checks the driver before downloading and verifies that the new runtime can initialize CUDA before activating it. For an offline cu134 update, place `tela-windows-x86_64-cu134.zip` in the plugin root, select cu134 and click **Install selected build**. [Official Tela archives and driver requirements](https://github.com/sfumato-ai/tela/releases/tag/v0.5.18)

Click **Update Tela** in **Tela Check Runtime 🐑**, or run `python install.py --update` from the plugin directory, to install the newest release approved for your platform in the plugin manifest. New Tela versions become available once the plugin's manifest includes them. Routine ComfyUI Manager updates keep the selected runtime while it remains approved. Switching runtime versions causes workflows to rerun and can change the result for a fixed seed.

Click **Restore Previous Version** if a workflow stops working after an update. The selection persists after restart, and **Update Tela** can activate the newest compatible version again. ComfyUI continues an update if you close the browser. Reopen the page and click **Check Runtime** to see the progress or active version.

If you already have the newest approved archive, place it next to `install.py` and click **Update Tela**. The installer reuses the file when its SHA-256 matches the manifest. Archives outside the manifest stay in place. To manage Tela manually, extract an approved official package and set `TELA_EXECUTABLE` to its executable before starting ComfyUI.

Tela v0.5.18 passed Windows V9 GPU tests for FL2VA, Ref2VA, two-stage sampling, and first-stage live previews. Both Windows CUDA builds can be installed side by side and restored through **Restore Previous Version**.

On Linux x86_64, plugin v0.10.0 passed the AV Latent two-stage test on ComfyUI V9 with an RTX 3080 and Tela v0.5.8 (cu128). Ref2VA generated a 320 × 192 clip, and FL2VA refined the upscaled AV Latent at 480 × 288. Both clips had 22 frames at 24 fps, and their decoded 32 kHz PCM audio matched byte for byte.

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

Select a model, a **Text Encoder**, a **Video VAE**, and an **Audio VAE**. For `input latent`, select a Video VAE that ComfyUI can load. The default VRAM budget is `auto`.

**INT8 TileShare** is an advanced option for Tela's video VAE decoder in `empty latent` mode. It defaults to off. Enabling it changes how Tela processes neighboring tiles and may make tile boundaries visible.

**Force Single Pass** defaults to off. Enable it in `empty latent` mode to sample the entire clip in one window at the selected VRAM budget. If the render runs out of VRAM, raise the budget, reduce the resolution or frame count, or turn this option off to allow automatic windowing. The console logs report when Tela switches to windows and whether it used separate prompts.

## Connect references and LoRAs

- **LoRA**. Leave `lora_stack` empty for zero LoRAs. For several LoRAs, connect each **Tela Add LoRA 🐑** output to the next `stack` input and the last output to the sampler (`branch`, `fold`, or `ref` mode). For `pika_6`, connect the matching Pika FL2VA or Ref2VA adapter. This preset fixes the step count at 6 and denoise at 1.0.
- **Images**. FL2VA uses **First Frame** and **Last Frame** for the opening and closing frames. In Ref2VA, connect **Add Reference Picture** to reveal the next socket, up to **nine** images. Connected images are numbered from `<Picture 1>` onward.
- **Video and audio**. **Reference Video (Ref2VA)** takes one guide, referenced as `<Video 1>`. The sampler reads the frame rate from a `VIDEO` input and converts the guide to 24 fps. For VideoHelperSuite `IMAGE` batches, set **force_rate** to 24 when loading footage at another frame rate. **Reference Audio (Ref2VA)** requires a picture or guide video. With a Tela ABI 5 runtime in `empty latent` mode, connect the first clip to reveal sockets for up to three standalone references. With images alone, they map to `<Audio 1>` through `<Audio 3>` in socket order. One external clip replaces the guide video's soundtrack. With multiple external clips, a retained guide soundtrack can take the first audio number.
- **Keep Audio**. In `empty latent` mode, both FL2VA and Ref2VA use this socket for a fixed soundtrack. Disconnect it to generate audio from multiple standalone references. In `input latent` mode, both samplers ignore this socket.

The plugin accepts one guide video. Tela v0.4.8 and v0.5.1 support one standalone reference clip through the plugin.

## Model files

The nodes use ComfyUI’s model folders and any extra folders defined in `extra_model_paths.yaml`.

Both samplers let you select registered weights under **Text Encoder**, **Video VAE**, and **Audio VAE** using the recommended filenames below. In `input latent` mode, ComfyUI encodes references and decodes output frames. The two-stage example uses the same INT8 ConvRot Video VAE for both passes. If ComfyUI fails to load it during refinement, select `minimax_h3_video_vae_fp16.safetensors` in the second sampler. A separate **VAE Decode** node uses the VAE connected to it.

| ComfyUI folder | File |
| --- | --- |
| `diffusion_models` | A Tela-compatible H3 FL2VA or Ref2VA video checkpoint. The examples use Pruned INT8. |
| `text_encoders` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` |
| `vae` | `minimax_h3_video_vae_int8_convrot.safetensors` and `minimax_h3_audio_vae_fp32.safetensors`. |
| `loras` | A compatible H3 LoRA for your sampler preset. The two-stage workflow uses Pika Ref2VA and TaoMate 3-step. |
| `latent_upscale_models` | `minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors` for the two-stage workflow. |

## Example workflows

- Try live preview with a `7230mb` budget. Set **Preview Frames** above 1 to preview motion during sampling. [Tela FL2VA Preview and VRAM Budget](example_workflows/Tela%20FL2VA%20Preview%20and%20VRAM%20Budget.json)
- Connect three audio clips and use `res_multistep` with the matching Ref2V four-step LoRA and custom SIGMAS. Select your own images and three audio files after importing. [Tela Ref2VA Three Audio References and Sampler Override](example_workflows/Tela%20Ref2VA%20Three%20Audio%20References%20and%20Sampler%20Override.json)
- [Tela FL2VA Sampler 🐑](example_workflows/Tela%20FL2VA%20Sampler%20%F0%9F%90%91.json) generates and saves a video. Connect a first or last frame if needed. Select a matching model and LoRA, dimensions divisible by 32 and a frame count of `17 × n + 5`.
- [Tela H3 Two Stage](example_workflows/Tela%20H3%20Two%20Stage.json) runs Pika Ref2VA at 480 × 864, upsamples the latent to 704 × 1280 and refines it with FL2VA, TaoMate (strength 0.75), Euler, 3 steps and 0.2 denoise. Replace the two input images with your own. This workflow uses the H3 3D latent upscaler. The final video keeps the first-stage audio.

- [Tela Ref2VA Sampler 🐑](example_workflows/Tela%20Ref2VA%20Sampler%20%F0%9F%90%91.json) shows a two-LoRA stack, two images, a guide video and a standalone soundtrack connected through **Keep Audio**. Replace the example input files after importing it.

### Two-stage wiring

1. **Stage 1.** Connect **Empty MiniMax H3 AV Latent** to **Tela Ref2VA Sampler 🐑** and select `empty latent`. The example uses `pika_6`, denoise 1.0, and an external Pika LoRA.
2. **Stage 2.** Connect the first sampler's **AV Latent** through **MiniMax H3 Latent Upscale With Model** to **Tela FL2VA Sampler 🐑** with `input latent`. The upscaler carries the audio latent through, and Stage 2 keeps it fixed while refining the picture. The example uses Euler with 3 steps, denoise 0.2, and an external TaoMate LoRA. In **Create Video**, connect the Stage 2 images and the first sampler's original **AUDIO** output.

## Development checks

Run `python -m unittest discover -s tests -v` from the plugin root.
