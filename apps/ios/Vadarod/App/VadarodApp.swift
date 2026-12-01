import SwiftUI
import SwiftData

@main
struct VadarodApp: App {
    var body: some Scene {
        WindowGroup {
            RootView()
                .preferredColorScheme(.dark)
        }
        .modelContainer(for: HistoryCache.self)
    }
}