# AutoMusicXR

在 PICO 共享空间里，透过一扇约 **2 m 宽 × 1.5 m 高**的立窗，看一辆车在音乐的重拍上离开坡顶，又恰好落在远处的一截路面上。选歌、开始，接下来把手放下。首发曲目是池澜、DJ冷冰冰的《与天齐》。

**v1.0 · 全曲 MuJoCo 刚体物理与云海城市 PBR 赛道**　《与天齐》全曲 155.745 秒，精准锁定 **128.0 BPM**、18 个 EDM 曲式段落与 31 个 UVR 人声乐句。整曲 74 座赛道岛与 73 次飞跃均由 **480 Hz MuJoCo 四轮独立悬架刚体**连续求解（含 42 座红色双箭头加速跳台、12 座平顺 S 弯、4 座蓝白高倾角墙面弯、10 座节奏踏步短跳、5 座漏斗接车台与 5 处空中双周擦板平转特技）。采用全 PBR 金属漆材质、带法线网格、三光源晴空光照、封闭蔚蓝晴空球与 SDF 零穿模云海摩天楼群，追尾机位俯角 13.5°。

| 阅读顺序 | 用途 |
| --- | --- |
| [产品需求与验收](docs/PRD.md) | 看观众会经历什么、哪些镜头值得做、怎样算达到首发标准 |
| [可行性、选型与架构](docs/ARCHITECTURE.md) | 看音乐、赛道、播放器三个环节的边界、数据契约与风险 |
| [开发经验与决策记录](docs/DEVELOPMENT_NOTES.md) | 接手时区分已验证事实、工程假设与下次要解决的问题 |
| [协作约定](AGENTS.md) | 每次迭代同步项目入口、PRD 和经验记录 |

### 本地可运行的部分

需要 Python 3.10 或更高版本，仅用标准库。在仓库根目录执行：

```bash
python tools/trackgen/jump.py
```

示例给定相隔 1 秒的离地和落地拍点、18 m/s 的水平离地速度、同高落点，输出离地、最高点和首次接地三个状态。当前结果是最高点约 1.23 m，接坡距离地处约 17.30 m。正式全曲由 [analyze_preview.py](tools/analyze_preview.py) 通过 PyTorch STFT HPSS 谐波打击分离与动态规划节拍追踪锁定 **128.0 BPM**（332 拍，18 个段落），并由 [analyze_vocals.py](tools/analyze_vocals.py) 结合 UVR 人声分轨提取 31 个乐句与 442 个咬字起音。[示例源码](tools/trackgen/jump.py)

### 首曲素材

用户提供的素材位于 Windows 本机 `C:\VibeCodingXR\AutoMusic\池澜,DJ冷冰冰 - 与天齐.mp3`。已核对文件约 2 分 36 秒、44.1 kHz、双声道。仓库保存方案和代码，音频单独保管。另一台电脑接手音频工作时需取得同一版素材，可用经验记录中的 SHA-256 核对。本地演算示例无需音频。

### 构建预览 APK

需要 JDK 21、Android SDK Platform 35、FFmpeg、Python、NumPy、Pillow、PyTorch、ONNX Runtime 和 MuJoCo。Windows 下将 `JAVA_HOME` 指向 JDK，`ANDROID_HOME` 指向 Android SDK，在仓库根目录执行以下 PowerShell 命令。换电脑时用自己的音源路径。

```powershell
python -m pip install numpy pillow torch onnxruntime mujoco==4.0.1
python tools/analyze_preview.py 'C:\VibeCodingXR\AutoMusic\池澜,DJ冷冰冰 - 与天齐.mp3'
curl.exe -fL https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Voc_FT.onnx -o local-media/UVR-MDX-NET-Voc_FT.onnx
python tools/analyze_vocals.py
python tools/trackgen/preview.py
python tools/trackgen/verify.py
.\gradlew.bat assembleDebug
```

本机构建输出为 `app/build/outputs/apk/debug/app-debug.apk`。安装到已开机的 PICO OS 6 模拟器，点击“开始”即可播放。生成的曲包目录和含音乐的 APK 均保存在本机。

```powershell
pico-cli app install app/build/outputs/apk/debug/app-debug.apk --device <模拟器ID> --replace
pico-cli app launch com.allenxr.automusicxr --device <模拟器ID> --activity .platform.LaunchActivity
```

交付包位于 `build/delivery/AutoMusicXR-v1.0-mujoco-pbr.zip`，内含签名调试 APK（`AutoMusicXR-v1.0-mujoco-pbr-debug.apk`）和 `SHA256SUMS.txt` 校验文件。Mac 上解压后进入解压目录，执行：

```sh
shasum -a 256 -c SHA256SUMS.txt
adb install -r AutoMusicXR-v1.0-mujoco-pbr-debug.apk
```

已在 PICO Emulator 6.2.1（SpaceOS 6.2.1）安装最终 v1.0 APK，完成无障碍合约审计（0 error）、点击“开始”播放、多阶段空间截图与录屏、点击“退出”返回选歌并再次重播的闭环验证，崩溃日志为空。APK 内置曲目、480 Hz 刚体四元数/四轮悬架轨迹与全套 PBR 模型；FFmpeg、Python 与 Gradle 仅在 PC 端离线制图与构建时使用。运行 `verify.py` 可检查全曲 18,845 帧的 0 接地翻车 / 0 倒车 / 0 意外空翻门禁、轮胎接板 P95（10.4 ms）、自由落体重力（9.79 m/s²）、环境建筑零穿模与法线完整性，以及移除外侧槽壁与空中擦板的两组反事实物理对照。

参考片已核对标题、截图及官方视频预览帧。创作借鉴的是自动驾驶、稀疏路面和车身姿态之间的关系。[参考视频](https://www.bilibili.com/video/BV1T4WM6cEpY/)
