import SwiftUI
import SwiftData

enum Route: Hashable { case chat, draft(String) }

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
                        StartOrbView(diameter: 136)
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
                do {
                    try await Task.sleep(for: .milliseconds(reduceMotion ? 250 : 700))
                } catch { return }
                withAnimation(reduceMotion ? nil : .easeOut(duration: 0.25)) {
                    showsSplash = false
                }
            }
    }

    private var navigation: some View {
        NavigationStack(path: $path) {
            HomeView(
                model: model,
                openChat: { path.append(.chat) },
                newChat: { model.newChat(); path.append(.chat) },
                openVoice: { showVoice = true },
                openHistory: { setHistory(open: true) },
                openProfile: { profileOpen = true }
            )
            .environment(\.mascotMotionEnabled,
                         !showsSplash && path.isEmpty && !showsHistory && !settingsOpen && !profileOpen && !showVoice)
            .navigationDestination(for: Route.self) { route in
                switch route {
                case .chat:
                    ChatView(model: model, openChat: nil, openSettings: { settingsOpen = true },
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
        .fullScreenCover(isPresented: $showVoice) {
            VoiceView {
                showVoice = false
                path.append(.chat)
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
                Color.black
                    .opacity(showsHistory ? 0.35 : 0)
                    .ignoresSafeArea()
                    .contentShape(Rectangle())
                    .onTapGesture { setHistory(open: false) }
                    .accessibilityHidden(true)

                NavigationStack {
                    ChatHistoryView(
                        model: model,
                        openSession: { id in
                            setHistory(open: false)
                            model.openSession(id)
                            path.append(.chat)
                        },
                        openSettings: { settingsOpen = true },
                        close: { setHistory(open: false) }
                    )
                }
                .frame(width: width)
                .offset(x: showsHistory || reduceMotion ? 0 : -width)
                .opacity(showsHistory || !reduceMotion ? 1 : 0)
                .accessibilityAddTraits(.isModal)
                .accessibilityAction(.escape) { setHistory(open: false) }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .animation(reduceMotion ? .easeOut(duration: 0.16) : .spring(response: 0.48, dampingFraction: 0.88),
                       value: showsHistory)
        }
        .accessibilityHidden(!showsHistory)
        .allowsHitTesting(showsHistory)
    }

    private func setHistory(open: Bool) {
        showsHistory = open
    }
}
