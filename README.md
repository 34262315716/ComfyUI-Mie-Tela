# ComfyUI-Mie-Tela

在 ComfyUI 中调用 Sfumato Tela 生成 MiniMax H3 视频。节点返回带音频的原生 VIDEO，可接 Save Video 保存 MP4。

## 安装

Windows x64 可用 V9 启动器的插件管理或 ComfyUI Manager 安装。管理器会调用本插件的 install.py，从 [Tela 官方 v0.4.8 发布页](https://github.com/sfumato-ai/tela/releases/tag/v0.4.8) 下载约 618 MB 的运行时，校验 SHA-256 后解压到 .runtime/tela-v0.4.8。已装好的运行时会直接复用。旧的本地 ZIP 若校验通过，也可免下载复用。

手工把插件放进 custom_nodes 后，用 ComfyUI 自己的 Python 在插件目录执行 python install.py，即可走同样的准备流程。某些 Manager 配置会在下一次启动时执行安装脚本。安装日志会显示下载和校验进度。

如果官网下载太慢或失败，先结束正在运行的安装任务。把完整的 v0.4.8 官方 `tela-windows-x86_64.zip` 放在插件根目录，和 `install.py` 同级，然后重新执行 `install.py`。脚本会优先校验并解压该 ZIP。下载和解压的半成品留在临时目录，无需手动删除即可重试。

ComfyUI 进程的 PATH 需要能找到 ffmpeg 和 ffprobe。V9 测试环境已具备这两个工具。可通过 TELA_EXECUTABLE 指定其他完整的 Tela 发行目录中的可执行文件。非 Windows x64 环境继续使用手工准备的 Tela。

插件通过 ComfyUI 的模型路径查找权重，支持 extra_model_paths.yaml，也支持文件在不同盘。主模型和 LoRA 通过下拉框选择，其余按文件名自动查找。

| ComfyUI 目录 | 所需文件 |
| --- | --- |
| diffusion_models | 兼容 Tela 的 H3 FL2VA 或 Ref2VA 视频 checkpoint |
| text_encoders | qwen3vl_32b_minimax_h3_int8_convrot.safetensors |
| vae | minimax_h3_video_vae_int8_convrot.safetensors |
| vae | minimax_h3_audio_vae_fp32.safetensors |
| loras | 可选，与 checkpoint 和采样设定匹配的 H3 LoRA |

## 工作流

加载 example_workflows/Tela FL2VA.json 后，确认下拉框里的 checkpoint 和 LoRA 在本机存在。若模型路径名称与你的不同，在下拉框重新选择。

- FL2VA 可做文生视频。把 Load Image 接到 reference_image 即可指定首帧，也可单独接 last_frame 指定尾帧。
- Ref2VA 把 reference_image 作为画面参考，可在提示词里用 <Picture 1> 指代。每个图像输入接一张图。
- 尺寸需为 32 的倍数。帧数用 17 × n + 5，例如 73 或 124。切换 LoRA 时同时核对采样器、shift 和步数。
- Tela Render 的 VIDEO 输出接 Save Video，成片进入 ComfyUI 的 output 目录。失败时错误中会给出 Tela 日志的位置。

每次执行使用独立 Tela 子进程。执行前会卸载 ComfyUI 缓存的模型以释放显存。4/8 步加速依赖对应 LoRA，示例用 8 步 FL2VA Turbo。

## 两阶段采样

加载 example_workflows/Tela H3 Two Stage.json。更换两张参考图和共享提示词后，可分别保存一采和二采成片。示例用 73 帧，一采 480 × 864，二采 704 × 1280。

1. Tela Pika Latent (Ref2VA) 用 Pika 的六步 LCM 和固定 sigma 调度。它从 Tela 的 H3 ABI v2 读取原始视频 latent、预览帧和第一阶段的 PCM 音频。
2. ComfyUI 原生 MiniMax H3 Latent Upscale With Model 放大视频 latent，再用 FL2VA Pruned INT8、TaoMate 3 步 LoRA（强度 0.75）、Euler、降噪 0.2 二次采样。
3. 二采使用音频 VAE 把一采 PCM 编码成音频 latent，供联合模型采样。最终视频沿用一采 PCM 音轨。

需要 Tela 发行里的 h3.dll 和 tokenizer、Pika Ref2VA LoRA、FL2VA 权重、TaoMate LoRA，以及 H3 专用 3D latent 放大权重。此示例用 ComfyUI 原生的 FP16 视频 VAE 解码二采结果。

## 检查

在插件目录运行 python -m unittest discover -s tests -v。

已在 V9 ComfyUI 0.47.0、Tela 0.4.8 和 RTX 5080 上验证 FL2VA 首帧图生视频。用现有 Pruned INT8、Turbo 8 步 LoRA 和 12 GB 预算，输出 512 × 320、24 fps、124 帧 MP4。V9 的 Save Video 直接保存了 H.264 视频和 AAC 音轨。另以 25 步 base FL2VA 跑通 73 帧文生视频，并确认 MP4 中有非静音音频。
