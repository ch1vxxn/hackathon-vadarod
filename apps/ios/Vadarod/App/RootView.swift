import SwiftUI
import SwiftData

enum Route: Hashable { case draft(String), documents }

struct RootView: View {
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var phase
    @Environment(\.modelContext) private var context
    @State private var model = ChatViewModel()
    @State private var path: [Route] = []
    @State private var settingsOpen = false
    @State private var profileOpen = false
    @AppStorage("bubi.appearance") private var appearance = "system"
    @State private var showsSplash = true
    @State private var showsHistory = false
    @State private var showsStart = true

    var body: some View {
        navigation
            .accessibilityHidden(showsSplash)
            .allowsHitTesting(!showsSplash)
            .overlay {
                if showsSplash {
                    ZStack {
                        RadialGradient(
                            colors: [
                                Color(red: 0.08, green: 0.45, blue: 0.34),
                                Color(red: 0.04, green: 0.29, blue: 0.22),
                                Color(red: 0.01, green: 0.16, blue: 0.12)
                            ],
                            center: .center, startRadius: 16, endRadius: 460
                        )
                        StartOrbView(diameter: 136, animated: false)
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .ignoresSafeArea()
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("Запуск BUBI")
                    .transition(.opacity)
                }
            }
            .task {
                guard showsSplash else { return }
                if reduceMotion { showsSplash = false; return }
                do {
                    try await Task.sleep(for: .milliseconds(180))
                } catch { return }
                withAnimation(.easeOut(duration: 0.16)) {
                    showsSplash = false
                }
            }
    }

    private var navigation: some View {
        ZStack {
            chatNavigation
                .accessibilityHidden(showsHistory)
                .allowsHitTesting(!showsHistory)
        }
        .overlay { historyDrawer }
        .tint(Theme.palette(for: colorScheme).accent)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
        .sheet(isPresented: $profileOpen) { ProfileView(model: model) }
        .preferredColorScheme(appearance == "dark" ? .dark : appearance == "light" ? .light : nil)
        .withTheme()
        .task(id: phase) {
            guard phase == .active else { return }
            model.attach(context)
            model.refresh()
        }
    }

    private var chatNavigation: some View {
        NavigationStack(path: $path) {
            ChatView(
                model: model,
                openMenu: { setHistory(open: true) },
                newChat: {
                    if model.settings.token.isEmpty || model.settings.url == nil { settingsOpen = true }
                    else { model.newChat() }
                },
                openSettings: { settingsOpen = true },
                openDraft: { path.append(.draft($0)) },
                showsStart: $showsStart
            )
            .environment(\.mascotMotionEnabled,
                         !showsSplash && path.isEmpty && !showsHistory && !settingsOpen && !profileOpen)
            .navigationDestination(for: Route.self) { route in
                switch route {
                case let .draft(id):
                    DraftView(model: model, draftID: id)
                case .documents:
                    ConversationWorkspaceView(
                        model: model,
                        openSettings: { settingsOpen = true },
                        ask: { prompt in
                            model.replaceComposerText(prompt)
                            path.removeAll()
                            model.send()
                        }
                    )
                    .task { model.refresh() }
                }
            }
        }
    }

    private var historyDrawer: some View {
        GeometryReader { geometry in
            let width = min(390, geometry.size.width * 0.88)
            ZStack(alignment: .leading) {
                if showsHistory {
                    Color.black.opacity(0.35)
                        .ignoresSafeArea()
                        .contentShape(Rectangle())
                        .onTapGesture { setHistory(open: false) }
                        .accessibilityHidden(true)
                        .transition(.opacity)

                    ChatHistoryView(
                        model: model,
                        openSession: { id in
                            guard !model.working else { return }
                            setHistory(open: false)
                            showsStart = false
                            model.openSession(id)
                        },
                        openHome: {
                            setHistory(open: false)
                            path.removeAll()
                            showsStart = true
                        },
                        openSettings: { setHistory(open: false); settingsOpen = true },
                        openDocuments: { setHistory(open: false); path.append(.documents) },
                        openProfile: { setHistory(open: false); profileOpen = true },
                        close: { setHistory(open: false) }
                    )
                    .frame(width: width, height: geometry.size.height)
                    .accessibilityAddTraits(.isModal)
                    .accessibilityAction(.escape) { setHistory(open: false) }
                    .transition(reduceMotion ? .opacity : .move(edge: .leading).combined(with: .opacity))
                    .zIndex(1)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .animation(.easeOut(duration: reduceMotion ? 0.12 : 0.24), value: showsHistory)
        }
        .accessibilityHidden(!showsHistory)
        .allowsHitTesting(showsHistory)
        .ignoresSafeArea(.keyboard)
    }

    private func setHistory(open: Bool) {
        showsHistory = open
    }
}
