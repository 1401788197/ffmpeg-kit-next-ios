# 9.0.2.1 验收记录

核对日期：2026-12-07。

## 构建与结构

- 官方上游 v9.0.2，具体源码提交和库开关固定在 `config/build.json`。
- Xcode 26.6（17F113），iPhoneOS / iPhoneSimulator SDK 26.5，最低 iOS 15.0。
- 真机 arm64、模拟器 arm64 / x86_64 三种架构均编译成功。
- 8 个动态 XCFramework，共 24 个架构切片通过结构、平台、最低系统版本和动态依赖检查。
- x264、kvazaar、VideoToolbox、AudioToolbox、zlib、bzip2、libiconv 已启用。

## 独立 SDK 运行验收

使用本仓库通用验证工程和合成素材，在 iOS Simulator 26.5 / arm64 实际运行，10 项检查全部通过：

1. x264、kvazaar、H.264/HEVC VideoToolbox、AAC、PNG、MJPEG 编码器注册。
2. H.264、HEVC、AAC、PNG、MJPEG 解码器注册。
3. MP4/MOV 封装与解封装注册。
4. crop、scale、setsar、transpose、hflip、vflip、format、null、overlay、volume、amix 滤镜注册。
5. 使用 libx264 与 AAC 生成合成输入视频。
6. 异步 libx264 裁剪、旋转、缩放成功，并收到非零进度回调。
7. FFprobe 媒体信息：输出 H.264、120×180、3 秒，保留 AAC 音轨。
8. 输出视频和音频完整解码通过。
9. libkvazaar 编码 64×64、0.5 秒 HEVC 视频，探测和解码通过。
10. 按会话取消返回取消状态。

首次验证驱动因输出完整能力清单而发生控制台超时；已将完整结果保存在文件，仅向控制台输出摘要。修正后重新构建并完整运行，正常退出且 10 项检查全部通过。

## 源码与打包

- 打包脚本的 9 项 fixture 检查通过。
- 实际候选源码归档解压后，原始 Git tree 校验和离线源码缓存检查通过；没有重复全量离线编译。
- 对应源码、构建修改、各组件完整许可证、工具链和 SHA-256 随产物提供。
- 候选产物与发布记录必须保持一致，正式 SHA-256 以实际 Release 附件为准。

## 验证范围

以上不包含真机 VideoToolbox 执行、所有 iOS 15 设备回归或任何消费应用的业务验收。原始失败素材、真实网络、系统相册写入和完整云视频下载链路需要由消费应用单独验证。

## CocoaPods 消费验证

使用实际候选 ZIP 和原始 SHA-256，在独立 Swift 消费工程执行以下检查，全部通过：

- 临时下载服务仅绑定 127.0.0.1，实际下载 ZIP 并由 CocoaPods 校验哈希；正式 Podspec 的 HTTPS 发布地址未被修改。
- `pod install` 成功。
- Swift `import ffmpegkit`、两种异步执行重载、session `getId()`、FFprobe、进度和会话清理 API 编译通过。
- 通用 iOS Simulator 的 arm64、x86_64 编译和链接通过，消费 App 正确嵌入全部 8 个动态 frameworks。

这个检查不运行消费 App，也不代替远端 Release 下载和真实业务回归。远端可用性应在发布后单独核对。
