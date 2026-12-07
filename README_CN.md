# ComfyUI-Mie-Tela

<img align="right" src="assets/icon.png" alt="ComfyUI-Mie-Tela 图标" width="96">

[English](README.md) | [简体中文](README_CN.md)

ComfyUI-Mie-Tela 把 [Sfumato Tela](https://github.com/sfumato-ai/tela) 的 MiniMax H3 采样接入 ComfyUI。你可以在工作流里选模型、接提示词和参考素材，分别取得视频 latent、解码后的画面帧和音轨。

## 两阶段采样的注意力对比

两个 Tela 采样节点的一采、二采都可以在高级选项中设置 **Attention**。`default` 沿用运行时选择。Tela v0.5.1 在明确指定 checkpoint 时默认使用密集注意力。`dense` 明确关闭 Spark-H3，`spark` 在运行时满足条件时启用 Spark-H3。短序列仍可能走密集注意力。 [Tela 参数说明](https://github.com/sfumato-ai/tela/blob/v0.5.1/docs/cli.md#L714-L715)

**两阶段速度实测。** Windows V9、RTX 5080、Tela v0.5.1，Tela 显存预算为 8 GB。同一条 Ref2VA 工作流生成 107 帧、24 fps，先以 864 × 480 一采，再把 latent 放大到 1152 × 640 后二采。一采用 Pika Ref2VA 搭配 `pika_6`，二采用 TaoMate 搭配 Euler 3 步、降噪 0.2。两个采样节点都选表中的 Attention 档位。用两组种子配对测试，第二组互换运行顺序，表中是两组平均值。

| 注意力 | 一采 DiT | 二采 DiT | 整条工作流 |
| --- | ---: | ---: | ---: |
| `dense` | 29.3 秒 | 28.0 秒 | 118.0 秒 |
| `spark` | 28.4 秒 | 23.1 秒 | 102.3 秒 |

开启 Spark 后，**整条工作流平均省 15.7 秒，约 13%**。DiT 的提速在二采更明显，一采耗时在两组里有波动。

## 采样设置

FL2VA 和 Ref2VA 的一采、二采都可以独立选择采样器和调度器。新选项保持默认值时，已保存的工作流沿用原有设置。

| 采样器 | 推荐起点 | 取舍 |
| --- | --- | --- |
| `euler` | 基础 H3 生成，或对已有 latent 做低降噪二采。TaoMate 示例用 3 步、降噪 0.2。 | 适合作为通用起点。基础模型生成通常比搭配加速 LoRA 要多跑几步。 |
| `lcm` | 明确推荐 LCM 的加速 LoRA。 | 步数和日程按对应 LoRA 的建议设置。 |
| `pika_6` | 对应的 Pika FL2VA 或 Ref2VA LoRA。 | 固定的 LCM 六步预设，降噪 1.0。 |
| `piflow` | 支持 pi-H3 适配器。 | [Tela 的 pi-H3 示例](https://github.com/sfumato-ai/tela/blob/v0.5.1/docs/cli.md#L450-L465) |

### 自定义调度和接线

- **Scheduler** 在采样节点的高级选项里。用匹配的加速 LoRA 时，建议先用 `default`。想换日程，可选 `simple`、`karras`、`exponential` 等 ComfyUI 调度器，无需再加载一份模型。
- **Sigmas** 可接 **Manual Sigmas（自定义 Sigmas）** 或其他兼容的 ComfyUI `SIGMAS` 输出。接线后，序列优先于 **Scheduler**、**Steps** 和 **Denoise**。序列应在 `[0, 1]` 内严格递减，并以 `0` 结束。
- **Sampler Override** 可接设为 `euler` 或 `lcm` 的 **KSamplerSelect**。pi-H3 使用的 `piflow` 直接在 Tela 节点里选。

## 插件可以做什么

- **用 FL2VA 或 Ref2VA 生成视频。** FL2VA 支持纯文生视频，也可以只接首帧、只接尾帧或同时接首尾帧。Ref2VA 可接参考图或引导视频，还可搭配参考音频。
- **接入加速 LoRA。** 为模型选用匹配的加速 LoRA 和采样预设，例如用对应的 Pika FL2VA 或 Ref2VA LoRA 搭配 `pika_6`。多个 LoRA 可以用 **Tela Add LoRA 🐑** 串联，分别设置强度。
- **做两阶段放大和二采。** 一采生成视频 latent，先在 ComfyUI 中放大，再用 FL2VA 或 Ref2VA 二采细化。两阶段示例用二采画面和一采音轨合成成片。

**平台支持**。支持 Windows x64 和 Linux x86_64，需要支持 CUDA 的 NVIDIA 显卡及兼容的驱动。

## Windows 安装

1. 在 **Mie V9 启动器**或 **ComfyUI Manager** 里通过 Git URL 安装 [MieMieeeee/ComfyUI-Mie-Tela](https://github.com/MieMieeeee/ComfyUI-Mie-Tela.git)。管理器会执行插件的安装脚本。部分 Manager 设置会等到下次启动 ComfyUI 时执行。
2. 安装器会下载并校验插件已验收的最新 Windows x64 官方包，目前为 **v0.5.1**。运行时按版本保存在插件内的 `.runtime/`。
3. 启动 ComfyUI，添加 **Tela Check Runtime 🐑**，点击 **Check Runtime**。节点在当前 ComfyUI 服务器上检查运行时文件，并试启动 Tela 验证 CUDA。缺少运行时时，节点会提供官方下载和安装指引。显示 **Runtime ready** 后，导入示例工作流并选择模型和参考素材。

手工安装时，把仓库克隆到 `ComfyUI/custom_nodes`，再用 ComfyUI 自带的 Python 在插件目录执行 `python install.py`。以下命令适用于标准 Windows 便携版，请在插件目录执行。

```powershell
..\..\..\python_embeded\python.exe install.py
```

### 自动下载太慢或失败

1. 结束当前安装任务，从 [Tela v0.5.1 官方发布页](https://github.com/sfumato-ai/tela/releases/tag/v0.5.1) 获取 `tela-windows-x86_64.zip`。此前的 [夸克网盘备用包](https://pan.quark.cn/s/bdd6b7526ce2) 对应 v0.4.8，可用于离线恢复旧运行时。
2. 保持 ZIP 原样，放到**插件根目录**，和 `install.py` 同级。之前的下载半成品无需手动清理。
3. 重启 ComfyUI。插件启动钩子会校验并解压根目录里的 ZIP。安装完成后，用 **Tela Check Runtime 🐑** 确认 Tela 可以启动。

## Linux 安装

1. 通过 **ComfyUI Manager** 安装插件，或将仓库克隆到 `ComfyUI/custom_nodes`。手动安装时，激活 ComfyUI 使用的 Python 环境，再在插件目录执行 `python install.py`。
2. 安装器会下载并校验插件已验收的最新 Linux x86_64 官方包，目前为 **v0.5.1**。离线安装时，从 [Tela v0.5.1 官方发布页](https://github.com/sfumato-ai/tela/releases/tag/v0.5.1) 获取 `tela-linux-x86_64.tar.gz`，将原始压缩包放到 `install.py` 同级目录，然后重启 ComfyUI。若 Python 环境下载时报 TLS 证书错误，也可按这个步骤离线安装。
3. 添加 **Tela Check Runtime 🐑**，点击 **Check Runtime**。确认 CUDA 初始化成功后，再运行工作流。

校验和解压成功后，安装器会删除本次使用的归档。清理失败时会在日志中提示归档路径，已安装的运行时仍可使用。

## 更新 Tela

在 **Tela Check Runtime 🐑** 节点点 **Update Tela**，或在插件目录运行 `python install.py --update`，即可安装当前插件清单里、本平台已验收的最新版本。新版本通过验收并随插件清单更新后，用户才能从这个入口升级。ComfyUI Manager 日常更新插件时沿用当前仍在清单里的 Tela。切换运行时后，同一工作流会重新采样，固定种子的生成结果也可能变化。

如果新版跑某个工作流有问题，点 **Restore Previous Version** 恢复已安装的上一版本。这个选择会在重启后保留，下一次点 **Update Tela** 可以重新启用最新版。更新过程中即使关掉浏览器，ComfyUI 服务器仍会继续处理。重新打开页面后点 **Check Runtime** 可查看进度或当前启用的版本。

如果已经下载了清单内的最新归档，可以放到插件根目录并点 **Update Tela**。文件的 SHA-256 和清单匹配后即可安装。清单外的归档原样保留。手动管理也可以解压清单内的官方包，并在启动 ComfyUI 前把 `TELA_EXECUTABLE` 指向其中的可执行文件。

Tela v0.5.1 已在 Windows V9 和 Linux x86_64 上通过 FL2VA 和 Ref2VA 二采的 GPU 实测。两边也都实测了已安装版本的回退和重新启用。

**Check Runtime** 会显示实际使用的可执行文件、共享库、ABI 和 CUDA 状态。旧工作流可以继续使用原来的接线和保存值。在 ABI 4 下，原先开启 `vae_tileshare` 的工作流使用标准 INT8 解码。

旧版 **Tela Render 🐑** 节点需要 ComfyUI 进程的 PATH 能找到 `ffmpeg` 和 `ffprobe`。

## 节点

| 节点 | 用途 |
| --- | --- |
| **Tela Check Runtime 🐑** | 点击 **Check Runtime** 检查运行时文件、Tela 启动和 CUDA 初始化。 |
| **Tela FL2VA Sampler 🐑** | 文生视频及首尾帧生成。可按需接 `First Frame` 和 `Last Frame`。 |
| **Tela Ref2VA Sampler 🐑** | 全能参考。接入有序参考图、参考视频和参考音频。 |
| **Tela Add LoRA 🐑** | 向 LoRA 栈添加一项，分别设置权重和应用方式。将最后一个节点的输出接到采样器。 |

两个采样器都支持 `empty latent` 一采和 `input latent` 二采。将解码后的 `IMAGE` 帧批次和 `AUDIO` 接入 **创建视频**，帧率设为 24，再接 **保存视频**。使用 VideoHelperSuite 时，把 **Video Combine** 的帧率设为 24，并打开 `save_output` 将成片保存到 ComfyUI 的输出目录。`video_latent` 可以接放大或下一阶段采样。

请分别选择模型、**Text Encoder**、**Video VAE** 和 **Audio VAE**。使用 `input latent` 时，Video VAE 需要能被 ComfyUI 加载，例如两阶段示例的 H3 FP16 Video VAE。显存预算默认是 `auto`。

**INT8 TileShare** 是 Tela 在 `empty latent` 模式下的高级视频 VAE 解码选项，默认关闭。开启后会改变相邻图块的处理方式，画面中可能出现块间接缝。

**Force Single Pass（强制不分段）** 默认关闭。在 `empty latent` 模式下开启后，Tela 会沿用所选显存预算，在一个窗口内采样整段视频。如果遇到显存不足，可以提高预算、降低分辨率或帧数，或者关闭此选项恢复自动分窗。控制台会显示分窗原因、窗口配置和逐窗提示词编码情况。

## 连接多个 LoRA 和参考素材

- **LoRA**。`lora_stack` 留空就加载 0 个 LoRA。需要多个时，依次将 **Tela Add LoRA 🐑** 的输出接到下一个的 `stack`，最后接入采样器（支持 `branch`、`fold`、`ref` 模式）。用 `pika_6` 时接入对应的 Pika FL2VA 或 Ref2VA LoRA。该预设固定为 6 步、降噪 1.0。
- **图片**。FL2VA 的 **First Frame** 和 **Last Frame** 分别指定片段的首帧和尾帧。Ref2VA 的 **Add Reference Picture** 每接一张就显示下一个插口，最多接 **9 张**。已接图片依次对应 `<Picture 1>`、`<Picture 2>` 等。
- **参考视频和音频**。**Reference Video (Ref2VA)** 接收一段引导视频，提示词里用 `<Video 1>` 指代。接 `VIDEO` 时会读取帧率并转为 24 fps。用 VideoHelperSuite 载入其他帧率的素材输出 `IMAGE` 时，请把 **force_rate** 设为 24。**Reference Audio (Ref2VA)** 接收一段参考音频，提示词里用 `<Audio 1>` 指代，需搭配参考图或引导视频。
- **Keep Audio**。FL2VA 和 Ref2VA 在 `empty latent` 模式下会使用这条音轨，插口留空时自动处理音频。选用 `input latent` 时，两个采样节点都会忽略此插口。

[MiniMax H3 模型说明](https://huggingface.co/MiniMaxAI/MiniMax-H3)列出的 Ref2VA 上限是 3 段视频、3 段独立音频、总计 12 个文件。当前插件的 Ref2VA 节点接收 1 段引导视频和 1 段独立音频。

## 模型文件

节点会读取 ComfyUI 的模型目录，以及 `extra_model_paths.yaml` 里配置的外置模型目录。

FL2VA 和 Ref2VA 节点都需在 **Text Encoder**、**Video VAE** 和 **Audio VAE** 下拉框中选择已登记的权重文件（推荐文件名见下表）。一采（`empty latent`）可使用 INT8 视频 VAE。二采（`input latent`）由 ComfyUI 编码参考素材和解码输出帧，示例使用 FP16 视频 VAE。工作流里单独的 **VAE Decode** 使用它连接的 VAE。

| ComfyUI 目录 | 文件 |
| --- | --- |
| `diffusion_models` | Tela 兼容的 H3 FL2VA 或 Ref2VA 视频 checkpoint。示例使用 Pruned INT8。 |
| `text_encoders` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` |
| `vae` | `minimax_h3_video_vae_int8_convrot.safetensors`、`minimax_h3_audio_vae_fp32.safetensors` 和示例解码用的 `minimax_h3_video_vae_fp16.safetensors`。 |
| `loras` | 与采样配置匹配的 H3 LoRA。两阶段示例使用 Pika Ref2VA 和 TaoMate 3 步。 |
| `latent_upscale_models` | 两阶段工作流使用 `minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors`。 |

## 示例工作流

- [Tela FL2VA Sampler 🐑](example_workflows/Tela%20FL2VA%20Sampler%20%F0%9F%90%91.json) 生成并保存视频，可按需连接首帧或尾帧。选好模型和 LoRA，宽高取 32 的倍数，帧数取 `17 × n + 5`。
- [Tela H3 Two Stage](example_workflows/Tela%20H3%20Two%20Stage.json) 先用 Pika Ref2VA 以 480 × 864 一采，再把 latent 放大到 704 × 1280，用 FL2VA、TaoMate（强度 0.75）、Euler 3 步和降噪 0.2 二采。导入后换成你自己的两张参考图。示例还需要 H3 3D latent 放大模型和 FP16 视频 VAE。成片沿用一采音轨。

- [Tela Ref2VA Sampler 🐑](example_workflows/Tela%20Ref2VA%20Sampler%20%F0%9F%90%91.json) 演示两个 LoRA 串联、双图、引导视频和通过 **Keep Audio** 保留的独立音轨。导入后换成自己的四份输入素材。

### 两阶段接线

1. **一采**。把 **Empty MiniMax H3 AV Latent** 接入 **Tela Ref2VA Sampler 🐑**，将起点设为 `empty latent`。示例用 `pika_6`、降噪 1.0，并用 **Tela Add LoRA 🐑** 接入 Pika。
2. **二采**。将一采视频 `LATENT` 放大后接入 **Tela FL2VA Sampler 🐑**，将起点设为 `input latent`。示例用 Euler 3 步、降噪 0.2，并接入 TaoMate。将二采图像和一采音轨分别接入 **Create Video** 合成。

## 开发验证

在插件目录运行 `python -m unittest discover -s tests -v`。参考环境为 Windows x64 的 V9 ComfyUI 0.47.0、Tela 0.4.8 和 RTX 5080。
