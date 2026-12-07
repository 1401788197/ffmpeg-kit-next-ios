# Generated from a real candidate ZIP. Publish this file only with matching immutable assets.
Pod::Spec.new do |s|
  s.name = 'FFmpegKitNextIOS-GPL'
  s.version = '9.0.2.1'
  s.summary = 'FFmpegKitNext iOS dynamic XCFrameworks with x264 and kvazaar (GPL).'
  s.homepage = 'https://github.com/1401788197/ffmpeg-kit-next-ios'
  s.author = { 'Jackson' => 'https://github.com/1401788197' }
  s.license = { :type => 'GPL-3.0-or-later', :file => 'LICENSES/GPL-3.0.txt' }
  s.ios.deployment_target = '15.0'
  s.source = {
    :http => 'https://github.com/1401788197/ffmpeg-kit-next-ios/releases/download/v9.0.2.1/FFmpegKitNextIOS-GPL-9.0.2.1.zip',
    :sha256 => '13c3f1dab07611ab2de861cd1f40ecf064244a11f64c3510e607b961d81a46e7'
  }
  s.vendored_frameworks = 'Frameworks/*.xcframework'
  s.module_name = 'ffmpegkit'
  s.preserve_paths = 'LICENSES/*', 'BUILD-MANIFEST.json'
end
