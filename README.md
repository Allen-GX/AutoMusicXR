# AutoMusicXR

在 PICO 共享空间里，透过一扇约 **2 m 宽 × 1.5 m 高**的立窗，看一辆车在音乐的重拍上离开坡顶，又恰好落在远处的一截路面上。选歌、开始，接下来把手放下。首发曲目是池澜、DJ冷冰冰的《与天齐》。

**v0.5 · 城市上空的擦板特技**　《与天齐》全曲 155.745 秒，约 7.79 km、85 次跨越。镜头俯视 18°，在窗内下方看见车尾。普通弯有能爬上的外侧槽壁，离地后保留出坡速度。片尾约 2:31，独立小板擦到车壳，车绕竖轴转过 3.14 圈，前方接板在约 2:33 接住车轮。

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

示例给定相隔 1 秒的离地和落地拍点、18 m/s 的水平离地速度、同高落点，输出离地、最高点和首次接地三个状态。当前结果是最高点约 1.23 m，接坡距离地处约 17.30 m。两个拍点是演算输入；当前全曲由独立的分析入口估得 127.66 BPM。[示例源码](tools/trackgen/jump.py)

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

交付包名为 `AutoMusicXR-v0.5-gravity.zip`，内含签名调试 APK 和 SHA-256 校验文件。Mac 上解压后进入解压目录，执行：

```sh
shasum -a 256 -c SHA256SUMS
adb install -r AutoMusicXR-v0.5-gravity.apk
```

已在 PICO Emulator 6.2.1 安装最终 APK，完整播放 85 次跨越，尾音结束后回到选歌。APK 内置曲目、路线和模型。FFmpeg、Python 与 Gradle 供重新制图和构建使用。人声分离模型与 MuJoCo 只在电脑端运行。车角碰撞、车轮与接板的接触、车体姿态都提前求解，设备读取同一份姿态和音轨。运行 `verify.py` 可检查坡唇切线与离地速度、全曲重力、车轮接板时差，还可复跑移除碰撞板与外侧槽壁的两组对照。

参考片已核对标题、截图及官方视频预览帧。创作借鉴的是自动驾驶、稀疏路面和车身姿态之间的关系。[参考视频](https://www.bilibili.com/video/BV1T4WM6cEpY/)
