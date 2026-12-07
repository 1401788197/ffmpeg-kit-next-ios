# ffmpeg-kit-next-ios

FFmpegKitNext 的社区 iOS XCFramework 分发项目，计划通过 GitHub Releases 发布构建产物，通过 CocoaPods 接入应用。

本项目独立维护分发配置，不是 Arthenica 官方二进制发布渠道。上游项目为 [arthenica/ffmpeg-kit-next](https://github.com/arthenica/ffmpeg-kit-next)。

## 当前状态

**仓库已初始化，尚无可安装的二进制版本。**目前只有发布方案与 Podspec 模板，未运行上游构建、Pod 安装验证或真机回归。不要将模板或规划中的版本当作已发布依赖。

计划首先评估上游 `v9.0.2`，目标部署版本为 iOS 15.0。正式发布前固定上游 commit、工具链、完整库配置和产物校验值。

## 分发方式

1. 仓库保存构建和发布配置、Podspec、许可说明及版本记录。
2. GitHub Releases 保存完整 XCFramework 集合的 ZIP、对应源码与补丁、构建清单和 SHA-256。
3. Podspec 通过 `source.http` 下载对应 Release ZIP，并验证 `sha256`。
4. 应用通过固定 tag/commit 的远程 `:podspec` 接入，不依赖向 CocoaPods 公共 trunk 发布。

后续可用同一批经过验证的产物增加 Swift Package Manager 支持。

## 许可边界

- 本仓库原创文档及打包配置使用 [MIT 许可证](LICENSE)。该许可证不覆盖 FFmpegKitNext、FFmpeg 或随包分发的第三方库。
- FFmpegKitNext 默认使用 LGPL v3；启用 GPL 组件后的组合产物适用 GPL v3。`libx264` 是需要特别核对的 GPL 组件，不能因为分发仓库公开，就认为闭源应用接入已满足许可条件。
- 计划区分不启用 GPL 的基础变体与显式启用的 GPL 变体；各变体必须分别记录许可、源码、库清单与实际编码器能力。具体构建配置尚未确定。
- 发布二进制时同时提供与其一致的源代码、修改、构建说明和所需许可文本，不能只上传 XCFramework。

详见 [发布方案](docs/distribution.md) 和 [Podspec 模板](templates/FFmpegKitNextIOS.podspec.template)。

## 官方资料

- [FFmpegKitNext Apple 构建说明（v9.0.2）](https://github.com/arthenica/ffmpeg-kit-next/blob/v9.0.2/apple/README.md)
- [FFmpeg 许可说明](https://ffmpeg.org/legal.html)
- [CocoaPods Podspec 语法](https://guides.cocoapods.org/syntax/podspec.html)
- [CocoaPods Podfile 语法](https://guides.cocoapods.org/syntax/podfile.html)
- [CocoaPods 官方博客](https://blog.cocoapods.org/)
