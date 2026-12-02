import SwiftUI
import SwiftData

@main
struct VadarodApp: App {
    var body: some Scene {
        WindowGroup {
            RootView()
        }
        .modelContainer(for: HistoryCache.self)
    }
}