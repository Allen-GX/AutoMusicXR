# AutoMusicXR

在 PICO 共享空间里，透过一扇约 **2 m 宽 × 1.5 m 高**的立窗，看一辆车在音乐的重拍上离开坡顶，又恰好落在远处的一截路面上。选歌、开始，接下来把手放下。首发曲目是池澜、DJ冷冰冰的《与天齐》。

**当前进度 · 2026-11-24**　v0.2 预览已在 PICO Emulator 6.2.1 验证。内置《与天齐》26 秒片段，包含三次自动起跳与接坡、立体窗、选歌、开始及左上退出。播完自动返回选歌。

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

示例给定相隔 1 秒的离地和落地拍点、18 m/s 的水平离地速度、同高落点，输出离地、最高点和首次接地三个状态。当前结果是最高点约 1.23 m，接坡距离地处约 17.30 m。两个拍点是演算输入；《与天齐》的段落和 BPM 要由实际音频产生。[示例源码](tools/trackgen/jump.py)

### 首曲素材

用户提供的素材位于 Windows 本机 `C:\VibeCodingXR\AutoMusic\池澜,DJ冷冰冰 - 与天齐.mp3`。已核对文件约 2 分 36 秒、44.1 kHz、双声道。仓库保存方案和代码，音频单独保管。另一台电脑接手音频工作时需取得同一版素材，可用经验记录中的 SHA-256 核对。本地演算示例无需音频。

### 构建预览 APK

需要 JDK 21、Android SDK Platform 35、FFmpeg、Python 和 NumPy。Windows 下将 `JAVA_HOME` 指向 JDK，`ANDROID_HOME` 指向 Android SDK，在仓库根目录执行以下 PowerShell 命令。换电脑时用自己的音源路径。

```powershell
python -m pip install numpy
python tools/analyze_preview.py 'C:\VibeCodingXR\AutoMusic\池澜,DJ冷冰冰 - 与天齐.mp3'
python tools/trackgen/preview.py
.\gradlew.bat assembleDebug
```

本机构建输出为 `app/build/outputs/apk/debug/app-debug.apk`。安装到已开机的 PICO OS 6 模拟器，点击“开始”即可播放。生成的曲包目录和含音乐的 APK 均保存在本机。

```powershell
pico-cli app install app/build/outputs/apk/debug/app-debug.apk --device <模拟器ID> --replace
pico-cli app launch com.allenxr.automusicxr --device <模拟器ID> --activity .platform.LaunchActivity
```

本轮把曲内 17.800–43.800 秒作为试听切片。下一步是量出画面和扬声器的实际时差，验证四轮接触与头显侧移视差，再把人工圈定的乐句搜索扩到全曲。

参考片已核对标题、截图及官方视频预览帧。创作借鉴的是自动驾驶、稀疏路面和车身姿态之间的关系。[参考视频](https://www.bilibili.com/video/BV1T4WM6cEpY/)
