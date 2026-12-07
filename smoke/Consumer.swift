// Created by Jackson. Compile-only public API consumer for the distributed Pod.
import UIKit
import ffmpegkit

@main
final class ConsumerAppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        window = UIWindow(frame: UIScreen.main.bounds)
        window?.rootViewController = UIViewController()
        window?.makeKeyAndVisible()
        return true
    }

    // This method is compiled and linked but the consumer app is never run.
    // It checks the Swift importer surface used by embedding applications.
    func compilePublicAPIs(input: String) {
        FFmpegKitConfig.enableRedirection()
        FFmpegKitConfig.setSessionHistorySize(16)
        let queue = DispatchQueue(label: "org.ffmpegkitnext.consumer.compile")
        let session = FFmpegKit.executeAsync("-version", withCompleteCallback: { session in
            _ = ReturnCode.isSuccess(session?.getReturnCode())
            _ = ReturnCode.isCancel(session?.getReturnCode())
            _ = session?.getOutput()
            _ = session?.getFailStackTrace()
        }, withLogCallback: { log in
            _ = log?.getMessage()
        }, withStatisticsCallback: { statistics in
            guard let statistics = statistics else { return }
            let time: Double = statistics.getTime()
            _ = (time, statistics.getVideoFrameNumber(), statistics.getSpeed())
        })
        _ = FFmpegKit.executeAsync("-version", withCompleteCallback: { _ in }, onDispatchQueue: queue)
        if let identifier = session?.getId() {
            _ = FFmpegKitConfig.getSession(identifier)
            FFmpegKit.cancel(identifier)
        }
        let probe = FFprobeKit.getMediaInformation(input)
        let information = probe?.getMediaInformation()
        _ = (information?.getDuration(), information?.getFormat(), information?.getSize())
        if let streams = information?.getStreams() as? [StreamInformation] {
            for stream in streams {
                _ = (stream.getType(), stream.getCodec(), stream.getWidth(), stream.getHeight(),
                     stream.getAverageFrameRate(), stream.getAllProperties())
            }
        }
        FFmpegKitConfig.clearSessions()
    }
}
