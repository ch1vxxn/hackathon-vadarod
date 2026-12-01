import SwiftUI
import SwiftData

enum Route: Hashable { case chat, draft(String) }

struct RootView: View {
    @Environment(\.scenePhase) private var phase
    @Environment(\.modelContext) private var context
    @State private var model = ChatViewModel()
    @State private var path: [Route] = []
    @State private var settingsOpen = false

    var body: some View {
        NavigationStack(path: $path) {
            HomeView(
                model: model,
                openChat: { path.append(.chat) },
                newChat: { model.newChat(); path.append(.chat) },
                openSession: { model.openSession($0); path.append(.chat) },
                openSettings: { settingsOpen = true }
            )
            .navigationDestination(for: Route.self) { route in
                switch route {
                case .chat:
                    ChatView(model: model, openChat: nil, openSettings: { settingsOpen = true },
                             openDraft: { path.append(.draft($0)) })
                case let .draft(id): DraftView(model: model, draftID: id)
                }
            }
        }
        .tint(Theme.green)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
        .task(id: phase) {
            guard phase == .active else { return }
            model.attach(context)
            model.refresh()
        }
    }
}