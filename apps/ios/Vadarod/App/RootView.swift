import SwiftUI
import SwiftData

enum Route: Hashable { case chat, draft(String), voice }

struct RootView: View {
    @Environment(\.scenePhase) private var phase
    @Environment(\.modelContext) private var context
    @State private var model = ChatViewModel()
    @State private var path: [Route] = []
    @State private var settingsOpen = false
    @State private var showVoice = false

    var body: some View {
        NavigationStack(path: $path) {
            HomeView(
                model: model,
                openChat: { path.append(.chat) },
                newChat: { model.newChat(); path.append(.chat) },
                openSession: { model.openSession($0); path.append(.chat) },
                openVoice: { showVoice = true },
                openSettings: { settingsOpen = true }
            )
            .navigationDestination(for: Route.self) { route in
                switch route {
                case .chat:
                    ChatView(model: model, openChat: nil, openSettings: { settingsOpen = true },
                             openDraft: { path.append(.draft($0)) })
                case let .draft(id): DraftView(model: model, draftID: id)
                case .voice: VoiceView(model: model)
                }
            }
        }
        .tint(Theme.palette(for: .light).accent)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
        .fullScreenCover(isPresented: $showVoice) { VoiceView(model: model) }
        .withTheme()
        .task(id: phase) {
            guard phase == .active else { return }
            model.attach(context)
            model.refresh()
        }
    }
}