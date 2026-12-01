import SwiftUI
import SwiftData

enum Route: Hashable { case chat(focusComposer: Bool), draft(String) }

struct RootView: View {
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var phase
    @Environment(\.modelContext) private var context
    @State private var model = ChatViewModel()
    @State private var path: [Route] = []
    @State private var settingsOpen = false
    @State private var profileOpen = false
    @State private var showVoice = false
    @State private var openChatAfterVoice = false
    @State private var showsSplash = true
    @State private var showsHistory = false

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
        NavigationStack(path: $path) {
            HomeView(
                model: model,
                openChat: { openChat(focusComposer: true) },
                newChat: {
                    guard path.isEmpty, !model.working else { return }
                    model.newChat()
                    openChat(focusComposer: false)
                },
                openVoice: { showVoice = true },
                openHistory: { setHistory(open: true) },
                openProfile: { profileOpen = true },
                openSettings: { settingsOpen = true }
            )
            .environment(\.mascotMotionEnabled,
                         !showsSplash && path.isEmpty && !showsHistory && !settingsOpen && !profileOpen && !showVoice)
            .navigationDestination(for: Route.self) { route in
                switch route {
                case let .chat(focusComposer):
                    ChatView(model: model, openChat: nil, focusComposerOnEntry: focusComposer, openSettings: { settingsOpen = true },
                             openDraft: { path.append(.draft($0)) })
                case let .draft(id): DraftView(model: model, draftID: id)
                }
            }
        }
        .accessibilityHidden(showsHistory)
        .allowsHitTesting(!showsHistory)
        .overlay { historyDrawer }
        .tint(Theme.palette(for: colorScheme).accent)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
        .sheet(isPresented: $profileOpen) { ProfileView() }
        .fullScreenCover(isPresented: $showVoice, onDismiss: {
            guard openChatAfterVoice else { return }
            openChatAfterVoice = false
            openChat(focusComposer: true)
        }) {
            VoiceView {
                openChatAfterVoice = true
                showVoice = false
            }
        }
        .withTheme()
        .task(id: phase) {
            guard phase == .active else { return }
            model.attach(context)
            model.refresh()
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

                    NavigationStack {
                        ChatHistoryView(
                            model: model,
                            openSession: { id in
                                guard !model.working else { return }
                                setHistory(open: false)
                                model.openSession(id)
                                openChat(focusComposer: false)
                            },
                            openSettings: { settingsOpen = true },
                            close: { setHistory(open: false) }
                        )
                    }
                    .frame(width: width)
                    .accessibilityAddTraits(.isModal)
                    .accessibilityAction(.escape) { setHistory(open: false) }
                    .transition(reduceMotion ? .opacity : .move(edge: .leading).combined(with: .opacity))
                    .zIndex(1)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .animation(.easeOut(duration: reduceMotion ? 0.12 : 0.22), value: showsHistory)
        }
        .accessibilityHidden(!showsHistory)
        .allowsHitTesting(showsHistory)
    }

    private func openChat(focusComposer: Bool) {
        guard path.isEmpty else { return }
        path.append(.chat(focusComposer: focusComposer))
    }

    private func setHistory(open: Bool) {
        showsHistory = open
    }
}
